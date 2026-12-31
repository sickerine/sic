#!/usr/bin/env python3
"""Streams small changes to sic, ends it at random moments, and compares it with a plain copy of what it accepted.

    stopped.py SIC WORK [--starts N] [--seed N] [--senders N] [--documents N] [--ways WAY,...]

Senders change groups of documents, each request all of one group: a price, a label, one word, one field, whole documents, or their
deletion. Meanwhile come other settings, snapshots and dumps. Somebody searches all the time and has to find each group as it was after
one of its changes, never half of one, and never older than what's said to be done. Then the server ends in one of these ways:

    kill    SIGKILL at any moment
    step    SIGKILL before, after or in the middle of one of its changes of files
    cut     the power goes at any moment: only what had reached the disk is there afterwards
    edge    the power goes before or after one of its changes of files
    full    the disk is full for a while, often also when it ends and starts again
    refuse  the disk refuses some writes or syncs, then the server ends in one of the other ways
    learn   an index gets nearly empty documents and then whole ones, and the server ends about when it learns anew how to pack them

After each start every task that was accepted has to be there once and to succeed, and documents, counts, settings and searches have to
be what a plain dictionary says. Dumps and snapshots have to start a server with the same documents, no files may be left over, and
starts may not take longer and longer. `cut`, `edge` and `full` need root, for a small ext4 of their own in WORK. All need a C compiler.
"""

import argparse
import collections
import contextlib
import errno
import http.client
import json
import os
import random
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "versions")]
from both import KEY, Server, named_files  # noqa: E402
from full import Disk  # noqa: E402
from kills import Control  # noqa: E402

LIBRARY = Path(__file__).resolve().parent.parent / "versions/kill.c"
MIB = 1 << 20
SEARCHABLE = [["title", "body", "extra"], ["title", "body"], ["body", "title", "extra"], ["title"], ["*"], ["extra", "title"]]
ALWAYS = ["g", "price", "label"]
FIRST = {"searchableAttributes": SEARCHABLE[0], "filterableAttributes": ALWAYS, "sortableAttributes": ["price"], "stopWords": [], "prefixSearch": "indexingTime",
         "typoTolerance": {"enabled": False}, "pagination": {"maxTotalHits": 1_000_000}, "faceting": {"maxValuesPerFacet": 100_000}}
# How the file of a model begins.
MODEL = 0x45434F44434953
FULL = {"no_space_left_on_device", "io_error", "internal"}


def letters(n, size=5):
    out = ""
    for _ in range(size):
        out, n = chr(97 + n % 25) + out, n // 25
    return out


def stamp(n):
    """A word that nothing else has. No other word has a z."""
    return "z" + letters(n, 6)


class Fault(Exception):
    pass


# What a plain copy says.


def merged(docs, op):
    """The documents after a request."""
    docs = dict(docs)
    if op.kind == "delete":
        for i in op.ids:
            docs.pop(i, None)
    elif op.kind == "delete by":
        for i in [i for i, d in docs.items() if d.get("g") == op.group]:
            del docs[i]
    else:
        for d in op.body:
            docs[d["id"]] = {**docs.get(d["id"], {}), **d} if op.method == "PUT" else d
    return docs


words_of = {}


def tokens(d, searchable):
    """The words of each field, in order."""
    known = words_of.get(id(d))
    if known is None or known[0] is not d:
        if len(words_of) > 300_000:
            words_of.clear()
        known = words_of[id(d)] = d, {name: str(v).lower().split() for name, v in d.items()}
    return [known[1][name] for name in (known[1] if searchable == ["*"] else searchable) if name in known[1]]


def matches(d, settings, q):
    """Whether a document has all words of a question. The last one may only have begun."""
    if q.get("filter") and not q["filter"][1](d):
        return False
    words = [w for w in q["words"] if w not in settings.get("stopWords", [])]
    fields = tokens(d, settings["searchableAttributes"])
    if settings.get("stopWords"):
        fields = [[w for w in f if w not in settings["stopWords"]] for f in fields]
    if q.get("phrase"):
        n = len(words)
        return any(f[i : i + n] == words for f in fields for i in range(len(f) - n + 1))
    begun = settings["prefixSearch"] != "disabled"
    return all(any(w in f or (begun and k == len(words) - 1 and any(x.startswith(w) for x in f)) for f in fields) for k, w in enumerate(words))


def found(docs, settings, q):
    return {i for i, d in docs.items() if matches(d, settings, q)}


def asked(q, **more):
    text = " ".join(q["words"])
    body = {"q": f'"{text}"' if q.get("phrase") else text, "limit": 1_000_000, "matchingStrategy": "all", **more}
    if q.get("filter"):
        body["filter"] = q["filter"][0]
    return body


class Op:
    """One request, and what became of it."""

    def __init__(self, index, kind, method, path, body, group=None, ids=(), note=None):
        self.index, self.kind, self.method, self.path, self.body, self.group, self.ids, self.note = index, kind, method, path, body, group, ids, note
        self.uid = None
        self.refused = False


class Group:
    """Documents that are always changed together, by one sender."""

    def __init__(self, index, name, ids, words):
        self.index, self.name, self.ids, self.words = index, name, ids, words
        self.lock = threading.Lock()
        # The documents before all requests that aren't settled yet, and after each of them.
        self.states, self.ops, self.count, self.unsure = [{}], [], 0, False
        self.number = 0

    def stamp(self, n):
        """What only its n-th change has. No other group begins with it."""
        return self.number * 4000 + n

    def request(self, r, large):
        """What to send next. Only whole documents bring back those that were deleted."""
        n, there = self.count, self.states[-1]
        self.count += 1
        name, some = f"/indexes/{self.index}/documents", lambda k: " ".join(r.choices(self.words, k=k))
        kind = "whole" if not there else r.choice(["price", "price", "price", "label", "label", "word", "word", "field", "whole", "delete"])
        base = self.stamp(n)
        if kind == "delete":
            how = r.randrange(3)
            if how == 0:
                return Op(self.index, "delete by", "POST", name + "/delete", {"filter": f'g = "{self.name}"'}, self.name)
            if how == 1 and len(self.ids) == 1:
                return Op(self.index, "delete", "DELETE", f"{name}/{self.ids[0]}", None, self.name, self.ids)
            return Op(self.index, "delete", "POST", name + "/delete-batch", self.ids, self.name, self.ids)
        docs = []
        body = some(60 if large else 8)
        for i in self.ids:
            d = {"id": i}
            if kind == "price":
                d["price"] = base
            elif kind == "label":
                d["label"] = "y" + letters(base, 6)
            elif kind == "word":
                old = there[i].get("title", "").split()
                d["title"] = " ".join([stamp(base), *old[1:]])
            elif kind == "field":
                d["body"] = f"{stamp(base)} {some(3)} {body}"
            else:
                d |= {"g": self.name, "price": base, "label": "y" + letters(base, 6), "title": f"{stamp(base)} {some(2)} {some(1)}", "body": f"{some(4)} stopp {body}", "extra": some(3), "stock": r.randrange(50)}
            docs.append(d)
        return Op(self.index, kind, "POST" if kind == "whole" else "PUT", name, docs, self.name)


# Disks.


def run(*command):
    out = subprocess.run([*([] if os.geteuid() == 0 else ["sudo", "-n"]), *map(str, command)], capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(f"{command}: {out.stderr.strip()}")
    return out.stdout.strip()


class Image:
    """An ext4 in a file. What the kernel hasn't written to it yet is lost when the power goes."""

    def __init__(self, work, size):
        self.at, self.images, self.cuts = work / "disk", [work / "image0", work / "image1"], 0
        self.at.mkdir()
        with open(self.images[0], "wb") as f:
            f.truncate(size)
        run("mkfs.ext4", "-q", "-F", "-m", "0", "-E", "lazy_itable_init=0,lazy_journal_init=0", self.images[0])
        self.mount()
        run("chown", os.getuid(), self.at)

    def mount(self):
        self.device = run("losetup", "-f", "--show", self.images[self.cuts % 2])
        # Nothing is written before somebody syncs, and a rename doesn't write what was renamed.
        run("mount", "-o", "commit=900,noauto_da_alloc,noatime", self.device, self.at)

    def written(self):
        s = Path(f"/sys/block/{Path(self.device).name}/stat").read_text().split()
        return s[4], s[6], s[8]

    def photograph(self):
        """Copies what's on the disk. Nobody may write to it meanwhile."""
        old, new = self.images[self.cuts % 2], self.images[1 - self.cuts % 2]
        for _ in range(20):
            before = self.written()
            new.unlink(missing_ok=True)
            subprocess.run(["cp", "--sparse=always", old, new], check=True)
            if before == self.written() and before[2] == "0":
                return
            time.sleep(0.05)
        raise RuntimeError("the disk doesn't come to rest")

    def unmount(self):
        for n in range(200):
            try:
                run("umount", self.at)
                break
            except RuntimeError:
                if n == 199:
                    raise
                time.sleep(0.05)
        run("losetup", "-d", self.device)

    def swap(self):
        """Puts the copy in the place of the disk."""
        self.unmount()
        self.images[self.cuts % 2].unlink()
        self.cuts += 1
        self.mount()

    def close(self):
        self.unmount()


class Plain:
    def __init__(self, work, size):
        self.at = work / "disk"
        self.at.mkdir()

    def close(self):
        pass


class Ours(Server):
    """sic with the library that counts its changes of files. What it prints stays when the disk is taken away."""

    PATIENCE = 60

    def __init__(self, program, folder, work, *more):
        self.work, self.read, self.dying = work, 0, False
        self.control = Control(work / "control", work / "kill.so")
        self.boot()
        super().__init__(program, folder, *more)

    def boot(self):
        (self.work / "boot").write_text(f"{uuid.uuid4()}\n")

    def wait(self):
        return 0 if self.dying else super().wait()

    def start(self, *more, end=None):
        """With `end`, what `arm` takes, it's meant to end before it answers."""
        self.folder.mkdir(parents=True, exist_ok=True)
        if not (self.folder / "output").is_symlink():
            (self.folder / "output").unlink(missing_ok=True)
            (self.folder / "output").symlink_to(self.work / "output")
        self.arm(**(end or {}))
        self.dying = end is not None
        extra = {"LD_PRELOAD": str(self.control.library), "KILL_AT": str(self.control.path), "BOOT": str(self.work / "boot")}
        os.environ.update(extra)
        try:
            super().start(*more)
        finally:
            for name in extra:
                del os.environ[name]

    def arm(self, after=0, how=0, stay=False, only=False, error=0, left=0, which=0):
        """Something happens after so many more changes of files."""
        c = self.control.map
        c[8:16] = bytes(8)
        c[16:32] = struct.pack("2Q", how, 0)
        c[40:80] = struct.pack("5Q", stay, only, error, left, which)
        if after:
            c[8:16] = struct.pack("Q", self.count() + after)

    def count(self):
        return struct.unpack("Q", self.control.map[:8])[0]

    def threads(self):
        """The states of all threads of the server and of the process above it."""
        states, pids = [], [self.process.pid, struct.unpack("Q", self.control.map[32:40])[0]]
        for pid in filter(None, pids):
            for t in Path(f"/proc/{pid}/task").glob("*/stat"):
                with contextlib.suppress(OSError):
                    states.append(t.read_text().rpartition(")")[2].split()[0])
        return states

    def freeze(self):
        """Stops it where it is. A thread that waits for the disk gets there first."""
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.process.pid, signal.SIGSTOP)
        until = time.monotonic() + 30
        while not all(s in "TtZX" for s in self.threads()):
            if time.monotonic() > until:
                raise RuntimeError(f"it doesn't stop: {self.threads()}")
            time.sleep(0.001)

    def said(self):
        """What it printed since the last time."""
        text = (self.work / "output").read_text(errors="replace")
        new, self.read = text[self.read :], len(text)
        # Without what it says at every start.
        return "\n".join(line for line in new.splitlines() if line and not line.startswith(("Config", "Database", "Server l", "Environment", "Package", "Anonymous", "sic ", "Peak", "A master")))


class Life:
    def __init__(self, o, r, work):
        self.o, self.r, self.work = o, r, work
        self.told, self.took, self.sizes = collections.Counter(), [], []
        self.words = [letters(n * 7919 % 25**5) for n in range(1, 400)]
        self.ways = o.ways
        self.disk = (Image if {"cut", "edge", "full"} & set(o.ways) else Plain)(work, 768 * MIB)
        self.folder = self.disk.at / "run"
        self.over = threading.Event()
        self.lock = threading.Lock()
        # The number of the last task whose request we know, what's settled, and what isn't yet.
        self.seen, self.docs, self.settings, self.ops, self.unknown, self.done = -1, {}, {}, [], [], {}
        # Settings that searches may go by while they change.
        self.possible = {}
        self.trouble = False
        self.joins = set()
        self.faults = []
        # How many indexes got nearly empty documents first, and how long after them learning anew was over.
        self.lessons, self.lasted, self.lasts = 0, 0, []
        more = ["--max-indexing-memory", r.choice(["64MiB", "256MiB", "1GiB"]), "--max-indexing-threads", r.choice(["1", "2", "3"])]
        print("  ", *more, flush=True)
        self.server = Ours(o.sic, self.folder, work, *more)
        self.http = threading.local()

    # Requests.

    def ask(self, method, path, body=None):
        """On a connection of this thread's own."""
        c = getattr(self.http, "c", None)
        if c is None:
            c = self.http.c = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=100)
        data = None if body is None else json.dumps(body)
        try:
            c.request(method, path, data, {"Authorization": f"Bearer {KEY}", **({"Content-Type": "application/json"} if data else {})})
            a = c.getresponse()
            text = a.read()
        except (OSError, http.client.HTTPException):
            c.close()
            self.http.c = None
            raise
        return a.status, json.loads(text) if text else None

    def send(self, op):
        """False if nobody knows what became of it."""
        with self.lock:
            self.ops.append(op)
            self.told["sent"] += 1
        path = op.path + (f"?customMetadata={op.note}" if op.note else "")
        try:
            status, answer = self.ask(op.method, path, op.body)
        except (OSError, http.client.HTTPException):
            with self.lock:
                self.unknown.append(op)
            return False
        if status == 202:
            op.uid = answer["taskUid"]
            self.told["accepted"] += 1
            return True
        with self.lock:
            self.told[f"refused with {answer.get('code')}" + (f" ({answer.get('message')})" if answer.get("code") == "internal" else "")] += 1
            op.refused = True
            # It may be done nevertheless.
            self.unknown.append(op)
        if not self.trouble or answer.get("code") not in FULL:
            self.fault(f"{op.method} {op.path} was refused: {status} {json.dumps(answer)[:300]}")
        return False

    def fault(self, text):
        with self.lock:
            self.faults.append(text)

    # Those who send and search while it runs.

    def sender(self, n, seed, calm):
        r = random.Random(seed)
        mine = [g for g in self.groups if g.owner == n]
        while not self.over.is_set():
            free = [g for g in mine if not g.unsure]
            if not free:
                return
            g = r.choices(free, [0.05 if len(g.ids) > 500 else 1 for g in free])[0]
            op = g.request(r, len(g.ids) > 500)
            with self.lock:
                self.note += 1
                op.note = f"n{self.note}"
            with g.lock:
                g.ops.append(op)
                g.states.append(merged(g.states[-1], op))
            if not self.send(op):
                g.unsure = True
                if not op.refused:
                    return
            if calm:
                self.over.wait(r.random() * calm)

    def manager(self, seed):
        """Changes settings and asks for snapshots and dumps, one after the other."""
        r = random.Random(seed)
        self.over.wait(r.random() * 0.3)
        while not self.over.is_set():
            kind = r.choice(["settings"] * 5 + ["snapshot", "dump"])
            if kind == "settings":
                index = r.choice(list(self.possible))
                op = Op(index, "settings", "PATCH", f"/indexes/{index}/settings", self.some_settings(r))
                with self.lock:
                    self.possible[index].append({**self.possible[index][-1], **op.body})
            else:
                op = Op(None, kind, "POST", f"/{kind}s", None)
            if not self.send(op):
                return
            self.over.wait(r.random() * r.choice([0.05, 0.5, 2]))

    def some_settings(self, r):
        return r.choice([
            lambda: {"searchableAttributes": r.choice(SEARCHABLE)},
            lambda: {"searchableAttributes": r.choice(SEARCHABLE)},
            lambda: {"searchableAttributes": r.choice(SEARCHABLE)},
            lambda: {"filterableAttributes": ALWAYS + r.choice([[], ["stock"], ["stock", "title"]])},
            lambda: {"sortableAttributes": r.choice([["price"], ["price", "stock"], ["label", "price"]])},
            lambda: {"stopWords": r.choice([[], ["stopp"]])},
            lambda: {"prefixSearch": r.choice(["indexingTime", "disabled"])},
        ])()

    def watcher(self, seed):
        """Searches for groups. What's found has to be all of what one of the group's states says, by one of the settings."""
        r = random.Random(seed)
        done = dict.fromkeys(self.possible, -1)
        while not self.over.is_set():
            try:
                g = r.choice(self.groups if r.random() < 0.8 else self.still)
                if r.random() < 0.3:
                    # The last task of an index that's said to be done. All before it are, too.
                    last = self.ask("GET", f"/tasks?limit=1&statuses=succeeded&indexUids={g.index}")[1]["results"]
                    if last:
                        done[g.index] = max(done[g.index], last[0]["uid"])
                        with self.lock:
                            self.done[last[0]["uid"]] = "succeeded"
                with g.lock:
                    first = max([0, *(k + 1 for k, op in enumerate(g.ops) if op.uid is not None and op.uid <= done[g.index])])
                with self.lock:
                    since = len(self.possible[g.index]) - 1
                    # Tasks of settings have no order that we'd know here, so all since the last start may count.
                q = {"words": [], "filter": (f'g = "{g.name}"', lambda d: d.get("g") == g.name)}
                if r.random() < 0.6:
                    d = next(iter(g.states[-1].values()), None) or next(iter(g.states[max(0, len(g.states) - 2)].values()), None)
                    text = (d or {}).get(r.choice(["title", "body", "extra"]), "").split()
                    q["words"] = [r.choice(text[:4])] if text else []
                    if text and r.random() < 0.3:
                        q["words"] = r.sample(text, min(2, len(text)))
                    q["words"] = stops_first(q["words"])
                status, a = self.ask("POST", f"/indexes/{g.index}/search", asked(q, facets=["price", "label"]))
                self.told["searches meanwhile"] += 1
                if status != 200:
                    self.fault(f"a search was refused: {status} {json.dumps(a)[:300]}")
                    return
                there = {h["id"]: h for h in a["hits"]}
                with g.lock:
                    states = g.states[first:]
                with self.lock:
                    ways = self.possible[g.index][: max(since, 0) + 50]
                if len(there) != len(a["hits"]) or a["estimatedTotalHits"] != len(there):
                    self.fault(f"{len(a['hits'])} hits with {len(there)} documents and a total of {a['estimatedTotalHits']} for {asked(q)}")
                for name in ("price", "label"):
                    count = collections.Counter(str(h[name]) for h in a["hits"] if name in h)
                    if a["facetDistribution"][name] != count:
                        self.fault(f"facets of {name} for {asked(q)}: {json.dumps(a['facetDistribution'][name])[:200]}, but the hits have {json.dumps(count)[:200]}")
                if self.trouble and g.ops:
                    # Which changes the disk let through is only known later. But each is whole.
                    if len({(h.get("price"), h.get("label")) for h in a["hits"]}) > 1:
                        self.fault(f"half a change of {g.name}: {json.dumps(a['facetDistribution'])[:300]}")
                    continue
                if not any(all(s.get(i) == h for i, h in there.items()) and any(there.keys() == found(s, w, q) for w in unique(ways)) for s in states):
                    self.fault(f"{g.name} isn't as it was at any time from its change {first} to {first + len(states) - 1}: {len(there)} hits for {json.dumps(asked(q))}, "
                               f"such as {json.dumps(a['hits'][:1])[:400]}. The last state has {json.dumps(next(iter(states[-1].values()), None))[:400]}; facets {json.dumps(a['facetDistribution'])[:200]}")
            except (OSError, http.client.HTTPException):
                if self.over.wait(0.02):
                    return

    # Between two streams.

    def first(self):
        """The indexes, documents that never change, and those that will."""
        r, n = self.r, self.o.documents
        self.note, self.groups, self.still = 0, [], []
        for index in ("a", "b"):
            s = dict(FIRST)
            self.settings[index], self.docs[index] = s, {}
            assert self.ask("PATCH", f"/indexes/{index}/settings", s)[0] == 202
            many = n if index == "a" else n // 10
            quiet = Group(index, f"still{index}", list(range(10**6, 10**6 + many)), self.words)
            for at in range(0, many, max(1, many // 3)):
                docs = [{"id": i, "g": quiet.name, "price": -1 - i % 97, "label": "y" + letters(i % 31, 6), "title": " ".join(r.choices(self.words, k=3)), "body": " ".join(r.choices(self.words, k=10)),
                         "extra": "zstillness " + r.choice(self.words), "stock": i % 50} for i in quiet.ids[at : at + max(1, many // 3)]]
                assert self.ask("POST", f"/indexes/{index}/documents?primaryKey=id", docs)[0] == 202
                quiet.states[0].update({d["id"]: d for d in docs})
            self.docs[index].update(quiet.states[0])
            self.still.append(quiet)
        at = 1
        for owner in range(self.o.senders):
            for k in range(max(3, 24 // self.o.senders)):
                size = r.choice([1, 1, 1, 2, 5, 20, 60])
                g = Group("b" if r.random() < 0.25 else "a", f"s{owner}g{k}", list(range(at, at + size)), self.words)
                g.owner, at = owner, at + size
                self.groups.append(g)
        large = Group("a", "large", list(range(at, at + 2500)), self.words)
        large.owner = 0
        self.groups.append(large)
        for k, g in enumerate(self.groups):
            g.number = k + 1
        self.settle()
        self.seen = self.ask("GET", "/tasks?limit=1")[1]["results"][0]["uid"]

    def settle(self, patience=120):
        until, more = time.monotonic() + patience, True
        while more:
            status, a = self.ask("GET", "/tasks?statuses=enqueued,processing&limit=1")
            if status != 200:
                raise Fault(f"tasks can't be read: {status} {json.dumps(a)[:300]}")
            more = a["total"]
            if time.monotonic() > until:
                raise Fault(f"{more} tasks aren't done after {patience} s: {json.dumps(a['results'])[:500]}")
            time.sleep(0.01)

    def new_tasks(self):
        """All tasks since the last look, by number."""
        tasks, at = [], None
        while True:
            a = self.ask("GET", "/tasks?limit=1000" + (f"&from={at}" if at is not None else ""))[1]
            tasks += [t for t in a["results"] if t["uid"] > self.seen]
            at = a["next"]
            if at is None or at <= self.seen:
                return {t["uid"]: t for t in tasks} if len({t["uid"] for t in tasks}) == len(tasks) else self.fault("a task is listed twice")

    def resolve(self):
        """Finds each request among the tasks, and takes what was done into the plain copy."""
        tasks = self.new_tasks()
        notes = collections.defaultdict(list)
        for uid, t in tasks.items():
            notes[t.get("customMetadata")].append(uid)
        left = set(tasks)
        types = {"settings": "settingsUpdate", "snapshot": "snapshotCreation", "dump": "dumpCreation", "drop": "indexDeletion"}
        for op in self.ops:
            if op.note:
                there = notes.get(op.note, [])
                if len(there) > 1:
                    raise Fault(f"{op.kind} {op.note} is there twice, as {there}")
                if op.uid is not None and there != [op.uid]:
                    raise Fault(f"accepted and lost: {op.kind} {op.note} of {op.group}, task {op.uid}, the last one there is {max(tasks, default=self.seen)}")
                op.uid = there[0] if there else None
            elif op.uid is not None and (op.uid not in tasks or tasks[op.uid]["type"] != types[op.kind]):
                raise Fault(f"accepted and lost: {op.kind}, task {op.uid}, there it's {tasks.get(op.uid)}")
            left.discard(op.uid)
        for op in self.unknown:
            if not op.note and op.uid is None:
                op.uid = next((u for u in sorted(left) if tasks[u]["type"] == types[op.kind]), None)
                left.discard(op.uid)
        if left:
            raise Fault(f"tasks that nobody sent: {[tasks[u] for u in sorted(left)][:3]}")
        # A request that the disk didn't take may have used up a number, whether somebody still heard of that or not.
        holes = sorted(set(range(self.seen + 1, max(tasks, default=self.seen))) - set(tasks))
        if len(holes) > (len(self.unknown) if self.trouble else 0):
            raise Fault(f"no tasks have the numbers {holes[:10]}, which nobody was told of, between {self.seen + 1} and {max(tasks)}; {len(self.unknown)} requests were refused or not answered, "
                        f"{'with' if self.trouble else 'without'} a bad disk")
        self.told["numbers used up by requests that a bad disk didn't take"] += len(holes)
        self.told["unanswered or refused, but done"] += sum(op.uid is not None for op in self.unknown)
        for uid, status in self.done.items():
            if uid in tasks and tasks[uid]["status"] != status:
                raise Fault(f"task {uid} was done before and now is {tasks[uid]['status']}")
        good = []
        for op in sorted((op for op in self.ops if op.uid is not None), key=lambda op: op.uid):
            t = tasks[op.uid]
            if t["status"] == "succeeded":
                good.append(op)
            elif self.trouble and t["status"] == "failed" and t["error"]["code"] in FULL:
                self.told[f"tasks failed with {t['error']['code']}"] += 1
            else:
                raise Fault(f"task {op.uid} ({op.kind} {op.group}) is {t['status']}: {json.dumps(t['error'])[:400]}")
        self.told["tasks done"] += len(good)
        return good

    def replay(self, good):
        for op in good:
            if op.kind == "drop":
                gone = op.path.split("/")[-1]
                del self.docs[gone], self.settings[gone]
            elif op.kind == "settings":
                self.settings[op.index] = {**self.settings[op.index], **op.body}
            elif op.index:
                self.docs[op.index] = merged(self.docs[op.index], op)

    def restore(self, good, before):
        """Starts servers from the last dump and snapshot of this stream."""
        for kind in ("dump", "snapshot"):
            last = [op for op in good if op.kind == kind][-1:]
            if not last or self.r.random() < 0.5:
                continue
            if kind == "dump":
                uid = self.ask("GET", f"/tasks/{last[0].uid}")[1]["details"]["dumpUid"]
                file = self.folder / f"dumps/{uid}.dump"
            else:
                file, = (self.folder / "snapshots").glob("*.snapshot")
            other = self.work / f"from-{kind}"
            shutil.rmtree(other, ignore_errors=True)
            s = Server(self.o.sic, other, f"--import-{kind}", str(file))
            try:
                s.settle()
                last_task = s.ask("GET", "/tasks?limit=1")[1]["results"][0]["uid"]
                docs = dict(before)
                for op in good:
                    if op.uid <= last_task and op.index and op.kind != "settings":
                        docs[op.index] = merged(docs[op.index], op)
                for index, want in docs.items():
                    self.compare(f"the {kind} of task {last[0].uid}, with tasks to {last_task}, index {index}", s.ask("GET", f"/indexes/{index}/documents?limit=1000000"), want)
                self.told[f"{kind}s compared"] += 1
            finally:
                s.stop(signal.SIGKILL)
                shutil.rmtree(other, ignore_errors=True)
        for f in (self.folder / "dumps").glob("*.dump"):
            f.unlink()

    def compare(self, what, answer, want):
        status, got = answer
        if status != 200:
            raise Fault(f"{what}: {status} {json.dumps(got)[:600]}")
        got = got["results"]
        there = {d["id"]: d for d in got}
        if len(there) != len(got):
            raise Fault(f"{what}: {len(got) - len(there)} documents are there twice")
        if there != want:
            wrong = sorted(i for i in there.keys() | want.keys() if there.get(i) != want.get(i))
            raise Fault(f"{what}: {len(wrong)} documents of {len(want)} differ, such as {wrong[:5]}: there {json.dumps(there.get(wrong[0]))[:400]}, wanted {json.dumps(want.get(wrong[0]))[:400]}")

    def questions(self, index):
        """Random ones, and some about words that were there a while ago."""
        r, s, docs = self.r, self.settings[index], self.docs[index]
        some = r.sample(sorted(docs), min(12, len(docs)))
        for i in some:
            d = docs[i]
            text = d.get(r.choice(["title", "title", "body", "extra"]), "").split()
            if not text:
                continue
            q = {"words": [r.choice(text)]}
            how = r.randrange(5)
            if how == 0:
                q["words"] = r.sample(text, min(2, len(text)))
            elif how == 1 and not s["stopWords"] and len(text) > 1:
                at = r.randrange(len(text) - 1)
                q = {"words": text[at : at + 2], "phrase": True}
            elif how == 2:
                q["words"][-1] = q["words"][-1][: r.choice([1, 2, 3])]
            if not q.get("phrase"):
                q["words"] = stops_first(q["words"])
            if r.random() < 0.5:
                p, g, y = d.get("price", 0), d.get("g", "none"), d.get("label", "none")
                q["filter"] = r.choice([(f"price >= {p}", lambda d, p=p: "price" in d and d["price"] >= p), (f"price < {p}", lambda d, p=p: "price" in d and d["price"] < p),
                                        (f'label = "{y}"', lambda d, y=y: d.get("label") == y), (f'g != "{g}"', lambda d, g=g: d.get("g") != g),
                                        (f'price = {p} OR label = "{y}"', lambda d, p=p, y=y: d.get("price") == p or d.get("label") == y)])
            yield q
        yield {"words": []}
        yield {"words": ["zstillness"]}
        yield {"words": ["z"]}
        for g in r.sample(self.groups, 5):
            if g.index == index and g.count:
                yield {"words": [stamp(g.stamp(max(0, g.count - r.randrange(1, 5))))]}

    def look(self):
        """Compares everything with the plain copy."""
        for index, docs in self.docs.items():
            self.compare(f"index {index}", self.ask("GET", f"/indexes/{index}/documents?limit=1000000"), docs)
            stats = self.ask("GET", f"/indexes/{index}/stats")[1]
            fields = collections.Counter(name for d in docs.values() for name in d)
            if stats["numberOfDocuments"] != len(docs) or {k: v for k, v in stats["fieldDistribution"].items() if v} != fields:
                raise Fault(f"the counts of {index} are {json.dumps(stats)[:300]}, wanted {len(docs)} and {json.dumps(fields)}")
            there = self.ask("GET", f"/indexes/{index}/settings")[1]
            for name, value in self.settings[index].items():
                got = there[name]
                if (sorted(got) != sorted(value) if name in ("filterableAttributes", "sortableAttributes", "stopWords") else any(got[k] != v for k, v in value.items()) if isinstance(value, dict) else got != value):
                    raise Fault(f"{name} of {index} is {got}, wanted {value}")
            for q in self.questions(index):
                want = found(docs, self.settings[index], q)
                a = self.ask("POST", f"/indexes/{index}/search", asked(q, facets=["price", "label", "g"], sort=["price:asc"], attributesToRetrieve=["id"]))[1]
                got = [h["id"] for h in a.get("hits", [])]
                self.told["searches compared"] += 1
                if len(got) != len(set(got)) or set(got) != want or a["estimatedTotalHits"] != len(want):
                    odd = sorted(set(got) ^ want)
                    raise Fault(f"index {index}, {json.dumps(asked(q))} finds {len(got)} (total {a.get('estimatedTotalHits')}), wanted {len(want)}, such as {[docs.get(i) for i in odd[:2]]}, by {self.settings[index]} {'' if got else json.dumps(a)[:300]}")
                for name in ("price", "label", "g"):
                    count = collections.Counter(str(docs[i][name]) for i in want if name in docs[i])
                    if a["facetDistribution"][name] != count:
                        odd = [k for k in count.keys() | a["facetDistribution"][name].keys() if count.get(k) != a["facetDistribution"][name].get(k)]
                        raise Fault(f"index {index}, facets of {name} for {json.dumps(asked(q))}: {[(k, a['facetDistribution'][name].get(k), count.get(k)) for k in odd[:5]]} (value, there, wanted)")
            want = sorted(d["price"] for d in docs.values() if "price" in d)
            a = self.ask("POST", f"/indexes/{index}/search", {"q": "", "sort": ["price:asc"], "limit": 1_000_000, "attributesToRetrieve": ["price"]})[1]
            if [h["price"] for h in a["hits"] if "price" in h] != want:
                raise Fault(f"index {index} isn't sorted by price")

    def anew(self):
        """A server that gets the same documents at once has to rank them with the same scores."""
        other = self.work / "anew"
        s = Server(self.o.sic, other)
        try:
            for index, docs in self.docs.items():
                s.ask("PATCH", f"/indexes/{index}/settings", self.settings[index])
                s.ask("POST", f"/indexes/{index}/documents?primaryKey=id", list(docs.values()))
            s.settle()
            for index in self.docs:
                for q in self.questions(index):
                    body = asked(q, showRankingScore=True, attributesToRetrieve=["id"])
                    a, b = (x("POST", f"/indexes/{index}/search", body)[1] for x in (self.ask, s.ask))
                    a, b = ({h["id"]: h["_rankingScore"] for h in x["hits"]} for x in (a, b))
                    if a != b:
                        odd = [i for i in a.keys() | b.keys() if a.get(i) != b.get(i)]
                        raise Fault(f"scores of {len(odd)} documents of {index} for {json.dumps(body)} aren't those of a new index, such as {[(i, a.get(i), b.get(i)) for i in odd[:3]]}, by {self.settings[index]}")
        finally:
            s.stop(signal.SIGKILL)
            shutil.rmtree(other, ignore_errors=True)
        self.told["compared with a new index"] += 1

    def manifests(self):
        for index in sorted((self.folder / "data/indexes").iterdir()):
            yield index, json.loads((index / "manifest").read_bytes()[:-8])

    def left_over(self):
        """Files that nothing needs, of those from before the last manifests. Newer ones may only be named in the log."""
        data = self.folder / "data"
        extra = [str(p.relative_to(data)) for p in data.rglob("*") if ".blood-tmp-" in p.name or "scratch" in p.relative_to(data).parts] + [f"files/{p.name}" for p in (data / "files").glob("*")]
        for index, m in self.manifests():
            named = named_files(m)
            extra += [f"{p.relative_to(data)} of {p.stat().st_size} bytes" for p in index.iterdir() if p.stem.isdigit() and int(p.stem) not in named and int(p.stem) < m["next"]]
        return extra

    def newest(self):
        return {index.name: max((int(p.stem) for p in index.iterdir() if p.stem.isdigit()), default=0) for index, _ in self.manifests()}

    def quiet(self):
        """After a while without requests nothing is left over. Large uploads make it write new manifests first, so that they name all that counts."""
        before = self.newest()
        # While there was no room for joins one comes only once the log has 4 MiB of an index's commits, which is about 16 of these.
        for n in range(24):
            for index in self.docs:
                docs = [{"id": 2 * 10**6 + i, "g": f"filler{index}", "price": -200 - i % 7, "label": "y" + letters(500 + i % 9, 6), "title": " ".join(self.r.choices(self.words, k=3)), "body": letters(self.r.randrange(25**9), 9) + " " + " ".join(self.r.choices(self.words, k=40))} for i in range(4000)]
                status, _ = self.ask("POST", f"/indexes/{index}/documents", docs)
                assert status == 202, status
                self.docs[index] = {**self.docs[index], **{d["id"]: d for d in docs}}
            self.settle()
            if all(m["next"] > before[index.name] for index, m in self.manifests()):
                break
        else:
            raise Fault(f"no new manifest after {n + 1} large uploads")
        self.told["checks for what's left over"] += 1
        until, extra = time.monotonic() + 25, True
        time.sleep(3)
        while extra and time.monotonic() < until:
            with contextlib.suppress(FileNotFoundError):
                extra = self.left_over()
            time.sleep(0.2)
        if extra:
            raise Fault(f"left over: {len(extra)} files, such as {extra[:6]}, with manifests up to {[(index.name, m['next']) for index, m in self.manifests()]}")
        files = [p for p in (self.folder / "data").rglob("*") if p.is_file()]
        self.sizes.append((sum(p.stat().st_blocks * 512 for p in files) / MIB, sum(p.suffix == ".seg" for p in files)))

    # One stream and one end.

    def stream(self, way):
        r = self.r
        self.over.clear()
        self.way = way
        self.trouble = way in ("full", "refuse")
        self.possible = {index: [s] for index, s in self.settings.items()}
        for g in self.groups:
            g.states, g.ops, g.unsure = [{i: self.docs[g.index][i] for i in g.ids if i in self.docs[g.index]}], [], False
        self.ops, self.unknown = [], []
        if way == "learn":
            return self.learn()
        calm = r.choice([0, 0, 0, 0.02, 0.2])
        threads = [threading.Thread(target=self.sender, args=(n, r.random(), calm)) for n in range(self.o.senders)]
        threads += [threading.Thread(target=self.watcher, args=(r.random(),)), threading.Thread(target=self.manager, args=(r.random(),))]
        for t in threads:
            t.start()
        long = r.choice([0.1, 0.5, 1, 1, 2, 2, 4]) * r.random()
        if way == "full":
            time.sleep(long / 2)
            disk = Disk(self.disk.at)
            disk.leave(r.choice([0, 100 << 10, MIB, 4 * MIB]))
            time.sleep(0.3 + long)
            way = r.choice(["kill", "cut", "stay"])
            self.still_full = way != "stay" and r.random() < 0.5
            if not self.still_full:
                disk.empty()
                time.sleep(r.random())
        elif way == "refuse":
            error, which = r.choice([(errno.EIO, 1), (errno.EIO, 0), (errno.ENOSPC, 2)])
            self.server.arm(r.randrange(1, 200), only=r.random() < 0.5, error=error, left=r.choice([1, 2, 10, 1000]), which=which)
            time.sleep(0.3 + long)
            way = r.choice([w for w in ("kill", "cut") if w == "kill" or "cut" in self.ways] + ["stay"])
            if r.random() < 0.7:
                self.server.arm()
                time.sleep(r.random())
        elif way in ("step", "edge"):
            time.sleep(long / 2)
            how, only = r.choice([1, 2, 3]) if way == "step" else r.choice([1, 2]), r.choice([0, 1, 2, 3, 3])
            self.server.arm(r.randrange(1, {2: 6, 3: r.choice([5, 25])}.get(only) or r.choice([5, 40, 200])), how, stay=way == "edge", only=only)
            if only == 2:
                # A new manifest comes once it's calm for a while.
                self.over.wait(1)
                self.over.set()
        elif way == "pause":
            # Then what waits for a pause is at work when it ends.
            time.sleep(long / 2)
            self.over.set()
            time.sleep(r.uniform(1.5, 8))
            way = r.choice([w for w in ("kill", "cut") if w == "kill" or "cut" in self.ways])
        else:
            time.sleep(long)
        self.end(way)
        self.over.set()
        for t in threads:
            t.join()

    def models(self, index):
        """The files of the models in a folder of an index."""
        out = set()
        for p in index.glob("*.part"):
            with contextlib.suppress(FileNotFoundError), open(p, "rb") as f:
                if struct.unpack("Q", f.read(8).ljust(8, b"\0"))[0] == MODEL:
                    out.add(p.name)
        return out

    def learn(self):
        """Its first model knows only nearly empty documents. It learns another one after a pause of two seconds, or between large uploads."""
        r = self.r
        old = [index for index in self.docs if index[0] == "c"]
        for index in old:
            self.send(Op(None, "drop", "DELETE", f"/indexes/{index}", None))
        self.lessons += 1
        index = f"c{self.lessons}"
        self.settings[index], self.docs[index] = {}, {}
        self.send(Op(index, "settings", "PATCH", f"/indexes/{index}/settings", {**FIRST, "searchableAttributes": r.choice(SEARCHABLE)}))
        many, some = r.choice([26000, 32000]), lambda k: " ".join(r.choices(self.words, k=k))

        def upload(docs):
            with self.lock:
                self.note += 1
                note = f"n{self.note}"
            return self.send(Op(index, "whole", "POST", f"/indexes/{index}/documents", docs, note=note))

        upload([{"id": 3 * 10**6 + i, "price": i % 90 + 10} for i in range(many)])
        self.settle()
        folder = max((self.folder / "data/indexes").iterdir(), key=lambda p: int(p.name))
        known = self.models(folder)
        self.told["indexes with a model of nearly empty documents"] += bool(known)
        # Often they take the place of nearly empty ones. Others send meanwhile, or nobody does.
        at, busy = 3 * 10**6 + r.choice([0, many // 2, many]), r.random() < 0.3
        threads = [threading.Thread(target=self.sender, args=(n, r.random(), 0.1)) for n in range(self.o.senders)] if busy else []
        for t in threads:
            t.start()
        parts, long = [r.randrange(1500, 4000) for _ in range(r.choice([3, 4, 5]))], r.choice([120, 300])
        wholes = []
        for size in parts:
            wholes.append([{"id": i, "g": f"whole{index}", "price": i % 1000, "label": "y" + letters(700 + i % 9, 6), "title": some(3), "body": some(long), "extra": some(3)} for i in range(at, at + size)])
            at += size
        first, between = not self.lasted, self.lasted and r.random() < 0.3
        send = threading.Thread(target=lambda: all(upload(docs) for docs in wholes))
        send.start()
        if not between:
            send.join()
        if not busy and not between:
            self.settle()
        began = time.monotonic()
        since = lambda: time.monotonic() - began
        aim = 1 if first else r.random() * (0.9 if between else 1)
        busy = busy or between
        sure = lambda *ways: r.choice([w for w in ways if w in self.ways] or ["kill"])
        if aim < 0.45:
            # While it reads and counts nothing is written.
            time.sleep(max(0, r.uniform(0, 1.5) if busy else r.uniform(1.97, self.lasted + 0.03)))
            way = sure("kill", "cut")
        elif aim < 0.9:
            # The first files after the pause are the new model, a manifest and what's joined with it.
            time.sleep(r.uniform(0, 0.5) if busy else r.uniform(1.5, 1.95))
            way = sure("step", "edge")
            if way != "kill":
                self.server.arm(r.randrange(1, r.choice([4, 12, 40])), r.choice([1, 2, 3] if way == "step" else [1, 2]), stay=way == "edge", only=1)
        else:
            while since() < 12 and not self.models(folder) - known:
                time.sleep(0.002)
            if since() > 1.5 and not busy and self.models(folder) - known:
                self.lasted = since()
                self.lasts.append(self.lasted)
            time.sleep(r.random() * r.choice([0, 0.05, 0.5]))
            way = sure("kill", "cut")
        before = self.models(folder) - known
        waited = since()
        self.end(way)
        after = self.models(folder) - known
        self.told["ends of a server that had just learned anew"] += bool(after)
        self.told["ends that took the new model's file away"] += bool(before - after)
        self.told["ends between large uploads"] += bool(between)
        self.told["ends within the time that learning takes, without its file"] += not busy and not after and waited > 2
        self.over.set()
        for t in [*threads, send]:
            t.join()

    def end(self, way):
        s = self.server
        self.told[f"ended by {way}"] += 1
        if way == "stay":
            s.arm()
            return
        if way in ("step", "edge"):
            # With nothing more to do it changes no more files.
            until = time.monotonic() + (8 if struct.unpack("Q", s.control.map[48:56])[0] > 1 else 3)
            what = lambda: struct.unpack("Q", s.control.map[24:32])[0]
            while time.monotonic() < until and not what():
                time.sleep(0.002)
            kind = chr(what()) if what() else "no"
            self.told[f"  at {kind}"] += 1
            if not what():
                way = {"step": "kill", "edge": "cut"}[way]
        data = self.folder / "data"
        joins = lambda: {p.read_bytes() for p in data.glob("indexes/*/joining")}
        notes = set()
        if way in ("cut", "edge"):
            s.freeze()
            # The note isn't synced, so it can be gone afterwards.
            notes = joins()
            self.disk.photograph()
        s.stop(signal.SIGKILL)
        if way in ("cut", "edge"):
            s.boot()
            self.disk.swap()
            if not self.still_full and isinstance(self.disk, Image):
                # Nobody had synced that what filled the disk was removed.
                Disk(self.disk.at).empty()
        # What it was at. Without this nobody knows whether the ends came at moments that matter.
        notes |= joins()
        self.told["ended in the middle of a join"] += bool(notes - self.joins)
        self.told["ended in the middle of a file"] += any(data.glob("indexes/*/.*blood-tmp-*"))
        self.joins |= notes

    def begin(self):
        """Starts it again, sometimes only to end it at once."""
        r, s = self.r, self.server
        while True:
            if r.random() < 0.15:
                way = r.choice([w for w in ("step", "edge") if w in self.ways] or ["kill"])
                s.start(end={"after": r.randrange(1, 40), "how": r.choice([1, 2, 3]), "stay": way == "edge"} if way != "kill" else {})
                time.sleep(r.random() * 0.05)
                self.told["ended while it started"] += 1
                self.end(way)
                continue
            try:
                s.start()
            except SystemExit:
                if not self.still_full:
                    raise Fault("it doesn't start")
                self.told["didn't start on a full disk"] += 1
                s.stop(signal.SIGKILL)
                self.make_room()
                continue
            self.http = threading.local()
            self.told["starts"] += 1
            if r.random() < 0.8:
                break
            way = r.choice([w for w in ("kill", "step", "cut", "edge") if w in self.ways] or ["kill"])
            if way in ("step", "edge"):
                s.arm(r.randrange(1, 30), r.choice([1, 2]), stay=way == "edge")
            else:
                time.sleep(r.random() * r.choice([0.02, 0.3]))
            self.told["ended right after a start"] += 1
            self.end(way)
        began = time.monotonic()
        self.ask("POST", "/indexes/a/search", {"q": self.words[0], "filter": "price > 5"})
        if not self.still_full:
            self.took.append((s.took, time.monotonic() - began))
        self.make_room()

    def make_room(self):
        if self.still_full:
            Disk(self.disk.at).empty()
            self.still_full = False

    def round(self, n):
        way = self.r.choice(self.ways + ["pause"])
        self.still_full = False
        self.done = {}
        self.stream(way)
        if self.server.process.poll() is not None:
            self.begin()
        self.http = threading.local()
        self.settle()
        if self.trouble:
            # Its number tells how many were used up right before it, which otherwise only the next stream would show.
            op = Op("a", "settings", "PATCH", "/indexes/a/settings", {})
            if not self.send(op):
                raise Fault(f"the disk is well again, but {'a request was refused' if op.refused else 'nobody answered'}")
            self.told["numbers used up at the end of a stream"] += op.uid - 1 - max(set(self.new_tasks()) - {op.uid}, default=self.seen)
            self.settle()
        good = self.resolve()
        before = dict(self.docs)
        self.replay(good)
        self.look()
        if not self.trouble:
            self.restore(good, before)
        self.trouble = False
        if n % 10 == 9:
            self.quiet()
            self.look()
        if n % 25 == 24:
            self.anew()
        self.seen = max([self.seen, *self.new_tasks()])
        said = self.server.said()
        if "broke down" in said or "trap" in said:
            raise Fault(f"it broke down by itself: {said[:3000]}")
        if self.faults:
            raise Fault("; ".join(self.faults[:3]))
        return way

    def live(self):
        self.still_full = False
        n, way = -1, "the first load"
        try:
            self.first()
            self.look()
            for n in range(self.o.starts):
                way = self.round(n)
                if n % 10 == 9:
                    print(f"  {n + 1:4} rounds, {self.told['starts']} starts, {self.told['accepted']} accepted, folder {self.sizes[-1][0]:.0f} MB with {self.sizes[-1][1]} segments", flush=True)
            starts = [a for a, _ in self.took]
            k = max(1, len(starts) // 4)
            first, last = statistics.median(starts[:k]), statistics.median(starts[-k:])
            searched = [b for _, b in self.took]
            print(f"  starts took {first * 1000:.0f} ms at first and {last * 1000:.0f} ms at last (longest {max(starts) * 1000:.0f}), the first search then {statistics.median(searched[:k]) * 1000:.0f} and {statistics.median(searched[-k:]) * 1000:.0f} ms (longest {max(searched) * 1000:.0f})")
            if self.lasts:
                print(f"  a new model was there {min(self.lasts):.1f} to {max(self.lasts):.1f} s after the last document", flush=True)
            if last > 3 * first + 0.3:
                raise Fault("starts take longer and longer")
            return True
        except (Fault, OSError, http.client.HTTPException, SystemExit, RuntimeError) as e:
            self.over.set()
            print(f"FAULT seed {self.o.seed} round {n + 1} ({way if n < 0 else self.way}): {type(e).__name__} {e}", flush=True)
            for f in self.faults[:5]:
                print("  meanwhile:", f, flush=True)
            with contextlib.suppress(OSError):
                print("  it printed:", self.server.said()[-3000:], flush=True)
            return False

    def close(self, keep):
        with contextlib.suppress(OSError):
            self.server.stop(signal.SIGKILL)
        if keep:
            subprocess.run(["tar", "-cJf", str(self.work.parent / f"{self.work.name}.tar.xz"), "--exclude=filler", "-C", str(self.disk.at), "run"], stderr=subprocess.DEVNULL)
        self.disk.close()
        print("  " + ", ".join(f"{k.strip()} {v}" for k, v in sorted(self.told.items())), flush=True)


def stops_first(words):
    """The last word of a question counts even if it's a stop word."""
    words = sorted(words, key=lambda w: w != "stopp")
    return words if words[-1:] != ["stopp"] else []


def unique(settings):
    """Those that a search for words can tell apart."""
    known = {json.dumps([s["searchableAttributes"], s["stopWords"], s["prefixSearch"]]): s for s in settings}
    return known.values()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sic", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("work", type=lambda x: Path(x).expanduser().resolve(), help="a folder for disks and what went wrong; one in memory is fastest")
    p.add_argument("--starts", type=int, default=100)
    p.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    p.add_argument("--senders", type=int, default=8)
    p.add_argument("--documents", type=int, default=3000, help="how many never change")
    p.add_argument("--ways", default="kill,step,cut,edge,full,refuse,learn")
    o = p.parse_args()
    o.ways = o.ways.split(",")
    work = o.work / f"seed{o.seed}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    subprocess.run([next(filter(shutil.which, ["cc", "clang", "gcc"]), "cc"), "-O2", "-shared", "-fPIC", "-o", str(work / "kill.so"), str(LIBRARY), "-ldl"], check=True)
    print(f"seed {o.seed}, {o.senders} senders, {o.documents} documents that never change, {', '.join(o.ways)}", flush=True)
    life = Life(o, random.Random(o.seed), work)
    good = False
    try:
        good = life.live()
    finally:
        life.close(not good)
    shutil.rmtree(work, ignore_errors=True)
    print(f"seed {o.seed}: {'nothing wrong' if good else 'WRONG'}", flush=True)
    sys.exit(not good)


if __name__ == "__main__":
    main()
