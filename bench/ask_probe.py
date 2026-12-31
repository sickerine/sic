#!/usr/bin/env python3
"""One server, the same segments, frequency bands off and on. Use the disposable probe build only.
Usage: python3 bench/ask_probe.py SERVER STORE OUT.json [--smoke]
The first pass builds the bytes, the second checks the counts, and neither is timed.
"""
from statistics import mean, median
import argparse, ctypes, hashlib, json, os, signal, struct, subprocess, sys, tempfile, time
from contextlib import ExitStack
from pathlib import Path
from bench import processes, start, stop

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance/versions"))
from common import copy

CORE = {"instructions": (0, 1), "cycles": (0, 0), "branch misses": (0, 5)}
ASK = "/indexes/docs/ask"


def threads(process):
    return sorted(int(t) for pid in processes(process) for t in os.listdir(f"/proc/{pid}/task"))


def counters(stack, tids, events):
    """A user-mode counter group per server thread. Reject multiplexed counts."""
    libc = ctypes.CDLL(None, use_errno=True)
    groups = []
    for tid in tids:
        leader = -1
        for typ, code in events.values():
            # PERF_FORMAT_GROUP | TOTAL_TIME_ENABLED | TOTAL_TIME_RUNNING, exclude kernel and hypervisor.
            attr = struct.pack("IIQQQQQ", typ, 112, code, 0, 0, 11, 96) + bytes(64)
            fd = libc.syscall(298, ctypes.create_string_buffer(attr), tid, -1, leader, 0)
            if fd < 0:
                raise OSError(ctypes.get_errno(), f"perf_event_open tid {tid}, event {typ}/{code:#x}")
            stack.callback(os.close, fd)
            if leader < 0:
                leader = fd
                groups.append(fd)
    layout = struct.Struct("Q" * (3 + len(events)))

    def read():
        totals = [0] * len(events)
        for fd in groups:
            n, enabled, running, *values = layout.unpack(os.read(fd, layout.size))
            if n != len(events) or enabled != running:
                raise RuntimeError(f"counter group incomplete or multiplexed: {n} events, {running}/{enabled}")
            for i, x in enumerate(values):
                totals[i] += x
        return totals
    return read


def faults(process):
    return sum(int(Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[9]) for p in processes(process))


def digest(data):
    body = json.loads(data)
    if "hits" not in body or "estimatedTotalHits" not in body:
        sys.exit(f"Bad reply: {str(body)[:200]}")
    for key in ("processingTimeMs", "requestUid"):
        body.pop(key, None)
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def prepare(stack, server, store, core, smoke, directory):
    folder = stack.enter_context(tempfile.TemporaryDirectory(dir=directory))
    copy(store, folder + "/data")
    os.sched_setaffinity(0, {core})
    process, client, _ = start(str(server.resolve()), folder, "--experimental-ask", "--log-level", "ERROR")
    stack.callback(stop, process)
    settings = dict(searchCutoffMs=60000, pagination=None)
    client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(settings))["taskUid"])
    current = client.ask("GET", "/indexes/docs/settings")
    stats = client.ask("GET", "/indexes/docs/stats")
    if stats["isIndexing"] or current["pagination"]["maxTotalHits"] != 1000 or current["searchCutoffMs"] != 60000:
        sys.exit("Store busy or settings did not take")
    if not smoke and stats["numberOfDocuments"] != 10300310:
        sys.exit("Expected the 10,300,310-paper race store")
    info = dict(version=subprocess.check_output([str(server.resolve()), "--version"], text=True),
                papers=stats["numberOfDocuments"], fields=current["searchableAttributes"])
    return process, client, info, Path(folder) / "band-counts"


def groups(questions):
    eight = [i for i, q in enumerate(questions) if "australia" in q.lower()]
    if len(eight) != 8 or len(questions) != 200:
        sys.exit("Need the eight Australia questions and the other 192")
    return dict(all=range(200), australia=eight, other=[i for i in range(200) if i not in eight])


def summarize(data):
    results = {}
    for kind in ("full", "bare"):
        data_for = [r for r in data["rounds"] if r["kind"] == kind and r["attempt"] == data["attempt"]]
        results[kind] = {}
        for label, idx in groups(data["questions"]).items():
            row = {}
            for key in CORE:
                costs = []
                for side in ("off", "on"):
                    runs = [r["counts"][key] for r in data_for if r["side"] == side]
                    costs.append(mean(median(run[i] for run in runs) for i in idx))
                row[key] = dict(off=costs[0], on=costs[1], pct=100 * (costs[1] / costs[0] - 1))
            results[kind][label] = row
            print(kind, label, {key: (round(d["off"]), round(d["on"]), round(d["pct"], 3)) for key, d in row.items()})
    blocks = {}
    for label, idx in groups(data["questions"]).items():
        row = {side: {key: sum(data["proof"][side][i][key] for i in idx) for key in data["proof"][side][0]}
               for side in ("off", "on")}
        row["reads_saved"] = row["off"]["loaded"] - row["on"]["loaded"]
        blocks[label] = row
        print("blocks", label, row)
    data["results"], data["blocks"] = results, blocks
    full = results["full"]
    valid = not data["smoke"] and data["drift"] <= 0.05 and not any(
        r["faults"] for r in data["rounds"] if r["attempt"] == data["attempt"])
    data["decision"] = ("pass" if full["all"]["cycles"]["pct"] <= -5 and
                        full["other"]["cycles"]["pct"] <= 0.5 else "fail") if valid else "unmeasured"
    print("Decision", data["decision"], "max drift", data["drift"], flush=True)


def save(out, data):
    temp = out.with_suffix(".partial")
    temp.write_text(json.dumps(data))
    temp.replace(out)


def measure(args, store, stack):
    cpus = sorted(os.sched_getaffinity(0))
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    if os.uname().machine != "x86_64" or not args.smoke and "EPYC" not in cpu:
        sys.exit("Expected x86-64 EPYC")
    questions = json.loads(Path(__file__).with_name("ask_questions.json").read_text())
    groups(questions)
    directory = args.out.resolve().parent if args.smoke else store.parent
    proc, client, info, path = prepare(stack, args.server, store, cpus[0], args.smoke, directory)
    os.sched_setaffinity(0, {cpus[-1]})
    data = dict(processor=cpu, server_cpu=cpus[0], client_cpu=cpus[-1], program=info,
                questions=questions, rounds=[], proof={}, reference={}, smoke=args.smoke)
    shapes = dict(full={}, bare=dict(attributesToRetrieve=[]), scores=dict(showRankingScore=True))

    def bodies(kind, mode):
        return [json.dumps(dict(q=q, wordForms=False, limit=10, bandProbe=mode, **shapes[kind])) for q in questions]

    # The same query set builds the bands for all three shapes before any PMU counter opens.
    time.sleep(5)
    keys = ("loaded", "windows", "skipped", "rows", "losers", "made", "missing")
    for side, mode in (("on", 4), ("off", 3)):
        data["proof"][side] = []
        answers = []
        for i, body in enumerate(bodies("scores", mode)):
            path.unlink(missing_ok=True)
            reply = client.send("POST", ASK, body)
            answers.append(digest(reply))
            if any("_rankingScore" not in h for h in json.loads(reply)["hits"]):
                sys.exit("Missing scores")
            counts = dict(zip(keys, map(int, path.read_text().split()), strict=True))
            if counts["missing"] or counts["losers"] > counts["rows"] or counts["skipped"] > counts["windows"]:
                sys.exit(f"Invalid proof counters at {i}: {counts}")
            data["proof"][side].append(counts)
        if answers != data["reference"].setdefault("scores", answers):
            sys.exit("Scored replies differ")
        print(side, "warm pass", {k: sum(x[k] for x in data["proof"][side]) for k in keys}, flush=True)
    if not sum(x["made"] for x in data["proof"]["on"]) or not sum(x["loaded"] for x in data["proof"]["off"]):
        sys.exit("No band construction or posting reads")
    requests = {}
    for kind in ("full", "bare"):
        for side, mode in (("off", 1), ("on", 2)):
            requests[kind, side] = bodies(kind, mode)
            answers = [digest(client.send("POST", ASK, b)) for b in requests[kind, side]]
            if answers != data["reference"].setdefault(kind, answers):
                sys.exit(f"{kind} replies differ")
    print("Equal scored, whole and bare replies", info, flush=True)
    save(args.out, data)
    # Wait for warm-up background work to settle before opening counters.
    quiet = 0
    for _ in range(60):
        def ticks():
            fields = Path(f"/proc/{proc.pid}/stat").read_text().rsplit(")", 1)[1].split()
            return int(fields[11]) + int(fields[12])
        start_ticks = ticks()
        time.sleep(1)
        quiet = quiet + 1 if ticks() - start_ticks <= 2 else 0
        if quiet >= 3:
            break
    else:
        sys.exit("Server did not settle")
    tids = threads(proc)
    read = counters(stack, tids, CORE)
    for attempt in range(1 if args.smoke else 2):
        data["attempt"] = attempt
        totals = {k: [] for k in requests}
        for turn in range(1 if args.smoke else 8):
            for i in range(2):
                kind = ("full", "bare")[(turn + i) % 2]
                for j in range(2):
                    side = ("off", "on")[(turn + j) % 2]
                    values = {key: [] for key in CORE}
                    pages = faults(proc)
                    for q, body in enumerate(requests[kind, side]):
                        before = read()
                        reply = client.send("POST", ASK, body)
                        after = read()
                        for key, a, b in zip(CORE, before, after):
                            values[key].append(b - a)
                        if digest(reply) != data["reference"][kind][q]:
                            sys.exit(f"Reply changed at {turn}/{kind}/{side}/{q}")
                    if threads(proc) != tids or not all(sum(col) > 0 for col in values.values()):
                        sys.exit("Thread set changed or counter inactive")
                    major = faults(proc) - pages
                    totals[kind, side].append(sum(values["cycles"]))
                    data["rounds"].append(dict(attempt=attempt, turn=turn, kind=kind, side=side, faults=major, counts=values))
                    save(args.out, data)
                    print(attempt, turn, kind, side, "faults", major, {k: sum(v) for k, v in values.items()}, flush=True)
        data["drift"] = max(abs(v[-1] / v[0] - 1) for v in totals.values())
        if data["drift"] <= 0.05 and not any(r["faults"] for r in data["rounds"] if r["attempt"] == attempt):
            break
        print("Drift or major faults", data["drift"], flush=True)
    summarize(data)
    save(args.out, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("server", "store", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    store = args.store.resolve()
    if (store / "data").is_dir() and not (store / "VERSION").exists():
        store /= "data"
    if not (store / "indexes").is_dir():
        sys.exit("Supply the server database directory")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("Stopped"))
    signal.signal(signal.SIGALRM, lambda *_: sys.exit("Exceeded 18 minutes"))
    with ExitStack() as stack:
        signal.alarm(1080)
        try:
            measure(args, store, stack)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
