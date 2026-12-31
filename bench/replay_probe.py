#!/usr/bin/env python3
"""Replay successful prefix batches separately from ranking on a linked copy of a store.

One client, one core. Limits 20..47 are diagnostic commands. Keep the first ten
rows on disk before continuing. Only 10, 20, 21 and 22 return pages. 22 is a
deliberately incomplete first-field-only comparison. 28 compares the sorted
(document, field, position) multisets from replay and one joined list walk.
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
    names = {10: "normal", 20: "capture", 21: "force_lists", 22: "first_page", 23: "records",
             24: "selected", 25: "parsed", 26: "first_records", 27: "joined", 28: "compare", 29: "empty"}
    counts = ["pending", "claims", "selected_rows", "rejected", "batches", "visits", "failed",
              "attempted_in_failed", "bytes", "distinct", "prefixes", "words_est", "list_bytes_est",
              "all_visits", "all_bytes", "restricted_visits", "all_batches", "all_distinct"]
    fds = {}

    def ask(q, mode, details=False):
        body = dict(q=q, limit=mode, attributesToRetrieve=["id"] if details else ["title"])
        if details:
            body.update(showRankingScore=True, showRankingScoreDetails=True)
        before = read(fds)
        reply = client.ask("POST", "/indexes/docs/search", json.dumps(body))
        after = read(fds)
        diff = {key: [a - b for a, b in zip(after[key], before[key])] for key in fds}
        return reply, diff

    def page(r):
        return r["hits"], r["estimatedTotalHits"]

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
            ref = page(ask(q, 10, True)[0])
            row = dict(q=q, total=ref[1], matches={}, values={}, samples={}, faults=[])
            row["matches"]["capture"] = page(ask(q, 20, True)[0]) == ref
            # Capture again without optional ranking details to follow the race request.
            ask(q, 20)
            row.update({name: ask(q, mode)[0]["estimatedTotalHits"] for mode, name in enumerate(counts, 30)})
            if number == 1 and q == "egg laying in" and not row["visits"]:
                sys.exit("The diagnostic did not capture any successful replay batches")
            modes = [10]
            if row["visits"]:
                for mode in (21, 22):
                    row["matches"][names[mode]] = page(ask(q, mode, True)[0]) == ref
                modes += [21, 22, 23, 24, 25, 26, 27, 29]
                checked = ask(q, 28)[0]["estimatedTotalHits"]
                row["checked"] = checked
            for turn in range(args.repeats):
                before = faults()
                for mode in (reversed(modes) if turn % 2 else modes):
                    reply, samples = ask(q, mode)
                    key = names[mode]
                    row["samples"].setdefault(key, []).append(samples)
                    row["values"][key] = reply["estimatedTotalHits"]
                row["faults"].append(faults() - before)
            if row["visits"]:
                row["matches"]["joined"] = checked == row["values"]["joined"] and checked < 1 << 40
            result["rows"].append(row)
            if number % 10 == 0 or number == len(questions):
                tmp = args.out.with_name(args.out.name + ".new")
                tmp.write_text(json.dumps(result, ensure_ascii=False))
                tmp.replace(args.out)
                print(number, "of", len(questions), flush=True)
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
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--first", type=int)
    args = p.parse_args()
    store = args.store.resolve()
    if (store / "data").is_dir() and not (store / "VERSION").exists():
        store /= "data"
    if not store.is_dir() or store == store.parent:
        sys.exit("Supply the server database directory")
    questions = json.loads(args.questions.read_text())[:args.first]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    signal.signal(signal.SIGALRM, lambda *_: sys.exit("Stopped before the 18-minute limit"))
    signal.alarm(990)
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
