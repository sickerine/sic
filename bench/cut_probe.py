#!/usr/bin/env python3
"""Compare ten-hit pages before and after letting the earlier bound continue.
20 baseline, 21 continue, 22 also test the title, 23 record the positions.
Use only with this diagnostic server, on one linked copy of the public data.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import signal
import struct
import sys
import tempfile
import time

from bench import processes, start, stop

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance/versions"))
from common import copy


def raw(pair):
    event, mask = (int(x, 16) for x in pair.split(":"))
    if not 0 <= event < 4096 or not 0 <= mask < 256:
        raise ValueError(pair)
    return (event & 255) | mask << 8 | (event >> 8) << 32


def counters(process, l3, memory):
    # Attach to existing server threads after warmup, inheriting any they start.
    # Counting Python as well can multiplex the hardware events on a single core.
    threads = sorted(int(t.name) for pid in processes(process) for t in Path(f"/proc/{pid}/task").iterdir())
    call = {"x86_64": 298, "aarch64": 241}[os.uname().machine]
    libc = ctypes.CDLL(None, use_errno=True)
    opened = {}
    missing = {}
    events = dict(instructions=(0, 1), cycles=(0, 0), branch_misses=(0, 5), l3=(4, raw(l3)), memory=(4, raw(memory)))
    for name, (kind, event) in events.items():
        fds = []
        attr = struct.pack("IIQQQQQ", kind, 112, event, 0, 0, 3, 2 | 32 | 64) + bytes(64)
        for tid in threads:
            fd = libc.syscall(call, ctypes.create_string_buffer(attr), tid, -1, -1, 0)
            if fd < 0:
                missing[name] = os.strerror(ctypes.get_errno())
                for old in fds:
                    os.close(old)
                break
            fds.append(fd)
        else:
            opened[name] = fds
    print("counter threads", len(threads), "unavailable", missing, flush=True)
    return opened, missing


def read(fds):
    return {key: [sum(xs) for xs in zip(*(struct.unpack("QQQ", os.read(fd, 24)) for fd in group))]
            for key, group in fds.items()}


def probe(args, process, client, questions):
    settings = dict(searchCutoffMs=60000, rankingRules=None, pagination=None, prefixSearch=None, typoTolerance=None)
    client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(settings))["taskUid"])
    current = client.ask("GET", "/indexes/docs/settings")
    stats = client.ask("GET", "/indexes/docs/stats")
    if stats["isIndexing"] or current["pagination"]["maxTotalHits"] != 1000 or current["searchCutoffMs"] != 60000:
        sys.exit("Busy index or incorrect settings")
    if current["prefixSearch"] == "disabled" or not current["typoTolerance"]["enabled"]:
        sys.exit("Need default prefix and typo settings")
    fds = {}

    def ask(q, mode, detail=False):
        body = dict(q=q, limit=mode, attributesToRetrieve=["id"] if detail else ["title"])
        if detail:
            body.update(showRankingScore=True, showRankingScoreDetails=True, showPerformanceDetails=True)
        before = read(fds)
        start = time.monotonic_ns()
        reply = client.ask("POST", "/indexes/docs/search", json.dumps(body))
        elapsed = time.monotonic_ns() - start
        after = read(fds)
        diff = {key: [a - b for a, b in zip(after[key], before[key])] for key in fds}
        tally = {}
        for step in reply.get("performanceDetails", {}):
            parts = step.split()
            if len(parts) == 5 and parts[2] == "probe":
                tally[int(parts[3])] = int(parts[4])
        return (reply["hits"], reply["estimatedTotalHits"]), diff, elapsed, tally

    def faults():
        return sum(int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[9]) for pid in processes(process))

    ask("health", 10)
    ask(questions[0], 20)
    time.sleep(3)
    fds, missing = counters(process, args.l3, args.memory)
    result = dict(documents=stats["numberOfDocuments"], settings={k: current[k] for k in [*settings, "searchableAttributes"]},
                  l3=args.l3, memory=args.memory, unavailable=missing, cpu=next((line.split(":", 1)[1].strip()
                  for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")), None),
                  units=["count", "enabled_ns", "running_ns"], rows=[])
    try:
        for number, q in enumerate(questions, 1):
            ref = ask(q, 10, True)[0]
            row = dict(q=q, total=ref[1], matches={}, samples={}, faults=[], details={}, elapsed=[])
            for mode in (20, 21, 22, 23):
                page, _, _, vals = ask(q, mode, True)
                row["matches"][mode] = page == ref
                if vals.get(0) != mode:
                    sys.exit(f"missing probe steps for mode {mode}")
                row["details"][mode] = {k:v for k,v in vals.items() if k<64}
                if mode == 23:
                    # Every position belongs to the preceding row. Keep numbers only, no document text.
                    row["positions"] = [vals[i] for i in range(64,max(vals)+1)]
            modes = [20,21,22] if row["details"][20].get(8) else [20]
            for turn in range(args.repeats):
                before = faults()
                for mode in (reversed(modes) if turn % 2 else modes):
                    page, samples, elapsed, _ = ask(q, mode)
                    row["samples"].setdefault(mode, []).append([elapsed,samples])
                page, _, elapsed, tally = ask(q, 20, True)
                row["elapsed"].append([elapsed,tally])
                row["faults"].append(faults() - before)
            result["rows"].append(row)
            tmp = args.out.with_name(args.out.name + ".new")
            tmp.write_text(json.dumps(result, ensure_ascii=False))
            tmp.replace(args.out)
            print(number, q, row["matches"], len(row["positions"]), flush=True)
    finally:
        for group in fds.values():
            for fd in group:
                os.close(fd)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("server", "store", "questions", "out"):
        p.add_argument(name, type=Path)
    # AMD Family 19h LS demand data fills. Same CCX includes other L2s.
    # Local and remote DRAM include I/O. Event and mask are hexadecimal.
    p.add_argument("--l3", default="43:02")
    p.add_argument("--memory", default="43:48")
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--first", type=int)
    args = p.parse_args()
    store = args.store.resolve()
    if (store / "data").is_dir() and not (store / "VERSION").exists():
        store /= "data"
    if not store.is_dir() or store == store.parent:
        sys.exit("Supply the server database directory")
    questions = json.loads(args.questions.read_text())[:args.first]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    signal.signal(signal.SIGALRM, lambda *_: sys.exit("Stopped before the 10-minute limit"))
    signal.alarm(510)
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with tempfile.TemporaryDirectory(dir=store.parent) as folder:
        copy(store, folder + "/data")
        process, client, _ = start(str(args.server.resolve()), folder, "--log-level", "ERROR")
        try:
            probe(args, process, client, questions)
        finally:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            stop(process)
            signal.alarm(0)


if __name__ == "__main__":
    main()
