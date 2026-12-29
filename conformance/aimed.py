#!/usr/bin/env python3
"""Asks Meilisearch and other programs the same random things, in indexes that are made for one way to go wrong each.

    aimed.py KIND MEILISEARCH BINARY... [--seed 1] [--seconds 60] [--documents N] [--distinct SHARE]

compare.py tries everything in small indexes. These need many documents of one shape, or many searches of one kind, before a fault can show:

    distance   a sort by distance after a rule about words, with many places within a few metres. It also works out the answer from
               Meilisearch's rule, and says whether Meilisearch itself followed it. Notices groups of the wrong width, a wrong count of
               how many documents a group has, and duplicates that are still in a group. --distinct is the share of searches with `distinct`.
               That rule isn't all there is to `distinct` with some hundred hits a page: there Meilisearch departs from it now and then, too.
    letter     a letter with 9,000 words, for filters that leave a few dozen documents in each block of 65,536. Notices a single lost
               record of a word's documents. Needs 440,000 documents: with fewer it noticed nothing.
    uneven     a word and a letter whose neighbours in the title are spread very unevenly over the blocks. Notices a search that takes too
               few of the documents it knows to be good, and a helping thread that gives up. Doesn't notice a bound that's one too low.
    numbers    many small uploads that change numbers, written together behind a large one, some with other changes, and `kill -9` in
               between. Afterwards every document, sorts, filters and facets are compared. Notices a missing value taken for a number, and
               with more than 65,536 documents, which it then loads at once, a wrong place in the later parts of a column.
    rivals     `distinct` on a field with several values, in small indexes with a few words that are typos, halves and joins of each other.
               A record that loses its place to another leaves its other values to the rest, and those tell which spellings are left when
               it's ranked how near words are. Notices values taken from a record that isn't placed. Some indexes have thousands of records,
               most of them equal, for what's only done with whole groups.

Each program starts with an empty folder of its own. The same seed gives the same documents, and the same searches in the same order.
It ends with 1 if a program differs from Meilisearch or doesn't answer any more.
"""
import argparse
import collections
import http.client
import json
import math
import os
import random
import signal
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bench"))
from bench import Client, start, stop

BLOCK = 1 << 16
SEARCH = "/indexes/i/search"
DOCUMENTS = "/indexes/i/documents"
# So long that no search ends early on a busy machine.
PATIENT = {"searchCutoffMs": 600000}
METRES = 111194.92664455873


class Gone(Exception):
    """A program doesn't answer any more."""


class Programs:
    """The servers, Meilisearch first, and how often each of the others differed."""

    def __init__(self, binaries):
        self.binaries = [os.path.abspath(b) for b in binaries]
        # By its file name, or by its path if several have that name, and by its place too if it's the same file.
        names = [os.path.basename(b) for b in binaries[1:]]
        names = [n if names.count(n) == 1 else b for n, b in zip(names, binaries[1:])]
        self.names = ["Meilisearch"] + [n if names.count(n) == 1 else f"{n} ({i + 1})" for i, n in enumerate(names)]
        self.folders = [tempfile.TemporaryDirectory() for _ in binaries]
        self.servers = []
        self.wrong, self.shown = collections.Counter(), collections.Counter()
        for i in range(len(binaries)):
            self.servers.append(None)
            self.start(i)

    def start(self, i):
        self.servers[i] = start(self.binaries[i], self.folders[i].name)[:2]

    def kill(self, i):
        process = self.servers[i][0]
        process.send_signal(signal.SIGKILL)
        os.wait4(process.pid, 0)
        self.start(i)

    def ask(self, method, path, body=None):
        body = None if body is None else body if isinstance(body, str) else json.dumps(body)
        return [self.one(i, method, path, body) for i in range(len(self.servers))]

    def one(self, i, method, path, body=None):
        try:
            return self.servers[i][1].ask(method, path, body)
        except (OSError, http.client.HTTPException) as e:
            self.wrong[self.names[i]] += 1
            with open(os.path.join(self.folders[i].name, "log"), errors="replace") as log:
                raise Gone(f"{self.names[i]} doesn't answer {method} {path} ({e}). The end of its log:\n" + "".join(log.readlines()[-6:])[-1500:])

    def write(self, method, path, body, wait=True):
        tasks = [a["taskUid"] for a in self.ask(method, path, body)]
        if wait:
            for i, task in enumerate(tasks):
                done = self.finished(i, task)
                if done["status"] != "succeeded":
                    raise SystemExit(f"{self.names[i]} didn't do {method} {path}: {json.dumps(done)[:600]}")

    def finished(self, i, task):
        """The task, once it's over."""
        while (found := self.one(i, "GET", f"/tasks/{task}"))["status"] in ("enqueued", "processing"):
            time.sleep(.005)
        return found

    def differ(self, what, answers):
        """Which programs answered something else than Meilisearch. The first three of each are printed."""
        wrong = [i for i in range(1, len(answers)) if answers[i] != answers[0]]
        for i in wrong:
            self.wrong[self.names[i]] += 1
            if self.shown[self.names[i]] < 3:
                self.shown[self.names[i]] += 1
                a, b = answers[0], answers[i]
                k = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                print(f"{self.names[i]} differs: {json.dumps(what)}\n   from {k} on\n   {str(a[k:k + 6])[:600]}\n   {str(b[k:k + 6])[:600]}", flush=True)
        return wrong

    def stop(self):
        for server in self.servers:
            if server and server[0].poll() is None:
                stop(server[0])


def scored(answer):
    """The hits with their scores, and then what was counted."""
    return [(h["id"], round(h["_rankingScore"], 9)) for h in answer["hits"]] + [
        json.dumps([answer.get(k) for k in ("estimatedTotalHits", "totalHits", "facetDistribution")], sort_keys=True)]


def distance(p, r, args):
    follows = collections.Counter()
    while True:
        yield from distances(p, r, args, follows)
        p.write("DELETE", "/indexes/i", None)


def distances(p, r, args, follows):
    """40 rounds in an index with documents of one shape."""
    rows = args.documents or r.choice([3000, 5000])
    step, heap, rare = r.choice([.02, .1, .3, 1, 4]), r.choice([1, 1, 3, 20]), r.choice([4, 10, 30])
    # With `distinct`, a document without the field is nobody's duplicate.
    without = r.choice([0, .12])
    rules = ["words", "typo"] + r.choice([["attributeRank", "sort", "wordPosition", "exactness"], ["attributeRank", "sort", "proximity"], ["wordPosition", "sort"], ["attributeRank", "wordPosition", "sort"]])
    before = rules[:rules.index("sort")]

    def document(i):
        good = [("red blue", "x"), ("red blue x", "red")]
        poor = [("x", "red blue"), ("red", "x x blue"), ("x x x red x blue", "")]
        t, b = r.choice(good if r.randrange(rare) == 0 else poor)
        d = {"id": i, "t": t, "b": b, "g": i % 9 if i % 3 else i, "n": i % 4}
        if r.random() < without:
            del d["g"]
        far = r.randrange(rows // heap) * step
        return d | ({"_geo": {"lat": 0, "lng": far / METRES}} if i % 17 else {})

    def first(d):
        """Whether the rules before the sort put it in the best group."""
        if "wordPosition" not in before:
            return d["t"].endswith("x blue") or d["t"].startswith("red blue")
        return d["t"].startswith("red blue") or ("attributeRank" not in before and d["b"] == "red blue")

    def metres(lng, at):
        x = (1 - math.cos(math.radians(lng) - math.radians(at))) / 2
        return math.floor(2 * 6371e3 * math.asin(math.sqrt(x)) * 1000 + .5) / 1000

    def expected(q, at, down):
        """The page by Meilisearch's rule, or None if it goes on behind the best group. Of 1,000 documents or more that are left it takes the
        nearest 1,000 by their exact distance, of fewer all of them by whole metres. Those up to a metre behind the first are equal."""
        left = {d["id"]: (metres(d["_geo"]["lng"], at), d) for d in documents if first(d) and "_geo" in d and not ("filter" in q and d["n"] == 2)}

        def fetch(some):
            sign = -1 if down else 1
            if len(some) >= 1000:
                return collections.deque(sorted(some, key=lambda i: (sign * left[i][0], i))[:1000])
            return collections.deque(sorted(some, key=lambda i: (sign * math.floor(left[i][0]), sign * i)))

        def rank(i):
            d = left[i][1]
            inexact = "exactness" in rules and q["q"].startswith("red") and d["t"] != "red blue"
            return d["n"] if len(q["sort"]) > 1 else 0, d["t"].endswith("x blue"), inexact, i

        out, seen, fetched = [], set(), fetch(left)
        while len(out) < q["offset"] + q["limit"]:
            equal, some = [], set(left)
            while len(equal) < 1000:
                if not fetched:
                    if not some:
                        break
                    fetched = fetch(some)
                i = fetched[0]
                if i in some:
                    if equal and abs(left[i][0] - left[equal[0]][0]) > 1:
                        break
                    equal.append(i)
                    some.discard(i)
                fetched.popleft()
            if not equal:
                return None
            for i in sorted(equal, key=rank):
                g = left[i][1].get("g") if "distinct" in q else None
                if g not in seen:
                    out.append(i)
                if g is not None:
                    seen.add(g)
            left = {i: x for i, x in left.items() if i in some and x[1].get("g") not in seen}
        return out[q["offset"]:q["offset"] + q["limit"]]

    p.write("PATCH", "/indexes/i/settings", PATIENT | {"searchableAttributes": ["t", "b"], "filterableAttributes": ["g", "n"], "sortableAttributes": ["_geo", "n"], "rankingRules": rules})
    documents, parts = [document(i) for i in range(rows)], r.choice([1, 3])
    for k in range(parts):
        p.write("POST", DOCUMENTS + "?primaryKey=id", documents[rows * k // parts:rows * (k + 1) // parts])
    print(f"{step} m apart, {sum(first(d) and '_geo' in d for d in documents)} documents in the best group, rules {rules[2:]}", flush=True)
    for _ in range(40):
        yield follows
        at, way = r.choice([0, 0, r.random() * rows // heap * step]) / METRES, r.choice(["asc", "asc", "desc"])
        q = {"q": r.choice(["red blue", "blue red", "red blue "]), "matchingStrategy": r.choice(["last", "all"]), "showRankingScore": True, "attributesToRetrieve": ["id"],
             "limit": r.choice([1, 5, 20, 40, 100, 400]), "offset": r.choice([0, 0, 0, 7, 60]), "sort": [f"_geoPoint(0, {at!r}):{way}"] + r.choice([[], ["n:asc"]])}
        if r.random() < args.distinct:
            q["distinct"] = "g"
        if r.random() < .2:
            q["filter"] = "n != 2"
        got = p.ask("POST", SEARCH, q)
        p.differ(q, [scored(a) for a in got])
        want = expected(q, at, way == "desc")
        follows["not told by the rule" if want is None else "Meilisearch follows the rule" if want == [h["id"] for h in got[0]["hits"]] else "Meilisearch DOESN'T follow the rule"] += 1


def letter(p, r, args):
    rows = args.documents or 440_000
    ends = ["", "a", "ea", "eas", "et", "ets", "earch", "un", "and", "ong", "ky", "mall", "tone", "tar", "tars", "now", "alt", "ail", "oil", "oap"]
    words = ["s" + e for e in ends] + ["s" + "".join(r.choices("aeiourtnlk", k=r.randint(2, 6))) for _ in range(9000)]
    # So many documents have the same number, 17 to 22 in a block.
    every = r.choice([3000, 3300, 3700])

    def document(i):
        t = r.choices(words, k=r.randint(8, 14)) + r.choices(["red", "blue", "tree", "map", "cat"], k=1) + (["rare"] if i % every == 7 else [])
        r.shuffle(t)
        return {"id": i, "t": " ".join(t), "k": i % every, "n": i % 5}

    p.write("PATCH", "/indexes/i/settings", PATIENT | {"searchableAttributes": ["t"], "filterableAttributes": ["k", "n"], "pagination": {"maxTotalHits": r.choice([1000, 100000])}, "typoTolerance": {"enabled": r.random() < .75}})
    for a in range(0, rows, 60000):
        p.write("POST", DOCUMENTS + "?primaryKey=id", [document(i) for i in range(a, min(rows, a + 60000))])
    some = rows // 50
    gone = r.randrange(rows - some)
    p.write("POST", DOCUMENTS + "/delete-batch", list(range(gone, gone + some)) + [r.randrange(rows) for _ in range(some // 3)])
    while (yield):
        k = r.randrange(every)
        q = {"q": r.choice(["s", "s", "s", "se", "st", "sea", "red s", "s s", "rare s", "blue tree s", "s red "]), "matchingStrategy": r.choice(["last", "all"]), "showRankingScore": True, "limit": r.choice([1, 5, 20, 100, 1000]), "attributesToRetrieve": ["id"]}
        if r.random() < .8 or q["q"] != "rare s":
            q["filter"] = r.choice([f"k = {k}", f"k IN [{k}, {(k + 1) % every}]", f"k = {k} AND n != 3"])
        if r.random() < .3:
            q["facets"] = ["n"]
        p.differ(q, [scored(a) for a in p.ask("POST", SEARCH, q)])


def uneven(p, r, args):
    blocks = max(17, (args.documents or 24 * BLOCK) // BLOCK)
    # With few in a block, a search knows all of them beforehand.
    each = {w: r.choice([2200, 2200, 90, 160]) for w in ("red", "blue", "green", "map", "tree", "cat")}
    # How many hits a page has, for how many neighbours there are in each block, and how far from the start.
    aims, plans, bodies = {}, {}, {}
    for w in each:
        k = aims[w] = r.choice([4, 10, 20, 20, 40, 70])
        plan = plans[w] = [[0, 9, 9] for _ in range(blocks)]
        for _ in range(-(-16 * k // blocks) + r.choice([0, 0, 1, 2, 5])):
            plan[r.randrange(16)][0] += 1
        for b in range(16, blocks):
            kind = r.random()
            plan[b] = [0, 9, 9] if kind < .4 else [r.randint(1, 3), 0, 3] if kind < .7 else [r.randint(k, 2 * k), 4, 12] if kind < .85 else [r.randint(1, 4), 2, 8]
        bodies[w] = r.choice([0, 0, 0, .00003])

    def texts(b):
        letter = lambda: "v" if r.random() < .2 else f"v{r.randrange(3000)}"
        out = []
        for w, n in each.items():
            near, low, high = plans[w][b]
            out += [("x " * r.randint(low, high) + f"{w} {letter()}", "x") for _ in range(near)]
            # Words that stand apart begin before nearly all neighbours.
            out += [("x " * r.randint(0, 2) + f"{w} x x {letter()}", f"x {w} v1" if r.random() < bodies[w] else "x") for _ in range(n - near)]
        out += [(f"x {letter()}", "x") for _ in range(12500 - len(out))]
        r.shuffle(out)
        return out

    p.write("PATCH", "/indexes/i/settings", PATIENT | {"searchableAttributes": ["title", "body"]})
    for a in range(0, blocks, 8):
        rows = []
        for b in range(a, min(blocks, a + 8)):
            some = texts(b)
            rows += [{"id": b * BLOCK + i, "title": t, "body": x} for i, (t, x) in enumerate(some)] + [{"id": i} for i in range(b * BLOCK + len(some), (b + 1) * BLOCK)]
        p.write("POST", DOCUMENTS + "?primaryKey=id", rows)
    if r.random() < .5:
        p.write("POST", DOCUMENTS + "/delete-batch", [b * BLOCK + r.randrange(12500) for b in range(blocks) for _ in range(500)])
    # Often four searches come at once, because threads that help a search leave it when another one comes.
    clients, pool = [[Client(c.port) for _ in range(4)] for _, c in p.servers], ThreadPoolExecutor(4)

    def question():
        w = r.choice(list(each))
        k, q = aims[w], {"q": w + " v", "matchingStrategy": r.choice(["last", "all"]), "showRankingScore": True, "attributesToRetrieve": ["id"]}
        if r.random() < .2:
            return q | {"hitsPerPage": max(1, k // 2), "page": 2}
        skipped = r.choice([0, 0, r.randrange(k)])
        return q | {"offset": skipped, "limit": k - skipped if r.random() < .7 else r.randint(1, 45)}

    while (yield):
        some = [question() for _ in range(r.choice([1, 4]))]
        got = [list(pool.map(lambda c, q: scored(c.ask("POST", SEARCH, json.dumps(q))), mine, some)) for mine in clients]
        for j, q in enumerate(some):
            p.differ(q, [answers[j] for answers in got])


def numbers(p, r, args):
    rows = args.documents or 3000
    number = lambda: r.choice([r.randint(0, 5), r.randint(0, 100000), -r.randint(0, 9), 0, r.randint(0, 9) / 4, True, False, 1e3, 2.0, 5.0, 123456789012, 0.1, 1e-7, -0.0])
    values = {"price": number, "stock": lambda: r.randint(0, 40), "on": lambda: r.random() < .5, "plain": number}
    whole = lambda i: {"id": i, "t": f"thing {i % 97}", "c": i % 7} | {f: v() for f, v in values.items()}
    p.write("PATCH", "/indexes/i/settings", {"searchableAttributes": ["t"], "filterableAttributes": ["price", "stock", "on", "c"], "sortableAttributes": ["price", "stock", "on", "id"], "rankingRules": ["words", "sort"], "pagination": {"maxTotalHits": rows * 2}, "faceting": {"maxValuesPerFacet": 300}})
    documents, parts = [whole(i) for i in range(rows)], 1 if rows > BLOCK else 3
    for k in range(parts):
        p.write("POST", DOCUMENTS + "?primaryKey=id", documents[rows * k // parts:rows * (k + 1) // parts])
    busy = json.dumps([{"id": i, "t": f"word{i} thing{i % 91} more{i * 7 % 1009} text"} for i in range(12000)])
    rounds = 0

    def upload():
        kind = r.random()
        if kind < .86:
            part = [{"id": r.choice(hot) if r.random() < .6 else r.randrange(rows)} | {f: values[f]() for f in r.sample(list(values), r.randint(1, 3))} for _ in range(r.choice([1, 1, 3, 30, 200]))]
            if r.random() < .08:
                r.choice(part).update(r.choice([{"t": "other words"}, {"price": None}, {"price": [1, 2]}, {"price": "7"}, {"new": 3}, {"stock": {"net": 4}}, {"c": 9}]))
            return "PUT", DOCUMENTS, part
        if kind < .91:
            return "POST", DOCUMENTS, [whole(r.choice(hot)) for _ in range(2)]
        if kind < .96:
            return "POST", DOCUMENTS + "/delete-batch", [r.choice(hot)]
        return "PUT", DOCUMENTS, [{"id": "not valid!", "price": 3}, {"id": 1, "price": 4}]

    while (yield):
        rounds += 1
        hot = [r.randrange(rows + 3) for _ in range(12)]
        sent = [upload() for _ in range(r.choice([1, 5, 12, 40]))]
        # They wait behind a large upload to another index, so that many are written together.
        p.write("POST", "/indexes/busy/documents?primaryKey=id", busy, wait=False)
        for method, path, body in sent:
            last = p.ask(method, path, body)
        if r.random() < .25:
            time.sleep(r.random() * .05)
            for i in range(1, len(p.servers)):
                p.kill(i)
        for i, a in enumerate(last):
            p.finished(i, a["taskUid"])
        what = {"round": rounds, "seed": args.seed}
        p.differ(what | {"asked": "tasks"}, [[(t["status"], (t["error"] or {}).get("code")) for t in a["results"]] for a in p.ask("GET", f"/tasks?limit={len(sent)}")])
        # Prices that hardly another document has, from anywhere and from the last documents: these are in the later parts of a column.
        some = [d.get("price") for first in (r.randrange(rows - 60), rows - r.randint(61, rows // 20)) for d in p.servers[0][1].ask("GET", f"{DOCUMENTS}?limit=60&offset={first}&fields=price")["results"]]
        some = sorted({x for x in some if type(x) in (int, float) and abs(x) > 9})
        rare = [{"filter": f"price = {x}", "sort": ["id:asc"], "limit": 50} for x in r.sample(some, min(8, len(some)))]
        # Which of equal ones comes first is up to internal numbers, and those to what was written together. So all go by their id in the end.
        for q in (*rare, {"filter": "price = 5", "sort": ["id:asc"], "limit": 50}, {"filter": "price > 2 AND on = true", "sort": ["price:asc", "id:asc"], "limit": 200}, {"sort": ["price:desc", "stock:asc", "id:asc"], "limit": 300}, {"sort": ["on:asc", "price:asc", "id:asc"], "limit": 300}, {"facets": ["price", "stock", "on", "c"], "limit": 0}, {"q": "thing", "filter": "stock IN [3, 4]", "sort": ["stock:asc", "price:desc", "id:asc"], "limit": 100}):
            got = p.ask("POST", SEARCH, q)
            # A field that no document has any more is still named by sic, without values.
            counts = [{f: v for f, v in (a.get("facetDistribution") or {}).items() if v} for a in got]
            p.differ(what | q, [[repr(sorted(h.items())) for h in a["hits"]] + [repr([a.get("estimatedTotalHits"), sorted((f, sorted(v.items())) for f, v in c.items()), a.get("facetStats")])] for a, c in zip(got, counts)])
        if rounds % (4 if rows < 20000 else 12) == 1:
            p.differ(what | {"asked": "documents"}, [sorted((d["id"], repr(sorted(d.items()))) for d in a["results"]) for a in p.ask("GET", f"{DOCUMENTS}?limit={rows * 2}")])


def rivals(p, r, args):
    common = ["proximity", "proximity exactness", "proximity sort", "sort proximity", "typo proximity wordPosition", "proximity typo exactness", "proximity attributeRank typo", "proximity wordPosition typo"]
    while True:
        words = r.choice(["red map redmap reds mad re", "sun day sunday suns dry su", "red mad reds re"]).split()
        # So many equal records are ranked as sets, not one by one. In a tenth of the indexes nearly all have one of two values, with their words
        # far apart, and only a few have other values, or a word or two that the rest don't have.
        filled = r.random() < .1
        size = args.documents or (r.choice([5000, 6000, 9000]) if filled else r.randint(5, 90))
        few = set(r.sample(range(size), min(size, r.randint(8, 90)))) if filled else range(size)
        values, several, own = 2 + len(few) // r.choice([2, 4, 8]), r.choice([.3, .6, 1]), r.choice([1, 1, 2])
        rest, gap = r.sample(words, len(words) - r.choice([1, 1, 2])), " " + "gone " * r.choice([0, 2, 8, 8])
        text = lambda least, most, some=words, gap=" ": gap.join(r.choices(some, k=r.randint(least, most)))

        def document(i):
            d = {"id": i, "n": r.randrange(3), "title": text(0, 5)}
            if i not in few:
                return d | {"body": text(3, 7, rest, gap), "g": r.randrange(own) if r.random() < .8 else [r.randrange(own), r.randrange(own)]}
            g = [r.randrange(values) for _ in range(r.choice([0, 2, 2, 3, 5]))] if r.random() < several else r.randrange(values)
            return d | {"body": text(1, 5)} | ({"g": g} if r.random() < .88 else {})

        rules = ["words"] + r.choice(common).split()
        p.write("PATCH", "/indexes/i/settings", PATIENT | {"searchableAttributes": ["title", "body"], "filterableAttributes": ["g"], "sortableAttributes": ["n"], "rankingRules": rules, "typoTolerance": {"minWordSizeForTypos": {"oneTypo": 3, "twoTypos": 5}}})
        p.write("POST", DOCUMENTS + "?primaryKey=id", [document(i) for i in range(size)])
        for _ in range(200 if filled else 40):
            yield
            q = {"q": " ".join(r.choices(words, k=r.choice([2, 3, 3, 4, 5]))) + r.choice(["", " "]), "distinct": "g", "matchingStrategy": r.choice(["all", "all", "last"]), "showRankingScore": True, "attributesToRetrieve": ["id"], "limit": r.choice([12, 40] if filled else [1, 5, 12, 40, 100]), "offset": r.choice([0, 0, 0, 3])}
            if r.random() < (.9 if filled else .7):
                q["attributesToSearchOn"] = ["body" if filled else r.choice(["title", "body", "body"])]
            if "sort" in rules and r.random() < .5:
                q["sort"] = [r.choice(["n:asc", "n:desc"])]
            p.differ({"rankingRules": rules, "documents": size} | q, [scored(a) for a in p.ask("POST", SEARCH, q)])
        p.write("DELETE", "/indexes/i", None)


def main():
    kinds = {"distance": distance, "letter": letter, "uneven": uneven, "numbers": numbers, "rivals": rivals}
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=kinds)
    parser.add_argument("programs", nargs="+", metavar="PROGRAM", help="Meilisearch 1.60.1, then those to compare with it")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=60, help="how long to ask once the first documents are in. New indexes in between count")
    parser.add_argument("--documents", type=int)
    parser.add_argument("--distinct", type=float, default=.35)
    args = parser.parse_args()
    if len(args.programs) < 2:
        parser.error("name Meilisearch and at least one other program")
    if args.kind == "numbers" and args.documents is not None and args.documents < 1220:
        parser.error("numbers needs at least 1,220 documents")
    p = Programs(args.programs)
    noted, asked = None, 0
    try:
        # Each kind loads its documents up to the first yield, and then asks once for every time it's told to go on.
        steps = kinds[args.kind](p, random.Random(args.seed), args)
        noted, asked, end = next(steps), 0, time.monotonic() + args.seconds
        while time.monotonic() < end:
            noted, asked = steps.send(True), asked + 1
    except Gone as e:
        print(e)
    finally:
        p.stop()
    print(f"{args.kind}, seed {args.seed}: {asked} rounds" + "".join(f", {n} times {k}" for k, n in (noted or {}).items()))
    print("different: " + ", ".join(f"{name} {p.wrong[name]}" for name in p.names[1:]))
    return 1 if p.wrong else 0


if __name__ == "__main__":
    sys.exit(main())
