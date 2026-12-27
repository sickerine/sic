"""Compares how often each value of a field is found, with the values' order and names, and the least and greatest numbers.

    python3 conformance/filter/facets.py FILTER_TOOL MEILISEARCH [ROUNDS] [DOCUMENTS] [QUESTIONS] [SEED]
"""
import json
import random
import sys
import tempfile

import both
import documents
from reference import Reference

PATTERNS = documents.FIELDS + ["*", "*", "*", "o*", "*.x", "*a*", "deep.l*", "_geo", "_geo.lat", "_geo*", "unknown", "o.zzz", "_vectors", "*zz"]


def main():
    tool, binary = sys.argv[1:3]
    rounds, count, questions, seed = [int(x) for x in sys.argv[3:]] + [4, 5000, 100, 1][len(sys.argv) - 3:]
    checked = refused = wrong = 0
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        settings = {"filterableAttributes": documents.RULES[n % len(documents.RULES)]}
        with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
            b = both.Both(tool, m, dir, settings, both.batches(r, count), at_once=True)
            for _ in range(8):
                orders = {r.choice(documents.FIELDS): r.choice(["alpha", "count", "sampledCount"]) for _ in range(4)}
                if r.random() < .7:
                    orders["*"] = r.choice(["alpha", "count", "count"])
                settings["faceting"] = {"maxValuesPerFacet": r.choice([0, 1, 2, 5, 20, 100, 100, 1000]), "sortFacetValuesBy": orders}
                b.change(settings)
                asked = [{"filter": f, "facets": r.sample(PATTERNS, r.choice([1, 1, 2, 3]))} for f in filters(r, m, questions)]
                for q, a in zip(asked, b.ask(asked)):
                    status, theirs = m.call("POST", "/indexes/i/search", {**q, "limit": 0}, exact=True)
                    # Up to a thousand documents are the whole sample, and no more are counted here.
                    sampled = status == 200 and dict(theirs)["estimatedTotalHits"] >= 1000
                    checked += 1
                    ours = json.loads(a, object_pairs_hook=list, parse_float=str)
                    if status != 200:
                        refused += 1
                        theirs = dict(theirs)
                        same = dict(ours).get("message") == theirs["message"].replace("Index `i`: ", "", 1) and theirs["code"] == dict(ours)["code"]
                    else:
                        theirs = [(k, v) for k, v in theirs if k in ("facetDistribution", "facetStats")]
                        same = like(ours, theirs, orders, sampled)
                    if not same:
                        wrong += 1
                        if wrong <= 5:
                            show(n, q, settings, ours, theirs)
    print(f"{checked} questions on {rounds} indexes of {count} documents, {refused} refused, {wrong} differ")
    sys.exit(wrong > 0)


def filters(r, m, n):
    """Filters that aren't refused, and none."""
    out = []
    while len(out) < n:
        f = documents.tree(r) if r.random() < .8 else None
        if f is None or m.call("POST", "/indexes/i/documents/fetch", {"filter": f, "limit": 0})[0] == 200:
            out.append(f)
    return out


def like(ours, theirs, orders, sampled):
    if dict(ours).keys() != dict(theirs).keys():
        return False
    a, b = dict(ours), dict(theirs)
    if a["facetStats"] != b["facetStats"] or [k for k, _ in a["facetDistribution"]] != [k for k, _ in b["facetDistribution"]]:
        return False
    for (k, x), (_, y) in zip(a["facetDistribution"], b["facetDistribution"]):
        if orders.get(k, orders.get("*")) == "sampledCount":
            # Which texts Meilisearch sees in a sample, and how they're written there, is up to chance. It lists numbers with the
            # same count in any order.
            if sampled or len(y) <= len(x):
                continue
        if x != y:
            return False
    return True


def show(n, q, settings, ours, theirs):
    print("round", n, ascii(q)[:300], settings["faceting"])
    a, b = dict(ours), dict(theirs)
    if "facetStats" not in a or "facetStats" not in b:
        print("  ours  ", json.dumps(ours)[:500], "\n  theirs", json.dumps(theirs)[:500])
        return
    x, y = dict(a["facetDistribution"]), dict(b["facetDistribution"])
    if x.keys() != y.keys() or a["facetStats"] != b["facetStats"]:
        for name, p, q in (("fields", set(x), set(y)), ("stats", {str(s) for s in a["facetStats"]}, {str(s) for s in b["facetStats"]})):
            print(f"  {name}: only ours {sorted(p - q)[:5]}, only theirs {sorted(q - p)[:5]}")
        return
    for k in x:
        if x[k] != y[k]:
            i = next((i for i, (p, q) in enumerate(zip(x[k], y[k])) if p != q), min(len(x[k]), len(y[k])))
            print(f"  {k}: ours {len(x[k])}, theirs {len(y[k])}, from {i}:\n    {ascii(x[k][i:i + 8])[:300]}\n    {ascii(y[k][i:i + 8])[:300]}")
            return


main()
