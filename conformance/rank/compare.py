"""Compare Blood against a disposable Meilisearch 1.60.2, including every score."""
import argparse
import collections
import itertools
import json
import random
import subprocess
import sys

from oracle import Oracle

DEFAULT = ["words", "typo", "proximity", "attribute", "sort", "exactness"]
SEPARATE = DEFAULT[:3] + ["attributeRank", "wordPosition"] + DEFAULT[4:]
WORDS = "sun flower sunflower sunny summer flowers flow fled flown red blue green the hot cold apple ample apples applepie pie".split()
QUERIES = ["sun flower ", "sunflower ", "flower sun", '"sun flower"', "sun fl",
           "sunnny flower ", "the sun ", "sun -red", 'sun -"red blue"', "summer",
           "sun", "apple pie", "appl", "appel ", "applepie ", "red blue green",
           "sun flower red", "hot", "hot apple", "green cold", "", "-red", "the ",
           'blue "red blue"', "apple green sunny flower ", "su", "xyz", "x sun"]


# Numbers and texts, some of them the same but for how they're spelled, and nothing.
MIXED = [1, 1.0, 2.5, -3, 1e300, "1", "a", "A", " a", "Été", "ete", "b", True, "true", False, None, [], {}, ["b", 2], [[7, "c"]]]
SORTS = ["price", "mixed", "in.tags", "group", "missing", "_geoPoint(48.8, 2.35)", "_geoPoint(-12.5,-90)"]


def corpus(rng, size):
    def words():
        return " ".join(rng.choices(WORDS, k=rng.randrange(7)))
    pairs = [("sunflower", "sun flower"), ("sunflower", ""), ("flower sun", "apple pie"),
             ("sun", "flower"), ("sun flower", "sun"), ("sun", "sun"), ("sun", "sun"),
             ("red blue green", "the hot apple"), ("applepie", "blue red")]
    docs = [dict(id=i, title=a, body=b, group=str(rng.randrange(7)), price=rng.randrange(5))
            for i, (a, b) in enumerate(pairs + [(words(), words()) for _ in range(size)])]
    for doc in docs:
        if rng.randrange(4):
            doc["mixed"] = rng.choice(MIXED)
        if rng.randrange(3):
            doc["in"] = dict(tags=[rng.choice(MIXED) for _ in range(rng.randrange(4))])
        if rng.randrange(3):
            doc["_geo"] = dict(lat=rng.choice([0, 48.8, -90, 12.5]), lng=rng.choice([0, 2.35, 2.350003, -180, 180, 90]))
    return docs


def questions(rng, n, rules, varied, columns=False):
    queries = []
    for i in range(n):
        q = rng.choice(QUERIES) if i % 3 else " ".join(rng.choices(WORDS, k=rng.randrange(1, 5)))
        params = dict(q=q, strategy=rng.choice(["last", "frequency", "all"]))
        if "sort" in rules and rng.randrange(4) == 0:
            params["sort"] = [rng.choice(["price:asc", "price:desc"])]
        if columns and "sort" in rules:
            params["sort"] = [s + rng.choice([":asc", ":desc"]) for s in rng.choices(SORTS, k=rng.randrange(4))]
        if varied:
            if rng.randrange(5) == 0:
                params["fields"] = [rng.randrange(2)]
            if rng.randrange(7) == 0:
                params["threshold"] = rng.choice([.3, .6, .9, 1.0])
            if rng.randrange(5) == 0:
                params["distinct"] = "group"
            if columns and rng.randrange(2):
                params["distinct"] = rng.choice(["group", "mixed", "in.tags", "price", "missing"])
            if rng.randrange(4) == 0:
                params.update(page=rng.randrange(4), per_page=rng.randrange(1, 6))
            elif rng.randrange(4) == 0:
                params.update(offset=rng.randrange(4), limit=rng.randrange(1, 6))
        queries.append(params)
    return queries


def config(mode, rules):
    local = dict(fields=[0, 1], rules=rules)
    remote = dict(rankingRules=rules, sortableAttributes=["price"], filterableAttributes=["group"])
    if mode == "geo":
        remote.update(sortableAttributes=["_geo", "price"])
    if mode == "columns":
        remote.update(sortableAttributes=["_geo", "price", "mixed", "in", "group", "missing"],
                      filterableAttributes=["group", "mixed", "in.tags", "price", "missing"])
    if mode == "filter":
        remote.update(filterableAttributes=["price", "group", "id"])
    if mode == "cutoff":
        remote.update(searchCutoffMs=0)
        local.update(cutoff_ms=0)
    if mode == "position":
        remote.update(wordPosition={"enabled": False})
        local.update(position=False)
    if mode == "attribute":
        remote.update(proximityPrecision="byAttribute")
        local.update(by_attribute=True)
    if mode == "stop":
        remote.update(stopWords=["the"])
        local.update(stop=["the"])
    if mode == "synonyms":
        remote.update(synonyms={"hot": ["sun", "red blue"], "sun flower": ["apple"]})
        local.update(synonyms=dict(all=[dict(words=k.split(), alternatives=[w.split() for w in v])
                                        for k, v in remote["synonyms"].items()]))
    if mode == "disabled":
        remote.update(typoTolerance={"enabled": False}, prefixSearch="disabled")
        local.update(typos=False, prefix=False)
    if mode == "exact":
        remote.update(typoTolerance={"disableOnAttributes": ["body"], "disableOnWords": ["apple"],
                                     "minWordSizeForTypos": {"oneTypo": 4, "twoTypos": 7}})
        local.update(exact=[1], disabled=["apple"], one=4, two=7)
    return local, remote


def reference(server, query):
    params = dict(query, attributesToRetrieve=["id"])
    params["matchingStrategy"] = params.pop("strategy")
    if "minimum" in params:
        params["facets"] = ["id"]
        params["filter"] = "price >= " + str(params.pop("minimum"))
    if "fields" in params:
        params["attributesToSearchOn"] = [["title", "body"][i] for i in params.pop("fields")]
    for local, remote in [("threshold", "rankingScoreThreshold"), ("per_page", "hitsPerPage")]:
        if local in params:
            params[remote] = params.pop(local)
    result = server.search(**params)
    out = dict(hits=result["hits"], total=result.get("totalHits", result.get("estimatedTotalHits")))
    if "facets" in params:
        out["matches"] = sorted(map(int, result["facetDistribution"].get("id", {})))
    return out


def members(answer):
    return [[(key, list(value)) for key, value in h["_rankingScoreDetails"].items()]
            for h in answer["hits"]]


def difference(expected, actual):
    if expected.get("matches") != actual.get("matches"):
        return "matches"
    if expected["total"] != actual["total"]:
        return "total"
    if len(expected["hits"]) != len(actual["hits"]):
        return "length"
    for a, b in zip(expected["hits"], actual["hits"]):
        if a["id"] != b["id"]:
            return "order"
        left, right = (h["_rankingScoreDetails"] for h in (a, b))
        for key in left.keys() | right.keys():
            if left.get(key) != right.get(key):
                return key
        if a["_rankingScore"] != b["_rankingScore"]:
            return "score"
    if members(expected) != members(actual):
        return "member order"
    return "other"


def run(args):
    rng = random.Random(args.seed)
    errors = collections.Counter()
    totals = collections.Counter()
    orders = [DEFAULT, SEPARATE, ["price:desc", "words", "exactness", "typo"], ["words"], []]
    if args.orders:
        orders = [list(p) for rules in (DEFAULT, SEPARATE) for p in itertools.permutations(rules)]
        orders = orders[args.start:args.start + args.orders]
    with open(args.failures, "w") as log:
        for mode in args.modes.split(","):
            for _ in range(args.datasets):
                records = corpus(rng, args.size)
                if mode == "unicode":
                    for doc in records:
                        doc["title"] += rng.choice([" café", " résumé", " été", " Αθήνα", " море", " العمل", ""])
                        doc["body"] += rng.choice([". café", " école", " Αθήνα", " море", ""])
                if mode == "geo":
                    for doc in records:
                        if rng.randrange(4):
                            doc["_geo"] = dict(lat=0, lng=rng.choice([0, 1, 1.000003, 2, 3, 12]))
                with Oracle(args.port) as server:
                    server.write("POST", "/documents", records)
                    for i, rules in enumerate(orders):
                        settings, patch = config(mode, rules)
                        if not i:
                            shared = patch
                        server.write("PATCH", "/settings", patch if not i else {"rankingRules": rules})
                        queries = questions(rng, args.queries, rules, not args.simple, mode == "columns")
                        if mode == "unicode":
                            for q in queries:
                                q["q"] = rng.choice(["Café ", "cafe", "résumé", "ÉCOLE", "été", "éT", "Афины", "море", "Αθήνα", "العمل", "red, café", "sun -café", "café. école", "CafÉ -море", "red école", "résumè", "ÉCOLÈ "])
                        if mode == "geo" and "sort" in rules:
                            for q in queries:
                                q["sort"] = [rng.choice(["_geoPoint(0, 0):asc", "_geoPoint(0, 0):desc"]), "price:asc"]
                        data = dict(settings=settings, queries=queries, documents=[json.dumps(d) for d in records],
                                    sortable=shared["sortableAttributes"], filterable=shared["filterableAttributes"])
                        if mode == "filter":
                            data["minimum"] = 2
                            if "sort" in rules:
                                for q in queries[::5]:
                                    q.update(sort=["price:desc"], distinct="group", threshold=.3)
                        run = subprocess.run([args.binary], input=json.dumps(data), text=True,
                                             stdout=subprocess.PIPE, check=True)
                        answers = [json.loads(line) for line in run.stdout.splitlines()]
                        assert len(answers) == len(queries)
                        for q, actual in zip(queries, answers):
                            if mode == "filter":
                                q["minimum"] = 2
                            expected = reference(server, q)
                            totals[mode] += 1
                            if actual != expected or members(actual) != members(expected):
                                kind = difference(expected, actual)
                                errors[(mode, kind)] += 1
                                print(json.dumps(dict(kind=kind, mode=mode, records=records,
                                                      settings=settings, q=q, actual=actual, expected=expected)),
                                      file=log, flush=True)
                        if (i + 1) % 100 == 0:
                            print(i + 1, totals, errors, flush=True)
            print(mode, totals[mode], dict((k, n) for (m, k), n in errors.items() if m == mode), flush=True)
    print(f"{sum(totals.values()) - sum(errors.values())}/{sum(totals.values())} identical")
    return bool(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    parser.add_argument("port", type=int)
    parser.add_argument("failures")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--size", type=int, default=22)
    parser.add_argument("--queries", type=int, default=60)
    parser.add_argument("--datasets", type=int, default=1)
    parser.add_argument("--orders", type=int, default=0, help="5760 tests every ordering of both lists")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--simple", action="store_true")
    parser.add_argument("--modes", default="default,attribute,stop,synonyms,disabled,exact,geo,unicode,cutoff,filter,columns,position")
    sys.exit(run(parser.parse_args()))
