#!/usr/bin/env python3
"""Sends heads of requests to Meilisearch and to our server that are unusual or wrong, and compares what comes back: the
status of each answer, whether the connection ends, and the content type and body of a 431.

These differ and may: sic answers 400 instead of 405 to a method it has never heard of, waits for a body
that isn't needed, doesn't ask for one that's there already, and knows no `connection: upgrade`.

    heads.py MEILISEARCH SIC
"""

import re
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import Engine  # noqa: E402

# Where each byte is tried.
PLACES = [
    "GET /health% HTTP/1.1\nhost: h\nconnection: close\n\n", "GET /health?a%b HTTP/1.1\nhost: h\nconnection: close\n\n",
    "GET /health HTTP/1.1\nhost: h\nuser-agent: a%b\nconnection: close\n\n", "GET /health HTTP/1.1\nhost: h\na%b: c\nconnection: close\n\n",
    "GET /health HTTP/1.1\nhost: a%b\nconnection: close\n\n",
]
FIRST = [
    "GET /health HTTP/1.1", "GET /health HTTP/1.0", "GET  /health HTTP/1.1", "GET /health  HTTP/1.1", "GET /health HTTP/1.1 ", "GET /health HTTP/1.2", "GET /health HTTP/2.0", "GET /health", "GET", "get /health HTTP/1.1",
    "FOO /health HTTP/1.1", "GET * HTTP/1.1", "OPTIONS * HTTP/1.1", "GET health HTTP/1.1", "GET http://h/health HTTP/1.1", "GET http://h/health HTTP/1.0", "GET ftp://h/health HTTP/1.1", "GET http:///health HTTP/1.1", "GET http://h HTTP/1.1",
    "GET //health HTTP/1.1", "GET /health/ HTTP/1.1", "GET /health? HTTP/1.1", "HEAD /health HTTP/1.1", "POST /health HTTP/1.1", "POST /health HTTP/1.0", "PUT /health HTTP/1.0", "CONNECT h:1 HTTP/1.1", "TRACE /health HTTP/1.1",
]
LINES = [
    [], ["host: h"], ["host: h", "host: h"], ["host: h", "Host: i"], ["host:"], ["host: "], ["host: h:1"], ["host: a b"], ["host: [::1]"], ["Host : h"], [" host: h"], ["host: h", " more"], ["host: h", "x"], ["host: h", ": x"], ["host: h", "x:"],
    *(["host: h", *x] for x in [
        ["content-type: a"] * 2, ["content-length: 2"], ["content-length: 2"] * 2, ["content-length: 2", "content-length: 3"], ["content-length: 2, 2"], ["content-length: +2"], ["content-length: -2"], ["content-length:"], ["content-length: 2 "],
        ["content-length: 02"], ["content-length: 0x2"], ["content-length: 0"], ["content-length: 99999999999999999999"], ["transfer-encoding: chunked"], ["transfer-encoding: Chunked"], ["transfer-encoding: chunked"] * 2, ["transfer-encoding: identity"],
        ["transfer-encoding: gzip, chunked"], ["transfer-encoding: chunked, identity"], ["transfer-encoding: "], ["transfer-encoding: chunked", "content-length: 2"], ["content-length: 2", "transfer-encoding: chunked"], ["content-length: 2", "transfer-encoding: identity"],
        ["connection: close"], ["connection: keep-alive"], ["connection: close, keep-alive"], ["connection: keep-alive, close"], ["connection: close", "connection: keep-alive"], ["connection: keep-alive", "connection: close"], ["connection: x"], ["connection: upgrade", "upgrade: websocket"],
        ["expect: 100-continue", "content-length: 2"], ["expect: x, 100-Continue", "content-length: 2"], ["expect: 200", "content-length: 2"], [f"x{n}: y" for n in range(95)], [f"x{n}: y" for n in range(96)], [f"x{n}: y" for n in range(200)],
        ["x: y"] * 95, ["x: y"] * 96,
    ]),
]


def answers(port, request):
    """The status of each answer to these bytes, and whether the connection ended."""
    with socket.create_connection(("127.0.0.1", port), timeout=0.4) as s:
        got, end = b"", "ended"
        try:
            s.sendall(request)
            while part := s.recv(65536):
                got += part
        except TimeoutError:
            end = "open"
        except ConnectionError:
            pass
    if got.startswith((b"HTTP/1.1 431 ", b"HTTP/1.0 431 ")):
        head, _, body = got.partition(b"\r\n\r\n")
        types = re.findall(rb"(?im)^content-type: *([^\r\n]*)", head)
        return f"431 {end} {types!r} {body!r}"
    return " ".join([*(x.decode() for x in re.findall(rb"HTTP/1\.[01] (\d\d\d)", got)), end])


def requests():
    for place in PLACES:
        for x in [bytes([n]) for n in range(256)] + ["\u009b".encode(), "é".encode()]:
            yield place.replace("\n", "\r\n").encode().replace(b"%", x)
    for first in FIRST:
        yield f"{first}\r\nhost: h\r\n\r\n".encode()
    for lines in LINES:
        for first in ("GET /health HTTP/1.1", "GET /health HTTP/1.0", "POST /indexes/none/search HTTP/1.1", "POST /indexes/none/search HTTP/1.0"):
            # A body in pieces, if it's read as one, and otherwise the beginning of a request that nobody understands.
            body = "2\r\n{}\r\n0\r\n\r\n" if any("chunked" in l.lower() for l in lines) else "{}" if first[0] == "P" or "content-length: 2" in lines else ""
            yield "\r\n".join([first, *lines, "", body]).encode()
    for ends in (b"GET /health HTTP/1.1\nhost: h\n\n", b"\r\n\r\nGET /health HTTP/1.1\r\nhost: h\r\n\r\n", b"GET /health HTTP/1.1\rhost: h\r\r", b"GET /health HTTP/1.1\r\nhost: h\r\nx: y\r\r\n\r\n", b"GET /health HTTP/1.1\r\nhost: h\r\n\r\n" * 2):
        yield ends


def main():
    found = []
    for program in sys.argv[1:3]:
        with tempfile.TemporaryDirectory() as folder:
            engine = Engine(program, folder)
            found.append([answers(engine.port, r) for r in requests()])
            engine.stop()
    wrong = 0
    for request, theirs, ours in zip(requests(), *found):
        if theirs != ours:
            wrong += 1
            print(repr(request)[1:200], "|", theirs, "| but", ours)
    print(f"{len(found[0])} requests, {wrong} answered differently")
    sys.exit(wrong > 0)


if __name__ == "__main__":
    main()
