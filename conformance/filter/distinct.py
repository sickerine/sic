"""Compares searches, most of them with distinct values, in indexes with more documents than a search looks at one by one, written
in several parts and some deleted again: the hits, their scores and what makes them, how many there are, and the facets. Says which took longest.

    python3 conformance/filter/distinct.py SIC MEILISEARCH [ROUNDS] [DOCUMENTS] [QUESTIONS] [SEED]
"""
import json
import os
import random
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "bench"))
import bench

WORDS = "red green blue small large old new quick slow warm".split()
RULES = ["words", "typo", "proximity", "attribute", "sort", "exactness"]


def value(r, kinds):
    v = r.randrange(kinds)
    return v if v % 3 == 0 else r.choice(["Key %d", "KEY %d", "key %d"]) % v


def document(r, i, blank, placed):
    d = {"id": i, "t": " ".join(r.choice(WORDS) for _ in range(r.randint(1, 6))), "c": r.choice("abcde")}
    if r.random() < .05:
        d["t"] += " " + r.choice(["greenblue", "warmold", "re d"])
    if r.random() < .3:
        d["u"] = " ".join(r.choice(WORDS) for _ in range(r.randint(1, 3)))
    for name, kinds in (("few", 6), ("some", 300), ("many", 100000)):
        if r.random() > .05:
            d[name] = value(r, kinds)
        elif r.random() < blank:
            # After several writes Meilisearch no longer sorts blank texts where it does after one, so they aren't sorted by.
            d[name] = r.choice([None, []] if name == "some" else ["", " ", None, []])
    if r.random() < .02:
        d["some"] = r.choice([0, 0.0, -0.0, [-0.0, "key 7"]])
    if r.random() < .8:
        d["all"] = [value(r, 2000) for _ in range(r.randint(1, 3))]
    if r.random() < placed:
        d["_geo"] = {"lat": r.randint(-40, 40) / 4, "lng": r.randint(-40, 40) / 4}
    d["n"] = r.choice([r.randrange(5), r.randrange(4000), "x%d" % r.randrange(9)])
    return d


def question(r, most, own, near):
    """With `near` mostly several words by distance, on small pages."""
    q = {"q": r.choice(["red", "green blue", "green blue", "blue re", "re", "smal", "slow warm old", "old r", "gren blue"] if near else ["", "", "red", "green blue", "re", "smal", "slow warm old", "s", "r", "slow w"])}
    if q["q"] and r.random() < .15:
        q["q"] += r.choice([" -small", " -red", " -old new", " -\"blue large\""])
    if r.random() < (.4 if near else .3 if own else .8):
        q["distinct"] = r.choice(["few", "some", "many", "all", "c", "n"])
    if r.random() < .4:
        q["filter"] = r.choice(["c = a", "c != b", "n < 3", "n > 100 AND n < 160", "few = 'key 1'", "few = 0 OR some = 3", "n > 5000"])
    if r.random() < .5:
        q["sort"] = r.sample([f"{f}:{w}" for f in ("n", "c", "some") for w in ("asc", "desc")], r.choice([1, 1, 2]))
    if r.random() < (.9 if near else .2):
        q["sort"] = r.sample(q.get("sort", []), 1 if "sort" in q and r.random() < .5 else 0) + [f"_geoPoint({r.randint(-9, 9) / 4}, {r.randint(-9, 9) / 4}):{r.choice(['asc', 'desc'])}"]
    if r.random() < .3:
        q["matchingStrategy"] = r.choice(["all", "frequency"])
    if r.random() < .1:
        q["rankingScoreThreshold"] = r.choice([.3, .8, .95])
    if r.random() < .5:
        q["facets"] = r.sample(["few", "c", "n"], r.choice([1, 2]))
    if r.random() < .25:
        q |= {"page": r.choice([0, 1, 1, 2, 5]), "hitsPerPage": r.choice([0, 1, 5, 20])}
    else:
        q |= {"offset": r.choice([0, 0, 0, 0, 1, 7, 30] if near else [0, 0, 0, 1, 7, 30, most - 1, most, most + 3]), "limit": r.choice([1, 2, 5, 20] if near else [0, 1, 5, 20, 20, 60])}
    return q


def first(x, y):
    """What's first in one list and otherwise in the other."""
    if not isinstance(x, list):
        return str(x)[:300]
    return next((f"{i}: {a}"[:300] for i, a in enumerate(x) if i >= len(y) or a != y[i]), len(x))


def plain(details):
    # Which of several places in the same metre it names depends on Meilisearch's tree.
    for name, x in details.items():
        if name.startswith("_geoPoint("):
            x.pop("value", None)
            x["distance"] = x["distance"] and int(x["distance"])
    return json.dumps(details, sort_keys=True)


def main():
    ours, theirs = sys.argv[1:3]
    rounds, count, questions, seed = [int(x) for x in sys.argv[3:]] + [4, 12000, 300, 1][len(sys.argv) - 3:]
    checked, wrong, kinds, slow = 0, 0, {}, []
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        most, own = r.choice([1000, 1000, 40, 100000]), r.choice([None, "few", "some", "many", "all"])
        rules = r.choice([RULES, RULES, ["n:desc"] + RULES, RULES + ["n:desc"], RULES + ["some:asc"], ["c:asc", "n:asc"], RULES[:2] + ["some:asc"] + RULES[2:], r.sample(RULES, 6), r.choice([["words"], RULES[:2], ["typo"]])])
        settings = {"rankingRules": rules, "filterableAttributes": ["few", "some", "many", "all", "c", "n"], "sortableAttributes": ["n", "c", "some", "_geo"], "searchableAttributes": r.choice([["t"], ["t", "u"], ["u", "t"], ["*"]]),
                    "distinctAttribute": own, "proximityPrecision": r.choice(["byWord", "byWord", "byAttribute"]), "pagination": {"maxTotalHits": most}, "faceting": {"maxValuesPerFacet": 5000},
                    # With 200,000 documents the usual 1.5 seconds can run out, and what's found by then is up to the machine.
                    "searchCutoffMs": 60000}
        if r.random() < .4:
            settings["synonyms"] = {w: r.sample(WORDS + ["warmold", "cold", "slow warm", "red old new"], r.choice([1, 1, 2, 3])) for w in r.sample(["red", "green", "blue", "slow", "smal", "re", "slow warm", "greenblue", "cold"], r.choice([1, 3, 6]))}
        blank, parts, placed = r.choice([0, 1]), r.choice([1, 3, 6, 12]), [.8, .8, .05, .05][n % 4]
        batches = [[document(r, i, blank, placed) for i in range(count * p // parts, count * (p + 1) // parts)] for p in range(parts)]
        batches.append([document(r, r.randrange(count), blank, placed) for _ in range(300)])
        gone = r.sample(range(count), 300)
        asked = [question(r, most, own, n % 2) for _ in range(questions)]
        for q in asked:
            if "sort" not in rules:
                q.pop("sort", None)
        said = []
        for binary in (ours, theirs):
            with tempfile.TemporaryDirectory() as dir:
                p, c, _ = bench.start(os.path.abspath(binary), dir)
                try:
                    c.wait(c.ask("POST", "/indexes", json.dumps({"uid": "i", "primaryKey": "id"}))["taskUid"])
                    c.wait(c.ask("PATCH", "/indexes/i/settings", json.dumps(settings))["taskUid"])
                    for b in batches:
                        c.wait(c.ask("POST", "/indexes/i/documents", json.dumps(b))["taskUid"])
                    c.wait(c.ask("POST", "/indexes/i/documents/delete-batch", json.dumps(gone))["taskUid"])
                    said.append([])
                    for q in asked:
                        start = time.perf_counter()
                        said[-1].append(c.ask("POST", "/indexes/i/search", json.dumps({**q, "attributesToRetrieve": ["id"], "showRankingScore": True, "showRankingScoreDetails": True})))
                        slow.append(((time.perf_counter() - start) * 1000, len(said) == 1, json.dumps(q), rules))
                finally:
                    bench.stop(p)
        for q, a, b in zip(asked, *said):
            checked += 1
            a, b = [{"hits": [h["id"] for h in x.get("hits", [])], "total": x.get("estimatedTotalHits", x.get("totalHits")), "facets": x.get("facetDistribution"), "scores": [round(h["_rankingScore"], 9) for h in x.get("hits", [])], "details": [plain(h["_rankingScoreDetails"]) for h in x.get("hits", [])], "code": x.get("code")} for x in (a, b)]
            differ = [k for k in a if a[k] != b[k]]
            if any('"skipped"' in d for d in a["details"]):
                differ.append("gave up")
                a["gave up"], b["gave up"] = "yes", ""
            if differ:
                wrong += 1
                kind = (("words" if q["q"] else "none"), "sort" in q, "page" in q, "own" if "distinct" not in q else "asked", tuple(differ))
                kinds[kind] = kinds.get(kind, 0) + 1
                if kinds[kind] <= 2:
                    print("round", n, settings["proximityPrecision"], "rules", rules, "synonyms", settings.get("synonyms"), "own", own, "most", most, "parts", parts, json.dumps(q), *(f"\n  {k}: ours {first(a[k], b[k])} theirs {first(b[k], a[k])}" for k in differ), flush=True)
                    if "hits" in differ:
                        newest = {d["id"]: d for b_ in batches for d in b_}
                        i = next((i for i, (x, y) in enumerate(zip(a["hits"], b["hits"])) if x != y), 0)
                        print("  from hit", i, *(f"\n    {[newest[x] for x in s['hits'][max(0, i - 1):i + 2]]}" for s in (a, b)), flush=True)
    for k in sorted(kinds, key=str):
        print(kinds[k], k)
    for ours_ in (True, False):
        own = sorted((x for x in slow if x[1] == ours_), reverse=True)
        print("ours" if ours_ else "theirs", f"median {own[len(own) // 2][0]:.1f} ms, longest", *(f"\n  {ms:.1f} ms {q} {' '.join(rules)}" for ms, _, q, rules in own[:3]))
    print(f"{checked} questions on {rounds} indexes of {count} documents, {wrong} differ")
    sys.exit(wrong > 0)


main()
