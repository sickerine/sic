#!/usr/bin/env python3
"""Kills sic while it writes and joins segments whose vectors have lists of their own, fills its disk, and restores dumps and snapshots.
    large.py SIC FILE WORK --vectors builtIn|userProvided [--model FILE] [--seconds N] [--seed N] [--only kills|disk|restore] [--disk FOLDER]
FILE has a title per line, as JSON, at least 90,000. MODEL is the prepared file of the built-in model. Lists of their own begin at 4,096 vectors
in a segment, and beside vectors of clients also only in an index of 65,536 documents: broken.py and versions/kills.py have fewer.
First everything is done once without harm. What there is after each task, and which of the changes of files belong to segments with such
lists, is known from then on. Kills hit these changes half of the time (versions/kill.c). DISK is a small file system with nothing else on it.
Afterwards there have to be exactly the documents of the tasks that are known, each with its vector, and searches by meaning have to find as many of
the truly nearest 20 as without harm. Clients' vectors have to be the same numbers. Those of the built-in model are kept in a few
bytes and depend a little on what they're joined with, so they have to be nearly the same.
It needs a C compiler, numpy and orjson. WORK/large-VECTORS-SEED.json has every fault, and WORK/faults the folders of the first ones.
"""
import argparse, collections, http.client, json, os, random, shutil, signal, subprocess, sys, threading, time
from pathlib import Path

import numpy as np
import orjson

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "versions"), str(HERE.parent / "tasks")]
import common  # noqa: E402
from common import Server, copy, gone  # noqa: E402
from full import Disk  # noqa: E402
from kills import KINDS, WAYS, Control  # noqa: E402

DOCS = "/indexes/a"
WIDTH = {"builtIn": 384, "userProvided": 32}
MARK = {"builtIn": b"SCL3" + (384).to_bytes(4, "little") + (114).to_bytes(4, "little"), "userProvided": b"SCL4" + (32).to_bytes(4, "little")}
# How far answers may stay behind those without harm, in points of the true 20, and how far a built-in vector may turn. With so few clients'
# vectors a question reads all rows of the lists, so nothing may be missing.
BEHIND, TURNED = {"builtIn": 3.0, "userProvided": 0.0}, 0.9


def kept(folder):
    """The files that never change: segments, and the parts beside them, such as the lists of clients' vectors."""
    return [f for f in folder.rglob("*") if f.suffix in (".seg", ".part")]


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-20)


class Plan:
    """The tasks, and the documents after each of them."""

    def __init__(self, kind, file, seed):
        self.kind, r, self.numbers = kind, random.Random(seed), np.random.default_rng(seed)
        with open(file) as f:
            titles = [json.loads(line)[:60] for line, _ in zip(f, range(110_000))]
        r.shuffle(titles)
        self.asked, titles = titles[:60], iter(titles[60:])
        # Few documents first, as the shared table of the built-in model is made of them. After smaller uploads than these no new segment gets lists of its own.
        before, after = ([30, 3000, 3000, 3500], [1500, 900]) if kind == "builtIn" else ([62_000, 16_000], [9000, 5000])
        self.centers = unit(self.numbers.normal(size=(300, WIDTH[kind])))
        self.questions = self.near(60) if kind == "userProvided" else None
        now, self.first, self.more, self.states = {}, [], [], []
        def upload(count, old):
            ids = r.sample(sorted(now), old) + list(range(self.next, self.next + count - old))
            self.next += count - old
            some = [{"id": i, "title": next(titles)} for i in ids]
            if kind == "userProvided":
                for d, v in zip(some, self.near(count)):
                    d["_vectors"] = {"m": v.tolist()}
            now.update((d["id"], d) for d in some)
            return "POST", DOCS + "/documents?primaryKey=id", some
        self.next = 0
        for n in before:
            self.first.append(upload(n, 0))
        self.states.append(dict(now))
        for n in after:
            self.more.append(upload(n, n // 3))
            self.states.append(dict(now))
            ids = r.sample(sorted(now), len(now) // 12)
            for i in ids:
                del now[i]
            self.more.append(("POST", DOCS + "/documents/delete-batch", ids))
            self.states.append(dict(now))

    def near(self, count):
        """Vectors in groups, as those of texts are."""
        return unit(self.centers[self.numbers.integers(0, len(self.centers), count)] + self.numbers.normal(size=(count, WIDTH[self.kind])) * 0.09).astype("f4")

    def settings(self):
        e = {"source": "builtIn", "documentTemplate": "{{doc.title}}"} if self.kind == "builtIn" else {"source": "userProvided", "dimensions": WIDTH[self.kind]}
        return "PATCH", DOCS + "/settings", {"embedders": {"m": e}}


def documents(server):
    """Titles and vectors by id. Of tens of thousands of vectors json would take most of the time."""
    ask = http.client.HTTPConnection("127.0.0.1", server.port, timeout=300)
    ask.request("GET", f"{DOCS}/documents?limit=1000000&retrieveVectors=true", headers={"Authorization": f"Bearer {server.key}"})
    reply = ask.getresponse()
    raw = reply.read()
    ask.close()
    assert reply.status == 200, raw[:500]
    out, vectors = {}, {}
    for d in orjson.loads(raw)["results"]:
        v = d.get("_vectors", {}).get("m", {}).get("embeddings") or []
        out[d["id"]], vectors[d["id"]] = d["title"], np.asarray(v, "f4").reshape(-1)
    return out, vectors


class Judge:
    """Says what's wrong with a server, and what share of the true 20 its searches find. `titles` has the vector that the built-in model made of each title without harm."""

    def __init__(self, plan):
        self.plan, self.titles, self.shares = plan, {}, {}

    def look(self, server, state, learn=False):
        plan, want, wrong = self.plan, self.plan.states[state], []
        got, vectors = documents(server)
        odd = [i for i in got.keys() | want.keys() if got.get(i) != (want[i]["title"] if i in want else None)]
        if odd:
            wrong.append(f"{len(odd)} of {len(want)} documents are missing or different, such as {odd[:3]}")
        without = [i for i in got if len(vectors[i]) != WIDTH[plan.kind]]
        if without:
            return [*wrong, f"{len(without)} documents have no vector, such as {without[:3]}"], None
        ids = sorted(got.keys() & want.keys())
        have = np.array([vectors[i] for i in ids])
        if plan.kind == "userProvided":
            right = np.array([want[i]["_vectors"]["m"] for i in ids], "f4")
            if (n := int((have != right).any(axis=1).sum())):
                wrong.append(f"{n} vectors came back changed")
        else:
            if learn:
                self.titles.update((got[i], v) for i, v in zip(ids, have))
            right = unit(np.array([self.titles.get(got[i], v) for i, v in zip(ids, have)]))
            turned = (unit(have) * right).sum(axis=1)
            if (n := int((turned < TURNED).sum())):
                wrong.append(f"{n} vectors aren't those of their titles, the worst {turned.min():.3f}")
        stats = server.ask("GET", DOCS + "/stats")[1]
        if stats["numberOfDocuments"] != len(want) or stats["numberOfEmbeddings"] != len(want):
            wrong.append(f"{len(want)} documents, but {stats['numberOfDocuments']} and {stats['numberOfEmbeddings']} vectors are counted")
        found = 0
        if plan.questions is None:
            plan.questions = have[np.random.default_rng(1).choice(len(have), 60, replace=False)]
        near = unit(plan.questions) @ unit(right).T
        for q, scores in zip(plan.questions, near):
            status, a = server.ask("POST", DOCS + "/search", {"vector": q.tolist(), "hybrid": {"embedder": "m", "semanticRatio": 1}, "limit": 20, "attributesToRetrieve": ["id"]})
            hits = [h["id"] for h in a.get("hits", [])] if status == 200 else []
            if len(hits) != 20 or len(set(hits)) != 20 or not want.keys() >= set(hits):
                wrong.append(f"a search gives {status} and {len(hits)} hits, some twice or deleted: {str(a)[:200]}")
                break
            least = np.partition(scores, -20)[-20]
            at = np.searchsorted(ids, hits)
            found += int((scores[np.minimum(at, len(ids) - 1)] >= least - 1e-6).sum())
        share = 100 * found / 20 / len(plan.questions)
        if learn:
            self.shares[state] = share
        elif share < self.shares[state] - BEHIND[plan.kind]:
            wrong.append(f"searches find {share:.1f}% of the true 20, without harm {self.shares[state]:.1f}%")
        # The newest are in the segments that were written last. Each has to be found by its own vector.
        newest = random.Random(state).sample(sorted(ids, key=lambda i: self.age(i, state))[-600:], 60)
        lost = 0
        for i in newest:
            status, a = server.ask("POST", DOCS + "/search", {"vector": vectors[i].tolist(), "hybrid": {"embedder": "m", "semanticRatio": 1}, "limit": 20, "attributesToRetrieve": ["id"]})
            lost += status != 200 or i not in [h["id"] for h in a["hits"]]
        if lost > (3 if plan.kind == "builtIn" else 0):
            wrong.append(f"{lost} of 60 new documents aren't found by their own vectors")
        return wrong, share

    def age(self, i, state):
        """The last task that wrote a document."""
        now = self.plan.states[state][i]
        return next(k for k in range(state + 1) if self.plan.states[k].get(i) is now)


def calm(server, folder, still=1.5, most=60):
    """Waits until nothing is done and no segments are joined."""
    until = time.monotonic() + 240
    while server.ask("GET", "/tasks?statuses=enqueued,processing&limit=1")[1]["total"]:
        assert time.monotonic() < until, "tasks don't end"
        time.sleep(0.05)
    began = changed = time.monotonic()
    was = None
    while time.monotonic() - began < most:
        now = sorted((f.name, f.stat().st_size) for f in kept(folder) if f.exists())
        if now != was:
            was, changed = now, time.monotonic()
        elif time.monotonic() - changed > still:
            return
        time.sleep(0.1)


class Watch(threading.Thread):
    """Notes at which change of a file each segment appeared, and keeps a second name for it to look into later."""

    def __init__(self, control, folder, to):
        super().__init__(daemon=True)
        self.control, self.folder, self.to, self.seen, self.go = control, folder, to, {}, True
        to.mkdir()
        self.start()

    def run(self):
        while self.go:
            count = self.control.read()[0]
            for f in kept(self.folder):
                if f.name not in self.seen:
                    try:
                        os.link(f, self.to / f.name)
                    except OSError:
                        continue
                    self.seen[f.name] = count
            time.sleep(0.01)

    def windows(self, mark):
        """The changes up to each segment with lists of its own, from the segment before."""
        self.go = False
        self.join()
        out, last = [], 0
        for name, at in sorted(self.seen.items(), key=lambda x: x[1]):
            if mark in (self.to / name).read_bytes() and at > last:
                out.append((last + 1, at))
            last = at
        return out


def own(folder, mark):
    return sum(mark in f.read_bytes() for f in kept(folder))


class Rounds:
    def __init__(self, o):
        self.o, self.kind, self.r = o, o.vectors, random.Random(f"{o.seed} {o.only}")
        self.here = o.work / f"run-{o.vectors}-{o.seed}-{o.only or 'all'}"
        shutil.rmtree(self.here, ignore_errors=True)
        self.here.mkdir(parents=True)
        self.plan = Plan(o.vectors, o.file, o.seed)
        self.judge, self.counts, self.faults = Judge(self.plan), collections.Counter(), []
        library = self.here / "kill.so"
        subprocess.run([next(filter(shutil.which, ["cc", "clang", "gcc", "clang-19"]), "cc"), "-O2", "-shared", "-fPIC", "-o", library, HERE.parent / "versions/kill.c", "-ldl"], check=True)
        self.control = Control(self.here / "control", library)

    def model(self, folder):
        if self.kind == "builtIn":
            (folder / "data/models").mkdir(parents=True, exist_ok=True)
            shutil.copy(self.o.model, folder / "data/models")

    def fault(self, folder, **about):
        self.faults.append(about)
        print("FAULT", json.dumps(about)[:1500], flush=True)
        if len(self.faults) <= 3:
            to = self.o.work / "faults" / f"{self.here.name}-{len(self.faults)}"
            shutil.rmtree(to, ignore_errors=True)
            shutil.copytree(folder, to)

    def whole(self):
        """Everything once without harm."""
        base, whole = self.here / "base", self.here / "whole"
        self.model(base)
        server = Server(self.o.sic, base)
        assert (done := server.do(*self.plan.settings()))["status"] == "succeeded", done
        for step in self.plan.first:
            assert (done := server.do(*step))["status"] == "succeeded", done
        calm(server, base)
        wrong, share = self.judge.look(server, 0, learn=True)
        server.stop()
        assert not wrong, wrong
        print(f"{len(self.plan.states[0]):,} documents, {own(base, MARK[self.kind])} segments with lists of their own, {share:.1f}% found", flush=True)
        copy(base / "data", whole / "data")
        self.control.arm()
        server = self.control.start(self.o.sic, whole)
        self.start = self.control.read()[0]
        watch = Watch(self.control, whole, self.here / "seen")
        for i, step in enumerate(self.plan.more):
            assert (done := server.do(*step))["status"] == "succeeded", done
            wrong, share = self.judge.look(server, i + 1, learn=True)
            assert not wrong, wrong
        calm(server, whole)
        self.changes = self.control.read()[0]
        self.windows = watch.windows(MARK[self.kind])
        wrong, share = self.judge.look(server, len(self.plan.more), learn=True)
        assert not wrong, wrong
        self.server, self.folder = server, whole
        print(f"{self.changes:,} changes of files, of which {sum(b - a + 1 for a, b in self.windows):,} up to {len(self.windows)} new segments with lists of their own;",
              f"at the end {len(self.plan.states[-1]):,} documents, {own(whole, MARK[self.kind])} such segments, {share:.1f}% found", flush=True)
        assert own(whole, MARK[self.kind]), "no segment has lists of its own, so nothing would be tested"

    def kills(self, seconds):
        assert self.windows, "no new segment got lists of its own, so no kill would hit one: take another seed"
        r, trial, until = self.r, self.here / "trial", time.monotonic() + seconds
        while time.monotonic() < until:
            aimed = r.random() < 0.5
            at, how = r.randint(*r.choice(self.windows)) if aimed else r.randint(1, self.changes), r.choice([1, 2, 3])
            copy(self.here / "base/data", trial / "data")
            self.control.arm(at, how)
            server = None
            try:
                server = self.control.start(self.o.sic, trial)
                for step in self.plan.more:
                    server.do(*step, patience=120)
                calm(server, trial)
            except (SystemExit, Exception):
                pass  # It was killed meanwhile.
            kind = self.control.read()[1]
            if server:
                server.kill()
            self.control.wait()
            self.control.arm()
            when = f"{WAYS[2 if how == 3 and kind != 'w' else how]} {KINDS[kind]}" if kind else "not at all, it had fewer changes"
            self.counts[f"killed {when}"] += 1
            self.counts["kills at a segment with lists of its own"] += bool(kind and aimed)
            self.after(trial, "kill", {"at change": at, "how": when})

    def after(self, trial, what, about):
        """Starts again and looks, before and after segments are joined, and lets it do the rest."""
        try:
            server = Server(self.o.sic, trial)
        except SystemExit as error:
            return self.fault(trial, **about, what="doesn't start again", says=str(error)[-600:])
        try:
            calm(server, trial, still=0)
            known = server.ask("GET", "/tasks?limit=1")[1]["total"] - 1 - len(self.plan.first)
            assert 0 <= known <= len(self.plan.more), f"it knows {known} tasks after the first ones"
            wrong = self.judge.look(server, known)[0]
            for step in self.plan.more[known:]:
                if (done := server.do(*step))["status"] != "succeeded":
                    wrong.append(f"a later task failed: {done['error']}")
            calm(server, trial)
            wrong += [f"at the end: {x}" for x in self.judge.look(server, len(self.plan.more))[0]]
            left = [f.name for f in (trial / "data").rglob("*") if ".blood-tmp-" in f.name]
            if left:
                wrong.append(f"left over: {left[:3]}")
            if server.traps():
                wrong.append(f"a thread stopped: {server.traps()[:3]}")
            self.counts[f"{what}s after which segments have lists of their own"] += own(trial, MARK[self.kind]) > 0
            if wrong:
                self.fault(trial, **about, what=wrong, tasks=known)
        except Exception as error:
            self.fault(trial, **about, what="doesn't answer", error=repr(error)[:600])
        finally:
            server.stop()

    def full(self, seconds):
        """Leaves less room than a task needs. It may fail for that reason alone, or wait."""
        r, disk, until = self.r, Disk(self.o.disk), time.monotonic() + seconds
        need = max(4 << 20, sum(f.stat().st_size for f in (self.here / "seen").iterdir()))
        trial = disk.folder / "trial"
        while time.monotonic() < until:
            disk.clear()
            shutil.copytree(self.here / "base/data", trial / "data")
            server, wrong, state = Server(self.o.sic, trial), [], 0
            about = {}
            try:
                for step in self.plan.more:
                    free = 0 if r.random() < 0.25 else int(need * r.random() ** 2)
                    about = {"task": state + 1, "free": free}
                    disk.leave(free)
                    status, reply = server.ask(*step)
                    if status == 202:
                        time.sleep(r.random() * 6)  # Joins go on without room, or wait for it.
                        if r.random() < 0.3:
                            server.kill()
                            disk.empty()
                            server = Server(self.o.sic, trial)
                            self.counts["kills with a full disk"] += 1
                        disk.empty()
                        calm(server, trial, still=0)
                        done = server.ask("GET", f"/tasks/{reply['taskUid']}")[1]
                        ok, said = done["status"] == "succeeded", (done.get("error") or {}).get("code")
                    else:
                        disk.empty()
                        ok, said = False, "no_space_left_on_device" if "No space left" in str(reply) else str(reply)[:300]
                    self.counts["tasks with little room: " + ("done" if ok else "failed for it")] += 1
                    if not ok:
                        if said != "no_space_left_on_device":
                            wrong.append(f"it says {said}")
                        wrong += self.judge.look(server, state)[0]
                        if (again := server.do(*step))["status"] != "succeeded":
                            wrong.append(f"with room again: {again['error']}")
                    state += 1
                    wrong += self.judge.look(server, state)[0]
                    if wrong:
                        break
                calm(server, trial)
                server.stop()
                server = Server(self.o.sic, trial)
                wrong += [f"after a new start: {x}" for x in self.judge.look(server, state)[0]]
                if server.traps():
                    wrong.append(f"a thread stopped: {server.traps()[:3]}")
                self.counts["rounds with little room, at the end with lists of their own"] += own(trial, MARK[self.kind]) > 0
                if wrong:
                    self.fault(trial, **about, what=wrong)
            except (SystemExit, Exception) as error:
                disk.empty()
                self.fault(trial, **about, what="doesn't answer or start", error=repr(error)[:600])
            finally:
                disk.empty()
                server.kill()

    def restore(self):
        for what in "dump", "snapshot":
            done = self.server.do("POST", f"/{what}s")
            assert done["status"] == "succeeded", done
            file = next((self.folder / f"{what}s").iterdir())
            to = self.here / f"from-{what}"
            if what == "dump":
                self.model(to)
            before, common.OPTIONS[:] = list(common.OPTIONS), [*common.OPTIONS, f"--import-{what}", str(file), f"--ignore-{what}-if-db-exists"]
            # A dump has the documents but not the vectors of the built-in model, so they're made again before it answers.
            Server.START, usual, began = 900, Server.START, time.monotonic()
            try:
                server = Server(self.o.sic, to)
            except SystemExit as error:
                self.fault(self.folder, what=f"doesn't start from the {what}", says=str(error)[-600:])
                continue
            finally:
                common.OPTIONS[:], Server.START = before, usual
            took = time.monotonic() - began
            calm(server, to)
            wrong, share = self.judge.look(server, len(self.plan.more))
            print(f"from the {what} of {file.stat().st_size / 1e6:.0f} MB: {own(to, MARK[self.kind])} segments with lists of their own, {share:.1f}% found, started in {took:.0f} s, {wrong or 'the same documents and vectors'}", flush=True)
            self.counts[f"restored from a {what}, with lists of their own: {own(to, MARK[self.kind])} segments"] += 1
            # A dump comes in one piece, so that the shared table of the built-in model may be large enough for all of it.
            if wrong or not own(to, MARK[self.kind]) and (what, self.kind) != ("dump", "builtIn"):
                self.fault(to, what=wrong or f"no lists of their own after the {what}")
            server.stop()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sic", type=Path)
    p.add_argument("file", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--vectors", choices=WIDTH, required=True)
    p.add_argument("--model", type=Path)
    p.add_argument("--seconds", type=int, default=240)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--only", choices=["kills", "disk", "restore"])
    p.add_argument("--disk", type=Path)
    o = p.parse_args()
    o.sic, o.work = o.sic.resolve(), o.work.resolve()
    rounds = Rounds(o)
    rounds.whole()
    if o.only in (None, "restore"):
        rounds.restore()
    rounds.server.stop()
    if o.only in (None, "kills"):
        rounds.kills(o.seconds)
    if o.only == "disk" or o.disk and not o.only:
        rounds.full(o.seconds)
    result = {"sic": subprocess.run([o.sic, "--version"], capture_output=True, text=True).stdout.splitlines()[:2], "vectors": o.vectors, "seed": o.seed, "counts": rounds.counts, "faults": rounds.faults}
    (o.work / f"large-{o.vectors}-{o.seed}-{o.only or 'all'}.json").write_text(json.dumps(result, indent=1))
    for what, n in sorted(rounds.counts.items()):
        print(f"{n:>6}  {what}")
    print(f"{len(rounds.faults)} faults")
    shutil.rmtree(rounds.here)
    sys.exit(bool(rounds.faults))


if __name__ == "__main__":
    main()
