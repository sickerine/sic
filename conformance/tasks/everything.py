#!/usr/bin/env python3
"""Moves a Meilisearch that uses everything it has over to sic with a dump, and back, and compares all there is.

    everything.py MEILISEARCH SIC [--searches N] [--seed N] [--keep FOLDER]

Meilisearch gets indexes whose settings are all other than the default, documents with odd values, places, vectors of its
own and from a service, foreign keys, rules, chats, a network, keys, webhooks and tasks of every outcome. Then sic and
another Meilisearch start from its dump, and two more from the dump that sic makes of it. Everything that can be asked is,
with thousands of searches, some with keys and tenant tokens. At last each server has to use the secrets that no answer
shows: one stand-in for all services notes who asks it for what. It must not be asked for anything during a start, since
that costs money elsewhere. What sic answers otherwise than the first server is printed, with what the other Meilisearch says.
"""

import argparse
import base64
import datetime
import gzip
import hashlib
import hmac
import http.client
import http.server
import json
import random
import shutil
import signal
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from both import KEY, Server
from moving import report

WORDS = "red green blue small large old new house garden river stone café Straße naïve C++ 日本 東京都 don't".split()
PLACES = [("Paris", 48.85, 2.35), ("Lyon", 45.76, 4.84), ("Tokyo", 35.68, 139.69), ("Quito", -0.18, -78.47), ("Suva", -18.14, 178.44), ("Apia", -13.83, -171.76)]
ODD = [
    0, -0.0, 1, -1, 1.0, 1.5, 0.1, 1e-7, 1e21, 1e300, -1e300, 5e-324, 1 / 3, 2**31, 2**53, 2**53 + 1, 2**63 - 1, 2**63, 2**64 - 1, -(2**63), True, False, None,
    "", " ", "a", "é", "e\u0301", "\u0000", "\u001f", "\u2028", "\ufeff", "\U0001f600", "\\", "\"", "/", "<b>&amp;</b>", "null", "true", "1", "1e3", "2026-12-28T00:00:00Z", "x" * 70_000, "word " * 3000, "א ב", "a\r\n\tb",
    [], {}, [[]], [{}], [None], [1, "1", 1.0, True], [[1, [2, [3]]]], {"": ""}, {"": {"": 1}}, {"a.b": 1, "a": {"b": 2}}, {"a": [{"b": 1}, {"b": [2, 3]}]}, {"z": 1, "a": 2, "m": {"z": 1, "a": 2}},
]
NAMES = ["odd", "odd_ä", "odd key", "odd.dot", "odd\"q", "odd\n", "Odd", "odd$", "odd-1", "_odd", "odd" * 40, ""]


class Outside:
    """The services that servers ask: an embedder, webhooks, a chat model and another server of a network."""

    def __init__(self, reply=None):
        self.asked, self.lock = [], threading.Lock()
        outside = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def body(self):
                if self.headers.get("Transfer-Encoding") != "chunked":
                    return self.rfile.read(int(self.headers.get("Content-Length") or 0))
                out = b""
                while size := int(self.rfile.readline(), 16):
                    out += self.rfile.read(size)
                    self.rfile.readline()
                self.rfile.readline()
                return out

            def do_POST(self):
                body = self.body()
                body = gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
                kind, answer = "application/json", {}
                if self.path == "/embed":
                    texts = json.loads(body)["texts"]
                    answer, body = {"rows": [vector(t) for t in texts]}, "\n".join(sorted(texts)).encode()
                elif self.path.endswith("/chat/completions"):
                    kind = "text/event-stream"
                    piece = {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Yes."}, "finish_reason": None}]}
                    answer = f"data: {json.dumps(piece)}\n\ndata: [DONE]\n\n"
                elif self.path.endswith("search"):
                    answer = {"hits": [], "processingTimeMs": 0, "limit": 20, "offset": 0, "estimatedTotalHits": 0}
                sent = (answer if isinstance(answer, str) else json.dumps(answer)).encode()
                with outside.lock:
                    secrets = {k: v for k, v in self.headers.items() if k.lower() in ("authorization", "openai-organization", "openai-project") or k.lower().startswith("x-mine")}
                    outside.asked.append((self.path, sorted((k.lower(), v) for k, v in secrets.items()), body.decode()))
                self.send_response(reply(self.path) if reply else 200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(sent)))
                self.end_headers()
                self.wfile.write(sent)

            do_GET = do_PATCH = do_PUT = do_POST

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *_: None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def told(self):
        """What was asked since the last time."""
        with self.lock:
            asked, self.asked = self.asked, []
        return asked


def vector(text):
    return [b / 128 - 1 for b in hashlib.blake2b(text.encode(), digest_size=3).digest()]


def documents(r):
    # Of vectors that are the same Meilisearch loses some, and of a document with several often the nearest. Only `served` has those.
    some, out = lambda: [r.uniform(-1, 1) for _ in range(3)], []
    for i in range(300):
        d = {"id": i, "title": " ".join(r.choices(WORDS, k=r.randint(1, 5))), "text": " ".join(r.choices(WORDS, k=r.randint(0, 30))), "tags": r.sample(["a", "b", "Ç", "d e"], r.randint(0, 3)),
             "price": r.choice([1, 2.5, 3, 10, None, "3"]), "by": r.choice(["ann", "bob", 3, ["ann", 3], "nobody", None]), "deep": {"name": r.choice(WORDS), "n": r.randint(0, 5)}, "group": r.choice([1, 2, "x", None])}
        if r.random() < 0.2:
            del d["price"]
        if r.random() < 0.7:
            d["_vectors"] = {"own": r.choice([some(), some(), some(), None, []])}
        if r.random() < 0.2:
            d.setdefault("_vectors", {})["served"] = r.choice([{"embeddings": some(), "regenerate": False}, {"embeddings": [some(), some()], "regenerate": False}, None])
        out.append(d)
    # The first name comes from another alphabet's order, so that the order of fields counts.
    out += [{"zz": n, "id": f"odd-{n}", NAMES[n % len(NAMES)]: v, "title": "odd"} for n, v in enumerate(ODD)]
    return out + [{"id": "x" * 511, "title": "a long id"}, {"id": "-_", "title": "a short id"}, {"title": "id comes last", "id": 2**53 + 1}, {"id": 4001, **{f"field_{n}": n for n in range(500)}}]


def settings(outside):
    """Two indexes, in which each setting is other than the default at least once."""
    template = "{{doc.title}} of {{doc.deep.name | upcase}}"
    embedders = {
        "own": {"source": "userProvided", "dimensions": 3},
        "bits": {"source": "userProvided", "dimensions": 3, "binaryQuantized": True, "distribution": {"mean": 0.4, "sigma": 0.2}},
        "served": {"source": "rest", "url": f"{outside.url}/embed", "apiKey": "secret-of-embedder", "dimensions": 3, "documentTemplate": template, "documentTemplateMaxBytes": 300, "headers": {"x-mine": "yes"},
                   "request": {"texts": ["{{text}}", "{{..}}"]}, "response": {"rows": ["{{embedding}}", "{{..}}"]}},
    }
    one = {
        "displayedAttributes": ["title", "id", "tags", "price", "deep", "by", "zz", *NAMES[:4]], "searchableAttributes": ["title", "text", "tags", "deep.name", "odd"],
        "filterableAttributes": ["tags", "price", "by", "id", "group", {"attributePatterns": ["deep.*", "odd*"], "features": {"facetSearch": False, "filter": {"equality": True, "comparison": True}}}],
        "sortableAttributes": ["price", "title", "id"], "foreignKeys": [{"foreignIndexUid": "people", "fieldName": "by"}],
        "rankingRules": ["sort", "words", "typo", "attributeRank", "proximity", "wordPosition", "exactness", "price:desc"], "stopWords": ["of", "old"], "nonSeparatorTokens": ["#", "+"], "separatorTokens": ["é", "&sep;"],
        "dictionary": ["J. R. R.", "C++"], "synonyms": {"house": ["home", "large garden"], "café": ["bistro"]}, "distinctAttribute": "group", "proximityPrecision": "byAttribute",
        "typoTolerance": {"enabled": True, "minWordSizeForTypos": {"oneTypo": 3, "twoTypos": 6}, "disableOnWords": ["river"], "disableOnAttributes": ["tags"], "disableOnNumbers": True},
        "wordPosition": {"enabled": False}, "faceting": {"maxValuesPerFacet": 7, "sortFacetValuesBy": {"*": "count", "tags": "alpha"}}, "pagination": {"maxTotalHits": 150}, "embedders": embedders, "searchCutoffMs": 60_000,
        "localizedAttributes": [{"attributePatterns": ["title"], "locales": ["jpn", "eng"]}, {"attributePatterns": ["te*"], "locales": ["fra"]}], "facetSearch": False, "prefixSearch": "disabled",
        "chat": {"description": "What's sold", "documentTemplate": "{{doc.title}}!", "documentTemplateMaxBytes": 99, "searchParameters": {"limit": 3, "sort": ["price:asc"], "hybrid": {"embedder": "own", "semanticRatio": 0.3}}},
    }
    two = {
        "filterableAttributes": ["*", "deep.n"], "sortableAttributes": ["price", "deep.n"], "rankingRules": ["words", "typo"], "typoTolerance": {"enabled": False}, "embedders": {"own": embedders["own"]},
        "faceting": {"sortFacetValuesBy": {"price": "count"}}, "synonyms": {"red": ["blue"]},
    }
    return one, two


def fill(s, outside, r):
    def ask(*request, status=300):
        code, answer = s.ask(*request)
        if code >= status:
            sys.exit(f"{request[:2]} gave {answer}")
        return answer

    features = ask("GET", "/experimental-features")
    ask("PATCH", "/experimental-features", {k: k != "legacySearch" for k in features})
    one, two = settings(outside)
    everything = documents(r)
    ask("POST", "/indexes", {"uid": "people", "primaryKey": "key"})
    ask("POST", "/indexes/people/documents", [{"key": k, "name": f"{k} {w}", "age": n} for n, (k, w) in enumerate(zip(["ann", "bob", 3, "eve"], WORDS))])
    ask("PATCH", "/indexes/people/settings", {"filterableAttributes": ["name", "age"]})
    ask("PATCH", "/indexes/one/settings", one)
    ask("POST", "/indexes/one/documents", everything)
    ask("POST", "/indexes/two/documents?primaryKey=id", [{k: v for k, v in d.items() if k != "_vectors"} | ({"_vectors": {"own": d["_vectors"]["own"]}} if "own" in d.get("_vectors", {}) else {}) for d in reversed(everything)])
    ask("PATCH", "/indexes/two/settings", two)
    ask("PATCH", "/indexes/places/settings", {"filterableAttributes": ["_geo"], "sortableAttributes": ["_geo"]})
    ask("POST", "/indexes/places/documents", [{"placeId": n, "name": name, "_geo": {"lat": lat, "lng": str(lng) if n % 2 else lng}} for n, (name, lat, lng) in enumerate(PLACES)] + [{"placeId": 9, "name": "nowhere", "_geo": None}])
    ask("PATCH", "/indexes/shapes/settings", {"filterableAttributes": ["_geojson"]})
    ask("POST", "/indexes/shapes/documents", [{"id": x, "_geojson": {"type": "Polygon", "coordinates": [[[x, 0], [x + 5, 0], [x + 5, 5], [x, 5], [x, 0]]]}} for x in (0, 20, 40)])
    ask("POST", "/indexes", {"uid": "bare"})
    # Tasks of every kind and outcome.
    ask("POST", "/indexes/two/documents", [{"no": "id"}])
    ask("POST", "/indexes/two/documents", [{"id": "a b"}])
    ask("PATCH", "/indexes/nowhere", {"primaryKey": "x"})
    ask("DELETE", "/indexes/nowhere")
    ask("PATCH", "/indexes/two/settings", {"rankingRules": ["words"], "distinctAttribute": None})
    ask("PATCH", "/indexes/two/settings", {"rankingRules": ["words", "typo"]})
    ask("POST", "/indexes/two/documents/delete", {"filter": "deep.n = 5"})
    ask("POST", "/indexes/two/documents/delete-batch", [1, "2", "none"])
    ask("DELETE", "/indexes/two/documents/7")
    ask("POST", "/indexes/two/documents/edit", {"filter": "deep.n = 4", "function": "doc.more = `${doc.title}${context.more}`", "context": {"more": " edited"}})
    ask("PUT", "/indexes/two/documents?customMetadata=mine", [{"id": 8, "more": {"nested": [1, 2.5, None]}}])
    ask("PUT", "/indexes/two/documents?skipCreation=true", [{"id": 90_000, "never": 1}])
    ask("POST", "/indexes/temporary/documents", [{"id": 1}])
    ask("PATCH", "/indexes/temporary", {"uid": "renamed"})
    ask("POST", "/swap-indexes", [{"indexes": ["renamed", "bare"]}])
    ask("DELETE", "/indexes/bare")
    ask("POST", "/indexes", {"uid": "bare"})
    ask("POST", "/indexes/two/documents/edit", {"filter": "deep.n = 3", "function": "doc.title += nothing"})
    ask("POST", "/indexes/people/compact")
    ask("POST", "/indexes/nowhere/compact")
    ask("POST", "/snapshots")
    ask("POST", "/export", {"url": outside.url, "indexes": {"none*": {}}})
    ask("POST", "/export", {"url": outside.url, "indexes": {"sha*": {"filter": "_geojson EXISTS"}, "people": {"overrideSettings": True}}})
    s.settle()
    # The queue is busy with the first, so that there's something to cancel.
    ask("PUT", "/indexes/one/documents", everything)
    for n in range(3):
        ask("POST", "/indexes/two/documents", [{"id": f"canceled-{n}"}])
    ask("POST", "/tasks/cancel?indexUids=two&statuses=enqueued")
    s.settle()
    later, past = ((datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30, seconds=n)).strftime("%Y-%m-%dT%H:%M:%SZ") for n in (0, 9))
    keys = [{"actions": ["search"], "indexes": ["one"], "expiresAt": later}, {"actions": ["*"], "indexes": ["*"], "expiresAt": None}, {"actions": ["documents.*", "tasks.get"], "indexes": ["t*"], "expiresAt": past},
            {"actions": ["search"], "indexes": ["*"], "expiresAt": None, "uid": "6062abda-a5aa-4414-ac91-ecd7944c0f8d"}, {"actions": ["indexes.*", "settings.get", "stats.get"], "indexes": ["one", "bare"], "expiresAt": None}]
    for n, key in enumerate(keys):
        ask("POST", "/keys", {"name": None if n == 1 else f"key {n}", "description": "ümlaut \"quoted\"", **key})
    ask("PATCH", f"/keys/{keys[3]['uid']}", {"name": "renamed"})
    ask("POST", "/webhooks", {"url": f"{outside.url}/hook", "headers": {"x-mine": "secret-of-hook", "authorization": "Bearer hook"}})
    for uid, more in (("helper", {"source": "openAi", "apiKey": "secret-of-chat", "baseUrl": f"{outside.url}/v1", "orgId": "org", "projectId": "project", "prompts": {"system": "Be kind."}}), ("other", {"source": "mistral", "apiKey": "abcdefghijkl"})):
        ask("PATCH", f"/chats/{uid}/settings", more)
    ask("PATCH", "/network", {"self": "me", "remotes": {"me": {"url": "http://127.0.0.1:9"}, "far": {"url": outside.url, "searchApiKey": "secret-of-far", "writeApiKey": "written"}}})
    ask("PATCH", "/dynamic-search-rules/pins", {"description": "first", "precedence": 1, "conditions": {"query": {"words": "red"}}, "actions": {"pin": [{"indexUid": "one", "id": "3", "position": 0}, {"id": "odd-4", "position": 2}]}})
    # For a word that no document has: with `byAttribute`, Meilisearch lets the scaled documents change the proximity of two words in the others.
    ask("PATCH", "/dynamic-search-rules/scales", {"active": True, "conditions": {"time": {"start": "2020-01-01T00:00:00Z"}, "query": {"words": "scaled"}}, "actions": {"scale": [{"weight": 1.7, "filter": "deep.n = 2"}, {"weight": 0.2, "ids": ["4", "5"]}]}})
    ask("PATCH", "/dynamic-search-rules/asleep", {"active": False, "conditions": {"query": {"isEmpty": True}}, "actions": {"pin": [{"id": "9", "position": 0}]}})
    s.settle()
    # All of it did what it should, or this would compare less than it says.
    plain, kept = ask("GET", "/indexes/bare/settings"), ask("GET", "/indexes/one/settings")
    if same := [k for k in plain if plain[k] == kept[k]]:
        sys.exit(f"these settings are still the default: {same}")
    kinds = {(t["type"], t["status"]) for t in rows(s, "tasks")}
    print(f"{len(kinds)} kinds of tasks and outcomes: {', '.join(sorted(f'{a} {b}' for a, b in kinds))}")


def rows(s, what):
    out, at = [], ""
    while at is not None:
        page = s.ask("GET", f"/{what}?limit=500{at}")[1]
        out += page["results"]
        at = f"&from={page['next']}" if page["next"] is not None else None
    return out


def token(key, uid, rules, **more):
    part = lambda x: base64.urlsafe_b64encode(json.dumps(x).encode()).rstrip(b"=")
    text = part({"alg": "HS256", "typ": "JWT"}) + b"." + part({"searchRules": rules, "apiKeyUid": uid, **more})
    return (text + b"." + base64.urlsafe_b64encode(hmac.new(key.encode(), text, hashlib.sha256).digest()).rstrip(b"=")).decode()


def ask_as(s, key, method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=300)
    c.request(method, path, None if body is None else json.dumps(body), {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    a = c.getresponse()
    out = a.status, json.loads(a.read() or b"null")
    c.close()
    return tidy(out)


def tidy(answer):
    """Leaves out what's another each time."""
    if isinstance(answer, dict):
        # When a token is too old, the message says what time it is.
        answer = {k: v.split(" and we're now")[0] if k == "message" else v for k, v in answer.items()}
        return {k: tidy(v) for k, v in answer.items() if k not in ("processingTimeMs", "requestUid", "queryUid")}
    return [tidy(x) for x in answer] if isinstance(answer, (list, tuple)) else answer


def condition(r):
    one = lambda: r.choice(["tags = a", "tags IN [b, 'ç']", "price > 2", "price 1 TO 3", "price IS NULL", "price NOT EXISTS", "by = ann", "by != 3", "deep.n >= 3", "odd EXISTS", "odd IS EMPTY", "odd = true", "odd > 9007199254740992", "id < 40",
                            "title CONTAINS red", "deep.name STARTS WITH s", "_foreign(by, age > 0)", "NOT group = x"])
    return one() if r.random() < 0.6 else f"{one()} {r.choice(['AND', 'OR'])} ({one()} OR {one()})"


def search(r, federated=False):
    q = {"q": r.choice(["", " ".join(r.choices(WORDS, k=r.randint(1, 3))), " ".join(r.choices([w[:3] for w in WORDS] + ["hose", "gardn", "home", "odd", "bistro", "Strasse", "large garden"], k=2)), f'"{r.choice(WORDS)} {r.choice(WORDS)}"', f"{r.choice(WORDS)} -{r.choice(WORDS)}"])}
    if r.random() < 0.4:
        q["filter"] = condition(r)
    if r.random() < 0.3:
        q["sort"] = [r.choice(["price:asc", "price:desc"])]
    if r.random() < 0.3:
        q |= {"hybrid": {"embedder": "own", "semanticRatio": r.choice([0.3, 0.7, 1])}, "vector": [r.uniform(-1, 1) for _ in range(3)]}
    if r.random() < 0.3:
        q |= {"showRankingScore": True, "showRankingScoreDetails": True}
    if r.random() < 0.2:
        q["matchingStrategy"] = r.choice(["all", "frequency"])
    if r.random() < 0.2:
        q |= {"attributesToHighlight": ["*"], "attributesToCrop": ["text", "title"], "cropLength": 4, "showMatchesPosition": True}
    if r.random() < 0.2:
        q["attributesToRetrieve"] = r.choice([["title"], ["*"], ["deep.name", "odd"]])
    if r.random() < 0.1:
        q["retrieveVectors"] = True
    if not federated:
        if r.random() < 0.3:
            q["facets"] = r.choice([["tags", "price"], ["*"], ["deep.n"]])
        if r.random() < 0.2:
            q["distinct"] = r.choice(["price", "deep.n"])
        q |= r.choice([{"limit": 5}, {"offset": 3}, {"page": 2, "hitsPerPage": 7}, {"limit": 200}, {}])
    return q


def request(r):
    """A random question about what the documents say."""
    way, uid = r.random(), r.choice(["one", "one", "two"])
    if way < 0.7:
        return "POST", f"/indexes/{uid}/search", search(r)
    if way < 0.8:
        return "POST", "/multi-search", {"federation": {"limit": 15}, "queries": [{"indexUid": uid, **search(r, True)}, {"indexUid": "two", "federationOptions": {"weight": 0.8}, **search(r, True)}]}
    if way < 0.85:
        return "POST", "/indexes/two/facet-search", {"facetName": r.choice(["tags", "title", "price", "deep.name"]), "facetQuery": r.choice([None, "a", "r", "s", "É"]), "q": r.choice(["", "red"])}
    if way < 0.9:
        return "POST", f"/indexes/{uid}/similar", {"id": r.randrange(300), "embedder": "own", "limit": 5, "showRankingScore": True}
    if way < 0.905:
        return "POST", "/indexes/one/search", {"q": f"{r.choice(WORDS)} scaled", "showRankingScoreDetails": True, "limit": 200}
    if way < 0.91:
        west = r.choice([-9, 11, 31])
        return "POST", "/indexes/shapes/search", {"filter": f"_geoBoundingBox([9, {west + 18}], [-3, {west}])"}
    if way < 0.95:
        point = f"{r.uniform(-60, 60):.3f}, {r.uniform(-180, 180):.3f}"
        return "POST", "/indexes/places/search", r.choice([{"sort": [f"_geoPoint({point}):{r.choice(['asc', 'desc'])}"]}, {"filter": f"_geoRadius({point}, {r.randrange(10**7)})"}])
    return "POST", f"/indexes/{uid}/documents/fetch", {"filter": condition(r), "limit": 100, "retrieveVectors": True}


def seen(s, seed, searches):
    """Everything that a server answers."""
    r, out = random.Random(seed), {}
    for what in ("tasks", "batches"):
        for x in rows(s, what):
            out[f"{what} {x['uid']}"] = x
    paths = ["/keys?limit=100", "/webhooks", "/experimental-features", "/indexes?limit=100", "/network", "/chats", "/chats/helper/settings", "/chats/other/settings"]
    stats = s.ask("GET", "/stats")[1]["indexes"]
    for uid in stats:
        out[f"stats of {uid}"] = {k: v for k, v in stats[uid].items() if "Size" not in k}
        paths += [f"/indexes/{uid}", f"/indexes/{uid}/settings", f"/indexes/{uid}/documents?limit=1000&retrieveVectors=true"]
        out[f"fields of {uid}"] = tidy(s.ask("POST", f"/indexes/{uid}/fields", {"limit": 1000}))
    for path in paths:
        out[path] = s.ask("GET", path)
    out["rules"] = s.ask("POST", "/dynamic-search-rules", {})
    for _ in range(searches):
        q = request(r)
        out[f"{q[1]} {json.dumps(q[2])}"] = tidy(s.ask(*q))
    keys = out["/keys?limit=100"][1]["results"]
    for n, key in enumerate(keys):
        for method, path in (("POST", "/indexes/one/search"), ("POST", "/indexes/two/search"), ("GET", "/indexes/two/documents?limit=1"), ("GET", "/tasks?limit=1&statuses=failed"), ("GET", "/indexes"), ("GET", "/indexes/one/settings"), ("GET", "/keys?limit=1"), ("GET", "/stats")):
            code, answer = ask_as(s, key["key"], method, path, {"limit": 2} if method == "POST" else None)
            out[f"{method} {path} with key {n}"] = code, answer if code >= 400 else None
        for m, rules in enumerate((["*"], ["one"], {"t*": {"filter": "deep.n = 1"}}, {"one": {"filter": ["tags = a", "price > 1"]}, "two": None}, {"people": {}}, [])):
            for uid in ("one", "two"):
                out[f"a search of {uid} with key {n} and rules {m}"] = ask_as(s, token(key["key"], key["uid"], rules), "POST", f"/indexes/{uid}/search", {"q": "red"})
        out[f"an old token of key {n}"] = ask_as(s, token(key["key"], key["uid"], ["*"], exp=1), "POST", "/indexes/one/search", {})
    return out


def used(s, outside):
    """What the services are asked for when everything with a secret is used."""
    outside.told()
    # Before anything changes: which of several equally frequent values it's told is up to how the documents came in.
    c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=60)
    c.request("POST", "/chats/helper/chat/completions", json.dumps({"model": "m", "stream": True, "messages": [{"role": "user", "content": "Hello?"}]}), {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    a = c.getresponse()
    answers = [(a.status, a.read().decode())]
    s.ask("POST", "/indexes/one/documents", [{"id": 1, "title": "changed", "deep": {"name": "x"}}, {"id": "new", "title": "new", "deep": {"name": "y"}}])
    s.settle()
    answers += [
        ask_as(s, KEY, "POST", "/indexes/one/search", {"q": "changed", "hybrid": {"embedder": "served", "semanticRatio": 1}, "filter": "id = new"}),
        ask_as(s, KEY, "POST", "/multi-search", {"federation": {}, "queries": [{"indexUid": "one", "q": "red", "federationOptions": {"remote": "far"}}]}),
    ]
    time.sleep(0.5)
    asked = {}
    for path, secrets, body in outside.told():
        if path == "/hook":
            body = [{k: v for k, v in json.loads(x).items() if k in ("type", "status", "indexUid", "details", "error")} for x in body.splitlines()]
        elif path != "/embed":
            body = tidy(json.loads(body))
            if path.endswith("search"):
                # Meilisearch also names everything that is as by default.
                body = [{k: q.get(k) for k in ("indexUid", "q")} for q in body["queries"]]
        asked[f"a request to {path}, {len([k for k in asked if path in k])}"] = [secrets, body]
    return {f"use {n}": x for n, x in enumerate(answers)} | asked


def dump(s, to):
    task = s.ask("POST", "/dumps")[1]["taskUid"]
    s.settle()
    told = s.ask("GET", f"/tasks/{task}")[1]
    if told["status"] != "succeeded":
        sys.exit(f"no dump: {told}")
    return Path(shutil.move(s.folder / "dumps" / f"{told['details']['dumpUid']}.dump", to)).resolve()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("meilisearch", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("sic", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("--searches", type=int, default=2000)
    p.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    p.add_argument("--keep", type=Path)
    o = p.parse_args()
    root, outside, servers = o.keep or Path(tempfile.mkdtemp()), Outside(), []
    root.mkdir(exist_ok=True)
    print(f"seed {o.seed}", flush=True)

    def start(program, name, *more):
        servers.append(Server(program, root / name, *more))
        servers[-1].settle()
        return servers[-1]

    def moved(path, since, first):
        """Both start from a dump, and ours is compared with `first`. Returns them, and what they answer."""
        both = []
        # What the last server tells its webhook about the dump may come late.
        time.sleep(0.5)
        outside.told()
        for program, name in ((o.sic, "sic"), (o.meilisearch, "Meilisearch")):
            both.append(start(program, f"{name} from {path.stem}", "--import-dump", str(path)))
            if asked := outside.told():
                print(f"{name} asked its services {len(asked)} times while it started from {path.stem}: {json.dumps(asked)[:600]}")
        with ThreadPoolExecutor() as pool:
            a, b = pool.map(lambda s: seen(s, o.seed, o.searches), both)
        return *both, a, b, report(first, a, b, since)

    bad = 0
    try:
        s = start(o.meilisearch, "first")
        fill(s, outside, random.Random(o.seed))
        first, since = seen(s, o.seed, o.searches), time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
        there = dump(s, root / "there.dump")
        ours, theirs, a, b, wrong = moved(there, since, first)
        bad += wrong
        back = dump(ours, root / "back.dump")
        print("\nWith secrets")
        bad += report(used(s, outside), used(ours, outside), used(theirs, outside), since)
        print("\nBack again")
        *_, returned, wrong = moved(back, since, a)
        bad += wrong
        print("\nBack again, Meilisearch from sic's dump beside the first one")
        for what in returned.keys() - b.keys():
            if returned[what]["type"] == "dumpCreation":
                del returned[what]
        # What a dump of Meilisearch itself doesn't bring over either isn't ours.
        bad += report(first, returned, b, since, "back")
    finally:
        for s in servers:
            if s.process.poll() is None:
                s.stop(signal.SIGKILL)
        if not o.keep:
            shutil.rmtree(root, ignore_errors=True)
    print(f"{bad} answers are sic's own")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
