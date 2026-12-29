#!/usr/bin/env python3
"""Sends the same requests to Meilisearch and to our server and compares what `/metrics` tells after them.

    metrics.py MEILISEARCH SIC

Times and sizes are left out, how many requests took how long among them, and so are the steps of a batch.
Of searches that were cut, Meilisearch only counts those of chats and sic all, which the last answer shows.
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
from elsewhere import Answers, Elsewhere  # noqa: E402
from engine import Engine  # noqa: E402

MASTER = "masterkeymasterkey"
TASKS = [
    ("POST", "/indexes/v/documents", [{"id": 1}, {"id": 2}, {"id": 3}]), ("POST", "/indexes/v/documents", [{"id": 1}, {"id": 4}]), ("DELETE", "/indexes/v/documents/4", None),
    ("PATCH", "/indexes/v/settings", {"sortableAttributes": ["a"]}), ("POST", "/indexes", {"uid": "z"}), ("DELETE", "/indexes/nope", None), ("PUT", "/indexes/v/documents", [{"id": 5}]),
]
OTHERS = [
    ("GET", path, None) for path in """/ /health // //indexes /indexes/ /indexes/v /indexes/w /indexes/a%20b /indexes/v/documents/1 /indexes/v/documents/7 /indexes/v/search?q=a /indexes/v/stats
    /indexes/v/settings/typo-tolerance /nope/x /q"u\\o%20te /a/b/c/d/e/f/g /keys/x /webhooks/x /chats/x /chats/x/settings /batches/0 /tasks/0/documents /dynamic-search-rules/x /metrics/ /metrics?x=1""".split()
] + [("POST", "/indexes/v/search", {"q": ""}), ("POST", "/indexes/v/search", {"q": 3}), ("PUT", "/health", None), ("OPTIONS", "/tasks", None), ("HEAD", "/health", None), ("POST", "/mcp", {})]
HOUSE = {"indexUid": "v", "q": "red house"}
# Six searches that are cut, and a request that's refused.
CUT = [("GET", "/indexes/v/search?q=red+house", None), ("POST", "/indexes/v/search", {"q": "red house"}), ("POST", "/multi-search", {"queries": [HOUSE, HOUSE]}),
       ("POST", "/multi-search", {"federation": {}, "queries": [HOUSE, HOUSE]}), ("POST", "/multi-search", {"queries": [HOUSE, {"indexUid": "nope", "q": ""}]})]
UNLIKE = re.compile(r"process_(?!max_fds).*|meilisearch_(db_size|used_db|task_queue|last_update|last_finished|last_indexed_documents_duration|http_response_time_seconds_(sum|bucket)).*")


class Model(Answers):
    """Asks for a search and says something once it has the answer, and tells what that cost."""

    def chunks(self):
        asked = json.loads(self.asked)
        choice = {"index": 0, "delta": {"content": "Fine."}, "finish_reason": None}
        calls = [{"index": i, "id": f"c{i}", "type": "function", "function": {"name": "_meiliSearchInIndex", "arguments": json.dumps({"index_uid": uid, "q": "", "filter": filter})}}
                 for i, (uid, filter) in enumerate([("v", None), ("v", ""), ("v", "nope = 1"), ("none", None)][:3 if "short" in asked["model"] else 4])]
        if asked["model"].startswith("only "):
            calls = [calls[0] | {"function": {"name": "_meiliSearchInIndex", "arguments": json.dumps({"index_uid": "v", "q": asked["model"][5:], "filter": None})}}]
        done = {"index": 0, "delta": {}, "finish_reason": "stop"}
        if asked["messages"][-1]["role"] != "tool":
            choice, done = {"index": 0, "delta": {"tool_calls": calls}, "finish_reason": None}, {"index": 0, "delta": {}, "finish_reason": "tool_calls"}
        cost = {"prompt_tokens": len(asked["messages"]), "completion_tokens": 5, "total_tokens": 100}
        for choices, usage in [([choice], None), ([done], None), ([], cost)]:
            yield {"id": "chat", "object": "chat.completion.chunk", "created": 0, "model": "any", "choices": choices, "usage": usage}


def ask(engine, method, path, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", engine.port, timeout=60)
    connection.request(method, path, None if body is None else json.dumps(body), {"Authorization": f"Bearer {MASTER}"} | ({"Content-Type": "application/json"} if body is not None else {}))
    response = connection.getresponse()
    text = response.read().decode()
    connection.close()
    return text, response.getheader("content-type")


def told(program):
    out = []
    with tempfile.TemporaryDirectory() as folder:
        model = Elsewhere(Model)
        engine = Engine(program, folder, "--master-key", MASTER, "--experimental-allowed-ip-networks", "any")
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
        ask(engine, "PATCH", "/experimental-features", {"chatCompletions": True})
        for workspace in ("a", "b"):
            ask(engine, "PATCH", f"/chats/{workspace}/settings", {"source": "openAi", "apiKey": "x", "baseUrl": model.address})
        for workspace, name in [("a", "short"), ("a", "short"), ("a", "long"), ("b", "sh\\ort"), ("none", "x")]:
            ask(engine, "POST", f"/chats/{workspace}/chat/completions", {"model": name, "stream": True, "messages": [{"role": "user", "content": "?"}]})
        look()
        # Without any time every search is cut that ranks something.
        chat = lambda q: ask(engine, "POST", "/chats/a/chat/completions", {"model": f"only {q}", "stream": True, "messages": [{"role": "user", "content": "?"}]})
        ask(engine, "PATCH", "/experimental-features", {"dynamicSearchRules": True})
        ask(engine, "POST", "/indexes/v/documents", [{"id": i, "title": " ".join(w for j, w in enumerate(["red", "house", "garden"]) if (i >> j) % 2)} for i in range(10, 40)])
        ask(engine, "PATCH", "/indexes/v/settings", {"searchCutoffMs": 0, "chat": {"documentTemplate": "{{doc.title}}"}})
        time.sleep(2)
        for settings in ({}, {"sort": ["a:asc"]}, {"distinct": "id"}, {"rankingScoreThreshold": 0.5}, {"limit": 1}):
            ask(engine, "PATCH", "/indexes/v/settings", {"filterableAttributes": ["id"], "chat": {"searchParameters": settings}})
            time.sleep(1)
            # With a threshold sic also counts a search that matches nothing.
            for q in ("", "red", "red house garden", "\"red house\"", "red -house") + (() if settings.keys() & {"rankingScoreThreshold", "limit"} else ("hose", "nothing")):
                chat(q)
                look()
        # A pinned document and one that's scaled, and a search whose hits have no text.
        ask(engine, "PATCH", "/dynamic-search-rules/some", {"conditions": {"query": {"words": "garden"}}, "actions": {"pin": [{"id": "11", "position": 0}], "scale": [{"weight": 3, "ids": ["12"]}]}, "active": True})
        time.sleep(1)
        chat("red garden")
        look()
        ask(engine, "PATCH", "/indexes/v/settings", {"chat": {"documentTemplate": "{{doc.none}}"}})
        time.sleep(1)
        chat("red house")
        look()
        ask(engine, "PATCH", "/indexes/v/settings", {"searchCutoffMs": 10000})
        time.sleep(1)
        chat("red house")
        look()
        ask(engine, "PATCH", "/indexes/v/settings", {"searchCutoffMs": 0})
        time.sleep(1)
        for request in CUT:
            ask(engine, *request)
        look()
        engine.stop()
        model.stop()
    return out


both = [[(text.split("\n"), kind) for text, kind in told(program)] for program in sys.argv[1:3]]
last = both[1][-1][0]
for i, line in enumerate(last):
    if line.startswith("meilisearch_degraded_search_requests "):
        last[i] = f"{line.split()[0]} {int(line.split()[1]) - 6}"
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
