#!/usr/bin/env python3
"""Sends the same requests to Meilisearch and to our server and compares what `/metrics` tells after them.

    metrics.py MEILISEARCH SIC

Times and sizes are left out, how many requests took how long among them, and so are the steps of a batch.
"""

import difflib
import http.client
import json
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import Engine  # noqa: E402

TASKS = [
    ("POST", "/indexes/v/documents", [{"id": 1}, {"id": 2}, {"id": 3}]), ("POST", "/indexes/v/documents", [{"id": 1}, {"id": 4}]), ("DELETE", "/indexes/v/documents/4", None),
    ("PATCH", "/indexes/v/settings", {"sortableAttributes": ["a"]}), ("POST", "/indexes", {"uid": "z"}), ("DELETE", "/indexes/nope", None), ("PUT", "/indexes/v/documents", [{"id": 5}]),
]
OTHERS = [
    ("GET", path, None) for path in """/ /health // //indexes /indexes/ /indexes/v /indexes/w /indexes/a%20b /indexes/v/documents/1 /indexes/v/documents/7 /indexes/v/search?q=a /indexes/v/stats
    /indexes/v/settings/typo-tolerance /nope/x /q"u\\o%20te /a/b/c/d/e/f/g /keys/x /webhooks/x /chats/x /chats/x/settings /batches/0 /tasks/0/documents /dynamic-search-rules/x /metrics/ /metrics?x=1""".split()
] + [("POST", "/indexes/v/search", {"q": ""}), ("POST", "/indexes/v/search", {"q": 3}), ("PUT", "/health", None), ("OPTIONS", "/tasks", None), ("HEAD", "/health", None), ("POST", "/mcp", {})]
UNLIKE = re.compile(r"meilisearch_(db_size|used_db|task_queue|last_update|last_finished|last_indexed_documents_duration|http_response_time_seconds_(sum|bucket)).*")


def ask(engine, method, path, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", engine.port, timeout=60)
    connection.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json"} if body is not None else {})
    response = connection.getresponse()
    text = response.read().decode()
    connection.close()
    return text, response.getheader("content-type")


def told(program):
    out = []
    with tempfile.TemporaryDirectory() as folder:
        engine = Engine(program, folder)
        look = lambda: out.append(ask(engine, "GET", "/metrics"))
        look()
        ask(engine, "PATCH", "/experimental-features", {"metrics": True})
        look()
        for request in TASKS:
            ask(engine, *request)
            # Asking whether it's done would count as well, and not as often for both.
            time.sleep(1)
        look()
        for request in OTHERS:
            ask(engine, *request)
        look()
        for on in (False, True):
            ask(engine, "GET", "/version")
            ask(engine, "PATCH", "/experimental-features", {"metrics": on})
        look()
        engine.stop()
    return out


both = [[(text.split("\n"), kind) for text, kind in told(program)] for program in sys.argv[1:3]]
wrong = 0
for (theirs, kind), (ours, other) in zip(*both):
    names = [[re.sub(r" \S+$", "", x) if UNLIKE.match(x) else x for x in lines if "last_finished" not in x] for lines in (theirs, ours)]
    lines = list(difflib.unified_diff(*names, "meilisearch", "sic", lineterm="", n=0))
    if kind != other:
        lines.append(f"content-type: {kind} and {other}")
    wrong += len(lines)
    print("\n".join(lines), end="\n" if lines else "")
print(f"{len(both[0])} answers, {wrong} lines differ")
sys.exit(wrong > 0)
