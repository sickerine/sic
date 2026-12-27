"""Compares federated searches with distinct values that are written in several ways, over two indexes: the hits, how many there are, the facets and what's refused.

    python3 conformance/filter/blends.py SIC MEILISEARCH [ROUNDS] [QUESTIONS] [SEED]
"""
import json
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "bench"))
import bench

VALUES = ["1", "1.0", "1e0", "0", "0.0", "-0.0", "1.5", "1.50", "-3", "-3.0", "9007199254740993", "9007199254740992", "18446744073709551616", "1e-6", "1e17", '"1"', '"1.5"', '"a"', '"A"', '" a"', '""', '" "', "true", '"true"', "null", "[]", "{}", "[1, 1.5]", "[1.0]", "[[1]]", '["a", null]', '[""]']


def document(r, i):
    fields = [f'"id": {i}', f'"t": "{" ".join(r.choices(["red", "green", "blue"], k=r.randint(1, 3)))}"']
    if r.random() < .9:
        fields.append(f'"v": {r.choice(VALUES)}')
    k = r.random()
    if k < .3:
        fields.append(f'"o": {{"v": {r.choice(VALUES)}}}')
    elif k < .5:
        fields.append(f'"o": [{{"v": {r.choice(VALUES)}}}, {{"v": {r.choice(VALUES)}}}]')
    elif k < .6:
        fields.append(f'"o.v": {r.choice(VALUES)}')
    return "{" + ", ".join(fields) + "}"


def question(r):
    queries = []
    for _ in range(r.randint(1, 3)):
        q = {"indexUid": r.choice("ab"), "q": r.choice(["", "red", "green", "blue red"])}
        if r.random() < .3:
            q["filter"] = r.choice(["v = 1", "v > 0", "o.v EXISTS"])
        if r.random() < .3:
            q["federationOptions"] = {"weight": r.choice([.5, .9])}
        if r.random() < .2:
            q["attributesToRetrieve"] = ["id"]
        queries.append(q)
    f = {"distinct": r.choice(["v", "o.v"]), "limit": r.choice([1, 5, 20, 60]), "offset": r.choice([0, 0, 2, 9])}
    if r.random() < .5:
        f["facetsByIndex"] = {u: r.choice([["v"], ["v", "o.v"], ["o"], ["o.*"], ["*v"], ["*"], None]) for u in "ab" if r.random() < .9}
        if r.random() < .5:
            f["mergeFacets"] = {}
    return {"federation": f, "queries": queries}


def ask(c, q):
    try:
        return c.ask("POST", "/multi-search", json.dumps(q))
    except SystemExit as refused:
        return {"refused": str(refused)}


def main():
    binaries = sys.argv[1:3]
    rounds, questions, seed = [int(x) for x in sys.argv[3:]] + [10, 200, 1][len(sys.argv) - 3:]
    checked = wrong = 0
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        batches = {u: "[" + ", ".join(document(r, i) for i in range(r.choice([5, 40]))) + "]" for u in "ab"}
        orders = {u: r.choice([{}, {}, {"*": "count"}, {"o.v": "count"}]) for u in "ab"}
        asked = [question(r) for _ in range(questions)]
        said = []
        for binary in binaries:
            with tempfile.TemporaryDirectory() as dir:
                p, c, _ = bench.start(os.path.abspath(binary), dir)
                try:
                    for u, batch in batches.items():
                        c.wait(c.ask("POST", "/indexes", json.dumps({"uid": u, "primaryKey": "id"}))["taskUid"])
                        c.wait(c.ask("PATCH", f"/indexes/{u}/settings", json.dumps({"filterableAttributes": ["v", "o"], "faceting": {"sortFacetValuesBy": orders[u]}}))["taskUid"])
                        c.wait(c.ask("POST", f"/indexes/{u}/documents", batch)["taskUid"])
                    said.append([ask(c, q) for q in asked])
                finally:
                    bench.stop(p)
        for q, a, b in zip(asked, *said):
            checked += 1
            a, b = [{k: v for k, v in x.items() if k not in ("processingTimeMs", "requestUid")} for x in (a, b)]
            for x in (a, b):
                # Which zero is the least of `0.0` and `-0.0` depends on the processor.
                x["facetStats"] = json.loads(json.dumps(x.get("facetStats")).replace("-0.0", "0.0"))
            differ = [k for k in {**a, **b} if json.dumps(a.get(k), sort_keys=True) != json.dumps(b.get(k), sort_keys=True)]
            if differ:
                wrong += 1
                if wrong <= 5:
                    print(json.dumps(q), *(f"\n  {k}: ours {json.dumps(a.get(k))[:900]}\n  theirs {json.dumps(b.get(k))[:900]}" for k in differ), flush=True)
    print(f"{checked} questions on {rounds} pairs of indexes, {wrong} differ")
    sys.exit(wrong > 0)


main()
