"""Measure one-core HTTP latency and concurrent throughput on a loaded bench index."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
from statistics import median
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bench"))
from bench import Client, SETS, questions, start, stop

KINDS = ("word", "typing", "words", "misspelled", "title", "phrase")


def search(client, body):
    return client.ask("POST", "/indexes/docs/search", body)


def latency(client, bodies, rounds):
    costs = []
    answers = []
    for body in bodies:
        answers.append(search(client, body))
        times = []
        for _ in range(rounds):
            start_ns = time.perf_counter_ns()
            result = search(client, body)
            times.append(time.perf_counter_ns() - start_ns)
            if result["hits"] != answers[-1]["hits"]:
                raise ValueError(f"Unstable hits for {body}")
        costs.append(median(times) / 1e6)
    return costs, answers


def throughput(client, bodies, expected, count, rounds):
    barrier = threading.Barrier(count + 1, timeout=120)
    clients = [Client(client.port) for _ in range(count)]

    def worker(i):
        try:
            barrier.wait()
            for j in range(len(bodies)):
                at = (i + j) % len(bodies)
                answer = search(clients[i], bodies[at])
                if answer["hits"] != expected[at]["hits"] or answer["estimatedTotalHits"] != expected[at]["estimatedTotalHits"]:
                    raise ValueError(f"Concurrent reply changed for {bodies[at]}")
        except BaseException:
            barrier.abort()
            raise

    with ThreadPoolExecutor(max_workers=count) as pool:
        rates = []
        for r in range(rounds + 1):
            jobs = [pool.submit(worker, i) for i in range(count)]
            began = time.perf_counter()
            barrier.wait()
            for job in jobs:
                job.result()
            if r:
                rates.append(count * len(bodies) / (time.perf_counter() - began))
    return median(rates)


def run(args):
    plan = SETS[args.dataset]
    files = sorted(args.data.glob(plan["files"]), key=lambda f: int(re.sub(r"\D", "", f.name) or 0))
    sample = questions(plan, list(map(str, files[:args.files])), args.count, args.seed)
    kinds = args.kinds.split(",")
    bodies = [json.dumps(q) for kind in kinds for q in sample[kind]]
    if not (args.folder / "data").is_dir():
        raise ValueError("Load the index first with bench.py --keep")
    for binary in args.binaries:
        cores = os.sched_getaffinity(0)
        try:
            os.sched_setaffinity(0, {min(cores)})
            process, client, _ = start(str(binary.resolve()), str(args.folder.resolve()))
        finally:
            os.sched_setaffinity(0, cores)
        try:
            times, expected = latency(client, bodies, args.rounds)
            print(binary.name, "one core, median, p95 and worst in ms", flush=True)
            for i, kind in enumerate(kinds):
                group = times[i * args.count:(i + 1) * args.count]
                p95 = sorted(group)[len(group) * 95 // 100]
                worst = sample[kind][group.index(max(group))]["q"]
                print(f"{kind} {median(group):.3f} {p95:.3f} {max(group):.3f} {worst!r}", flush=True)
        finally:
            stop(process)
        if args.clients == 0:
            continue
        process, client, _ = start(str(binary.resolve()), str(args.folder.resolve()))
        try:
            rate = throughput(client, bodies, expected, args.clients, args.rounds)
            print(f"{binary.name} {len(cores)} logical CPUs {args.clients} clients {rate:.1f} queries/s", flush=True)
        finally:
            stop(process)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=SETS)
    parser.add_argument("data", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("binaries", type=Path, nargs="+")
    parser.add_argument("--files", type=int, help="same file count as bench.py --files")
    parser.add_argument("--kinds", default=",".join(KINDS))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--clients", type=int, default=16)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--rounds", type=int, default=5)
    run(parser.parse_args())
