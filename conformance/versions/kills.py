#!/usr/bin/env python3
"""Kills sic at chosen changes of files, and damages its files, on folders that an older version wrote.

    kills.py OLD NEW WORK [--seeds 1-16] [--jobs N] [--seconds N] [--prepare | --fetch]

For each seed OLD writes a folder of made-up documents. NEW starts on copies of it, adds and deletes documents and joins
segments, and is killed before, after or in the middle of one of all the changes it makes to files. Started again, it
has to have every document of the tasks it knows, and give the same answers as a server that wasn't killed.

Then bytes of single files are changed in a folder of NEW's. It may refuse to start or answer with errors. No document may come
back changed without an error, no index may vanish, and it has to go on taking documents. What it may do is counted, with
an example of each: a client's own vectors have no checksum that's looked at before the next join, and searches can go wrong.

It needs a C compiler. WORK/kills-OLD-NEW.json has every fault, and folders to look at are kept in WORK/faults.
"""

import collections
import json
import mmap
import os
import random
import shutil
import struct
import time
from pathlib import Path

from common import HERE, Server, copy, gone, options, program, run, small, work_through

DOCS = "/indexes/a"
WAYS = {1: "before", 2: "after", 3: "in the middle of"}
KINDS = {"w": "a write", "s": "a sync", "t": "a cut", "r": "a rename", "l": "a link", "u": "a removal", "d": "a new folder", "c": "a copy", "a": "a reservation", "o": "a new file"}


class Folder:
    """Everything random about one folder: its words, settings, documents and searches."""

    def __init__(self, seed):
        self.r = r = random.Random(seed)
        self.words = ["".join(r.choices("aabcdeilnorstu", k=r.choice([2, 3, 4, 5, 6, 7, 9]))) for _ in range(4000)] + ["é", "мир", "日本", "straße", "naïve"]
        self.size = r.choice([0, 3, 8, 32])  # of vectors
        self.wide = r.random() < 0.4

    def word(self):
        r, w = self.r, self.words[int(len(self.words) * self.r.random() ** 3)]
        kind = r.random()
        if kind < 0.8:
            return w
        # Spellings that a key doesn't tell: capitals anywhere, accents, joined and dotted names.
        return r.choice([w.capitalize(), w.upper(), "".join(c.upper() if r.random() < 0.4 else c for c in w), r.choice(["Mc", "O’", "de ", "ß", "ǅ"]) + w,
                         f"{w} ", f" {w}", w.replace("a", "á"), (w + " ") * r.randrange(2, 40), "\u0301" + w, w + "\U0001f600"])

    def text(self, n):
        return " ".join(self.word() for _ in range(n))

    def value(self):
        r = self.r
        return r.choice([lambda: None, lambda: True, lambda: r.randrange(-10**12, 10**12), lambda: r.random() * 10 ** r.randrange(-5, 20), lambda: "", self.word,
                         lambda: self.text(3), list, dict, lambda: [self.word() for _ in range(r.randrange(6))], lambda: {"a": self.word(), "b": {"c": r.randrange(9)}}])()

    def document(self, i, part=False):
        r, d = self.r, {"id": i}
        if r.random() < 0.95:
            d["title"] = self.text(r.randrange(1, 8))
        if r.random() < 0.7:
            d["body"] = self.text(r.choice([0, 1, 5, 40, 200]))
        if r.random() < 0.8:
            d["n"] = r.randrange(50)
        if r.random() < 0.5:
            d["g"] = [self.word() for _ in range(r.randrange(1, 4))]
        if r.random() < 0.4:
            d["any"] = self.value()
        if r.random() < 0.1:
            d["_geo"] = {"lat": r.uniform(-80, 80), "lng": r.uniform(-170, 170)}
        if self.wide and r.random() < 0.05:
            d.update({f"w{k}": self.value() for k in range(r.choice([10, 300]))})
        if r.random() < 0.001:
            d["body"] = self.text(70_000)
        if part:
            return {k: v for k, v in d.items() if k == "id" or r.random() < 0.5}
        if self.size:
            d["_vectors"] = {"e": [round(r.gauss(0, 1), 3) for _ in range(self.size)] if r.random() < 0.9 else None}
        return d

    def settings(self):
        r, s = self.r, {}
        s["filterableAttributes"] = r.choice([["n", "g"], ["n", "g", "any", "_geo"], ["*"]])
        s["sortableAttributes"] = r.choice([[], ["n"], ["_geo", "n", "title"]])
        s["searchableAttributes"] = r.choice([["title", "body"], ["body", "title", "g"], ["*"]])
        if r.random() < 0.2:
            s["stopWords"] = self.words[:3]
        if self.size:
            s["embedders"] = {"e": {"source": "userProvided", "dimensions": self.size}}
        return s

    def steps(self):
        """What the older version does, and then what the newer one does while it's killed."""
        r, n = self.r, 0
        first = [("PATCH", DOCS + "/settings", self.settings())]
        for _ in range(r.choice([2, 3, 4])):
            count = r.choice([130, 1000, 2000])
            first.append(("POST", DOCS + "/documents?primaryKey=id", [self.document(n + i) for i in range(count)]))
            n += count
        first.append(("PUT", DOCS + "/documents", [self.document(r.randrange(n), True) for _ in range(300)]))
        first.append(("POST", DOCS + "/documents/delete-batch", [r.randrange(n) for _ in range(r.choice([1, 300]))]))
        # Enough text that it's worth learning a model for documents.
        more = [("POST", DOCS + "/documents", [self.document(n + 2000 * k + i) for i in range(1500)]) for k in range(2)]
        return first, [*more, ("POST", DOCS + "/documents/delete-batch", [r.randrange(n + 3500) for _ in range(900)])]

    def searches(self, count):
        r, found = self.r, []
        for _ in range(count):
            q = {"q": self.text(r.choice([0, 1, 1, 2, 2, 3])), "limit": r.choice([5, 20, 200]), "attributesToRetrieve": ["id"], "showRankingScore": True}
            if r.random() < 0.2:
                q["q"] = q["q"][:-1]
            if r.random() < 0.3:
                q["filter"] = r.choice([f"n = {r.randrange(50)}", f"n > {r.randrange(50)}", f"g = {json.dumps(self.word())}", "NOT n 3 TO 9", "g EXISTS"])
            if r.random() < 0.2:
                q["facets"] = r.choice([["n"], ["g"], ["*"]])
            if self.size and r.random() < 0.2:
                q["vector"], q["hybrid"] = [round(r.gauss(0, 1), 3) for _ in range(self.size)], {"embedder": "e", "semanticRatio": r.choice([0.5, 1])}
            found.append(q)
        return found


def state(server, searches):
    """All that a client can see of the index."""
    status, documents = server.ask("GET", DOCS + "/documents?limit=1000000&retrieveVectors=true")
    if status != 200:
        return {"documents": (status, documents)}
    stats = server.ask("GET", DOCS + "/stats")[1]
    seen = {"documents": documents["results"], "settings": server.ask("GET", DOCS + "/settings"),
            "counts": {k: stats.get(k) for k in ("numberOfDocuments", "fieldDistribution", "numberOfEmbeddings")}}
    for i, q in enumerate(searches):
        status, answer = server.ask("POST", DOCS + "/search", q)
        seen[f"search {i}"] = status, {k: v for k, v in answer.items() if k not in ("processingTimeMs", "requestUid")}
    return seen


def difference(right, got, searches):
    """The first few things that aren't the same, or nothing."""
    out = []
    for key in right:
        if right[key] == got.get(key):
            continue
        if key == "documents" and isinstance(got[key], list):
            a, b = ({d["id"]: d for d in x[key]} for x in (right, got))
            wrong = [i for i in {*a, *b} if a.get(i) != b.get(i)]
            out.append({"documents": len(wrong) or "in another order", "first": [small([a.get(i), b.get(i)]) for i in wrong[:2]]})
        else:
            out.append({key: small(right[key]), "instead": small(got.get(key)), **({"asked": searches[int(key[7:])]} if key.startswith("search ") else {})})
    return out[:4]


def quiet(server, folder, still=1.0, most=30):
    """Waits until segments aren't joined anymore."""
    began = changed = time.monotonic()
    was = None
    while time.monotonic() - began < most and server.process.poll() is None:
        now = sorted(f.name for f in folder.rglob("*.seg"))
        if now != was:
            was, changed = now, time.monotonic()
        elif time.monotonic() - changed > still:
            return
        time.sleep(0.1)


class Control:
    """The file through which kill.c counts and is told when to kill."""

    def __init__(self, path, library):
        path.write_bytes(bytes(4096))
        self.library, self.path = library, path
        with open(path, "r+b") as f:
            self.map = mmap.mmap(f.fileno(), 4096)

    def arm(self, at=0, how=0):
        self.map[:40] = struct.pack("5Q", 0, at, how, 0, 0)

    def read(self):
        count, _, _, what, _ = struct.unpack("5Q", self.map[:40])
        return count, chr(what) if what else None

    def wait(self):
        """Until the server that was killed has ended. Its parent, which we started, can be gone before it."""
        pid, = struct.unpack("Q", self.map[32:40])
        gone([pid] if pid else [])

    def start(self, binary, folder):
        os.environ.update(LD_PRELOAD=str(self.library), KILL_AT=str(self.path))
        try:
            return Server(binary, folder)
        finally:
            del os.environ["LD_PRELOAD"], os.environ["KILL_AT"]


def keep(folder, work, name):
    """Copies a folder to where it can be looked at. Three of a seed are enough."""
    to = work / "faults" / name
    if len(list(to.parent.glob(f"{name.split('-')[0]}-*"))) >= 3:
        return None
    shutil.rmtree(to, ignore_errors=True)
    to.parent.mkdir(exist_ok=True)
    shutil.copytree(folder, to)
    return f"faults/{name}"


def kills(seed, work, here, old, new, seconds, counts, faults):
    made = Folder(f"kills {seed}")
    first, more = made.steps()
    searches = made.searches(50)
    base, whole, trial = here / "base", here / "whole", here / "trial"
    server = Server(old, base)
    for step in first:
        server.do(*step)
    right = [state(server, searches)]
    server.stop()
    # What it's like without a kill, and how many changes of files there are.
    control = Control(here / "control", work / "kill.so")
    copy(base / "data", whole / "data")
    control.arm()
    server = control.start(new, whole)
    marks = [control.read()[0]]
    unlike = difference(right[0], state(server, searches), searches)
    if unlike:
        faults.append({"seed": seed, "what": "the newer version reads the folder otherwise", "differences": unlike, "folder": keep(base, work, f"{seed}-read")})
    for step in more:
        server.do(*step)
        right.append(state(server, searches))
    quiet(server, whole, 3)
    marks.append(control.read()[0])
    unlike = difference(right[-1], state(server, searches), searches)
    if unlike:
        faults.append({"seed": seed, "what": "joining changed answers", "differences": unlike, "folder": keep(whole, work, f"{seed}-joined")})
    server.stop()
    assert marks[1] > marks[0] > 0, "kill.so sees no changes of files"
    chance, end, n = random.Random(f"places {seed}"), time.monotonic() + seconds, 0
    while time.monotonic() < end:
        n += 1
        # Often during the first start, which changes the folder of an older version.
        at, how = chance.randint(1, marks[0] + 1) if chance.random() < 0.3 else chance.randint(1, marks[1]), chance.choice([1, 2, 3])
        copy(base / "data", trial / "data")
        control.arm(at, how)
        server = None
        try:
            server = control.start(new, trial)
            for step in more:
                server.do(*step, patience=60)
            until = time.monotonic() + 4
            while server.process.poll() is None and time.monotonic() < until:
                time.sleep(0.05)
        except (SystemExit, Exception):
            pass  # It was killed meanwhile.
        kind = control.read()[1]
        if server:
            server.kill()
        control.wait()
        control.arm()
        counts["kills"] += kind is not None
        # Only a write can be left half done.
        when = f"{WAYS[2 if how == 3 and kind != 'w' else how]} {KINDS[kind]}" if kind else "not at all, it had fewer changes"
        counts[f"killed {when}"] += 1
        about = {"seed": seed, "kill": n, "at change": at, "how": when}
        try:
            server = Server(new, trial)
        except SystemExit as error:
            faults.append({**about, "what": "doesn't start again", "says": str(error)[-600:], "folder": keep(trial, work, f"{seed}-kill-{n}")})
            continue
        try:
            until = time.monotonic() + 120
            while server.ask("GET", "/tasks?statuses=enqueued,processing&limit=1")[1]["total"]:
                assert time.monotonic() < until, "tasks don't end"
                time.sleep(0.05)
            known = server.ask("GET", "/tasks?limit=1")[1]["total"] - len(first)
            assert 0 <= known <= len(more), f"it knows {known} of {len(more)} tasks after the first ones"
            unlike = difference(right[known], state(server, searches), searches)
            if not unlike and chance.random() < 0.4:
                quiet(server, trial)
                unlike = difference(right[known], state(server, searches), searches)
            left = [f.name for f in (trial / "data").rglob("*") if ".blood-tmp-" in f.name]
            if left:
                time.sleep(1)
                left = [f.name for f in (trial / "data").rglob("*") if f.name in left]
            if unlike or left or server.traps():
                faults.append({**about, "tasks known": known, "what": "something is missing or changed" if unlike else "a file is left over" if left else "a thread stopped",
                               "differences": unlike, "left over": left, "log": server.traps()[:5], "folder": keep(trial, work, f"{seed}-kill-{n}")})
        except Exception as error:
            faults.append({**about, "what": "doesn't answer after it", "error": small(repr(error)), "folder": keep(trial, work, f"{seed}-kill-{n}")})
        finally:
            server.stop()


def spoil(chance, data):
    """One damage to a file's bytes, and what it is."""
    whole = len(data)
    at, how = chance.randrange(whole), chance.choice(["a bit", "a byte", "eight bytes of ones", "512 zeros", "cut", "64 bytes turned round"])
    if chance.random() < 0.3:
        at = max(0, whole - 1 - chance.randrange(400))
    if how == "a bit":
        data[at] ^= 1 << chance.randrange(8)
    elif how == "a byte":
        data[at] = chance.randrange(256)
    elif how == "cut":
        del data[at:]
    else:
        size = {"eight bytes of ones": 8, "512 zeros": 512, "64 bytes turned round": 64}[how]
        piece = data[at:at + size]
        data[at:at + size] = b"\xff" * len(piece) if size == 8 else bytes(len(piece)) if size == 512 else piece[::-1]
    return f"{how} at {at} of {whole}"


def damages(seed, work, here, new, seconds, counts, faults, notes):
    made = Folder(f"damage {seed}")
    made.size = made.size or 8
    first, more = made.steps()
    searches = made.searches(40)
    base, trial = here / "sound", here / "damaged"
    server = Server(new, base)
    for step in first + more[:1]:
        server.do(*step)
    quiet(server, base, 2)
    right = state(server, searches)
    server.stop()
    files = [f for f in (base / "data").rglob("*") if f.is_file() and f.stat().st_size]
    chance, end, told = random.Random(f"places {seed}"), time.monotonic() + seconds, set()

    def note(kind, about, **more):
        counts[f"damage: {kind}"] += 1
        if kind not in told:
            told.add(kind)
            notes.append({**about, "what": kind, **more})

    n = 0
    while time.monotonic() < end:
        n += 1
        file, name = chance.choice(files), f"{seed}-damage-{n}"
        shutil.rmtree(trial, ignore_errors=True)
        shutil.copytree(base / "data", trial / "data")
        victim = trial / file.relative_to(base)
        data = bytearray(victim.read_bytes())
        about = {"seed": seed, "damage": n, "file": str(file.relative_to(base / "data")), "how": spoil(chance, data)}
        victim.write_bytes(data)
        counts["damages"] += 1
        before = sorted(f.name for f in (trial / "data/indexes").iterdir())
        try:
            server = Server(new, trial, patience=30)
        except SystemExit as error:
            if "trap" in str(error) or "damaged" not in str(error) and "Invalid" not in str(error) and "version" not in str(error):
                note("refused without saying that something is damaged", about, says=str(error)[-600:])
            else:
                note("refused to start", about, says=str(error)[-600:])
            if sorted(f.name for f in (trial / "data/indexes").iterdir()) != before:
                faults.append({**about, "what": "an index vanished", "folder": keep(trial, work, name)})
            continue
        try:
            got = state(server, searches)
            unlike = [k for k in right if right[k] != got.get(k)]
            if "documents" in unlike and isinstance(got["documents"], list):
                a, b = ({d["id"]: d for d in x["documents"]} for x in (right, got))
                fields = {k for i in {*a, *b} for k in {*a.get(i, {}), *b.get(i, {}), *(["id"] if (i in a) != (i in b) else [])} if a.get(i, {}).get(k) != b.get(i, {}).get(k)}
                if fields - {"_vectors"}:
                    faults.append({**about, "what": "documents came back changed without an error", "fields": sorted(fields), "differences": difference(right, got, searches),
                                   "folder": keep(trial, work, name)})
                else:
                    note("vectors came back changed", about)
            elif "documents" in unlike:
                note("an error instead of the documents", about, says=small(got["documents"]))
            elif unlike:
                silent = [k for k in unlike if k.startswith("search ") and got[k][0] == 200]
                note("searches are wrong without an error" if silent else "errors instead of answers", about, differences=difference(right, got, searches))
            else:
                note("no effect", about)
            if server.traps():
                note("a thread stopped", about, log=server.traps()[:3])
        except Exception as error:
            note("a request without an answer", about, error=small(repr(error)), log=server.traps()[:3])
            # What comes next is about new documents, not about the search that stopped it.
            server.kill()
            try:
                server = Server(new, trial, patience=30)
            except SystemExit as error:
                faults.append({**about, "what": "doesn't start again after a request without an answer", "error": str(error)[-600:], "folder": keep(trial, work, name)})
                continue
        stopped = len(server.traps())
        # Whatever is damaged, it goes on with new documents, or says why not.
        try:
            for step in more[1:]:
                done = server.do(*step, patience=60)
                if done["status"] != "succeeded":
                    note("a later task failed", about, says=small(done["error"]))
        except Exception as error:
            faults.append({**about, "what": "takes no documents anymore", "error": small(repr(error)), "log": server.traps()[stopped:][:5], "folder": keep(trial, work, name)})
        if sorted(f.name for f in (trial / "data/indexes").iterdir()) != before:
            faults.append({**about, "what": "an index vanished", "folder": keep(trial, work, name)})
        server.kill()


def one(seed, work, old, new, seconds):
    work, counts, faults, notes = Path(work), collections.Counter(), [], []
    here = work / "run" / f"kills-{seed}"
    shutil.rmtree(here, ignore_errors=True)
    here.mkdir(parents=True)
    kills(seed, work, here, old, new, seconds * 0.6, counts, faults)
    damages(seed, work, here, new, seconds * 0.4, counts, faults, notes)
    shutil.rmtree(here)
    return {"counts": counts, "faults": faults, "notes": notes}


def main():
    p = options(__doc__)
    p.add_argument("--seconds", type=int, default=600, help="how long each seed kills and damages, 600 if left out")
    args = p.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    if args.fetch:
        for name in (args.old, args.new):
            program(name, args.work, only_fetch=True)
        return
    (old, about_old), (new, about_new) = (program(name, args.work) for name in (args.old, args.new))
    compiler = next(filter(shutil.which, ["cc", "clang", "gcc", "clang-19"]), "cc")
    run(compiler, "-O2", "-shared", "-fPIC", "-o", args.work / "kill.so", HERE.parent / "kill.c", "-ldl")
    if args.prepare:
        return
    work = args.work.resolve()
    work_through(args, "kills", {"old": about_old, "new": about_new, "seconds a round": args.seconds}, [(seed, str(work), old, new, args.seconds) for seed in args.seeds], one)


if __name__ == "__main__":
    main()
