#!/usr/bin/env python3
"""A search engine with a known fault, for checking that the comparisons find it.

    FAULTY_ENGINE=PATH_TO_BINARY FAULT=NAME faulty.py [options of the engine]

Runs the engine behind a proxy that spoils some answers. It takes the engine's place wherever a
binary is asked for.
"""

import http.client
import json
import os
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def change_hits(answer, change):
    for part in [answer, *(answer.get("results") or [])]:
        if isinstance(part, dict) and isinstance(part.get("hits"), list):
            change(part)


def swap_ties(part):
    """The last two hits change places."""
    if len(part["hits"]) > 2:
        part["hits"][-1], part["hits"][-2] = part["hits"][-2], part["hits"][-1]


def total(part):
    if part.get("estimatedTotalHits", 0) > 2:
        part["estimatedTotalHits"] -= 1


def score(part):
    for hit in part["hits"]:
        typo = hit.get("_rankingScoreDetails", {}).get("typo")
        if typo and typo["typoCount"] == 1:
            typo["typoCount"] = 0


def crop(part):
    for hit in part["hits"]:
        for name, value in hit.get("_formatted", {}).items():
            if isinstance(value, str) and value.startswith("…"):
                hit["_formatted"][name] = value[1:]


FAULTS = {"none": lambda part: None, "swap": swap_ties, "total": total, "score": score, "crop": crop}


def main():
    engine, fault = os.environ["FAULTY_ENGINE"], FAULTS[os.environ["FAULT"]]
    options = sys.argv[1:]
    at = options.index("--http-addr") + 1
    host, port = options[at].split(":")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        inner = free.getsockname()[1]
    options[at] = f"127.0.0.1:{inner}"
    # The engine ends when our end of the pipe closes, however we end.
    watched = 'exec 3<&0; (exec >/dev/null 2>&1; read x <&3; kill -9 $$) & exec "$@" 3<&- </dev/null'
    child = subprocess.Popen(["/bin/sh", "-c", watched, "sh", engine, *options], stdin=subprocess.PIPE)
    threading.Thread(target=lambda: os._exit(child.wait() or 1), daemon=True).start()

    class Proxy(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def pass_on(self):
            body = self.rfile.read(int(self.headers.get("content-length") or 0))
            connection = http.client.HTTPConnection("127.0.0.1", inner)
            try:
                connection.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
                for name, value in self.headers.items():
                    connection.putheader(name, value)
                connection.endheaders(body)
                response = connection.getresponse()
                answer = response.read()
            except OSError:
                self.send_error(502)
                return
            finally:
                connection.close()
            if "json" in (response.getheader("content-type") or ""):
                value = json.loads(answer)
                if isinstance(value, dict):
                    change_hits(value, fault)
                    answer = json.dumps(value, ensure_ascii=False).encode()
            self.send_response_only(response.status)
            for name, value in response.getheaders():
                if name.lower() not in ("content-length", "transfer-encoding", "connection"):
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = pass_on

        def log_message(self, *_):
            pass

    ThreadingHTTPServer((host, int(port)), Proxy).serve_forever()


if __name__ == "__main__":
    main()
