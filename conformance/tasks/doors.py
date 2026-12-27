#!/usr/bin/env python3
"""Compares who is let in where: every route with a key for every action, in Meilisearch and sic.

    doors.py MEILISEARCH SIC [--show N] [--part N/M]

There is a key for each action and each kind of `*`, for all indexes and for some, keys with two actions, and tenant
tokens of them. Each asks every route, about an index it's for and one it isn't for. Status and error have to be equal,
and the names of the indexes that an answer has. The same is done without any key, with wrong ones, and with servers
that have no master key. Those that sic lets in and Meilisearch doesn't are listed first.
"""

import argparse
import collections
import contextlib
import http.client
import itertools
import json
import re
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import both
from keys import ACTIONS, token

NOBODY = "00000000-0000-4000-8000-000000000000"
# Read, and written to. A pattern `film*` is for two of them.
READ, WRITTEN = ("films", "books"), ("filmnew", "booknew")
NAMES = re.compile(r'"(films|books|filmnew|booknew)"')
SCOPES = (["*"], ["films", "filmnew"], ["film*"], ["books"])
RULES = (["*"], ["films", "filmnew"], {"film*": {"filter": "n = 1"}}, {"books": None}, [])


class Bare(both.Server):
    """A server without a master key."""

    def start(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        self.log = open(self.folder / "output", "ab")
        self.process = subprocess.Popen([str(self.program), "--db-path", "data", "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics"],
                                        cwd=self.folder, stdout=self.log, stderr=self.log, start_new_session=True)
        self.wait()


def kebab(name):
    return re.sub("[A-Z]", lambda c: "-" + c[0].lower(), name)


def routes(settings, tools):
    """Every route, first those that only read."""
    out = []
    for i in READ:
        at = f"/indexes/{i}"
        out += [("GET", at + end, None) for end in ("", "/search?q=a", "/documents", "/documents/1", "/stats", "/settings", "/similar?id=1&embedder=x")]
        out += [("POST", at + end, body) for end, body in (
            ("/search", {}), ("/facet-search", {"facetName": "n"}), ("/similar", {"id": 1, "embedder": "x"}), ("/documents/fetch", {}), ("/fields", {}), ("/documents/edit", {}),
            ("/documents/delete", {}), ("/documents/delete-batch", {}))]
        out += [("GET", f"/tasks?indexUids={i}", None), ("GET", f"/batches?indexUids={i}", None), ("POST", "/render-template", {"template": {"kind": "documentTemplate", "indexUid": i, "embedder": "x"}}),
                ("POST", "/multi-search", {"queries": [{"indexUid": i}]}), ("POST", "/multi-search", {"federation": {}, "queries": [{"indexUid": i}]})]
        for tool in tools:
            arguments = {"indexUid": i, "uid": i, "facetName": "n", "queries": [{"indexUid": i}]}
            out.append(("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}))
    out += [("GET", path, None) for path in (
        "/", "/health", "/version", "/stats", "/indexes", "/keys", f"/keys/{NOBODY}", "/tasks", "/tasks/0", "/tasks/1", "/tasks/0/documents", "/tasks/stream", "/batches", "/batches/0", "/batches/1",
        "/batches/stream", "/experimental-features", "/webhooks", f"/webhooks/{NOBODY}", "/network", "/metrics", "/chats", "/chats/x", "/chats/x/settings", "/dynamic-search-rules/x", "/nowhere")]
    out += [("POST", path, body) for path, body in (
        ("/multi-search", {"queries": [{"indexUid": i} for i in READ]}), ("/multi-search", {"federation": {}, "queries": [{"indexUid": i} for i in READ]}), ("/render-template", {}),
        ("/render-template", {"template": {"kind": "inlineDocumentTemplate", "inline": "x"}}), ("/dynamic-search-rules", {}), ("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}),
        ("/keys", {}), ("/webhooks", {}), ("/logs/stderr", {}), ("/logs/stream", {"mode": 5}), ("/export", {}), ("/network/control", {}), ("/chats/x/chat/completions", {}),
        ("/tasks/cancel", None), ("/indexes", {}), ("/swap-indexes", {}))]
    # From here on something may change.
    for i in WRITTEN:
        at = f"/indexes/{i}"
        out += [("POST", "/indexes", {"uid": i}), ("PATCH", at, {}), ("POST", at + "/documents", [{"id": 1}]), ("PUT", at + "/documents", [{"id": 1}]), ("DELETE", at + "/documents/1", None),
                ("POST", at + "/documents/delete-batch", [1]), ("POST", at + "/documents/delete", {"filter": "n = 1"}), ("POST", at + "/documents/edit", {"function": "doc.n = 1"}),
                ("DELETE", at + "/documents", None), ("PATCH", at + "/settings", {}), ("POST", at + "/compact", None), ("DELETE", at + "/settings", None),
                ("POST", "/tasks/cancel?indexUids=" + i, None), ("DELETE", "/tasks?uids=999999&indexUids=" + i, None)]
        for name, value in settings.items():
            path = f"{at}/settings/{kebab(name)}"
            out += [("GET", path, None), ("PATCH" if isinstance(value, dict) and name != "synonyms" else "PUT", path, value), ("DELETE", path, None)]
        out.append(("DELETE", at, None))
    out += [("POST", "/swap-indexes", [{"indexes": pair}]) for pair in (["filmnew", "films"], ["filmnew", "booknew"], ["booknew", "books"])]
    out += [("PATCH", f"/keys/{NOBODY}", {}), ("DELETE", f"/keys/{NOBODY}", None), ("DELETE", "/tasks?uids=999999", None), ("POST", "/tasks/cancel?uids=999999", None),
            ("PATCH", "/experimental-features", {}), ("PATCH", f"/webhooks/{NOBODY}", {}), ("DELETE", f"/webhooks/{NOBODY}", None), ("PATCH", "/network", {}), ("DELETE", "/logs/stream", None),
            ("PATCH", "/chats/x/settings", {}), ("DELETE", "/chats/x/settings", None), ("DELETE", "/chats/x", None), ("PATCH", "/dynamic-search-rules/x", {}),
            ("DELETE", "/dynamic-search-rules/x", None), ("DELETE", "/dynamic-search-rules", None), ("POST", "/dumps", None), ("POST", "/snapshots", None)]
    return out


class Pair:
    def __init__(self, options, folder, kind):
        self.pool = ThreadPoolExecutor(2)
        self.servers = list(self.pool.map(lambda n: kind([options.meilisearch, options.sic][n], Path(folder) / str(n)), range(2)))
        self.connections = [None, None]

    def one(self, n, method, path, body, bearer):
        stream = method == "GET" and path.endswith("/stream")
        for again in (True, False):
            if not self.connections[n]:
                self.connections[n] = http.client.HTTPConnection("127.0.0.1", self.servers[n].port, timeout=10)
            if stream:
                self.connections[n].timeout = 0.3
                self.connections[n].close()
            headers = {"Content-Type": "application/json"} if body is not None else {}
            if bearer is not None:
                headers["Authorization"] = f"Bearer {bearer}"
            try:
                self.connections[n].request(method, path, None if body is None else json.dumps(body), headers)
                answer = self.connections[n].getresponse()
                if stream and answer.status == 200:
                    raise TimeoutError
                return answer.status, answer.getheader("content-type"), answer.read().decode(errors="replace")
            except (OSError, http.client.HTTPException) as error:
                self.connections[n].close()
                self.connections[n] = None
                if stream and isinstance(error, TimeoutError):
                    # Whoever is let in waits for something to happen.
                    return 200, "", ""
                if isinstance(error, TimeoutError):
                    return 0, "", "no answer"
                if not again:
                    raise

    def ask(self, *request):
        return list(self.pool.map(lambda n: self.one(n, *request), range(2)))

    def settle(self):
        list(self.pool.map(both.Server.settle, self.servers))

    def stop(self):
        for connection in self.connections:
            if connection:
                connection.close()
        for server in self.servers:
            server.stop()


def seen(answer):
    """What an answer tells about who may do what."""
    status, _, text = answer
    if status >= 400:
        with contextlib.suppress(ValueError):
            error = json.loads(text)
            return status, error.get("code"), re.sub(r"we're now `\d+`|`[0-9a-f-]{36}`", "", error.get("message", ""))
        return status, text[:200]
    # A tool tells its failures with a 200.
    failed = re.search(r'"isError":true|"error":\{"code":(-?\d+)', text)
    return status, failed[0] if failed else "", sorted(set(NAMES.findall(text.replace("\\", ""))))


def main():
    o = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    o.add_argument("meilisearch", type=lambda p: Path(p).expanduser().resolve())
    o.add_argument("sic", type=lambda p: Path(p).expanduser().resolve())
    o.add_argument("--show", type=int, default=40)
    o.add_argument("--part", default="1/1", help="only every Mth key, beginning with the Nth")
    o = o.parse_args()
    part, parts = map(int, o.part.split("/"))
    asked, found, keys_made = 0, collections.OrderedDict(), 0

    def compare(pair, who, bearer, some):
        nonlocal asked
        for method, path, body in some:
            real, ours = (seen(answer) for answer in pair.ask(method, path, body, bearer))
            asked += 1
            if real != ours:
                refused = lambda x: x[0] in (401, 403)
                kind = "LETS IN MORE" if refused(real) and not refused(ours) else "shuts out" if refused(ours) and not refused(real) else "differs"
                found.setdefault((kind, method, re.sub("films|filmnew|books|booknew", "*", path), str(real)[:160], str(ours)[:160]), []).append((who, path, body))

    with tempfile.TemporaryDirectory() as folder:
        pair = Pair(o, folder, both.Server)
        master = lambda *request: pair.ask(*request, both.KEY)
        features = json.loads(master("GET", "/experimental-features", None)[0][2])
        master("PATCH", "/experimental-features", {name: True for name in features})
        for name in READ:
            master("PATCH", f"/indexes/{name}/settings", {"filterableAttributes": ["n"]})
            master("POST", f"/indexes/{name}/documents", [{"id": i, "n": i, "a": "a"} for i in range(4)])
            pair.settle()
        settings = json.loads(master("GET", "/indexes/films/settings", None)[0][2])
        listed = json.loads(master("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})[0][2] or "{}")
        tools = [tool["name"] for tool in (listed.get("result") or {}).get("tools", [])]
        all_routes = routes(settings, tools)
        print(len(all_routes), "routes and bodies,", len(tools), "tools", flush=True)

        number = itertools.count()
        def key(actions, indexes, ends=None):
            nonlocal keys_made
            n = next(number)
            if n % parts != part - 1 and not ends:
                return None
            new = {"uid": str(uuid.UUID(int=n + 1, version=4)), "actions": actions, "indexes": indexes, "expiresAt": ends}
            compare(pair, f"the new key {actions} {indexes}", both.KEY, [("POST", "/keys", new)])
            codes = [json.loads(text).get("key") for _, _, text in pair.ask("GET", f"/keys/{new['uid']}", None, both.KEY)]
            assert codes[0] == codes[1] or None in codes, codes
            keys_made += 1
            return None if None in codes else (new["uid"], codes[0])

        def everything(who, bearer):
            pair.settle()
            compare(pair, who, bearer, all_routes)

        for who, bearer in ((("master", both.KEY), ("nobody", None), ("an empty key", ""), ("a wrong key", "wrong")) if part == 1 else ()):
            everything(who, bearer)
        ends = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 2))
        old = key(["*"], ["*"], ends)
        for action in ACTIONS:
            for indexes in SCOPES:
                if made := key([action], indexes):
                    everything(f"{action} for {indexes}", made[1])
        # Some routes ask for two, and tokens are only good for searching, whatever else their key may do.
        pairs = [["settings.get", "documents.get"], ["settings.*", "documents.*"], ["search", "documents.*"], ["search", "*.get"], ["chatCompletions", "search"], ["indexes.*", "documents.add"], ["tasks.*", "indexes.get"]]
        for actions in [*pairs, ["search"], ["chatCompletions"], ["*"], ["*.get"], ["documents.*"], ["settings.get"], ["indexes.get"]]:
            for indexes in SCOPES:
                if made := key(actions, indexes):
                    if len(actions) > 1:
                        everything(f"{actions} for {indexes}", made[1])
                    for rules in RULES:
                        everything(f"a token of {actions} for {indexes} with {rules}", token(made[1], {"searchRules": rules, "apiKeyUid": made[0], "exp": None}))
        if old:
            time.sleep(2)
            everything("an old key", old[1])
        pair.stop()
    if part == 1:
        with tempfile.TemporaryDirectory() as folder:
            pair = Pair(o, folder, Bare)
            pair.ask("PATCH", "/experimental-features", {name: True for name in features}, None)
            for name in READ:
                pair.ask("POST", f"/indexes/{name}/documents", [{"id": 1, "n": 1}], None)
            for who, bearer in (("nobody, without a master key", None), ("a wrong key, without a master key", "wrong")):
                pair.settle()
                compare(pair, who, bearer, all_routes)
            pair.stop()
        # After the streams above Meilisearch would never end this, and do nothing else.
        for n, action in enumerate(ACTIONS):
            if action.startswith(("*", "tasks", "search")):
                with tempfile.TemporaryDirectory() as folder:
                    pair = Pair(o, folder, both.Server)
                    new = {"uid": NOBODY, "actions": [action], "indexes": ["*"], "expiresAt": None}
                    code = json.loads(pair.ask("POST", "/keys", new, both.KEY)[0][2])["key"]
                    compare(pair, f"{action} for ['*']", code, [("POST", "/tasks/compact", None)])
                    pair.stop()
    order = {"LETS IN MORE": 0, "shuts out": 1, "differs": 2}
    for (kind, method, path, real, ours), times in sorted(found.items(), key=lambda one: order[one[0][0]])[: o.show]:
        print(f"{kind}: {method} {path}, {len(times)} times\n  Meilisearch {real}\n  sic         {ours}")
        for who, at, body in times[:4]:
            print(f"    {who}: {at} {json.dumps(body)[:200]}")
    print(f"{keys_made} keys, {asked} questions, {sum(map(len, found.values()))} answers differ; in {len({f[1:3] for f in found if f[0] == 'LETS IN MORE'})} routes sic lets in more")


if __name__ == "__main__":
    main()
