#!/usr/bin/env python3
"""Kills sic at random moments of its long tasks and looks whether everything is there in the end.

    crash.py SIC [--rounds N] [--seed N] [--documents N]

Every round adds, changes and deletes documents with vectors, makes a dump and a snapshot and exports
to another server, while sic is killed again and again. In the end every task has to have succeeded, and
the server, the target of the export, and servers started from the dump and the snapshot, which are
killed while they start, have to have the documents that a plain dictionary has. Dumps, snapshots and
exports are done before other tasks. Those that wait go along with a dump or a snapshot, not with an export.
"""

import argparse
import contextlib
import http.client
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from both import WORDS, Server

DIMENSIONS = 32


def documents(r, count, ids):
    for i in r.sample(range(ids), count):
        d = {"id": i, "title": " ".join(r.choices(WORDS, k=4)), "n": r.randrange(100)}
        if r.random() < 0.8:
            d["_vectors"] = {"v": [r.randrange(-8, 8) / 4 for _ in range(DIMENSIONS)]}
        else:
            d["_vectors"] = {"v": None}
        yield d


def found(server):
    """All documents by id, with their vectors for the embedder."""
    out, at = {}, 0
    while True:
        page = server.ask("GET", f"/indexes/a/documents?limit=1000&offset={at}&retrieveVectors=true")[1].get("results", [])
        for d in page:
            vectors = d.pop("_vectors", {}).get("v", {}).get("embeddings", [])
            out[d["id"]] = (json.dumps(d, sort_keys=True), json.dumps([[float(x) for x in v] for v in vectors]))
        at += len(page)
        if len(page) < 1000:
            return out


def wanted(model):
    out = {}
    for i, d in model.items():
        d = dict(d)
        v = d.pop("_vectors", {}).get("v")
        out[i] = (json.dumps(d, sort_keys=True), json.dumps([[float(x) for x in v]] if v else []))
    return out


def same(what, a, b):
    if a == b:
        return True
    wrong = [i for i in a.keys() | b.keys() if a.get(i) != b.get(i)]
    print(f"{what}: {len(wrong)} documents differ of {len(b)}, such as {wrong[0]}\n  there  {str(a.get(wrong[0]))[:300]}\n  wanted {str(b.get(wrong[0]))[:300]}")
    return False


def one_of(what, a, states):
    """Whether documents are as they were at some time."""
    return any(a == b for b in states) or same(what, a, states[-1])


def start_killed(sic, folder, r, longest, *more):
    """Starts a server and kills it while it starts, a few times, and then lets it start."""
    folder.mkdir()
    kills = 0
    for _ in range(r.randrange(5)):
        p = subprocess.Popen([sic, "--db-path", "data", "--http-addr", "127.0.0.1:0", "--no-analytics", "--master-key", "masterkeymasterkey", *more], cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(r.random() * longest)
        # A Mac says there is no permission when only dead processes are left in the group.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(p.pid, signal.SIGKILL)
            kills += 1
            p.wait()
            while True:
                os.killpg(p.pid, 0)
                time.sleep(0.001)
    return Server(sic, folder, *more), kills


def round(o, r, folder):
    ours, target = Server(o.sic, folder / "ours"), Server(o.sic, folder / "target")
    servers, model, states, kills, good = [ours, target], {}, [{}], 0, True
    try:
        ours.ask("PATCH", "/indexes/a/settings", {"embedders": {"v": {"source": "userProvided", "dimensions": DIMENSIONS}}, "filterableAttributes": ["n"]})
        tasks = 1
        dump = snapshot = export = None
        for step in range(r.choice([3, 6, 9])):
            kind = r.choice(["put", "put", "put", "patch", "delete", "dump", "snapshot", "export"])
            if kind == "put":
                new = list(documents(r, r.randrange(1, o.documents), 2 * o.documents))
                model.update({d["id"]: d for d in new})
                a = ours.ask("POST", "/indexes/a/documents", "\n".join(map(json.dumps, new)), "application/x-ndjson")
            elif kind == "patch":
                new = [{"id": i, "more": step} for i in r.sample(range(2 * o.documents), r.randrange(1, o.documents)) if i in model]
                for d in new:
                    model[d["id"]] = {**model[d["id"]], **d}
                a = ours.ask("PUT", "/indexes/a/documents", new)
            elif kind == "delete":
                n = r.randrange(100)
                model = {i: d for i, d in model.items() if d["n"] != n}
                a = ours.ask("POST", "/indexes/a/documents/delete", {"filter": f"n = {n}"})
            elif kind == "dump":
                a = ours.ask("POST", "/dumps")
                dump = (a[1]["taskUid"], len(states) - 1)
            elif kind == "snapshot":
                a = ours.ask("POST", "/snapshots")
                snapshot = len(states) - 1
            else:
                a = ours.ask("POST", "/export", {"url": f"http://127.0.0.1:{target.port}", "apiKey": "masterkeymasterkey"})
                export = len(states)
            assert a[0] in (200, 202), a
            tasks += 1
            states.append(wanted(model))
            for _ in range(r.choice([0, 0, 1, 2])):
                time.sleep(r.random() * r.choice([0.02, 0.2, 1]))
                ours.stop(signal.SIGKILL)
                ours.start()
                kills += 1
        while ours.busy() and kills < 60:
            time.sleep(r.random() * r.choice([0.1, 0.5, 2]))
            ours.stop(signal.SIGKILL)
            ours.start()
            kills += 1
        ours.settle()
        target.settle()
        bad = [x for x in ours.ask("GET", "/tasks?limit=1000")[1]["results"] if x["status"] != "succeeded"]
        total = ours.ask("GET", "/tasks")[1]["total"]
        if bad or total != tasks:
            good = False
            print(f"{total} tasks of {tasks}, not done: {json.dumps(bad)[:700]}")
        good &= same("the server", found(ours), states[-1])
        if export is not None:
            # An export that was cut off starts again, so nothing's missing, but nothing's taken away either.
            there = found(target)
            good &= any(all(there.get(i) == d for i, d in state.items()) for state in states if state or not there) or same("the target", there, states[export])
        if dump:
            uid = ours.ask("GET", f"/tasks/{dump[0]}")[1]["details"]["dumpUid"]
            s, n = start_killed(o.sic, folder / "from-dump", r, 0.5, "--ignore-dump-if-db-exists", "--import-dump", str(ours.folder / "dumps" / f"{uid}.dump"))
            kills += n
            servers.append(s)
            s.settle()
            good &= one_of("the dump", found(s), states[dump[1]:])
        if snapshot is not None:
            files = list((ours.folder / "snapshots").iterdir())
            assert len(files) == 1, files
            s, n = start_killed(o.sic, folder / "from-snapshot", r, 0.2, "--ignore-snapshot-if-db-exists", "--import-snapshot", str(files[0]))
            kills += n
            servers.append(s)
            s.settle()
            good &= one_of("the snapshot", found(s), states[snapshot:])
        left = [str(p.relative_to(ours.folder)) for d in ("dumps", "snapshots", "data/files", "data/scratch") for p in (ours.folder / d).glob("*") if (ours.folder / d).exists()]
        extra = [p for p in left if not p.endswith((".dump", ".snapshot"))]
        if extra:
            good = False
            print("left over", extra[:10])
    finally:
        for s in servers:
            with contextlib.suppress(OSError, http.client.HTTPException):
                s.stop(signal.SIGKILL)
    return good, tasks, kills


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sic", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("--rounds", type=int, default=10)
    p.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    p.add_argument("--documents", type=int, default=4000)
    o = p.parse_args()
    tasks = kills = bad = 0
    for n in range(o.rounds):
        folder = Path(tempfile.mkdtemp())
        good, t, k = round(o, random.Random(f"{o.seed} {n}"), folder)
        tasks, kills = tasks + t, kills + k
        if good:
            shutil.rmtree(folder, ignore_errors=True)
        else:
            bad += 1
            print(f"round {n} of seed {o.seed} is wrong, see {folder}")
    print(f"seed {o.seed}: {o.rounds} rounds, {tasks} tasks, killed {kills} times, {bad} rounds wrong")
    sys.exit(bad > 0)


main()
