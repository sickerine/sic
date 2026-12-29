#!/usr/bin/env python3
"""Measures one engine on one data set, a step at a time, so that others can use the machine in between.

    run.py ENGINE SET STEP [--files N] [--limit SECONDS] [--flat DIR] [--raw DIR] [--work DIR]

ENGINE is one of those in engines.py, SET one of those in questions.py. The steps, in order: `load` (exits with 75 when its
time is up: call it again until it's done), `warm`, `cold`, `clean`. Results are added to WORK/results/ENGINE-SET-N.json.
DIR for --flat is what flat.py wrote, and for --raw the original files. Linux, as root, for the control groups of machine.py.
"""
import argparse, glob, json, os, re, shutil, signal, statistics, sys
from engines import ENGINES
from questions import KINDS, SETS, questions
import machine

HOME = os.path.expanduser("~/.cache/sic/work/engines")


def converted(engine, file):
    """The file as the engine takes it, made before the clock starts."""
    if not hasattr(engine, "convert"):
        return file
    out = f"{engine.folder}/next"
    with open(file, "rb") as f, open(out, "w") as o:
        o.writelines(json.dumps(engine.convert(json.loads(line))) + "\n" for line in f)
    return out


def load(engine, files, result, save, limit):
    state = result.setdefault("load", {"files": 0, "seconds": 0, "cpu": 0, "peak": 0, "resident": 0})
    if state.get("done"):
        return
    if hasattr(engine, "bulk"):
        state.update(engine.bulk(files), files=len(files))
        engine.start()
        finish(engine, state)
        engine.stop()
        return save()
    start = machine.now()
    engine.start()
    if not state["files"]:
        engine.setup()
    while state["files"] < len(files) and machine.now() - start < limit:
        file = converted(engine, files[state["files"]])
        began = machine.now()
        engine.load(file)
        state["seconds"] += machine.now() - began
        state["files"] += 1
        print(state["files"], round(state["seconds"], 1), flush=True)
    done = state["files"] == len(files) and machine.now() - start < limit
    if done:
        began = machine.now()
        engine.refresh()
        state["searchable"] = state["seconds"] + machine.now() - began
        state["settled"] = state["seconds"] + (engine.settle() or machine.now()) - began
        finish(engine, state)
    used = engine.stop()
    state["cpu"] += used["cpu"]
    state["peak"], state["resident"] = max(state["peak"], used["peak"]), max(state["resident"], used["resident"])
    save()
    if not done:
        sys.exit(75)


def finish(engine, state):
    engine.rest()
    sizes = engine.sizes() if hasattr(engine, "sizes") else machine.sizes(engine.files())
    state["files_on_disk"] = {}
    for f, s in sizes.items():
        kind = f if hasattr(engine, "sizes") else os.path.splitext(f)[1] or os.path.basename(f)
        state["files_on_disk"][kind] = state["files_on_disk"].get(kind, 0) + s
    state["disk"] = sizes["."] if "." in sizes else sum(sizes.values())
    state["documents_disk"] = engine.documents_bytes(sizes)
    state["done"] = True


def timed(engine, q, count=False):
    began = machine.now()
    hits, found, took = engine.ask(q, count)
    return took if took is not None else (machine.now() - began) * 1000, hits, found


def summary(times):
    times = sorted(times)
    return {"p50": times[len(times) // 2], "p95": times[len(times) * 95 // 100], "mean": statistics.fmean(times), "max": times[-1]}


def warm(engine, asked, result, save):
    engine.start()
    floor = []
    for _ in range(300):
        began = machine.now()
        engine.floor()
        floor.append((machine.now() - began) * 1000)
    out = result["warm"] = {"start_seconds": engine.took, "floor": statistics.median(floor)}
    result["counts"], result["hits"] = {}, {}
    for kind in KINDS:
        if kind not in engine.able or kind not in asked:
            continue
        # What runs on Java or keeps things in memory needs a while to get fast.
        until = machine.now() + 3
        while machine.now() < until:
            for q in asked[kind]:
                engine.ask(q)
        found = [timed(engine, q, True) for q in asked[kind]]
        result["counts"][kind], result["hits"][kind] = [f[2] for f in found], [len(f[1]) for f in found]
        began, rounds = machine.now(), []
        while len(rounds) < 9 and (len(rounds) < 5 or machine.now() - began < 2):
            rounds.append([timed(engine, q)[0] for q in asked[kind]])
        out[kind] = summary([statistics.median(times) for times in zip(*rounds)])
        print(f"{kind:12} {out[kind]['p50']:9.3f} {out[kind]['p95']:9.3f}", flush=True)
    result["search"] = engine.stop()
    save()


def cold(engine, asked, result, save):
    """Files out of memory, but the engine warmed up with other questions: what runs on Java is slow at first, whatever is in memory."""
    out = result["cold"] = {}
    engine.start()
    out["start_seconds"] = engine.took
    engine.evict()
    out["first"] = timed(engine, next(iter(asked.values()))[-1])[0]
    kinds = [kind for kind in KINDS if kind in engine.able and kind in asked]
    for kind in kinds:
        others = [q for q in asked[kind] if q not in asked[kind][-15:]]
        until = machine.now() + 3
        while others and machine.now() < until:
            for q in others:
                engine.ask(q)
    for kind in kinds:
        times, reads, kept, left = [], [], [], 0
        for q in asked[kind][-15:]:
            left = max(left, engine.evict())
            before = engine.read()
            times.append(timed(engine, q)[0])
            reads.append([b - a for a, b in zip(before, engine.read())])
            kept.append(machine.cached_by_kind(engine.data))
        by = {k: statistics.median(c.get(k, 0) for c in kept) for k in set().union(*kept)}
        out[kind] = {**summary(times), "read": statistics.median(r[0] for r in reads), "reads": statistics.median(r[1] for r in reads), "left": left,
                     "by file": {k: v for k, v in sorted(by.items(), key=lambda x: -x[1]) if v}}
        print(f"{kind:12} {out[kind]['p50']:9.2f} {out[kind]['max']:9.2f} ms {out[kind]['read'] / 1024:10.0f} KB in {out[kind]['reads']:4.0f} {left / 1024:8.0f} KB stayed", flush=True)
    engine.stop()
    save()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=ENGINES), p.add_argument("set", choices=SETS), p.add_argument("step", choices=["load", "warm", "cold", "clean"])
    p.add_argument("--limit", type=float, default=1e9, help="seconds after which load stops for now")
    p.add_argument("--files", type=int), p.add_argument("--work", default=HOME)
    p.add_argument("--flat", default=HOME + "/flat"), p.add_argument("--raw", default=HOME + "/in")
    a = p.parse_args()
    kind = ENGINES[a.engine]
    if getattr(kind, "raw", False):
        files = sorted(glob.glob(f"{a.raw}/{a.set}*/*.ndjson") + glob.glob(f"{a.raw}/{a.set}.json"), key=lambda f: int(re.sub(r"\D", "", os.path.basename(f)) or 0))
    else:
        files = sorted(glob.glob(f"{a.flat}/{a.set}/*.ndjson"))
    files = files[:a.files]
    name = f"{a.engine}-{a.set}-{len(files)}"
    folder, path = f"{a.work}/run/{name}", f"{a.work}/results/{name}.json"
    if a.step == "clean":
        return shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder, exist_ok=True), os.makedirs(a.work + "/results", exist_ok=True)
    result = json.load(open(path)) if os.path.exists(path) else {"engine": a.engine, "set": a.set, "input": sum(map(os.path.getsize, files))}
    engine = kind(a.set, folder)

    def save():
        if engine.version != result.setdefault("version", engine.version):
            sys.exit(f"{path} is of {result['version']}, this is {engine.version}")
        json.dump(result, open(path, "w"), indent=1)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
    try:
        if a.step == "load":
            load(engine, files, result, save, a.limit)
        else:
            {"warm": warm, "cold": cold}[a.step](engine, questions(a.set, f"{a.flat}/{a.set}/00.ndjson", 100), result, save)
    finally:
        engine.stop()


main()
