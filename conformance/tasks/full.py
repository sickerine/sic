#!/usr/bin/env python3
"""Fills the disk under a server at every stage of its work, and looks at what it does then and afterwards.

    full.py PROGRAM FILE --disk FOLDER [--only STAGE...] [--free BYTES...] [--quiet]

FOLDER is a small file system of its own, a few hundred MB, that has nothing else on it: everything in it is
removed. The file has a document with a unique `id` and a `title` per line, at least 60,000.

Each trial starts the server on a copy of the same data, leaves so many bytes free, and sends one request.
While the disk is full the server has to answer searches, everything it accepted has to be there, and no
file may be left of what it couldn't finish. Then there's room again. Without a restart, what waited has to
be done, and the same request has to succeed. After a kill and a start all documents have to be the same.
"""

import argparse
import contextlib
import http.client
import json
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path

from both import Server, named_files

BASE, MORE = 20_000, 40_000
KIB, MIB = 1 << 10, 1 << 20


class Disk:
    """A small file system, of which a file takes all that isn't to be free."""

    def __init__(self, folder):
        self.folder = Path(folder)
        if not os.path.ismount(self.folder):
            sys.exit(f"{folder} isn't a file system of its own.")
        self.filler = self.folder / "filler"

    def free(self):
        s = os.statvfs(self.folder)
        return s.f_bavail * s.f_frsize

    def leave(self, size):
        """Fills all but so many bytes."""
        piece = os.urandom(MIB)
        with open(self.filler, "ab", buffering=0) as f:
            for step in (MIB, 4 * KIB):
                while self.free() >= size + step:
                    try:
                        f.write(piece[:step])
                    except OSError:
                        break
        for _ in range(100):
            if self.free() >= size:
                break
            os.truncate(self.filler, max(0, self.filler.stat().st_size - max(4 * KIB, size - self.free())))

    def empty(self):
        self.filler.unlink(missing_ok=True)

    def clear(self):
        for p in self.folder.iterdir():
            if p.is_dir() and not p.name.startswith("."):
                shutil.rmtree(p)
            elif p.is_file():
                p.unlink()


class Trial:
    def __init__(self, o, disk, base, load, stage, free):
        self.o, self.disk, self.load, self.stage, self.free = o, disk, load, stage, free
        self.wrong, self.searches, self.slowest, self.lowest = [], 0, 0.0, None
        disk.clear()
        self.folder = disk.folder / "run"
        shutil.copytree(base, self.folder, symlinks=True)
        self.server = Server(o.program, self.folder, *o.more)
        self.documents = {"a": dict(load.base), "b": dict(load.small)}

    def ask(self, *request):
        return self.server.ask(*request)

    def tasks(self):
        return {t["uid"]: t for t in self.ask("GET", "/tasks?limit=1000")[1]["results"]}

    def search(self, wanted=None):
        """Searches on a connection of its own until told to stop."""
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=30)
        headers = {"Authorization": "Bearer masterkeymasterkey", "Content-Type": "application/json"}
        while not self.over.is_set():
            i, title = self.load.titles[self.searches % len(self.load.titles)]
            began = time.monotonic()
            try:
                connection.request("POST", "/indexes/a/search", json.dumps({"q": title, "limit": 50, "attributesToRetrieve": ["id"]}), headers)
                r = connection.getresponse()
                body = json.loads(r.read())
            except (OSError, http.client.HTTPException, ValueError) as e:
                self.wrong.append(f"a search failed: {e!r}")
                return
            if r.status != 200 or i not in [h["id"] for h in body["hits"]]:
                self.wrong.append(f"a search for the title of {i} gives {r.status} {json.dumps(body)[:200]}")
                return
            self.searches += 1
            self.slowest = max(self.slowest, time.monotonic() - began)
            free = self.disk.free()
            self.lowest = free if self.lowest is None else min(self.lowest, free)
            time.sleep(0.01)

    def look(self, when):
        """Compares all documents."""
        there = {x["uid"]: x for x in self.ask("GET", "/indexes?limit=100")[1]["results"]}
        for uid, documents in self.documents.items():
            if uid not in there:
                self.wrong.append(f"{when}: the index {uid} isn't there")
                continue
            got = self.ask("GET", f"/indexes/{uid}/documents?limit=1000000")[1]["results"]
            got = {d["id"]: d for d in got}
            if got != documents:
                odd = [i for i in got.keys() | documents.keys() if got.get(i) != documents.get(i)]
                self.wrong.append(f"{when}: {len(odd)} documents of {uid} are missing or different, {len(got)} are there of {len(documents)}, such as {json.dumps(got.get(odd[0]))[:150]}")
        for uid in there.keys() - self.documents.keys() - {"c"}:
            self.wrong.append(f"{when}: there's an index {uid}")

    def effect(self):
        """What the request does to the documents."""
        a = self.documents["a"]
        effect = self.stage.effect
        if effect == "more":
            a.update(self.load.more)
        elif effect == "one":
            a[-1] = {"id": -1, "title": "one"}
        elif effect == "less":
            for i in self.load.some:
                a.pop(i, None)
        elif effect == "edit":
            for i, d in a.items():
                a[i] = {**d, "seen": d.get("seen", 0) + 1}
        elif effect == "drop":
            self.documents.pop("b", None)

    def left_over(self, waiting):
        """Files of what couldn't be finished."""
        data = self.folder / "data"
        found = [str(p.relative_to(self.folder)) for p in self.folder.rglob("*") if p.is_file() and (".blood-tmp-" in p.name or p.name.endswith((".dump.part", ".snapshot.part", ".new", ".moved")) or "scratch" in p.parts)]
        for folder in (data / "files", data / "update_files"):
            if folder.exists() and not waiting:
                found += [str(p.relative_to(self.folder)) for p in folder.iterdir()]
        for index in (data / "indexes").iterdir():
            if (index / "manifest").exists():
                m = json.loads((index / "manifest").read_bytes()[:-8])
                top = m["next"]
                named = named_files(m)
                # Small commits are in the log, and the manifest doesn't know their segments yet.
                found += [f"{p.relative_to(self.folder)} of {p.stat().st_size} bytes" for p in index.iterdir() if p.stem.isdigit() and int(p.stem) not in named and (int(p.stem) < top or p.stat().st_size > 256 * KIB)]
        return found

    def check_files(self, waiting=False, *, full=False):
        # A restarted worker can already be joining segments. Give it time to finish its own temporary file.
        until = time.monotonic() + self.o.patience
        while left := self.left_over(waiting):
            if full:
                # A full disk can leave an empty attempt file. Check it again once there's room.
                attempt = self.folder / "data/attempt.new"
                if self.o.ours and "data/attempt.new" in left:
                    try:
                        if attempt.stat().st_size == 0:
                            left.remove("data/attempt.new")
                    except FileNotFoundError:
                        left.remove("data/attempt.new")
                if not left:
                    return
            if full or time.monotonic() >= until:
                self.wrong.append(f"left over: {left[:6]}")
                return
            time.sleep(0.05)

    def run(self):
        before = self.tasks()
        self.over = threading.Event()
        self.thread = thread = threading.Thread(target=self.search)
        if self.stage.name != "joining":
            # What it does for an index that was just opened is over by then.
            self.ask("POST", "/indexes/a/search", {"q": "the"})
            time.sleep(0.3)
        self.disk.leave(self.free)
        thread.start()
        if self.stage.request == "many":
            try:
                return self.many()
            finally:
                self.over.set()
                thread.join()
        said, uid = "", None
        try:
            if self.stage.request:
                status, answer = self.send()
                if status == 202:
                    uid = answer["taskUid"]
                else:
                    said = f"{status} {answer.get('code')}: {answer.get('message')}" if status >= 400 else f"{status}"
            until = time.monotonic() + self.o.patience
            while time.monotonic() < until and (uid is None or self.tasks()[uid]["status"] in ("enqueued", "processing")):
                time.sleep(0.02)
        except (OSError, http.client.HTTPException) as e:
            self.wrong.append(f"no answer: {e!r}")
        alive = self.server.process.poll() is None
        if not alive:
            self.wrong.append(f"the server ended with {self.server.process.returncode}")
            self.over.set()
            thread.join()
            self.disk.empty()
            self.server.start()
        there = self.tasks()
        if lost := before.keys() - there.keys():
            self.wrong.append(f"tasks {lost} are gone")
        extra = there.keys() - before.keys() - {uid}
        if extra:
            self.wrong.append(f"there are tasks nobody was told of: {[(there[t]['type'], there[t]['status']) for t in extra]}")
        done = False
        if uid is not None:
            t = there.get(uid)
            if not t:
                self.wrong.append(f"the accepted task {uid} is gone")
            else:
                said = t["status"] + (f" {t['error']['code']}: {t['error']['message']}" if t["error"] else "")
                done = t["status"] == "succeeded"
        elif self.stage.request and said and int(said.split()[0]) < 300:
            done = True
        waiting = uid is not None and there.get(uid, {}).get("status") in ("enqueued", "processing")
        time.sleep(0.1)
        self.check_files(waiting, full=True)
        after = self.disk.free()
        if self.stage.name == "joining":
            said = f"{self.pieces()} segments, then "
            if self.free < 8 * MIB and self.pieces() == 1:
                self.wrong.append("nothing was left to join")
        # There's room again.
        self.disk.empty()
        if waiting:
            until = time.monotonic() + 30
            while time.monotonic() < until and self.server.busy():
                time.sleep(0.05)
            t = self.tasks()[uid]
            said += f", then {t['status']}" + (f" {t['error']['code']}" if t["error"] else "")
            done = t["status"] == "succeeded"
            if not done:
                self.wrong.append("what waited wasn't done after there was room")
        if done:
            self.effect()
        elif self.stage.request:
            status, answer = self.send()
            self.server.settle()
            t = self.tasks()[answer["taskUid"]] if status == 202 else {"status": "succeeded" if status < 300 else str(answer), "error": None}
            if t["status"] != "succeeded":
                self.wrong.append(f"with room it's {t['status']} {t['error']}")
            else:
                self.effect()
        if self.stage.name == "joining":
            # It looks once a minute whether there's room now.
            until = time.monotonic() + 70
            while time.monotonic() < until and self.pieces() > 1:
                time.sleep(0.2)
            said += f"{self.pieces()} segments in the end"
        self.over.set()
        if thread.is_alive():
            thread.join()
        self.look("with room again")
        self.server.stop(signal.SIGKILL)
        self.server.start()
        self.look("after a kill")
        self.check_files()
        self.server.stop()
        return said, after

    def many(self):
        """Sends small documents, and then settings, until a few are refused. All that were accepted have to be there and
        end, and those that say so have to be done."""
        before, refused, accepted, n = len(self.tasks()), {}, {}, 0
        for request in (lambda: ("POST", f"{A}/documents", [{"id": -n, "title": "one " * 200}]), lambda: ("PATCH", "/indexes/b/settings", {"stopWords": [f"{n}" * 40]})):
            some = 0
            while some < 20 and n < 9000:
                n += 1
                status, answer = self.ask(*request())
                if status == 202:
                    accepted[answer["taskUid"]] = -n if request()[0] == "POST" else None
                else:
                    some += 1
                    refused[f"{status} {answer['code']}"] = refused.get(f"{status} {answer['code']}", 0) + 1
        time.sleep(self.o.patience)
        full = self.ended(accepted, False)
        # A start doesn't change anything, whether the disk is full or not.
        self.over.set()
        self.thread.join()
        self.server.stop(signal.SIGKILL)
        self.server.start()
        there = self.ask("GET", "/tasks?limit=1")[1]["total"]
        if there != before + len(accepted):
            self.wrong.append(f"{before + len(accepted)} tasks were accepted, and there are {there}")
        started = self.server.took
        time.sleep(self.o.patience)
        again = self.ended(accepted, False)
        # Deleting has to work, or nobody could make room.
        status, answer = self.ask("DELETE", "/indexes/b", None)
        until = time.monotonic() + self.o.patience
        while status == 202 and time.monotonic() < until and self.ask("GET", f"/tasks/{answer['taskUid']}")[1]["status"] in ("enqueued", "processing"):
            time.sleep(0.02)
        dropped = self.ask("GET", f"/tasks/{answer['taskUid']}")[1]["status"] if status == 202 else f"{status} {answer['code']}"
        if dropped == "succeeded":
            self.documents.pop("b")
        self.check_files(True, full=True)
        after = self.disk.free()
        self.disk.empty()
        self.server.settle()
        done = self.ended(accepted, True)
        if self.o.ours and (self.folder / "data/attempt.new").exists():
            # Only the next batch replaces the attempt file if nothing was waiting for room.
            status, reply = self.ask("PATCH", f"{A}/settings", {"filterableAttributes": ["id"]})
            self.server.settle()
            if status != 202 or self.tasks()[reply["taskUid"]]["status"] != "succeeded":
                self.wrong.append("the next batch failed with room again")
        self.look("with room again")
        self.check_files()
        return f"{len(accepted)} accepted, then {refused}; {full}; after a start in {started * 1000:.0f} ms {again}; the index b: {dropped}; with room {done}", after

    def ended(self, accepted, last):
        """How many tasks ended in which way. The last time, notes the documents of those that succeeded."""
        there, at = {}, None
        while True:
            page = self.ask("GET", "/tasks?limit=1000" + (f"&from={at}" if at is not None else ""))[1]
            there.update((t["uid"], t) for t in page["results"])
            at = page["next"]
            if at is None:
                break
        counts = {}
        for uid, i in accepted.items():
            t = there.get(uid)
            how = "gone" if t is None else t["status"] + (" " + t["error"]["code"] if t["error"] else "")
            counts[how] = counts.get(how, 0) + 1
            if how == "gone" or last and how not in ("succeeded", "failed no_space_left_on_device"):
                self.wrong.append(f"the accepted task {uid} is {how}")
            if last and how == "succeeded" and i is not None:
                self.documents["a"][i] = {"id": i, "title": "one " * 200}
        return counts

    def pieces(self):
        return len(json.loads((min((self.folder / "data/indexes").iterdir()) / "manifest").read_bytes()[:-8])["pieces"]) if self.o.ours else "?"

    def send(self):
        method, path, body = self.stage.request[:3]
        if body == "more":
            return self.ask(method, path, self.load.body, "application/x-ndjson")
        if body == "some":
            body = self.load.some
        return self.ask(method, path, body)


class Stage:
    def __init__(self, name, request, effect="", free=()):
        self.name, self.request, self.effect, self.free = name, request, effect, free


A = "/indexes/a"
STAGES = [
    Stage("one document", ("POST", f"{A}/documents", [{"id": -1, "title": "one"}]), "one", [0, 8 * KIB, 64 * KIB, 2 * MIB]),
    Stage("many documents", "many", "", [0, 64 * KIB, 1 * MIB, 3 * MIB, 6 * MIB]),
    Stage("upload", ("POST", f"{A}/documents", "more"), "more", [0, 64 * KIB, 4 * MIB, 15 * MIB, 18 * MIB, 20 * MIB, 22 * MIB, 24 * MIB, 28 * MIB, 32 * MIB, 40 * MIB]),
    Stage("settings", ("PATCH", f"{A}/settings", {"searchableAttributes": ["title"], "filterableAttributes": ["by"], "sortableAttributes": ["time"]}), "", [0, 64 * KIB, 512 * KIB, 2 * MIB, 4 * MIB, 8 * MIB]),
    Stage("deletion", ("POST", f"{A}/documents/delete-batch", "some"), "less", [0, 8 * KIB, 64 * KIB, 512 * KIB]),
    Stage("edition", ("POST", f"{A}/documents/edit", {"function": "if doc.seen == () { doc.seen = 0 } doc.seen += 1"}), "edit", [0, 64 * KIB, 1 * MIB, 4 * MIB, 8 * MIB]),
    Stage("drop index", ("DELETE", "/indexes/b", None), "drop", [0, 8 * KIB]),
    Stage("create index", ("POST", "/indexes", {"uid": "c", "primaryKey": "id"}), "", [0, 8 * KIB, 64 * KIB]),
    Stage("dump", ("POST", "/dumps", None), "", [0, 64 * KIB, 1 * MIB, 2 * MIB, 4 * MIB]),
    Stage("snapshot", ("POST", "/snapshots", None), "", [0, 64 * KIB, 1 * MIB, 4 * MIB, 8 * MIB]),
    Stage("key", ("POST", "/keys", {"actions": ["search"], "indexes": ["*"], "expiresAt": None}), "", [0, 8 * KIB]),
    Stage("joining", None, "", [0, 64 * KIB, 1 * MIB, 4 * MIB, 16 * MIB]),
]


class Load:
    def __init__(self, path):
        with open(path, "rb") as f:
            lines = [line for line, _ in zip(f, range(BASE + MORE))]
        documents = [json.loads(line) for line in lines]
        self.lines = lines
        self.base = {d["id"]: d for d in documents[:BASE]}
        self.more = {d["id"]: d for d in documents[BASE:]}
        self.small = {d["id"]: d for d in documents[:1000]}
        self.body = b"".join(lines[BASE:])
        self.some = [d["id"] for d in documents[5000:5100]]
        self.titles = [(d["id"], d["title"]) for d in documents[:2000] if len(d.get("title", "").split()) > 4 and '"' not in d["title"] and " -" not in d["title"]][:200]


def base(o, load, folder, joined):
    """The data that every trial starts with. If its segments aren't to be joined, the server is killed before it does that."""
    server = Server(o.program, folder, *o.more)
    server.ask("PATCH", "/experimental-features", {"editDocumentsByFunction": True})
    server.ask("PATCH", f"{A}/settings", {"filterableAttributes": ["id"]})
    step = BASE // 5
    for at in range(0, BASE, step):
        server.ask("POST", f"{A}/documents?primaryKey=id", b"".join(load.lines[at : at + step]), "application/x-ndjson")
        server.settle()
    server.ask("POST", "/indexes/b/documents?primaryKey=id", b"".join(load.lines[:1000]), "application/x-ndjson")
    server.settle()
    if joined:
        server.ask("GET", f"{A}/search?q=a")
        time.sleep(3)
    server.stop(signal.SIGKILL)
    (folder / "output").unlink()
    (folder / "output").symlink_to(o.output)
    return folder


def size(n):
    return f"{n / MIB:g} MiB" if n >= MIB else f"{n / KIB:g} KiB"


def main():
    more = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("program", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("file")
    p.add_argument("--disk", required=True)
    p.add_argument("--only", nargs="+")
    p.add_argument("--free", nargs="+", type=int)
    p.add_argument("--patience", type=float, default=4, help="how long a task may stay unfinished before there's room again, in seconds")
    o = p.parse_args(sys.argv[1 : sys.argv.index("--")] if more else sys.argv[1:])
    o.more, o.ours = more, "meili" not in o.program.name
    disk, load, bad, trials = Disk(o.disk), Load(o.file), 0, 0
    with tempfile.TemporaryDirectory() as root:
        o.output = Path(root) / "output"
        stages = [s for s in STAGES if (o.ours or s.name != "joining") and (not o.only or s.name in o.only)]
        bases = {joined: base(o, load, Path(root) / f"base-{joined}", joined) for joined in {s.name != "joining" for s in stages}}
        for stage in stages:
            for free in o.free or stage.free:
                o.output.write_bytes(b"")
                trial = Trial(o, disk, bases[stage.name != "joining"], load, stage, free)
                try:
                    said, after = trial.run()
                finally:
                    disk.empty()
                    with contextlib.suppress(OSError):
                        trial.server.stop(signal.SIGKILL)
                trials += 1
                bad += bool(trial.wrong)
                print(f"{stage.name}, {size(free)} free: {said}. {trial.searches} searches, the slowest {trial.slowest * 1000:.0f} ms, {size(after)} free afterwards, at least {size(trial.lowest or 0)}", flush=True)
                for w in trial.wrong:
                    print(f"    WRONG {w}")
                for line in [x for x in o.output.read_text(errors="replace").splitlines() if "listening" not in x][:3]:
                    print(f"    | {line[:300]}")
    disk.clear()
    print(f"{trials} trials, {bad} wrong")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
