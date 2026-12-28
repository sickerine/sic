#!/usr/bin/env python3
"""Sends the same requests to Meilisearch and to our server and compares what `/logs/stream` tells of them.
Before that it tries every byte in every place of a request's head.

    logs.py MEILISEARCH SIC

Left out are moments and lengths of time, what Meilisearch tells of its inside, such as the steps of a batch, the form in
which its program keeps an error, and whether it repeats the outcome of a request, as it does unless a key was refused.
"""

import difflib
import http.client
import json
import re
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import Engine  # noqa: E402

REQUESTS = [
    ("POST", "/logs/stream", {"mode": "json"}), ("GET", "/health", None), ("GET", "/version?x=1&y=%20z", None), ("GET", "/indexes/none/search?q=a%20b", None),
    ("GET", "/no%20where/\"x\"", None), ("DELETE", "/health", None), ("POST", "/indexes/i/search", "{bad\n"), ("POST", "/indexes/i/search", {"q": "", "filter": "a \"\t'é"}),
    ("POST", "/indexes", {"uid": "i"}), ("POST", "/indexes", {"uid": "i"}), ("POST", "/indexes/i/documents", [{"id": 1}, {"id": 2}]), ("POST", "/indexes/i/documents", [{"x": 1}]),
    ("POST", "/indexes/i/search", {"q": "", "hitsPerPage": -1}), ("POST", "/logs/stderr", {"target": "warn"}), ("GET", "/keys", None),
]
TARGETS = ["info", "warn", "off", "error", "INFO", "3", "info,", "meilisearch=", "meili=info", "MEILI=info", "meilisearch=off,info", "tracing_actix_web=warn", "index_scheduler=info", "index_scheduler=info,index_scheduler::scheduler=off",
           "index_scheduler::scheduler::x=info,meilisearch=info", "meilisearch=error,meilisearch=info", "meilisearch[{method}]=info", "info,nope=debug"]
INSIDE = re.compile(r"Primary key was not specified|document indexing done|Batch failed while doing")
LENGTH = re.compile(r"(\d\.\d\d|\d\d\.\d|\d{3,4})(ns|µs|ms)")

FORM = re.compile(r"HTTP request: (ResponseError|DeserrError) \{.*?(?=$|\"\},\"target\")")
TWICE = re.compile(r"(\x1b\[3m(status_code|error)\x1b.*?)(?: \1)(?=\x1b\[1m\}| \x1b\[3merror)")


def ask(port, method, path, body=None, agent=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = ({"Content-Type": "application/json"} if body is not None else {}) | ({"User-Agent": agent} if agent else {})
    connection.request(method, path, body if body is None or isinstance(body, str) else json.dumps(body), headers)
    return connection, connection.getresponse()


def told(program, mode, target):
    """What the stream tells: its headers, the lines about requests and those about batches."""
    with tempfile.TemporaryDirectory() as folder:
        engine = Engine(program, folder, "--experimental-enable-logs-route")
        connection, stream = ask(engine.port, "POST", "/logs/stream", {"mode": mode, "target": target})
        text = []
        reader = threading.Thread(target=lambda: text.append(stream.read().decode()))
        reader.start()
        refused = []
        for n, request in enumerate(REQUESTS):
            c, answer = ask(engine.port, *request, agent=[None, 'x "y" \\z', "curl/8"][n % 3])
            body = answer.read()
            if request[1].startswith("/logs"):
                refused.append((answer.status, body))
            c.close()
            if answer.status == 202:
                time.sleep(0.3)
        # Asking whether it's done would be told as well, and not as often by both.
        time.sleep(0.5)
        c, answer = ask(engine.port, "DELETE", "/logs/stream")
        refused.append((answer.status, answer.read()))
        c.close()
        reader.join(10)
        ended = not reader.is_alive()
        engine.stop()
        lines = re.sub(rf"127\.0\.0\.1:{engine.port}", "HOST", "".join(text)).split("\n")
        lines = [LENGTH.sub("LENGTH", re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z", "TIME", l)) for l in lines if not INSIDE.search(l)]
        lines = [TWICE.sub(r"\1", FORM.sub("HTTP request: ERROR", l)) for l in lines]
        batches = [l for l in lines if "index_scheduler" in l]
        headers = sorted((k.lower(), v) for k, v in stream.getheaders() if k.lower() not in ("date", "connection"))
        return [repr(x) for x in (stream.status, headers, *refused, ended, *[l for l in lines if l not in batches], *batches)]


def heads(program):
    """Which bytes a request may have in its path, its query and a header: the status for each, or none if it closes."""
    with tempfile.TemporaryDirectory() as folder:
        engine = Engine(program, folder)
        found = []
        for place, head in (("path", b"GET /health%s HTTP/1.1\r\nhost: h\r\n"), ("query", b"GET /health?a%sb HTTP/1.1\r\nhost: h\r\n"), ("header", b"GET /health HTTP/1.1\r\nhost: h\r\nuser-agent: a%sb\r\n")):
            for text in [bytes([x]) for x in range(256)] + ["\u009b".encode(), "é".encode()]:
                with socket.create_connection(("127.0.0.1", engine.port), timeout=10) as s:
                    s.sendall(head % text + b"connection: close\r\n\r\n")
                    answer = b""
                    while part := s.recv(65536):
                        answer += part
                    found.append(f"{place} {text!r} {answer[9:12].decode()}")
        engine.stop()
        return found


def main():
    theirs, ours = (heads(program) for program in sys.argv[1:3])
    lines = len(theirs)
    wrong = sum(a != b for a, b in zip(theirs, ours))
    for a, b in zip(theirs, ours):
        if a != b:
            print(a, "but", b)
    for target in TARGETS:
        for mode in ("human", "json"):
            theirs, ours = (told(program, mode, target) for program in sys.argv[1:3])
            lines += len(theirs)
            for line in difflib.unified_diff(theirs, ours, f"{mode} {target}", "", n=0, lineterm=""):
                wrong += line[0] in "+-" and line[:3] not in ("+++", "---")
                print(line)
    print(f"{lines} lines, {wrong} differ")
    sys.exit(wrong > 0)


main()
