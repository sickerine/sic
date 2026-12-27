#!/usr/bin/env python3
"""Times servers next to each other with the ranking rules in different orders, on documents of one of bench.py's sets.

    orders.py SET DATA NAME=SERVER... [--searches N] [--seed N] [--order NAME]...

SERVERs take Meilisearch's command line. Each question is asked five times in turns, and its median counts. Besides the times it
says how many questions the servers answer differently, by the documents, their scores and the total.
"""
import argparse, glob, json, os, re, statistics, tempfile
from bench import SETS, clock, questions, start, stop

USUAL = ["words", "typo", "proximity", "attribute", "sort", "exactness"]


def orders(field):
    """What people do with the rules: one of their own at the end or elsewhere, and a usual one moved up."""
    return {
        "usual": USUAL,
        "own last": [*USUAL, field],
        "own first": [field, *USUAL],
        "own third": ["words", "typo", field, *USUAL[2:]],
        "exactness second": ["words", "exactness", "typo", "proximity", "attribute", "sort"],
        "exactness third": ["words", "typo", "exactness", "proximity", "attribute", "sort"],
        "attribute second": ["words", "attribute", "typo", "proximity", "sort", "exactness"],
        "proximity second": ["words", "proximity", "typo", "attribute", "sort", "exactness"],
        "typo late": ["proximity", "sort", "attribute", "typo", "words", field, "exactness"],
        "few": ["words", "typo", field],
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("set", choices=SETS), p.add_argument("data"), p.add_argument("servers", nargs="+", metavar="NAME=SERVER")
    p.add_argument("--searches", type=int, default=50), p.add_argument("--seed", type=int, default=1), p.add_argument("--order", action="append")
    a = p.parse_args()
    plan = SETS[a.set]
    files = sorted(glob.glob(os.path.join(a.data, plan["files"])), key=lambda f: int(re.sub(r"\D", "", os.path.basename(f)) or 0))
    if not files:
        raise SystemExit(f"no {plan['files']} in {a.data}")
    asked = questions(plan, files, a.searches, a.seed)
    own = plan["settings"]["filterableAttributes"][0] + ":desc"
    with tempfile.TemporaryDirectory() as folder:
        running = {}
        for server in a.servers:
            name, path = server.split("=", 1)
            os.makedirs(f"{folder}/{name}")
            process, client, _ = start(os.path.abspath(path), f"{folder}/{name}")
            running[name] = process, client
            client.wait(client.ask("POST", "/indexes", json.dumps({"uid": "docs", "primaryKey": "id"}))["taskUid"])
            client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(plan["settings"]))["taskUid"])
            for file in files:
                with open(file, "rb") as body:
                    last = client.ask("POST", "/indexes/docs/documents" + ("/delete-batch" if file.endswith(".delete.json") else ""), body,
                                      "application/json" if file.endswith(".json") else "application/x-ndjson")
            client.wait(last["taskUid"])
        print(f"{'milliseconds, p50 / p95 / max':32}", *(f"{name:>26}" for name in running), "  differ")
        for order, rules in orders(own).items():
            if a.order and order not in a.order:
                continue
            for _, client in running.values():
                client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps({"rankingRules": rules}))["taskUid"])
            for kind in ("word", "typing", "words", *["sort"] * ("sort" in rules)):
                took, differ = {name: [] for name in running}, 0
                for body in asked[kind]:
                    body, once, said = json.dumps({**body, "showRankingScore": True}), {name: [] for name in running}, set()
                    for _ in range(5):
                        for name, (_, client) in running.items():
                            began = clock()
                            client.ask("POST", "/indexes/docs/search", body)
                            once[name].append((clock() - began) * 1000)
                    for name, (_, client) in running.items():
                        found = client.ask("POST", "/indexes/docs/search", body)
                        said.add(json.dumps([[[h["id"], round(h["_rankingScore"], 6)] for h in found["hits"]], found["estimatedTotalHits"]]))
                        took[name].append(statistics.median(once[name]))
                    differ += len(said) > 1
                line = []
                for t in map(sorted, took.values()):
                    line.append(f"{t[len(t) // 2]:.2f} / {t[len(t) * 95 // 100]:.2f} / {t[-1]:.2f}")
                print(f"{order + ', ' + kind:32}", *(f"{x:>26}" for x in line), f"  {differ}", flush=True)
        for process, _ in running.values():
            stop(process)


if __name__ == "__main__":
    main()
