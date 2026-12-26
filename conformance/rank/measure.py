"""Release scorer with the plain test index versus a local HTTP search."""
import argparse
import json
import statistics
import subprocess
import time
import tempfile
from pathlib import Path

from oracle import Oracle

QUERIES = ["red ", "red sun ", "sun ", "s", "yellow ", ""]


def title(i):
    slot = i % 1000
    if slot == 0:
        return "red sun"
    if slot < 10:
        return "red green"
    if slot < 100:
        return "yellow sun"
    if slot < 320:
        return "yellow silver"
    return "blue sky"


def measure(binary, job):
    with tempfile.TemporaryDirectory(dir=Path(binary).resolve().parent) as directory:
        output = subprocess.check_output([binary, directory], input=json.dumps(job), text=True)
    rows = [json.loads(line) for line in output.splitlines()]
    assert len(rows) == len(QUERIES)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("binaries", nargs="+")
    parser.add_argument("--documents", type=int, default=300000)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    records = [dict(title=title(i), body="") for i in range(args.documents)]
    queries = [dict(q=q) for q in QUERIES]
    with Oracle(args.port) as server:
        for start in range(0, len(records), 50000):
            server.write("POST", "/documents", [dict(r, id=i) for i, r in
                         enumerate(records[start:start + 50000], start)])
        settings = dict(fields=[0, 1], rules=server.call("GET", server.index + "/settings")["rankingRules"])
        job = dict(settings=settings, queries=queries, documents=[json.dumps(dict(id=i, **d)) for i, d in enumerate(records)])
        expected = []
        samples = {}
        for q in QUERIES:
            elapsed = []
            for i in range(args.rounds + 1):
                start = time.perf_counter_ns()
                result = server.search(q, attributesToRetrieve=["id"])
                elapsed.append(time.perf_counter_ns() - start)
            samples[q] = [statistics.median(elapsed[1:]) / 1e6]
            expected.append(dict(hits=result["hits"], total=result["estimatedTotalHits"]))
        for binary in args.binaries:
            for q, answer, oracle in zip(QUERIES, measure(binary, job), expected):
                if answer != oracle:
                    raise ValueError((q, answer["total"], oracle["total"], answer["hits"][:1], oracle["hits"][:1]))
            for q, row, oracle in zip(QUERIES, measure(binary, dict(job, rounds=args.rounds)), expected):
                assert row["count"] == (len(oracle["hits"]) + oracle["total"]) * (args.rounds + 1)
                samples[q].append(statistics.median(row["times"]) / 1e6)
        print("Warm median ms, HTTP including JSON, then Blood ranking without JSON")
        for q in QUERIES:
            print(repr(q), *samples[q])


if __name__ == "__main__":
    main()
