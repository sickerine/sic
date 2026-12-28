#!/usr/bin/env python3
"""Asks a network of two servers while the other one has trouble, once with two Meilisearch and once with two of ours, and
compares what comes back: the other has no such index, doesn't know the key, has networks switched off, answers with an
error or something else, takes too long, or isn't there. It also gives the network itself every wrong part.

A `message` for `/network/control` that's a list isn't asked: Meilisearch takes `["exportNoIndexForRemote", "r"]` for an object, and sic doesn't.

    network.py MEILISEARCH SIC [--show]
"""

import json
import os
import re
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tasks"))
from both import KEY, Server  # noqa: E402

# Seconds that a server waits for another.
PATIENCE = 2
os.environ["MEILI_EXPERIMENTAL_REMOTE_SEARCH_TIMEOUT_SECONDS"] = str(PATIENCE)
# What a server that isn't one answers.
ODD = {
    "500": (500, b'{"message":"no","code":"internal"}'), "503": (503, b""), "400": (400, b'{"message":"no","code":"bad_request"}'), "404": (404, b"nothing"),
    "401": (401, b"{}"), "403": (403, b"{}"), "302": (302, b""), "418": (418, b"?"), "words": (200, b"hello"), "nothing": (200, b""), "an object": (200, b"{}"),
    "hits alone": (200, b'{"hits":[{"id":1}],"processingTimeMs":0,"limit":20,"offset":0,"estimatedTotalHits":1}'), "too late": (200, b"{}"),
}
LEFT_OUT = re.compile(r'"(requestUid|version)": "[^"]*"|"processingTimeMs": \d+')


def odd_server(name):
    status, body = ODD[name]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if name == "too late":
                time.sleep(4 * PATIENCE)
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.handle_error = lambda *_: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


def ask(server, method, path, body=None):
    status, answer = server.ask(method, path, body)
    if isinstance(answer, dict) and "taskUid" in answer:
        server.settle()
    text = re.sub(r"127\.0\.0\.1:\d+", "HOST", json.dumps(answer, sort_keys=True, ensure_ascii=False))
    return f"{status} {LEFT_OUT.sub('', text)}"


def play(program, folder, addresses):
    out = []
    near, far = Server(program, folder / "near"), Server(program, folder / "far")
    here, there = (f"http://127.0.0.1:{s.port}" for s in (near, far))

    def note(name, *request):
        out.append((name, ask(near, *request)))

    def network(**change):
        note(f"network {json.dumps(change)}".replace(here, "HERE").replace(there, "THERE"), "PATCH", "/network", change)

    def other(url, key=KEY):
        near.ask("PATCH", "/network", {"remotes": {"other": {"url": url, "searchApiKey": key}}})

    def questions(name):
        far_query = {"indexUid": "a", "q": "cat", "federationOptions": {"remote": "other"}}
        note(f"{name}: both", "POST", "/multi-search", {"federation": {}, "queries": [{"indexUid": "a", "q": "cat"}, far_query]})
        note(f"{name}: the other alone", "POST", "/multi-search", {"federation": {"facetsByIndex": {"a": ["c"]}}, "queries": [far_query]})
        note(f"{name}: search", "POST", "/indexes/a/search", {"q": "cat", "useNetwork": True})
        note(f"{name}: facets", "POST", "/indexes/a/facet-search", {"facetName": "c", "useNetwork": True})
        note(f"{name}: documents", "POST", "/indexes/a/documents/fetch", {"useNetwork": True})

    try:
        for n, s in enumerate((near, far)):
            s.ask("PATCH", "/experimental-features", {"network": True})
            ask(s, "POST", "/indexes/a/documents", [{"id": n, "t": "cat", "c": "x"}, {"id": 5, "t": "cat", "c": "y"}])
            ask(s, "PATCH", "/indexes/a/settings", {"filterableAttributes": ["c"]})
        questions("no network")
        network(self="me", remotes={"me": {"url": here, "searchApiKey": KEY}})
        questions("alone")
        network(remotes={"other": {"url": there, "searchApiKey": KEY}})
        questions("fine")
        for change in ({"shards": {"s": {"remotes": ["nobody"]}}}, {"shards": {"s": {"remotes": []}}}, {"shards": {"s": {"addRemotes": ["other"]}}}, {"leader": "me"}, {"leader": "nobody"}, {"leader": 5}, {"leader": None},
                       {"self": "nobody"}, {"self": None}, {"self": 5}, {"self": "me"}, {"previousRemotes": {}}, {"previousShards": {}}, {"remotes": 5}, {"remotes": {"x": {}}}, {"remotes": {"x": {"url": 5}}}, {"remotes": {"x": {"url": "x"}}}, {"nope": 1}):
            network(**change)
            questions("after it")
        origin, message = {"remoteName": "r", "taskUid": 1}, {"type": "importFinishedForRemote", "remote": "r", "successful": True}
        origins = (None, {}, ["r", 1], ["r", 1, None], {**origin, "taskUid": "1"}, {**origin, "taskUid": -1}, {**origin, "networkVersion": None}, {**origin, "networkVersion": "x"})
        messages = (None, {}, {"type": "x"}, {"type": "exportNoIndexForRemote"}, {**message, "successful": 1}, {**message, "type": "statusChangeForRemote", "status": "x"}, {**message, "type": "statusChangeForRemote", "status": "available"})
        for body in ({}, [], 5, {"origin": origin}, {"origin": origin, "message": message}, *({"origin": x, "message": message} for x in origins), *({"origin": origin, "message": x} for x in messages)):
            note(f"control {json.dumps(body)}", "POST", "/network/control", body)
        other(there, "wrong")
        questions("wrong key")
        other(there, None)
        questions("no key")
        other(there)
        far.ask("PATCH", "/experimental-features", {"network": False})
        questions("switched off there")
        far.ask("PATCH", "/experimental-features", {"network": True})
        ask(far, "DELETE", "/indexes/a")
        questions("no such index there")
        for name, address in addresses.items():
            other(address)
            questions(f"answers with {name}")
        other(there)
        far.stop()
        questions("stopped")
        other("http://nowhere.invalid")
        questions("no such name")
    finally:
        near.stop()
        if far.process.poll() is None:
            far.stop()
    return out


def main():
    programs = [Path(x).resolve() for x in sys.argv[1:3]]
    addresses = {name: odd_server(name) for name in ODD}
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(2) as pool:
        theirs, ours = pool.map(lambda n: play(programs[n], Path(folder) / str(n), addresses), range(2))
    wrong = 0
    for (name, real), (_, other) in zip(theirs, ours):
        wrong += real != other
        if real != other or "--show" in sys.argv:
            print(name, real, *([other] if real != other else []), sep="\n  ")
    codes = sorted(set(re.findall(r'"code": "(\w+)"', " ".join(x for _, x in theirs))))
    print(f"{len(theirs)} requests, {wrong} answered differently. Errors: {', '.join(codes)}")
    sys.exit(wrong > 0)


if __name__ == "__main__":
    main()
