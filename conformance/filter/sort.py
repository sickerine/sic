"""Compares the order of sorted searches and lists of documents, the values their details have, distinct, and what's refused.

    python3 conformance/filter/sort.py FILTER_TOOL MEILISEARCH [ROUNDS] [DOCUMENTS] [QUESTIONS] [SEED]
"""
import json
import random
import sys
import tempfile

import both
import documents
from reference import Reference

SORTABLE = [["n", "s", "m", "o", "list", "deep", "rare", "id", "_geo"], ["_geo", "o.b", "n", "list.x", "m"], ["n", "o"], []]
DISTINCT = ["n", "s", "m", "o.a", "list.x", "rare", "unknown", "o", "id", "o.b.c"]


def rule(r, fine):
    if r.random() < .3:
        p = documents.place(r)
        name = f"_geoPoint({r.choice(['', ' '])}{p['lat']}, {p['lng']})"
    else:
        name = r.choice(documents.FIELDS if fine or r.random() < .9 else ["unknown", "o.zzz", "_vectors", "o.a.b", "_geo.lat"])
    return name + r.choice([":asc", ":desc"])


def once(all):
    return list(dict.fromkeys(all))


def main():
    tool, binary = sys.argv[1:3]
    rounds, count, questions, seed = [int(x) for x in sys.argv[3:]] + [8, 700, 300, 1][len(sys.argv) - 3:]
    checked = refused = wrong = 0
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        shown = r.choice([["*"], ["n", "o", "s"], ["*"]])
        ranking = ["sort"] if r.random() < .8 else ["words"]
        settings = {"filterableAttributes": documents.RULES[n % len(documents.RULES)], "sortableAttributes": SORTABLE[r.choice([0, 0, 0, 1, 2, 3])],
                    "displayedAttributes": shown, "rankingRules": ranking, "pagination": {"maxTotalHits": 1000000}}
        with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
            b = both.Both(tool, m, dir, settings, both.batches(r, count))
            asked = []
            while len(asked) < questions:
                f = documents.tree(r) if r.random() < .5 else None
                if f and ("_shard" in f or m.call("POST", "/indexes/i/documents/fetch", {"filter": f, "limit": 0})[0] != 200):
                    continue
                q = {"filter": f, "sort": [rule(r, r.random() < .95) for _ in range(r.choice([0, 1, 1, 1, 2, 3]))], "search": r.random() < .7, "limit": r.choice([0, 1, 5, 20, 100, 100000])}
                if q["search"]:
                    q |= {"offset": r.choice([0, 0, 0, 3, 50, count - 5]), "ranking": ranking} if sys.version_info >= (3, 9) else {}
                    if shown != ["*"]:
                        q["shown"] = shown
                    if r.random() < .3:
                        q["distinct"] = r.choice(DISTINCT)
                else:
                    q["limit"] = 100000
                asked.append(q)
            for q, a in zip(asked, b.ask([{**q, "offset": 0, "limit": q["offset"] + q["limit"]} if "distinct" in q else q for q in asked])):
                checked += 1
                ours = json.loads(a)
                if q["search"]:
                    status, theirs = m.call("POST", "/indexes/i/search", {**{k: q[k] for k in ("filter", "sort", "offset", "limit", "distinct") if k in q}, "showRankingScoreDetails": True})
                else:
                    status, theirs = m.call("POST", "/indexes/i/documents/fetch", {k: q[k] for k in ("filter", "sort", "limit")} | {"fields": ["id"]})
                if status != 200:
                    refused += 1
                    theirs = (theirs["message"].replace("Index `i`: ", "", 1), theirs["code"].replace("_search_sort", "_sort").replace("_document_sort", "_sort"))
                    same = (ours.get("message"), ours.get("code")) == theirs
                elif "keys" not in ours:
                    same = False
                elif q["search"]:
                    same = search_like(b, shown, q, ours, theirs)
                    if not same and shown == ["*"]:
                        ours, theirs, left = ours["keys"], [str(h["id"]) for h in theirs["hits"]], []
                else:
                    # Meilisearch lists some documents twice and leaves others out.
                    theirs = [str(d["id"]) for d in theirs["results"]]
                    listed, theirs = set(theirs), once(theirs)
                    left = [k for k in ours["keys"] if k not in listed]
                    ours = [k for k in ours["keys"] if k in listed]
                    if count >= 1000 and any(x.startswith("_geoPoint") for x in q["sort"]):
                        # It starts over with the first thousand places.
                        same = ours[:900] == theirs[:900] or not q["sort"][0].startswith("_geoPoint")
                    else:
                        same = ours == theirs and all(empty(b.newest[k], q["sort"]) for k in left)
                if not same:
                    wrong += 1
                    if wrong <= 5:
                        if isinstance(ours, list):
                            i = next((i for i, (x, y) in enumerate(zip(ours, theirs)) if x != y), 0)
                            ours, theirs = [i, left] + [b.newest[k] for k in ours[i:i + 3]], [b.newest[k] for k in theirs[i:i + 3]]
                        print("round", n, settings["sortableAttributes"], ascii(q)[:300], "\n  ours  ", ascii(ours)[:600], "\n  theirs", ascii(theirs)[:600])
    print(f"{checked} questions on {rounds} indexes of {count} documents, {refused} refused, {wrong} differ")
    sys.exit(wrong > 0)


def empty(d, rules):
    """Whether a document has nothing to sort by in a field that it may have."""
    roots = {k.split(".")[0] for k in d}
    return any(x.split(":")[0].split(".")[0] in roots for x in rules)


def written(d, path):
    """The empty texts and zeros that a document has in a field."""
    out = set()
    for k, v in d.items():
        if k == path:
            for x in v if isinstance(v, list) else [v]:
                if isinstance(x, str) and not x.strip() or isinstance(x, float) and x == 0:
                    out.add("" if isinstance(x, str) else 0)
        elif path.startswith(k + "."):
            for x in v if isinstance(v, list) else [v]:
                if isinstance(x, dict):
                    out |= written(x, path[len(k) + 1:])
    return out


def again(b, field, ours, offset):
    """Meilisearch goes over the hits up to the end of a page once more, and leaves out those with an empty text or 0.0 that
    an earlier one has."""
    seen, keys, details = set(), [], []
    for k, d in zip(ours["keys"], ours["details"]):
        w = written(b.newest[k], field)
        if not w & seen:
            keys.append(k)
            details.append(d)
            seen |= w
    ours["keys"], ours["details"] = keys[offset:], details[offset:]


def search_like(b, shown, q, ours, theirs):
    hits = theirs["hits"]
    if "distinct" in q:
        again(b, q["distinct"], ours, q["offset"])
    if shown == ["*"] and [str(h["id"]) for h in hits] != ours["keys"]:
        return False
    if len(hits) != len(ours["keys"]) or ("distinct" not in q and theirs["estimatedTotalHits"] != ours["total"]):
        return False
    for h, d in zip(hits, ours["details"]):
        for name, x in h.get("_rankingScoreDetails", {}).items():
            if name.startswith("<") or name == "words":
                continue
            y = d.get(name)
            if y is None or ("distance" in x) != ("distance" in y):
                return False
            if name.startswith("_geoPoint"):
                # Theirs is of the first within a metre.
                if (x["distance"] is None) != (y["distance"] is None) or (x["distance"] is not None and abs(x["distance"] - y["distance"]) > 1.0001):
                    return False
            elif x["value"] != y["value"] or type(x["value"]) != type(y["value"]):
                return False
    return True


main()
