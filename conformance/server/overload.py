#!/usr/bin/env python3
"""Asks for more at once than a server lets run and wait, and looks who's refused, how, and how soon.

    overload.py SERVER [--clients 200] [--waiting 5] [--each 1]

Every client has a connection of its own and asks once, all at the same time, for something that takes a while.
Meilisearch refuses at once all that may neither run (--each for every processor) nor wait. sic refuses those that
have waited for 5 seconds while too many others still wait, see not-tested.md.
"""

import argparse
import collections
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from engine import free_port  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument("server")
p.add_argument("--clients", type=int, default=200)
p.add_argument("--waiting", type=int, default=5)
p.add_argument("--each", type=int, default=1)
p.add_argument("--drop", type=int, default=60)
p.add_argument("--searches", type=int, default=300, help="how many are in one request")
a = p.parse_args()
folder = tempfile.mkdtemp(prefix="queue-")
port = free_port()
server = subprocess.Popen(
    [a.server, "--http-addr", f"127.0.0.1:{port}", "--db-path", f"{folder}/db", "--no-analytics", f"--experimental-search-queue-size={a.waiting}", f"--experimental-nb-searches-per-core={a.each}", f"--experimental-drop-search-after={a.drop}", "--experimental-enable-metrics"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=folder)


def ask(method, path, body=None, c=None):
    c = c or http.client.HTTPConnection("127.0.0.1", port, timeout=600)
    c.request(method, path, None if body is None else json.dumps(body), {"content-type": "application/json"})
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def words(i):
    return " ".join(f"w{i * k % 997}" for k in range(1, 60))


def crowd(name, method, path, body):
    out, gate = [], threading.Barrier(a.clients)

    def one():
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=600)
        c.connect()
        gate.wait()
        begin = time.monotonic()
        try:
            status, headers, text = ask(method, path, body, c)
        except (OSError, http.client.HTTPException) as x:
            return out.append((repr(x)[:60], {}, b"", time.monotonic() - begin, None))
        took = time.monotonic() - begin
        # The connection has to be good for another request, whatever came of this one.
        again = ask("GET", "/health", None, c)[0]
        out.append((status, headers, text, took, again))

    all_ = [threading.Thread(target=one) for _ in range(a.clients)]
    [t.start() for t in all_]
    [t.join() for t in all_]
    print(f"{name}: {dict(collections.Counter(x[0] for x in out))}, afterwards {dict(collections.Counter(x[4] for x in out))}")
    for status in sorted({x[0] for x in out}, key=str):
        took = sorted(x[3] for x in out if x[0] == status)
        print(f"  {status}: middle {took[len(took) // 2] * 1000:.0f} ms, last {took[-1] * 1000:.0f} ms")
    for x in out:
        if x[0] == 503:
            print("  ", x[2].decode(), {k.lower(): v for k, v in x[1].items() if k.lower() != "date"})
            break


try:
    for _ in range(200):
        try:
            if ask("GET", "/health")[0] == 200:
                break
        except OSError:
            time.sleep(0.05)
    ask("PUT", "/indexes/a/settings/filterable-attributes", ["n"])
    uid = json.loads(ask("POST", "/indexes/a/documents", [{"id": i, "n": i % 7, "text": words(i)} for i in range(20000)])[2])["taskUid"]
    while json.loads(ask("GET", f"/tasks/{uid}")[2])["status"] not in ("succeeded", "failed"):
        time.sleep(0.1)
    print(f"{os.path.basename(a.server)}: {os.cpu_count()} processors, {a.clients} clients, {a.waiting} may wait")
    many = {"queries": [{"indexUid": "a", "q": f"w{i} w{i * 3} w{i * 7}", "limit": 100} for i in range(a.searches)]}
    crowd("many searches", "POST", "/multi-search", many)
    crowd("a mistake", "POST", "/multi-search", {"queries": 1})
    crowd("one search", "POST", "/indexes/a/search", {"q": "w1 w2 w3 w4", "limit": 1000})
    crowd("facets", "POST", "/indexes/a/facet-search", {"facetName": "n", "q": "w1"})
    crowd("documents", "GET", "/indexes/a/documents?limit=20000", None)
    crowd("fetched documents", "POST", "/indexes/a/documents/fetch", {"limit": 20000})
    print([x for x in ask("GET", "/metrics")[2].decode().split("\n") if "searches_" in x and x[0] != "#" or "search_queue" in x and x[0] != "#"])
finally:
    server.kill()
