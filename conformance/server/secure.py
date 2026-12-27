#!/usr/bin/env python3
"""Starts a server with TLS and tries what clients do to it.

    secure.py MEILISEARCH BINARY [--clients 40] [--seconds 10]

First both programs get certificates and keys of every kind, good and bad: they have to start, answer and refuse alike,
but for the cases in KNOWN. Then BINARY runs twice, with TLS and without, and gets the same requests both ways, cut in
random places, small and large, many at once: the answers have to be the same to the byte. In the end come clients that
say nothing, speak plain HTTP, know only TLS 1.2, or vanish halfway, after which no socket may be left over.
It needs the program `openssl`, 3.0 or later.
"""

import argparse
import json
import os
import random
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import free_port, spawn  # noqa: E402

o = argparse.ArgumentParser()
o.add_argument("programs", nargs=2, metavar="PROGRAM")
o.add_argument("--clients", type=int, default=40)
o.add_argument("--seconds", type=float, default=10)
o = o.parse_args()
room = Path(tempfile.mkdtemp(prefix="secure-"))
wrong = 0

# What sic refuses though Meilisearch takes it: a self-signed certificate that says it's an authority, and TLS 1.2.
KNOWN = {"an authority's own certificate", "the chain in another order", "TLS 1.2"}


def note(good, what):
    global wrong
    wrong += not good
    print("ok    " if good else "WRONG ", what, flush=True)


def openssl(*args):
    subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True, cwd=room)


def make_certificates():
    openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-keyout", "ca.key", "-out", "ca.pem", "-subj", "/CN=ca", "-days", 30)
    (room / "ext").write_text("subjectAltName=DNS:localhost,IP:127.0.0.1\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=serverAuth\n")
    for name, *how in [("p256", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"), ("p384", "EC", "-pkeyopt", "ec_paramgen_curve:P-384"), ("rsa", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"), ("ed", "ED25519")]:
        openssl("genpkey", "-algorithm", *how, "-out", f"{name}.key")
        openssl("req", "-new", "-key", f"{name}.key", "-subj", "/CN=localhost", "-out", "csr")
        openssl("x509", "-req", "-in", "csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-days", 30, "-extfile", "ext", "-out", f"{name}.pem")
        (room / f"{name}.full").write_text((room / f"{name}.pem").read_text() + (room / "ca.pem").read_text())
    openssl("rsa", "-in", "rsa.key", "-traditional", "-out", "rsa.old")
    openssl("ec", "-in", "p256.key", "-out", "p256.old")
    openssl("pkcs8", "-topk8", "-in", "p256.key", "-passout", "pass:x", "-out", "p256.locked")
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "self.key", "-out", "self.pem", "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1", "-days", 30)
    (room / "back").write_text((room / "ca.pem").read_text() + (room / "p256.pem").read_text())
    (room / "both").write_text((room / "p256.key").read_text() + (room / "p256.full").read_text())
    (room / "text").write_text("hello")


def client(roots="ca.pem", newest=None):
    c = ssl.create_default_context(cafile=room / roots)
    c.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
    if newest:
        c.maximum_version = newest
    return c


class Server:
    def __init__(self, program, *args):
        self.port, self.folder = free_port(), Path(tempfile.mkdtemp(dir=room))
        self.out = open(self.folder / "said", "wb")
        self.process = spawn([program, "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics", "--log-level", "ERROR", "--db-path", f"{self.folder}/data", "--dump-dir", f"{self.folder}/dumps", *map(str, args)], stdout=self.out, stderr=self.out)
        for _ in range(400):
            try:
                self.plain().close()
                break
            except OSError:
                if self.process.poll() is not None:
                    break
                time.sleep(0.02)

    def plain(self, wait=60):
        return socket.create_connection(("127.0.0.1", self.port), timeout=wait)

    def stop(self):
        self.process.stdin.close()
        self.process.wait()

    def sockets(self):
        """How many sockets its processes have open."""
        table = [tuple(map(int, l.split())) for l in subprocess.check_output(["ps", "-axo", "pid=,ppid="], text=True).splitlines()]
        mine = {self.process.pid}
        for _ in range(4):
            mine |= {p for p, parent in table if parent in mine}
        said = subprocess.run(["lsof", "-nP", "-p", ",".join(map(str, mine))], capture_output=True, text=True).stdout
        return len(re.findall(r" (?:unix|IPv4|sock) ", said))


def message(method, path, body=b""):
    return f"{method} {path} HTTP/1.1\r\nHost: a\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body


def whole(got):
    """How long the first answer is, once its head is there."""
    end = got.find(b"\r\n\r\n")
    return end + 4 + int(re.search(rb"(?i)content-length: (\d+)", got[:end])[1]) if end >= 0 else None


def answer(s, slow=None, rest=None):
    """The next answer, without its date. What comes after it goes to `rest`, where the next one begins."""
    rest = bytearray() if rest is None else rest
    size = whole(rest)
    while size is None or len(rest) < size:
        if slow and slow.random() < 0.1:
            time.sleep(0.01)
        piece = s.recv(65536)
        if not piece:
            break
        rest += piece
        size = size or whole(rest)
    head, _, body = bytes(rest[:size]).partition(b"\r\n\r\n")
    del rest[:size]
    return re.sub(rb"(?i)date: [^\r]*", b"", head), body


def healthy(server, context):
    try:
        with context.wrap_socket(server.plain(5), server_hostname="127.0.0.1") as s:
            s.sendall(message("GET", "/health"))
            return s.version(), json.loads(answer(s)[1])["status"]
    except (OSError, ValueError, TypeError) as e:
        return type(e).__name__


def certificates():
    cases = [("P-256", "p256.full", "p256.key"), ("P-384", "p384.full", "p384.key"), ("RSA", "rsa.full", "rsa.key"), ("Ed25519", "ed.full", "ed.key"), ("without the authority", "p256.pem", "p256.key"), ("an old RSA key", "rsa.full", "rsa.old"),
             ("an old EC key", "p256.full", "p256.old"), ("one file for both", "both", "both"), ("an authority's own certificate", "self.pem", "self.key"), ("the chain in another order", "back", "p256.key"), ("another's key", "p256.full", "rsa.key"),
             ("a key with a password", "p256.full", "p256.locked"), ("no certificate", "gone", "p256.key"), ("no key", "p256.full", "gone"), ("text", "text", "text")]
    for name, chain, key in cases:
        seen = []
        for program in o.programs:
            server = Server(program, "--ssl-cert-path", room / chain, "--ssl-key-path", room / key)
            code = server.process.poll()
            # A panic is a refusal too.
            seen.append(healthy(server, client("self.pem" if chain == "self.pem" else "ca.pem")) if code is None else "refused")
            server.stop()
        note((seen[0] == seen[1]) != (name in KNOWN), f"{name}: {seen[0]}" + (f" / {seen[1]}" if seen[0] != seen[1] else ""))


def fill(server, context):
    rng = random.Random(1)
    words = ["".join(rng.choices("abcdefgh", k=5)) for _ in range(500)]
    documents = [{"id": i, "text": " ".join(rng.choices(words, k=12)), "long": "x" * rng.choice([0, 10, 2000])} for i in range(20000)]
    with (context.wrap_socket(server.plain(), server_hostname="127.0.0.1") if context else server.plain()) as s:
        s.sendall(message("POST", "/indexes/d/documents", json.dumps(documents).encode()))
        assert answer(s)[0].startswith(b"HTTP/1.1 202")
        while True:
            s.sendall(message("GET", "/tasks/0"))
            state = json.loads(answer(s)[1])["status"]
            if state in ("succeeded", "failed"):
                return state == "succeeded"
            time.sleep(0.1)


def same(secure, plain, context, seed, until, seen):
    """Sends the same requests both ways, several on a connection, and compares the answers."""
    rng = random.Random(seed)
    try:
        while time.monotonic() < until:
            both = [context.wrap_socket(secure.plain(), server_hostname="127.0.0.1"), plain.plain()]
            for _ in range(rng.randint(1, 8)):
                kind, some = rng.random(), rng.randint(0, 19999)
                if kind < 0.5:
                    asked = message("GET", f"/indexes/d/documents/{some}")
                elif kind < 0.7:
                    asked = message("GET", f"/indexes/d/documents?limit={rng.choice([1, 100, 5000])}&offset={some}")
                elif kind < 0.9:
                    asked = message("POST", "/indexes/d/documents/fetch", json.dumps({"ids": rng.choices(range(20000), k=rng.choice([1, 20, 3000]))}).encode())
                else:
                    asked = message("POST", "/indexes/d/search", b"{" + b" " * rng.choice([1, 70000, 3000000]) + b"\"nothing\":1}")
                times = rng.choice([1, 1, 3])
                cuts = sorted(rng.choices(range(len(asked) * times + 1), k=rng.choice([0, 0, 1, 5])))
                got = []
                for s in both:
                    at = 0
                    for cut in [*cuts, len(asked) * times]:
                        s.sendall((asked * times)[at:cut])
                        at = cut
                    rest = bytearray()
                    got.append([answer(s, rng if s is both[0] else None, rest) for _ in range(times)])
                seen.append(got[0] == got[1])
            both[0].close()
            both[1].close()
    except Exception as e:
        print("      ", type(e).__name__, e)
        seen.append(False)


def main():
    make_certificates()
    certificates()
    context = client()
    papers = ["--ssl-cert-path", room / "p256.full", "--ssl-key-path", room / "p256.key"]
    secure, plain = Server(o.programs[1], *papers), Server(o.programs[1])
    note(fill(secure, context) and fill(plain, None), "an upload of some 20 MB")
    seen, until = [], time.monotonic() + o.seconds
    threads = [threading.Thread(target=same, args=(secure, plain, context, i, until, seen)) for i in range(o.clients)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    note(all(seen) and len(seen) > o.clients, f"{len(seen)} requests of {o.clients} clients have the same answers with TLS as without, {seen.count(False)} don't")
    time.sleep(1)
    before = secure.sockets()

    theirs = Server(o.programs[0], *papers)
    for name, server in [("Meilisearch", theirs), ("BINARY", secure)]:
        s = server.plain(10)
        began = time.monotonic()
        try:
            ended = s.recv(10) == b""
        except ConnectionResetError:
            ended = True
        except TimeoutError:
            ended = False
        note(ended, f"{name} ends a connection that says nothing after {time.monotonic() - began:.0f} s")
        s = server.plain(10)
        s.sendall(message("GET", "/health"))
        try:
            got = s.recv(1000)
        except ConnectionResetError:
            got = b""
        note(not got.startswith(b"HTTP"), f"{name} says {got[:7]} to plain HTTP")
    seen = [healthy(s, client(newest=ssl.TLSVersion.TLSv1_2)) for s in (theirs, secure)]
    note((seen[0] == seen[1]) != ("TLS 1.2" in KNOWN), f"TLS 1.2: {seen[0]} / {seen[1]}")
    theirs.stop()

    rng = random.Random(2)
    left = []
    for i in range(200):
        s = secure.plain()
        if i % 4:
            s = context.wrap_socket(s, server_hostname="127.0.0.1")
            s.sendall([message("GET", "/indexes/d/documents?limit=5000"), message("POST", "/indexes/d/search", b"{}")[: -rng.randint(1, 40)], message("GET", "/health")][i % 4 - 1])
        left.append(s)
    note(healthy(secure, context) == ("TLSv1.3", "available"), "200 others that don't go on keep nobody waiting")
    [s.close() for s in left]
    time.sleep(5)
    after = secure.sockets()
    note(after <= before, f"{before} sockets before and {after} after they've gone")
    secure.stop()
    plain.stop()
    print("all fine" if not wrong else f"{wrong} wrong")
    sys.exit(wrong > 0)


main()
