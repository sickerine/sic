#!/usr/bin/env python3
"""Sends the same requests to Meilisearch and to our server and compares the answers.

    compare.py MEILISEARCH SIC [--only PART_OF_A_PATH] [--rounds N] [--seed N] [--show N] [--key]

Both start on empty folders. First come the requests as they should be, then the same ones spoiled in
random ways: another value, a missing or misspelled field, a parameter too many, broken JSON, the wrong
content type. Status, headers and bodies have to be equal, apart from times, sizes and random names.
With --key both have a master key, and requests come with all kinds of keys.
"""

import argparse
import collections
import copy
import http.client
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from engine import free_port, matching  # noqa: E402

MASTER = "a-master-key-of-some-length"
MOVIES = [
    {"id": 1, "title": "Alien", "genres": ["Horror", "Sci-Fi"], "year": 1979, "rating": 8.5, "crew": {"director": "Scott"}},
    {"id": 2, "title": "Aliens", "genres": ["Action", "Sci-Fi"], "year": 1986, "rating": 8.4, "crew": {"director": "Cameron"}},
    {"id": 3, "title": "Brazil", "genres": ["Comedy"], "year": 1985, "rating": 7.9, "_geo": {"lat": 48.8, "lng": 2.3}},
    {"id": 4, "title": "The Thing", "overview": "An alien thing in the ice, with \"quotes\" & <b>tags</b>", "year": 1982, "genres": None},
    {"id": 5, "title": "Blade Runner", "overview": "A blade runner must pursue replicants", "year": 1982, "rating": 8.1},
]
SETTINGS = {
    "displayedAttributes": ["*"], "searchableAttributes": ["title", "overview", "crew"],
    "filterableAttributes": ["genres", "year", "rating", "_geo", {"attributePatterns": ["crew.*"], "features": {"facetSearch": True, "filter": {"equality": True, "comparison": False}}}],
    "sortableAttributes": ["year", "rating", "_geo"],
    "rankingRules": ["words", "typo", "proximity", "attributeRank", "sort", "wordPosition", "exactness", "year:desc"],
    "stopWords": ["the", "a"], "nonSeparatorTokens": ["#"], "separatorTokens": ["|"], "dictionary": ["J.R.R."],
    "synonyms": {"film": ["movie"], "scifi": ["sci-fi"]}, "distinctAttribute": None, "proximityPrecision": "byWord",
    "typoTolerance": {"enabled": True, "minWordSizeForTypos": {"oneTypo": 4, "twoTypos": 8}, "disableOnWords": ["brazil"], "disableOnAttributes": ["crew"], "disableOnNumbers": False},
    "faceting": {"maxValuesPerFacet": 10, "sortFacetValuesBy": {"*": "count"}}, "pagination": {"maxTotalHits": 500},
    "searchCutoffMs": 150, "localizedAttributes": [{"attributePatterns": ["title"], "locales": ["eng"]}],
    "facetSearch": True, "prefixSearch": "indexingTime",
}
SEARCH = {
    "q": "alien", "offset": 0, "limit": 3, "attributesToRetrieve": ["id", "title"], "attributesToCrop": ["overview"], "cropLength": 4,
    "cropMarker": "…", "attributesToHighlight": ["title"], "highlightPreTag": "<em>", "highlightPostTag": "</em>",
    "showMatchesPosition": True, "showRankingScore": True, "showRankingScoreDetails": True, "filter": "year > 1970",
    "sort": ["year:asc"], "distinct": "year", "facets": ["genres"], "matchingStrategy": "last", "attributesToSearchOn": ["title"],
    "rankingScoreThreshold": 0.1, "locales": ["eng"], "retrieveVectors": False,
}


def base():
    """The requests as they should be: method, path, parameters, body."""
    out = []

    def add(method, path, params=None, body=None):
        out.append((method, path, params or {}, body))

    add("GET", "/health")
    add("GET", "/")
    add("GET", "/version")
    add("POST", "/indexes", None, {"uid": "films", "primaryKey": "id"})
    add("PATCH", "/indexes/films/settings", None, SETTINGS)
    add("POST", "/indexes/films/documents", None, MOVIES)
    add("PUT", "/indexes/films/documents", {"primaryKey": "id"}, [{"id": 1, "seen": True}])
    add("POST", "/indexes/plain/documents", {"customMetadata": "mine"}, MOVIES)
    add("PUT", "/indexes/plain/documents", {"skipCreation": "true"}, [{"id": 9}])
    add("GET", "/indexes", {"offset": "0", "limit": "2"})
    add("GET", "/indexes/films")
    add("PATCH", "/indexes/films", None, {"primaryKey": "id"})
    add("GET", "/indexes/films/stats")
    add("GET", "/stats")
    add("GET", "/indexes/films/documents", {"offset": "1", "limit": "2", "fields": "id,title"})
    add("GET", "/indexes/films/documents", {"filter": "year > 1980", "sort": "year:desc"})
    add("GET", "/indexes/films/documents", {"ids": "1,3", "retrieveVectors": "true"})
    add("GET", "/indexes/films/documents/1", {"fields": "id,crew.director"})
    add("POST", "/indexes/films/documents/fetch", None, {"offset": 0, "limit": 2, "fields": ["title", "crew"], "filter": "genres = Horror", "ids": [1, "2"], "sort": ["year:asc"]})
    add("POST", "/indexes/films/documents/fetch", None, {"fields": ["*"]})
    add("POST", "/indexes/films/documents/fetch", None, {"ids": [[]], "filter": "genres"})
    add("POST", "/indexes/films/documents/fetch", None, {"ids": ["a b"], "sort": ["year"]})
    for name in SETTINGS:
        route = "/indexes/films/settings/" + re.sub("[A-Z]", lambda c: "-" + c[0].lower(), name)
        object_like = isinstance(SETTINGS[name], dict) and name != "synonyms"
        add("GET", route)
        add("PATCH" if object_like else "PUT", route, None, SETTINGS[name])
        add("DELETE", route)
        add("PATCH" if object_like else "PUT", route, None, SETTINGS[name])
    add("GET", "/indexes/films/settings")
    for q in ({}, {"q": "alien"}, {"q": "aliens thing"}, {"q": "alein", "page": 1, "hitsPerPage": 2}, {"q": "", "limit": 2, "offset": 1},
              {"q": "\"blade runner\" -thing"}, {"q": "th", "showRankingScore": True}, SEARCH):
        add("POST", "/indexes/films/search", None, q)
        add("POST", "/indexes/plain/search", None, q)
    add("GET", "/indexes/films/search", {"q": "alien", "limit": "2", "offset": "0", "attributesToRetrieve": "id,title", "showRankingScore": "true"})
    add("GET", "/indexes/films/search", {k: v if isinstance(v, str) else ",".join(v) if isinstance(v, list) else json.dumps(v) for k, v in SEARCH.items()})
    for fields in (["_geo", "title"], ["_vectors"], SETTINGS["searchableAttributes"]):
        add("PUT", "/indexes/films/settings/searchable-attributes", None, fields)
        add("POST", "/indexes/films/search", None, {"q": "alien", "attributesToSearchOn": ["nope"]})
    add("POST", "/multi-search", None, {"queries": [{"indexUid": "films", "q": "alien"}, {"indexUid": "plain", "q": "brazil", "limit": 1}]})
    add("POST", "/multi-search", None, {"federation": {"limit": 3, "offset": 0}, "queries": [{"indexUid": "films", "q": "alien"}, {"indexUid": "plain", "q": "brazil", "federationOptions": {"weight": 0.5}}]})
    add("POST", "/multi-search", None, {"federation": {}, "queries": [{"indexUid": "films", "q": "alien", "sort": []}, {"indexUid": "films", "sort": ["year:desc"]}]})
    add("POST", "/indexes/films/facet-search", None, {"facetName": "genres", "facetQuery": "sci", "q": "alien", "filter": "year > 1970"})
    add("POST", "/indexes/films/similar", None, {"id": 1, "embedder": "default", "limit": 2})
    add("GET", "/indexes/films/similar", {"id": "1", "embedder": "default"})
    add("POST", "/indexes/films/fields", None, {"offset": 0, "limit": 3, "filter": {"attributePatterns": ["t*"], "searchable": True}})
    add("DELETE", "/indexes/plain/documents/5")
    add("POST", "/indexes/plain/documents/delete-batch", None, [1, "2"])
    add("POST", "/indexes/films/documents/delete", None, {"filter": "year = 1985"})
    add("POST", "/indexes/films/documents/edit", None, {"function": "doc.seen = true", "filter": "year > 1980", "context": {"a": 1}})
    add("DELETE", "/indexes/plain/documents")
    add("GET", "/tasks", {"limit": "3", "from": "4", "statuses": "succeeded", "types": "documentAdditionOrUpdate", "indexUids": "films", "reverse": "false"})
    add("GET", "/tasks", {"uids": "1,2", "afterEnqueuedAt": "2020-01-01", "beforeStartedAt": "2100-01-01T00:00:00Z", "batchUids": "1", "canceledBy": "1"})
    add("GET", "/tasks/1")
    add("GET", "/tasks/1/documents")
    add("GET", "/batches", {"limit": "2", "statuses": "succeeded"})
    add("GET", "/batches/1")
    add("POST", "/tasks/cancel", {"statuses": "enqueued", "uids": "1"})
    add("DELETE", "/tasks", {"uids": "1000", "types": "indexCreation"})
    add("POST", "/swap-indexes", None, [{"indexes": ["films", "plain"], "rename": False}])
    add("POST", "/swap-indexes", None, [{"indexes": ["films", "plain"]}])
    add("GET", "/keys", {"limit": "3"})
    add("POST", "/keys", None, {"name": "a", "description": "b", "uid": "7b4f0f4a-0000-4000-8000-000000000001", "actions": ["search"], "indexes": ["films"], "expiresAt": "2100-01-01T00:00:00Z"})
    add("GET", "/keys/7b4f0f4a-0000-4000-8000-000000000001")
    add("PATCH", "/keys/7b4f0f4a-0000-4000-8000-000000000001", None, {"name": "c", "description": None})
    add("DELETE", "/keys/7b4f0f4a-0000-4000-8000-000000000001")
    add("GET", "/experimental-features")
    add("PATCH", "/experimental-features", None, {"metrics": True, "logsRoute": True, "containsFilter": True, "editDocumentsByFunction": True, "getTaskDocumentsRoute": True})
    add("PATCH", "/experimental-features", None, {"chatCompletions": True, "dynamicSearchRules": True, "compositeEmbedders": True, "multimodal": True, "foreignKeys": True})
    add("GET", "/webhooks")
    add("POST", "/webhooks", None, {"url": "http://127.0.0.1:1/hook", "headers": {"x-one": "two"}})
    add("GET", "/webhooks/7b4f0f4a-0000-4000-8000-000000000002")
    add("GET", "/dynamic-search-rules")
    add("POST", "/dynamic-search-rules", None, {"offset": 0, "limit": 2, "filter": {"active": True}})
    add("GET", "/chats")
    add("GET", "/chats/one/settings")
    add("PATCH", "/chats/one/settings", None, {"source": "openAi", "apiKey": "sk-abcdefgh", "prompts": {"system": "Be brief"}})
    add("DELETE", "/chats/one/settings")
    add("POST", "/export", None, {"url": "http://127.0.0.1:1", "indexes": {"none": {"filter": None}}})
    add("POST", "/logs/stderr", None, {"target": "info"})
    add("DELETE", "/logs/stream")
    add("GET", "/network")
    add("PATCH", "/network", None, {"self": "me", "remotes": {"me": {"url": "http://127.0.0.1:1"}}})
    add("POST", "/render-template", None, {"template": {"kind": "inlineDocumentTemplate", "inline": "{{doc.title}}"}, "input": {"kind": "indexDocument", "indexUid": "films", "id": "1"}})
    add("DELETE", "/indexes/films/settings")
    add("PATCH", "/indexes/films/settings", None, SETTINGS)
    add("DELETE", "/indexes/nothing")
    add("GET", "/nowhere")
    add("PUT", "/health")
    add("HEAD", "/health")
    add("OPTIONS", "/indexes")
    return out


VALUES = [None, True, False, 0, 1, -1, 3, 1.5, -0.0, 1e30, 2**64, 2**32, "", "x", "*", "films", "true", "0", "alien", "year", "year:asc", "é", " ", "a b", "_geo", "id",
          "doggo:asc", "year > 1", "2020-01-01T00:00:00Z", [], {}, [None], [1], ["*"], ["x"], [[]], [{}], {"a": 1}, {"*": 1}]
WORDS = ["", " ", "0", "1", "-1", "1.5", "true", "TRUE", "null", "*", "x", "x,y", ",", "1,,2", "films", "é", "%", "18446744073709551616", "[1]", "{\"a\":1}", "\"x\"", "year:asc", "year>1", "a:b:c", "2020-01-01"]


def places(v, path=()):
    """Every spot in a JSON value."""
    yield path
    if isinstance(v, dict):
        for k in v:
            yield from places(v[k], path + (k,))
    elif isinstance(v, list):
        for i in range(len(v)):
            yield from places(v[i], path + (i,))


def misspell(name, r):
    if not name:
        return "x"
    i = r.randrange(len(name))
    return r.choice([name[:i] + name[i + 1:], name[:i] + "x" + name[i:], name[:i] + name[i].swapcase() + name[i + 1:], name + "s"])


def spoil(value, r):
    """One random change in a JSON value."""
    value = copy.deepcopy(value)
    path = r.choice(list(places(value)))
    if not path:
        return r.choice(VALUES) if r.random() < 0.3 or not isinstance(value, dict) else dict(value, **{r.choice(["nope", "Q", "uid", "limits", "filterr"]): r.choice(VALUES)})
    inside = value
    for p in path[:-1]:
        inside = inside[p]
    what = r.random()
    if what < 0.6:
        inside[path[-1]] = copy.deepcopy(r.choice(VALUES))
    elif isinstance(inside, list):
        del inside[path[-1]]
    elif what < 0.75:
        del inside[path[-1]]
    else:
        inside[misspell(path[-1], r)] = inside.pop(path[-1])
    return value


def spoiled(request, r):
    """A request with something wrong, most likely."""
    method, path, params, body = request
    headers = {"content-type": "application/json"} if body is not None else {}
    data = None if body is None else json.dumps(body, ensure_ascii=r.random() < 0.5).encode()
    kind = r.random()
    if kind < 0.05:
        method = r.choice(["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"])
    elif kind < 0.15 and "/" in path[1:]:
        parts = path.split("/")
        i = r.randrange(1, len(parts))
        parts[i] = r.choice(["", "x", "a%20b", "%2F", "é", "Films", "films", "1", "*", "99999999999", misspell(parts[i], r)])
        path = "/".join(parts)
    elif body is not None and kind < 0.75:
        for _ in range(r.choice([1, 1, 1, 2])):
            body = spoil(body, r)
        data = json.dumps(body, ensure_ascii=r.random() < 0.5).encode()
    elif body is not None and kind < 0.9:
        i = r.randrange(len(data) + 1)
        data = r.choice([data[:i], data + b"x", data[:i] + r.choice([b",", b"}", b"]", b"\"", b"\xff", b"\\", b"\n", b"0", b"-"]) + data[i:], b"", b" ", b"\n" + data])
    elif body is not None:
        headers = r.choice([{}, {"content-type": ""}, {"content-type": "text/plain"}, {"content-type": "application/json; charset=utf-8"}, {"content-type": "text/csv"},
                            {"content-type": "application/x-ndjson"}, {"content-type": "Application/JSON"}, {"content-type": "nonsense"},
                            {"content-type": "application/json+foo"}, {"content-type": "application/vnd.api+json"},
                            {"content-type": "application/json; charset"}, {"content-type": 'application/json; charset="broken'}])
    else:
        params = dict(params)
        if params and r.random() < 0.8:
            name = r.choice(list(params))
            if r.random() < 0.7:
                params[name] = r.choice(WORDS)
            else:
                params[misspell(name, r)] = params.pop(name)
        else:
            params[r.choice(["nope", "limit", "offset", "q", "from"])] = r.choice(WORDS)
    return method, path, params, data, headers


class Server:
    def __init__(self, command, folder, key):
        self.port = free_port()
        args = ["--http-addr", f"127.0.0.1:{self.port}", "--db-path", folder + "/data", "--dump-dir", folder + "/dumps", "--snapshot-dir", folder + "/snapshots",
                "--no-analytics", "--max-indexing-threads", "2"] + (["--master-key", MASTER] if key else [])
        self.process = subprocess.Popen([command, *matching(command)] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=folder)
        self.connection = None
        for _ in range(100):
            time.sleep(0.05)
            try:
                if self.ask("GET", "/health")[0] == 200:
                    return
            except OSError:
                pass
        raise SystemExit(f"{command} doesn't answer")

    def ask(self, method, path, params=None, data=None, headers=None):
        url = path + ("?" + urllib.parse.urlencode(params) if params else "")
        url = urllib.parse.quote(url, safe="/?&=%+*:,;~!$'()@[]")
        for attempt in (0, 1):
            if self.connection is None:
                self.connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
            try:
                self.connection.request(method, url, body=data, headers=headers or {})
                answer = self.connection.getresponse()
                body = answer.read()
                break
            except (http.client.HTTPException, OSError):
                self.connection.close()
                self.connection = None
                if attempt or self.process.poll() is not None:
                    raise
        return answer.status, {k.lower(): v for k, v in answer.getheaders()}, body

    def settle(self, uid, headers):
        """Waits for a task, and says whether it ended."""
        for _ in range(5000):
            status, _, body = self.ask("GET", f"/tasks/{uid}", headers=headers)
            if status != 200 or json.loads(body)["status"] not in ("enqueued", "processing"):
                return True
            time.sleep(0.004)
        return False


def sends(data):
    """Whether an export has documents to send. Meilisearch tries a server that isn't there for ever, and does nothing else meanwhile."""
    try:
        body = json.loads(data or b"")
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    names = body.get("indexes")
    return names is None or isinstance(names, dict) and any("*" in name for name in names)


PLAIN = [
    (r'"\d{4}-\d\d-\d\dT[^"]*Z"', '"TIME"'), (r'"PT[^"]*S"', '"DURATION"'), (r'"requestUid":"[^"]*"', '"requestUid":"ID"'),
    (r'"processingTimeMs":\d+', '"processingTimeMs":0'), (r'"(\w*(?:[dD]atabaseSize|DbSize|DocumentSize|[iI]ndexSize))":(\d+|"[^"]*")', r'"\1":0'),
    (r'"commit(Sha|Date)":"[^"]*"', r'"commit\1":""'), (r'"key":"[0-9a-f]{64}"', '"key":"KEY"'),
    (r',"internalDatabaseSizes":\{[^{}]*\}', ""),
    (r'"(progressTrace|writeChannelCongestion|embedderRequests|batchStrategy)":("[^"]*"|\{[^{}]*\})', r'"\1":0'),
    (r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", "UUID"),
]
HEADERS = ["content-type", "allow", "vary", "access-control-allow-origin", "content-encoding", "location"]


def plain(answer):
    status, headers, body = answer
    text = body.decode("utf-8", "replace")
    for pattern, by in PLAIN:
        text = re.sub(pattern, by, text)
    # Webhooks are in the order of their random ids.
    hooks = re.findall(r'\{"uuid":"UUID".*?\}\}', text)
    if len(hooks) > 1:
        text = text.replace(",".join(hooks), ",".join(sorted(hooks)))
    return status, {h: headers.get(h) for h in HEADERS}, text


def main():
    p = argparse.ArgumentParser()
    p.add_argument("meilisearch")
    p.add_argument("sic")
    p.add_argument("--only", default="")
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--show", type=int, default=20)
    p.add_argument("--key", action="store_true")
    o = p.parse_args()
    r = random.Random(o.seed)
    folders = [tempfile.mkdtemp(prefix="sic-compare-") for _ in range(2)]
    servers = []
    agree, total = collections.Counter(), collections.Counter()
    shown = collections.Counter()
    try:
        for command, folder in zip((o.meilisearch, o.sic), folders):
            servers.append(Server(command, folder, o.key))
        wanted = [q for q in base() if o.only in q[1]]
        setup = [q for q in base() if q[0] in ("POST", "PATCH", "PUT") and q[1] in ("/indexes", "/indexes/films/settings", "/indexes/films/documents", "/indexes/plain/documents")]
        plan = [(q, False) for q in (base() if not o.only else setup + wanted)]
        for _ in range(o.rounds):
            plan += [(q, True) for q in wanted]
            plan += [(q, False) for q in setup]
        for request, bad in plan:
            if bad:
                method, path, params, data, headers = spoiled(request, r)
            else:
                method, path, params, body = request
                data = None if body is None else json.dumps(body).encode()
                headers = {"content-type": "application/json"} if data else {}
            if request[1] == "/export" and sends(data):
                continue
            if o.key:
                auth = r.choice([MASTER] * 6 + ["", "wrong", None]) if bad else MASTER
                if auth is not None:
                    headers["authorization"] = "Bearer " + auth
            answers = []
            for s in servers:
                try:
                    answers.append(s.ask(method, path, params, data, headers))
                except Exception as e:
                    answers.append((0, {}, repr(e).encode()))
                    if s.process.poll() is not None:
                        raise SystemExit(f"stopped with {s.process.returncode} at {method} {path} {params} {data}")
            if answers[0][0] == 202:
                for s, a in zip(servers, answers):
                    if a[0] == 202 and b"taskUid" in a[2]:
                        if not s.settle(json.loads(a[2])["taskUid"], headers):
                            raise SystemExit(f"a task doesn't end: {method} {path} {params} {data}")
            # Numbers of tasks stay in step only if both have had as many.
            promised = [a[0] in (200, 202) and b'{"taskUid"' in a[2] for a in answers]
            if promised[0] != promised[1]:
                servers[promised[0]].ask("DELETE", "/indexes/nothing", headers=headers)
            theirs, ours = map(plain, answers)
            route = f"{request[0]} {request[1]}"
            total[route] += 1
            if theirs == ours:
                agree[route] += 1
                continue
            if "isn't there yet" in ours[2]:
                shown["(not there yet)"] += 1
                continue
            shown[route] += 1
            if shown[route] <= 3 and sum(1 for x in shown if shown[x]) <= o.show:
                print(f"--- {method} {path} {params or ''} {headers or ''}\n    {(data or b'')[:400].decode('utf-8', 'replace')}")
                same = next((i for i, (x, y) in enumerate(zip(theirs[2], ours[2])) if x != y), min(len(theirs[2]), len(ours[2])))
                for name, x in (("theirs", theirs), ("ours  ", ours)):
                    print(f"  {name} {x[0]} { {h: x[1][h] for h in HEADERS if theirs[1][h] != ours[1][h]} } ...{x[2][max(0, same - 80):same + 220]}")
    finally:
        for s in servers:
            s.process.terminate()
            s.process.wait()
        for f in folders:
            shutil.rmtree(f, ignore_errors=True)
    for route in total:
        if agree[route] < total[route]:
            print(f"{agree[route]:5}/{total[route]:<5} {route}")
    print(f"{sum(agree.values())} of {sum(total.values())} agree; {shown['(not there yet)']} ask for something that isn't there yet")


if __name__ == "__main__":
    sys.exit(main())
