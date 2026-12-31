#!/usr/bin/env python3
"""Kills sic at random moments while it works on a large index, and looks at everything after each start.

    crash_large.py SIC FILE... [--kills N] [--seed N] [--folder FOLDER] [--syncs] [-- OPTIONS OF SIC]

The files have a document with a unique `id` per line, and become a task each. The first few documents are
a task of their own, so that the index outgrows the model learned from them and learns another one.
A first run without kills measures how long the tasks take, and then learning and joining segments, which
sic does once the queue is empty. Half of the kills come while the files are sent and loaded, each in a
folder of its own, and every other one of them while the first segment is written. The others come while it learns, joins, or changes documents on the side, each in a
copy of the folder as it was right after the last task. After each start every task that was answered has
to be there, every document of every task that was seen as finished is fetched and compared, searches have
to find some of them, and once there's nothing more to do no file may be there that the index doesn't name.
"""

import argparse
import contextlib
import copy
import hashlib
import http.client
import json
import os
import random
import re
import shutil
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path

from both import Server, named_files

AT_ONCE = 10_000


def digest(document):
    return hashlib.blake2b(json.dumps(document, sort_keys=True).encode(), digest_size=8).digest()


class Load:
    """The files, and what a fetch of their documents has to give."""

    def __init__(self, files):
        self.bodies, self.digests, self.titles = [], [], []
        for path in files:
            self.bodies.append(Path(path).read_bytes())
        # Few enough for another model, which takes 81 times as many documents.
        lines = self.bodies[0].splitlines(keepends=True)
        few = sum(b.count(b"\n") for b in self.bodies) // 100
        self.bodies[:1] = [b"".join(lines[:few]), b"".join(lines[few:])]
        for body in self.bodies:
            documents = [json.loads(line) for line in body.splitlines()]
            self.digests.append({d["id"]: digest(d) for d in documents})
            # A search leaves out words after a minus, and looks for what's in quotes as it is.
            self.titles.append([(d["id"], d["title"]) for d in documents if len(d.get("title", "").split()) > 3 and not re.search(r'(^|\s)-|"', d["title"])][:1000])
        total = sum(map(len, self.digests))
        if len(set().union(*self.digests)) != total:
            sys.exit("The ids aren't unique.")
        self.total = total


class Run:
    def __init__(self, options, load, folder, finished=()):
        self.options, self.load, self.folder = options, load, folder
        self.finished, self.wrong = set(finished), []
        self.server = Server(options.sic, folder, *options.more)

    def index(self):
        return next((self.folder / "data/indexes").iterdir())

    def manifest(self):
        # The first commits can still be in the log alone when the last task ends.
        path = self.index() / "manifest"
        until = time.monotonic() + self.server.PATIENCE
        while True:
            try:
                return json.loads(path.read_bytes()[:-8])
            except FileNotFoundError:
                if time.monotonic() >= until or self.server.process.poll() is not None:
                    raise
                time.sleep(0.05)

    def tasks(self):
        return {t["uid"]: t for t in self.server.ask("GET", "/tasks?limit=1000")[1]["results"]}

    def syncs(self):
        """How many segments are being synced at this moment."""
        count = 0
        for pid in self.pids():
            for p in Path(f"/proc/{pid}/task").glob("*/syscall"):
                with contextlib.suppress(OSError):
                    call = p.read_text().split()
                    # The numbers of fsync and fdatasync on x86-64.
                    count += call[0] in ("74", "75") and os.readlink(f"/proc/{pid}/fd/{int(call[1], 16)}").endswith(".seg")
        return count

    def see(self):
        """Remembers the tasks that are finished, which have to stay so, and returns those at hand."""
        tasks = self.tasks()
        for uid, t in tasks.items():
            if t["status"] == "succeeded":
                self.finished.add(uid)
            elif t["status"] == "failed":
                self.wrong.append(f"task {uid} failed: {json.dumps(t['error'])}")
        return [uid for uid, t in tasks.items() if t["status"] == "processing"]

    def send(self, server=None, start=0):
        """Sends what isn't there yet, and returns how many tasks were answered."""
        server, done = server or self.server, start
        with contextlib.suppress(OSError, http.client.HTTPException):
            if start == 0:
                server.ask("PATCH", "/indexes/a/settings", {"filterableAttributes": ["id"], "searchableAttributes": ["title", "text"]})
                done = 1
            for body in self.load.bodies[max(0, start - 1) :]:
                server.ask("POST", "/indexes/a/documents", body, "application/x-ndjson")
                done += 1
        self.sent = done

    def send_aside(self):
        """Sends on a connection of its own, which a kill cuts."""
        aside = copy.copy(self.server)
        aside.connection = None
        thread = threading.Thread(target=self.send, args=(aside,))
        thread.start()
        return thread

    def kill(self):
        self.server.stop(signal.SIGKILL)

    def start(self):
        self.server.start()
        return self.server.took

    def wake(self):
        """What sic does while the queue is empty, it does for indexes that somebody has asked for."""
        self.server.ask("GET", "/indexes/a/search?limit=1")

    def look(self, r, changed=None):
        """Compares the documents of finished tasks. Task 0 is the settings, and task n the n-th batch of documents."""
        there = self.tasks()
        for uid in self.finished:
            if there.get(uid, {}).get("status") != "succeeded":
                self.wrong.append(f"task {uid} was finished and now is {there.get(uid)}")
        for n, digests in enumerate(self.load.digests, 1):
            if n not in self.finished:
                continue
            ids, bad = list(digests), 0
            for at in range(0, len(ids), AT_ONCE):
                page = self.server.ask("POST", "/indexes/a/documents/fetch", {"ids": ids[at : at + AT_ONCE], "limit": AT_ONCE})[1]
                got = {}
                for d in page.get("results", []):
                    if changed is not None:
                        d.pop("changed", None)
                    got[d["id"]] = digest(d)
                bad += sum(got.get(i) != digests[i] for i in ids[at : at + AT_ONCE])
            if bad:
                self.wrong.append(f"{bad} documents of task {n} are missing or different")
            for i, title in r.sample(self.load.titles[n - 1], 5):
                hits = self.server.ask("POST", "/indexes/a/search", {"q": title, "filter": f"id = {i}", "attributesToRetrieve": ["id"]})[1]
                if [h["id"] for h in hits.get("hits", [])] != [i]:
                    self.wrong.append(f"a search for the title of {i} gives {json.dumps(hits)[:300]}")

    def quiet(self):
        """Waits until nothing changes in the index any more, and tells what changed until then."""
        self.server.settle()
        steps, last, since = [], None, time.monotonic()
        while time.monotonic() - since < 5:
            folder = self.index()
            now = sorted((p.name, p.stat().st_size) for p in folder.iterdir() if p.exists())
            cpu = sum(cpu_time(pid) for pid in self.pids())
            if last is None or now != last[0] or cpu - last[1] > 0.02:
                m = self.manifest()
                state = (newest_model(m), len(m["pieces"]))
                if not steps or steps[-1][1] != state:
                    steps.append((time.monotonic(), state))
                last, since = (now, cpu), time.monotonic()
            time.sleep(0.05)
        return steps

    def pids(self):
        first = self.server.process.pid
        # Any thread of it may have started the process that does the work.
        return [first, *(int(pid) for p in Path(f"/proc/{first}/task").glob("*/children") for pid in p.read_text().split())]

    def left_over(self):
        """Files that nothing needs, once it's quiet."""
        m, folder, data = self.manifest(), self.index(), self.folder / "data"
        named = named_files(m)
        extra = [p.name for p in folder.iterdir() if p.name not in ("manifest", "known") and not (p.name.split(".")[0].isdigit() and int(p.name.split(".")[0]) in named)]
        extra += [str(p.relative_to(data)) for p in (data / "files").iterdir()]
        extra += [p.name for p in data.iterdir() if p.name not in self.options.expected]
        if extra:
            self.wrong.append(f"left over: {extra[:10]}")

    def count(self):
        s = self.server.ask("GET", "/indexes/a/stats")[1]
        want = sum(len(d) for n, d in enumerate(self.load.digests, 1) if n in self.finished)
        if s["numberOfDocuments"] != want or s["isIndexing"]:
            self.wrong.append(f"{want} documents are finished, but the statistics say {json.dumps(s)[:200]}")


def cpu_time(pid):
    try:
        f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(f[11]) + int(f[12])) / 100
    except OSError:
        return 0


def halves(folder):
    """The files that are half written."""
    return sorted(p.name.split(".blood-tmp-")[0].lstrip(".") for p in (folder / "data/indexes").glob("*/.*") if ".blood-tmp-" in p.name)


def newest_model(manifest):
    """The number of the model that was learned last."""
    return max((a["id"] for a in manifest["assets"] if a["name"] is None and a.get("owner") is None), default=0)


def unfinished(folder):
    """What was being written when it was killed."""
    said = [f"{name} half written" for name in halves(folder)]
    for index in (folder / "data/indexes").iterdir() if (folder / "data/indexes").exists() else []:
        named = {p["id"] for p in json.loads((index / "manifest").read_bytes()[:-8])["pieces"]} if (index / "manifest").exists() else set()
        said += sorted(p.name + " not in the manifest" for p in index.glob("*.seg") if not p.name.startswith(".") and int(p.stem) not in named)
    return said


def report(n, when, run, took, note):
    wrong = run.wrong
    print(f"{n:3} {when}: {len(run.finished)} tasks finished, started in {took * 1000:.0f} ms{note}{'' if not wrong else ' WRONG ' + '; '.join(wrong[:5])}", flush=True)
    return bool(wrong)


def main():
    more = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sic", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("files", nargs="+")
    p.add_argument("--kills", type=int, default=20)
    p.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    p.add_argument("--folder")
    p.add_argument("--syncs", action="store_true", help="kill it only while it loads, and every other time while it syncs several segments at once")
    o = p.parse_args(sys.argv[1 : sys.argv.index("--")] if more else sys.argv[1:])
    o.more = more
    r, load, root, bad = random.Random(o.seed), Load(o.files), Path(tempfile.mkdtemp(dir=o.folder)), 0
    print(f"seed {o.seed}: {load.total} documents in {len(load.bodies)} tasks", flush=True)

    # Without kills: how long everything takes, and what is there in the end.
    run = Run(o, load, root / "calm")
    began = time.monotonic()
    run.send()
    run.server.settle()
    run.see()
    run.kill()
    loading = time.monotonic() - began
    shutil.copytree(root / "calm", root / "loaded")
    o.expected = {q.name for q in (root / "calm/data").iterdir()}
    run.start()
    run.wake()
    began = time.monotonic()
    steps = run.quiet()
    learned = next((t for (t, s), (_, before) in zip(steps[1:], steps) if s[0] != before[0]), began) - began
    joined = steps[-1][0] - began
    run.look(r)
    run.count()
    run.left_over()
    run.kill()
    print(f"without kills: {loading:.1f} s loading, {learned:.1f} s learning, {joined - learned:.1f} s joining, {' '.join(str(s) for _, s in steps)}")
    bad += report(0, "without kills", run, run.server.took, "")
    finished = run.finished
    shutil.rmtree(root / "calm")

    early = o.kills if o.syncs else o.kills // 2
    for n in range(1, early + 1):
        run = Run(o, load, root / "early")
        sending = run.send_aside()
        doing, syncs = [], 0
        if n % 2 and not o.syncs:
            # The first segment, for which the index has no manifest yet.
            while not halves(run.folder) and len(run.finished) < 2:
                doing = run.see()
        else:
            # Counted from a task that is done, as no two runs take equally long.
            done = r.randrange(len(load.bodies))
            while len(run.finished) < done:
                run.see()
                time.sleep(0.002)
            if n % 2:
                while syncs < 2 and len(run.finished) <= len(load.bodies):
                    doing, syncs = run.see(), run.syncs()
                time.sleep(r.random() * 0.005)
                syncs = run.syncs()
            else:
                time.sleep(r.random() * loading / len(load.bodies) / 2)
                doing = run.see()
        run.kill()
        sending.join()
        there, cut, took = run.sent, unfinished(run.folder), run.start()
        tasks = run.tasks()
        if len(tasks) not in (there, there + 1):
            run.wrong.append(f"{there} tasks were answered, and {len(tasks)} are there")
        waiting = sum(t["status"] in ("enqueued", "processing") for t in tasks.values())
        run.look(r)
        seen = len(run.finished)
        run.send(start=len(tasks))
        run.server.settle()
        run.see()
        run.wake()
        run.quiet()
        run.look(r)
        run.count()
        run.left_over()
        note = f", killed in task {doing} with {seen} finished and {there} answered, {waiting} were waiting, {syncs} segments being synced {cut}"
        bad += report(n, "loading", run, took, note)
        run.kill()
        if run.wrong:
            run.folder.rename(root / f"wrong-{n}")
        else:
            shutil.rmtree(run.folder)

    for n in range(early + 1, o.kills + 1):
        shutil.copytree(root / "loaded", root / "late")
        run = Run(o, load, root / "late", finished)
        run.wake()
        kind = ["learning", "joining", "learning", "changing"][n % 4]
        changed = None
        if kind == "changing":
            changed = 2 + r.randrange(len(load.bodies) - 1)
            time.sleep(r.random() * joined)
            some = [{"id": i, "changed": n} for i in r.sample(list(load.digests[changed - 1]), 10_000)]
            run.server.ask("PUT", "/indexes/a/documents", some)
            time.sleep(r.random() * 1.5)
        else:
            # A folder that was just copied can take less time than the first one.
            model = newest_model(run.manifest())
            until = time.monotonic() + (r.random() * learned if kind == "learning" else run.server.PATIENCE)
            while learned and newest_model(run.manifest()) == model and time.monotonic() < until:
                time.sleep(0.002)
            if kind == "joining":
                time.sleep(r.random() * (joined - learned) / 2)
        run.see()
        before = run.manifest()
        run.kill()
        cut = unfinished(run.folder)
        took = run.start()
        run.look(r, changed)
        steps = run.quiet()
        run.see()
        run.look(r, changed)
        run.count()
        run.left_over()
        after = run.manifest()
        note = f", killed with model {newest_model(before)} and {len(before['pieces'])} segments {cut}, in the end {newest_model(after)} and {len(after['pieces'])}"
        if changed and len(run.finished) != len(finished) + 1:
            run.wrong.append("the change isn't done")
        bad += report(n, kind, run, took, note)
        run.kill()
        if not run.wrong:
            shutil.rmtree(run.folder)
        else:
            run.folder.rename(root / f"wrong-{n}")
    print(f"{o.kills} kills, {bad} wrong{f', see {root}' if bad else ''}")
    if not bad:
        shutil.rmtree(root)
    sys.exit(bad > 0)


main()
