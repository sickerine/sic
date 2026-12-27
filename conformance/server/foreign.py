#!/usr/bin/env python3
"""Compares what foreign keys do in Meilisearch and in our server: filters about other indexes, and their documents in hits.

    foreign.py MEILISEARCH SIC [--rounds N] [--seed N] [--show N]

Each round makes new documents, foreign keys and settings, and sends the same requests to both, some with a key
that isn't for all indexes. The answers have to be equal, apart from times. Now and then they aren't when filters
about two other indexes are both wrong: Meilisearch names either, now one and now the other.
"""

import argparse
import http.client
import json
import random
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import Engine  # noqa: E402

MASTER = "masterkeymasterkey"
WORDS = "red green blue small 1 2 k3".split()
IDS = ["1", "2", "3", "k4", "k-5", 1, 2, 3, 6, "zz"]
ODD = IDS + [None, True, 1.5, "", " 1", "a b", -1, [], {}, "red"]
FIELDS = ["one", "many", "deep.key", "deep", "both.a", "id", "title"]


class Client:
    def __init__(self, program, folder):
        self.engine = Engine(program, folder, "--master-key", MASTER)
        self.connection = http.client.HTTPConnection("127.0.0.1", self.engine.port, timeout=60)

    def ask(self, method, path, body=None, key=MASTER):
        headers = {"Authorization": f"Bearer {key}"} | ({"Content-Type": "application/json"} if body is not None else {})
        self.connection.request(method, path, None if body is None else json.dumps(body), headers)
        response = self.connection.getresponse()
        text = response.read()
        return response.status, json.loads(text) if text else None

    def settle(self, method, path, body=None):
        status, task = self.ask(method, path, body)
        assert status == 202, (path, body, status, task)
        while True:
            found = self.ask("GET", f"/tasks/{task['taskUid']}")[1]
            if found["status"] not in ("enqueued", "processing"):
                return
            time.sleep(0.005)


def value(r):
    """What a field with keys may have."""
    return r.choice([
        lambda: r.choice(IDS), lambda: r.choice(ODD), lambda: [r.choice(IDS) for _ in range(r.randint(0, 4))], lambda: [r.choice(ODD) for _ in range(3)],
        lambda: {"key": r.choice(IDS)}, lambda: [{"key": r.choice(ODD)} for _ in range(2)], lambda: {"key": [r.choice(IDS), [r.choice(IDS)]], "a": r.choice(ODD)},
    ])()


def document(r, number, whole):
    out = {"id": number, "title": " ".join(r.choices(WORDS, k=3)), "year": r.randint(1, 5)}
    for name in ("one", "many", "deep", "both", "both.a", "deep.key"):
        if whole or r.random() < 0.6:
            out[name] = value(r)
    return out


def condition(r, joined, depth=0):
    """A filter, most often about an index that a field in `joined` leads to."""
    kind = r.random()
    if depth < 2 and kind < 0.3:
        return f"({condition(r, joined, depth + 1)} {r.choice(['AND', 'OR'])} {condition(r, joined, depth + 1)})"
    if depth < 3 and kind < 0.38:
        return f"NOT {condition(r, joined, depth + 1)}"
    if joined and kind < 0.8:
        inner = condition(r, [], 1) if r.random() < 0.97 else condition(r, joined)
        return f"_foreign({r.choice(joined if r.random() < 0.97 else FIELDS)}, {inner})"
    return r.choice([f"year {r.choice(['=', '>', '<='])} {r.randint(1, 5)}", f"title = '{r.choice(WORDS)}'", "year EXISTS", f"id IN [1, 2, {r.choice(IDS)}]", "nope = 1" if r.random() < 0.1 else "year > 2"])


def search(r, joined, many):
    out = {"q": r.choice(["", "", "red", "1", "k3 blue", "zz"])}
    if r.random() < 0.6:
        out["filter"] = condition(r, joined) if r.random() < 0.8 else [condition(r, joined), [condition(r, joined), condition(r, joined)]]
    if r.random() < 0.4:
        out["attributesToRetrieve"] = r.sample(["*", "id", "title", *FIELDS, "deep.key"], r.randint(1, 3))
    if r.random() < 0.5:
        out["attributesToHighlight"] = r.choice([["*"], ["title"], ["one", "many"], ["deep"]])
    if r.random() < 0.2:
        out["attributesToCrop"] = ["title:1", "one:1"]
        out["showMatchesPosition"] = True
    if r.random() < 0.2:
        out["showRankingScore"] = True
    if not many and r.random() < 0.3:
        out["limit"] = r.randint(0, 3)
    if not many and r.random() < 0.2:
        out["facets"] = ["year"]
    return out


def request(r, joined, uids):
    uid = r.choice(uids + ["books"] * 3)
    kind = r.random()
    if kind < 0.45:
        return "POST", f"/indexes/{uid}/search", search(r, joined[uid], False)
    if kind < 0.7:
        together = r.random() < 0.6
        asked = [r.choice(uids + ["books"] * 3 + (["none"] if r.random() < 0.1 else [])) for _ in range(r.randint(1, 3))]
        queries = [search(r, joined.get(u, []), together) | {"indexUid": u} for u in asked]
        return "POST", "/multi-search", {"queries": queries} | ({"federation": {}} if together else {})
    text = condition(r, joined[uid])
    if kind < 0.8:
        return "POST", f"/indexes/{uid}/documents/fetch", {"filter": text}
    if kind < 0.85:
        return "GET", f"/indexes/{uid}/documents?filter={quote(text)}", None
    if kind < 0.95:
        return "POST", f"/indexes/{uid}/facet-search", {"facetName": "title", "filter": text}
    return "POST", f"/indexes/{uid}/documents/{r.choice(['delete', 'edit'])}", {"filter": text + " AND _foreign(one, id = 1)"}


def plain(x):
    """An answer without what differs from one time to the next."""
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items() if k not in ("processingTimeMs", "requestUid")}
    return [plain(v) for v in x] if isinstance(x, (list, tuple)) else x


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("programs", nargs=2)
    options.add_argument("--rounds", type=int, default=5)
    options.add_argument("--requests", type=int, default=400)
    options.add_argument("--seed", type=int, default=1)
    options.add_argument("--show", type=int, default=5)
    options = options.parse_args()
    asked = wrong = failed = 0
    for seed in range(options.seed, options.seed + options.rounds):
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            both = [Client(program, folder) for program, folder in zip(options.programs, (one, two))]
            r = random.Random(seed)
            uids = ["books", "people", "places"]
            changes = []
            for uid in uids:
                # The first document has all fields, so that both engines know them in the same order.
                changes.append(("POST", f"/indexes/{uid}/documents?primaryKey=id", [document(r, n, n == 1) for n in ([1, 2, 3, "k4", "k-5", 6] if uid != "books" else range(1, 13))]))
                settings = {"filterableAttributes": ["title", "year", "id", *(FIELDS if uid == "books" else [])]}
                if r.random() < 0.3:
                    settings["displayedAttributes"] = r.sample(["id", "title", "one", "deep"], 2)
                if uid == "books" or r.random() < 0.5:
                    others = [u for u in uids] + (["none"] if r.random() < 0.1 else [])
                    settings["foreignKeys"] = [{"foreignIndexUid": r.choice(others), "fieldName": r.choice(FIELDS[:5])} for _ in range(r.randint(1, 5))]
                changes.append(("PATCH", f"/indexes/{uid}/settings", settings))
            joined = {uid: [k["fieldName"] for k in changes[2 * i + 1][2].get("foreignKeys", [])] for i, uid in enumerate(uids)}
            keys = [{"uid": f"00000000-0000-4000-8000-00000000000{n}", "actions": ["*"], "indexes": some, "expiresAt": None} for n, some in enumerate((["books"], ["books", "p*"]))]
            codes = []
            for client in both:
                client.ask("PATCH", "/experimental-features", {"foreignKeys": True, "editDocumentsByFunction": True})
                for change in changes:
                    client.settle(*change)
                codes.append([client.ask("POST", "/keys", key)[1]["key"] for key in keys])
            for n in range(options.requests):
                if n == options.requests * 9 // 10:
                    for client in both:
                        client.ask("PATCH", "/experimental-features", {"foreignKeys": False})
                wanted = request(r, joined, uids)
                key = r.choice([None] * 8 + [0, 1])
                answers = [plain(client.ask(*wanted, MASTER if key is None else code[key])) for client, code in zip(both, codes)]
                asked += 1
                failed += answers[0][0] >= 400
                if answers[0] != answers[1]:
                    wrong += 1
                    if wrong <= options.show:
                        print(f"seed {seed}, key {key}: {json.dumps(wanted)}\n  foreignKeys: {[c[2].get('foreignKeys') for c in changes[1::2]]}\n  meilisearch {json.dumps(answers[0])}\n  sic         {json.dumps(answers[1])}")
            for client in both:
                client.connection.close()
                client.engine.stop()
    print(f"{asked} requests, {failed} of them refused by Meilisearch, {wrong} answered differently")
    sys.exit(wrong > 0)


main()
