#!/usr/bin/env python3
"""Compares what keys and tenant tokens may do in Meilisearch and sic.

    keys.py MEILISEARCH SIC [--rounds N] [--seed N] [--show N]

Every round makes random keys with the same uids in both, which have to come out with the same codes,
and asks for all kinds of things with keys, tenant tokens and broken tokens. Status and body have to be equal.
"""

import argparse
import base64
import hashlib
import hmac
import http.client
import json
import random
import re
import tempfile
import time
import uuid
from pathlib import Path

from both import KEY, Server
from compare import search_ids

ACTIONS = """* *.get search documents.* documents.add documents.get documents.delete indexes.* indexes.create indexes.get
indexes.update indexes.delete indexes.swap indexes.compact tasks.* tasks.cancel tasks.delete tasks.get tasks.compact settings.* settings.get
settings.update stats.* stats.get metrics.* metrics.get dumps.* dumps.create snapshots.* snapshots.create version keys.create
keys.get keys.update keys.delete experimental.get experimental.update export network.get network.update chatCompletions
chats.* chats.get chats.delete chatsSettings.* chatsSettings.get chatsSettings.update webhooks.get webhooks.update webhooks.delete webhooks.create webhooks.*
fields.post dynamicSearchRules.* dynamicSearchRules.get dynamicSearchRules.create dynamicSearchRules.update dynamicSearchRules.delete""".split()
INDEXES = ["films", "films-old", "books", "none"]
PATTERNS = ["*", "films", "films*", "films-*", "books", "b*", "none", "x*"]
TIMES = r'"(enqueuedAt|startedAt|finishedAt|createdAt|updatedAt|duration|lastUpdate)":("[^"]*"|null)'


def part(value):
    data = value if isinstance(value, bytes) else (value if isinstance(value, str) else json.dumps(value, separators=(",", ":"))).encode()
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def token(code, claims, hash="HS256", head=None):
    message = part(head or {"alg": hash, "typ": "JWT"}) + "." + part(claims)
    kind = {"HS384": hashlib.sha384, "HS512": hashlib.sha512}.get(hash, hashlib.sha256)
    return message + "." + part(hmac.new(code.encode(), message.encode(), kind).digest())


def key(r):
    now = time.time()
    when = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(s))
    expiry = [None, None, when(now + 86400), when(now + 2), "2099-01-01X00:00:00Z",
              "2099-01-01T12:13:14.123400000+05:30", "2099-01-01T12:13:14.1234567899Z"]
    return {"uid": str(uuid.UUID(int=r.getrandbits(128), version=4)), "name": r.choice([None, "a name"]), "actions": r.sample(ACTIONS, r.choice([1, 1, 2, 3])) if r.random() < 0.8 else ["search"],
            "indexes": r.sample(PATTERNS, r.choice([1, 1, 2])), "expiresAt": r.choice(expiry)}


def rules(r):
    rule = lambda: r.choice([None, {}, {"filter": "n = 1"}, {"filter": ["n > 1", ["n < 5", "n = 9"]]}, {"filter": "n ="}, {"filter": "nothing = 1"}, {"filter": None}, {"filter": 3}, {"other": 1}])
    return r.choice([lambda: ["*"], lambda: r.sample(PATTERNS, 2), lambda: {p: rule() for p in r.sample(PATTERNS, r.choice([1, 2, 3]))},
                     lambda: {r.choice(PATTERNS): rule()}, lambda: r.choice([[], {}, None, "films", 1, ["a b"], {"a b": None}, {"films": 1}, [1], {"films": []}, ["**"], ["f*s"]])])()


def tenant(r, keys):
    k = r.choice(keys)
    now = int(time.time())
    claims = {"searchRules": rules(r), "apiKeyUid": r.choice([k["uid"]] * 8 + [k["uid"].replace("-", ""), "{" + k["uid"] + "}"]), "exp": r.choice([None, now + 3600, now + 7200])}
    if r.random() < 0.3:
        claims.update(r.choice([{"exp": now - 100}, {"exp": now + 0.5}, {"exp": "soon"}, {"exp": -1}, {"exp": True}, {"apiKeyUid": "x"}, {"apiKeyUid": str(uuid.UUID(int=5))}, {"apiKeyUid": 1}, {"apiKeyUid": None}, {"more": 1}, {"aud": "x"}, {"aud": []}, {"aud": 5}, {"aud": None}]))
    if r.random() < 0.1:
        claims.pop(r.choice(list(claims)))
    items = list(claims.items())
    r.shuffle(items)
    claims = dict(items)
    hash = r.choice(["HS256"] * 4 + ["HS384", "HS512"])
    t = token(k["key"], claims, hash)
    if r.random() < 0.2:
        t = r.choice([lambda: token("wrong", claims), lambda: token(k["key"], claims, head={"alg": "none"}), lambda: token(k["key"], claims, head={"alg": "RS256"}), lambda: token(k["key"], claims, head={"typ": "JWT"}),
                      lambda: token(k["key"], claims, head={"alg": "HS1"}), lambda: token(k["key"], "[1]"), lambda: token(k["key"], "{"), lambda: token(k["key"], b"\xff"), lambda: "a.b.c", lambda: "..", lambda: t + "x", lambda: t[:-3],
                      lambda: t.replace(".", ".!", 1), lambda: t + ".x", lambda: t.rsplit(".", 1)[0], lambda: token(k["key"], [])])()
    return t


def request(r, keys):
    i = r.choice(INDEXES)
    k = r.choice(keys)
    return r.choice([
        ("GET", f"/indexes/{i}/search?q=a", None), ("POST", f"/indexes/{i}/search", {"filter": r.choice([None, "n = 1", ["n = 2"]])}), ("POST", f"/indexes/{i}/facet-search", {"facetName": "n"}),
        ("POST", "/multi-search", {"queries": [{"indexUid": x, "q": ""} for x in r.sample(INDEXES, 2)]}), ("POST", "/multi-search", {"federation": {}, "queries": [{"indexUid": x} for x in r.sample(INDEXES[:3], 2)]}),
        ("GET", f"/indexes/{i}/documents", None), ("GET", f"/indexes/{i}/documents/1", None), ("POST", f"/indexes/{i}/documents/fetch", {"limit": 2}), ("DELETE", f"/indexes/{i}/documents/77", None),
        ("GET", "/indexes", None), ("GET", f"/indexes/{i}", None), ("PATCH", f"/indexes/{i}", {}), ("GET", f"/indexes/{i}/settings", None), ("GET", f"/indexes/{i}/settings/stop-words", None), ("PUT", f"/indexes/{i}/settings/stop-words", []),
        ("GET", f"/indexes/{i}/stats", None), ("GET", "/stats", None), ("GET", "/tasks", None), ("GET", f"/tasks?indexUids={i}", None), ("GET", f"/tasks/{r.randrange(8)}", None), ("GET", f"/batches/{r.randrange(4)}", None),
        ("GET", "/batches", None), ("GET", "/version", None), ("GET", "/keys", None), ("GET", f"/keys/{k['uid']}", None), ("GET", f"/keys/{k['key']}", None), ("PATCH", f"/keys/{k['uid']}", {"name": "new"}), ("GET", "/experimental-features", None),
        ("GET", "/webhooks", None), ("GET", "/network", None), ("GET", "/chats", None), ("POST", "/swap-indexes", [{"indexes": [i, "none"]}]), ("POST", "/tasks/cancel?uids=1", None), ("DELETE", "/tasks?uids=9999", None), 
        ("POST", f"/indexes/{i}/fields", {}), ("GET", "/dynamic-search-rules", None), ("POST", "/dynamic-search-rules", {}), ("GET", "/health", None), ("POST", "/indexes", {"uid": i}), ("GET", f"/indexes/{i}/similar?id=1&embedder=x", None)])


class Pair:
    def __init__(self, programs, folder):
        self.servers = [Server(p, Path(folder) / str(n)) for n, p in enumerate(programs)]
        self.connections = [http.client.HTTPConnection("127.0.0.1", s.port, timeout=60) for s in self.servers]

    def ask(self, method, path, body, bearer):
        out = []
        for c in self.connections:
            headers = {"Content-Type": "application/json"} if body is not None else {}
            if path == "/multi-search":
                headers["Meili-Include-Metadata"] = "true"
            if bearer is not None:
                headers["Authorization"] = f"Bearer {bearer}"
            c.request(method, path, None if body is None else json.dumps(body), headers)
            a = c.getresponse()
            out.append((a.status, a.read().decode()))
        return out

    def settle(self):
        for s in self.servers:
            s.settle()


def plain(answer, path):
    status, text = answer
    if path == "/multi-search" and status == 200:
        body = json.loads(text)
        search_ids(body)
        text = json.dumps(body, separators=(",", ":"), sort_keys=True)
    text = re.sub(TIMES, r'"\1":""', text)
    text = re.sub(r"we're now `\d+`", "we're now", text)
    text = re.sub(r'"(processingTimeMs|databaseSize|usedDatabaseSize|indexSize|usedIndexSize|rawDocumentDbSize|avgDocumentSize)":\d+', r'"\1":0', text)
    text = re.sub(r'"(requestUid|commitSha|commitDate)":"[^"]*"', r'"\1":""', text)
    text = re.sub(r',"sicVersion":"[^"]*"', "", text)
    # The keys that are there from the start have random uids.
    text = re.sub(r'("name":"Default [^{}]*?"key":)"[^"]*","uid":"[^"]*"', r'\1"","uid":""', text)
    if path.startswith("/batches") and status == 200:
        text = re.sub(r'"(progressTrace|writeChannelCongestion|internalDatabaseSizes)":\{[^{}]*\},?', "", text)
    return status, text


def main():
    o = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    o.add_argument("meilisearch", type=lambda p: Path(p).expanduser().resolve())
    o.add_argument("sic", type=lambda p: Path(p).expanduser().resolve())
    o.add_argument("--rounds", type=int, default=5)
    o.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    o.add_argument("--requests", type=int, default=1500)
    o.add_argument("--show", type=int, default=20)
    o = o.parse_args()
    asked = different = 0
    for n in range(o.rounds):
        r = random.Random(f"{o.seed} {n}")
        with tempfile.TemporaryDirectory() as folder:
            pair = Pair([o.meilisearch, o.sic], folder)

            def compare(method, path, body, bearer, note=""):
                nonlocal asked, different
                answers = pair.ask(method, path, body, bearer)
                asked += 1
                a, b = (plain(x, path) for x in answers)
                if a != b:
                    different += 1
                    if different <= o.show:
                        at = max(0, next((i for i, (x, y) in enumerate(zip(a[1], b[1])) if x != y), 0) - 150)
                        print(f"{method} {path} {json.dumps(body)} {note}\n  Meilisearch {a[0]} {a[1][at:at + 500]}\n  sic         {b[0]} {b[1][at:at + 500]}")
                return answers[0]

            keys = []
            for name in INDEXES[:3]:
                compare("PATCH", f"/indexes/{name}/settings", {"filterableAttributes": ["n"]}, KEY)
                pair.settle()
                compare("POST", f"/indexes/{name}/documents", [{"id": i, "n": i, "a": "a"} for i in range(6)], KEY)
                pair.settle()
            # A working tenant request every round, including queries of one index with different filters.
            owner = {**key(r), "indexes": ["films"], "actions": ["search"], "expiresAt": None}
            status, text = compare("POST", "/keys", owner, KEY)
            if status == 201:
                k = json.loads(text)
                keys.append(k)
                bearer = token(k["key"], {"apiKeyUid": k["uid"], "searchRules": {"films": {"filter": "n >= 2"}}})
                queries = [{"indexUid": "films", "filter": f} for f in ("n < 4", ["n >= 3", "n < 5"])]
                compare("POST", "/multi-search", {"queries": queries}, bearer)
                for merge in (False, True):
                    federation = {"facetsByIndex": {"films": ["n"]}, "distinct": "n"}
                    if merge:
                        federation["mergeFacets"] = {"maxValuesPerFacet": 2}
                    compare("POST", "/multi-search", {"queries": queries, "federation": federation}, bearer)
                queries[1]["filter"] = "n ="
                compare("POST", "/multi-search", {"queries": queries}, bearer)
                queries[1]["federationOptions"] = {"queryPosition": 8}
                compare("POST", "/multi-search", {"queries": queries, "federation": {}}, bearer)
            for _ in range(14):
                status, text = compare("POST", "/keys", key(r), KEY)
                if status == 201:
                    keys.append(json.loads(text))
            first = [json.loads(t)["results"] for _, t in pair.ask("GET", "/keys?limit=100", None, KEY)]
            hide = lambda all: [{**k, "uid": "", "key": "", "createdAt": "", "updatedAt": ""} if k["uid"] not in {x["uid"] for x in keys} else {**k, "createdAt": "", "updatedAt": ""} for k in all]
            asked += 1
            if hide(first[0]) != hide(first[1]):
                different += 1
                print("lists of keys differ", *map(json.dumps, map(hide, first)), sep="\n  ")
            for _ in range(o.requests):
                bearer, note = r.choice([lambda: (r.choice(keys)["key"], "key"), lambda: (tenant(r, keys), "tenant"), lambda: (tenant(r, keys), "tenant"), lambda: r.choice([(None, "nothing"), ("", "empty"), ("wrong", "wrong"), (KEY, "master")])])()
                owner = next((k for k in keys if k["key"] == bearer), None)
                if note == "tenant":
                    note = bearer + " " + " ".join(base64.urlsafe_b64decode(p + "===").decode("utf-8", "replace") if set(p) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_") and len(p) % 4 != 1 else p for p in bearer.split(".")[:2])
                elif owner:
                    note = json.dumps({f: owner[f] for f in ("actions", "indexes", "expiresAt")})
                method, path, body = request(r, keys)
                compare(method, path, body, bearer, note)
                if method != "GET":
                    pair.settle()
            for s in pair.servers:
                s.stop()
    print(f"seed {o.seed}: {asked} answers, {different} differ")


if __name__ == "__main__":
    main()
