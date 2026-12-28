#!/usr/bin/env python3
"""Starts a server with TLS and tries what clients do to it.

    secure.py MEILISEARCH BINARY [--clients 40] [--seconds 10]

First both programs get certificates and keys of every kind, good and bad, and every option there is for TLS: they have to
start, answer and refuse alike, but for the cases in KNOWN. The same goes for clients of every kind. Then BINARY runs twice, with TLS and without, and gets the same requests both ways, cut in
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
from concurrent.futures import ThreadPoolExecutor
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

SUITES = ["TLS_AES_128_GCM_SHA256", "TLS_AES_256_GCM_SHA384", "TLS_CHACHA20_POLY1305_SHA256"]
# What sic refuses though Meilisearch takes it: a self-signed certificate that says it's an authority, certificates of
# clients, TLS 1.2, and clients that agree on a key with P-384 alone. And it doesn't look for the OCSP answer,
# which it can't send.
KNOWN = {*(f"{suite} with P-384" for suite in SUITES), "an authority's own certificate", "certificates of clients", "certificates of clients, required", "certificates of clients, required without roots", "an OCSP answer that's missing", "TLS 1.2"}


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
    (room / "empty").write_text("")
    openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:4096", "-out", "large.key")
    openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:1024", "-out", "small.key")
    openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-521", "-out", "p521.key")
    for name in ("large", "small", "p521"):
        openssl("req", "-new", "-key", f"{name}.key", "-subj", "/CN=localhost", "-out", "csr")
        openssl("x509", "-req", "-in", "csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-days", 30, "-extfile", "ext", "-out", f"{name}.pem")
    # An authority between, and a certificate that's over.
    (room / "between.ext").write_text("basicConstraints=critical,CA:TRUE\nkeyUsage=keyCertSign\n")
    openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", "between.key")
    openssl("req", "-new", "-key", "between.key", "-subj", "/CN=between", "-out", "csr")
    openssl("x509", "-req", "-in", "csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-days", 30, "-extfile", "between.ext", "-out", "between.pem")
    openssl("req", "-new", "-key", "p256.key", "-subj", "/CN=localhost", "-out", "csr")
    openssl("x509", "-req", "-in", "csr", "-CA", "between.pem", "-CAkey", "between.key", "-CAcreateserial", "-days", 30, "-extfile", "ext", "-out", "leaf.pem")
    (room / "three").write_text("".join((room / f).read_text() for f in ("leaf.pem", "between.pem", "ca.pem")))
    (room / "two").write_text("".join((room / f).read_text() for f in ("leaf.pem", "between.pem")))
    (room / "database").write_text("")
    (room / "ca.conf").write_text("[ca]\ndefault_ca=c\n[c]\ndatabase=database\nnew_certs_dir=.\nserial=serial\ndefault_md=sha256\npolicy=p\n[p]\ncommonName=supplied\n")
    openssl("ca", "-batch", "-config", "ca.conf", "-rand_serial", "-notext", "-cert", "ca.pem", "-keyfile", "ca.key", "-in", "csr", "-extfile", "ext", "-startdate", "20200101000000Z", "-enddate", "20200201000000Z", "-out", "over.pem")
    (room / "windows").write_bytes((room / "p256.full").read_bytes().replace(b"\n", b"\r\n"))
    (room / "talk").write_text("Subject: localhost\n" + (room / "p256.pem").read_text() + "\nIssuer: ca\n" + (room / "ca.pem").read_text())
    openssl("ecparam", "-name", "prime256v1", "-out", "parameters")
    (room / "parameters.key").write_text((room / "parameters").read_text() + (room / "p256.old").read_text())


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
    # We take connections before our data is open, which may take seconds on a busy disk.
    try:
        with context.wrap_socket(server.plain(30), server_hostname="127.0.0.1") as s:
            s.sendall(message("GET", "/health"))
            return s.version(), json.loads(answer(s)[1])["status"]
    except (OSError, ValueError, TypeError) as e:
        return type(e).__name__


def certificates():
    papers = [("P-256", "p256.full", "p256.key"), ("P-384", "p384.full", "p384.key"), ("RSA", "rsa.full", "rsa.key"), ("Ed25519", "ed.full", "ed.key"), ("without the authority", "p256.pem", "p256.key"), ("an old RSA key", "rsa.full", "rsa.old"),
              ("an old EC key", "p256.full", "p256.old"), ("one file for both", "both", "both"), ("an authority's own certificate", "self.pem", "self.key"), ("the chain in another order", "back", "p256.key"), ("another's key", "p256.full", "rsa.key"),
              ("a key with a password", "p256.full", "p256.locked"), ("no certificate", "gone", "p256.key"), ("no key", "p256.full", "gone"), ("text", "text", "text"), ("RSA with 4,096 bits", "large.pem", "large.key"), ("RSA with 1,024 bits", "small.pem", "small.key"),
              ("P-521", "p521.pem", "p521.key"), ("an authority between", "three", "p256.key"), ("an authority between, without the first", "two", "p256.key"), ("an authority between that's missing", "leaf.pem", "p256.key"), ("a certificate that's over", "over.pem", "p256.key"),
              ("lines as in Windows", "windows", "p256.key"), ("words between the certificates", "talk", "p256.key"), ("the curve before the key", "p256.full", "parameters.key"), ("an empty certificate", "empty", "p256.key"), ("an empty key", "p256.full", "empty"),
              ("a folder as certificate", ".", "p256.key"), ("a folder as key", "p256.full", ".")]
    cases = [(name, ["--ssl-cert-path", room / chain, "--ssl-key-path", room / key], "self.pem" if chain == "self.pem" else "ca.pem") for name, chain, key in papers]
    usual = ["--ssl-cert-path", room / "p256.full", "--ssl-key-path", room / "p256.key"]
    for name, *more in [("resumption", "--ssl-resumption"), ("tickets", "--ssl-tickets"), ("resumption and tickets", "--ssl-resumption", "--ssl-tickets"), ("an OCSP answer", "--ssl-ocsp-path", room / "text"), ("an OCSP answer that's missing", "--ssl-ocsp-path", room / "gone"),
                        ("certificates of clients", "--ssl-auth-path", room / "ca.pem"), ("certificates of clients, required", "--ssl-auth-path", room / "ca.pem", "--ssl-require-auth"), ("roots for clients that are missing", "--ssl-auth-path", room / "gone"),
                        ("certificates of clients, required without roots", "--ssl-require-auth")]:
        cases.append((name, usual + more, "ca.pem"))
    cases += [("only a certificate", usual[:2], None), ("only a key", usual[2:], None)]

    def seen(case):
        _, args, roots = case
        out = []
        for program in o.programs:
            server = Server(program, *args)
            # A panic is a refusal too.
            out.append((healthy(server, client(roots)) if roots else unsafe(server)) if server.process.poll() is None else "refused")
            server.stop()
        return out

    with ThreadPoolExecutor(4) as pool:
        for case, both in zip(cases, pool.map(seen, cases)):
            compare(case[0], both)


def compare(name, both):
    note((both[0] == both[1]) != (name in KNOWN), f"{name}: {both[0]}" + (f" / {both[1]}" if both[0] != both[1] else ""))


def unsafe(server):
    """Whether it speaks plain HTTP."""
    with server.plain(30) as s:
        s.sendall(message("GET", "/health"))
        return answer(s)[0][:15]


def said(server, *args, before=b""):
    """What `openssl` gets as a client: whether it's an answer. It says `before` to its own prompt first."""
    p = subprocess.Popen(["openssl", "s_client", "-connect", f"127.0.0.1:{server.port}", "-CAfile", room / "ca.pem", "-verify_return_error", *map(str, args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for piece in (before, message("GET", "/health")):
            if piece:
                time.sleep(0.3)
                p.stdin.write(piece)
                p.stdin.flush()
        time.sleep(0.3)
        return "answers" if b'"available"' in p.communicate(b"Q\n", timeout=10)[0] else "refuses"
    except (BrokenPipeError, subprocess.TimeoutExpired):
        return "refuses"
    finally:
        p.kill()
        p.wait()


def chosen(server):
    """The protocol the server chooses for a client that offers HTTP/2 alone."""
    context = client()
    context.set_alpn_protocols(["h2"])
    try:
        with context.wrap_socket(server.plain(5), server_hostname="127.0.0.1") as s:
            return str(s.selected_alpn_protocol())
    except (OSError, ssl.SSLError):
        return "refuses"


def by_hand(server, size=None, change=lambda b: b, rude=False):
    """A client whose bytes go through our hands: in pieces of `size`, or changed. A rude one hangs up without a word."""
    come, go = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = client().wrap_bio(come, go, server_hostname="127.0.0.1")
    out = bytearray()
    with server.plain(5) as s:
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        def flush():
            data = change(go.read())
            for at in range(0, len(data), size or max(len(data), 1)):
                s.sendall(data[at : at + (size or len(data))])

        def until(step):
            while True:
                try:
                    return step()
                except ssl.SSLWantReadError:
                    flush()
                    piece = s.recv(65536)
                    if not piece:
                        raise ConnectionResetError from None
                    come.write(piece)

        try:
            until(tls.do_handshake)
            tls.write(message("GET", "/health"))
            flush()
            if rude:
                return "gone"
            while b"available" not in out:
                out += until(lambda: tls.read(65536))
            return "answers"
        except (OSError, ssl.SSLError):
            return "refuses"


def raw(server, data):
    with server.plain(10) as s:
        try:
            s.sendall(data)
            while piece := s.recv(65536):
                if piece.startswith(b"HTTP"):
                    return "plain HTTP"
            return "ends it"
        except ConnectionResetError:
            return "ends it"
        except TimeoutError:
            return "waits"


def again(server):
    """A client that comes back with what it kept of its last session."""
    context, session = client(), None
    for _ in range(3):
        with context.wrap_socket(server.plain(5), server_hostname="127.0.0.1", session=session) as s:
            s.sendall(message("GET", "/health"))
            if b"available" not in answer(s)[1]:
                return "refuses"
            session = s.session
    return "answers"


def clients(servers):
    cases = [(f"{suite} with {group}", lambda s, a=("-tls1_3", "-ciphersuites", suite, "-groups", group): said(s, *a)) for suite in SUITES for group in ("X25519", "P-256", "P-384")]
    cases += [(f"a client that only knows {what}", lambda s, a=args: said(s, "-tls1_3", *a)) for what, args in {
        "a curve we don't": ("-groups", "P-521"), "large primes": ("-groups", "ffdhe2048"), "HTTP/2 and 1.1": ("-alpn", "h2,http/1.1"), "HTTP/1.1": ("-alpn", "http/1.1"), "another protocol": ("-alpn", "smtp"),
        "RSA signatures": ("-sigalgs", "rsa_pss_rsae_sha256")}.items()]
    cases += [("a client that only knows HTTP/2", chosen), ("a client that guesses the wrong curve first", lambda s: said(s, "-tls1_3", "-groups", "P-521:X25519")), ("a client that names no server", lambda s: said(s, "-noservername")), ("a client that names another server", lambda s: said(s, "-servername", "other.example")),
              ("a client with a certificate nobody asked for", lambda s: said(s, "-cert", room / "ed.pem", "-key", room / "ed.key")), ("a client that changes its keys", lambda s: said(s, "-tls1_3", before=b"k\n")), ("a client that wants ours changed too", lambda s: said(s, "-tls1_3", before=b"K\n")),
              ("a client that comes back", again), ("a hello byte by byte", lambda s: by_hand(s, 1)), ("a hello in pieces of 100", lambda s: by_hand(s, 100)), ("a hello with a wrong byte", lambda s: by_hand(s, change=lambda b: b[:30] + b"\0" + b[31:-1] + bytes([b[-1] ^ 1]) if len(b) > 31 else b)),
              ("a client that hangs up without a word", lambda s: by_hand(s, rude=True)), ("noise", lambda s: raw(s, random.Random(3).randbytes(5000))), ("a record that's too long", lambda s: raw(s, b"\x16\x03\x01\xff\xff" + bytes(70000))),
              ("a record of nothing", lambda s: raw(s, b"\x16\x03\x01\x00\x00")), ("an alert first", lambda s: raw(s, b"\x15\x03\x03\x00\x02\x02\x28")), ("data before the hello", lambda s: raw(s, b"\x17\x03\x03\x00\x20" + bytes(32)))]
    for s in servers:
        healthy(s, client())
    with ThreadPoolExecutor(4) as pool:
        for (name, _), both in zip(cases, pool.map(lambda c: [c[1](s) for s in servers], cases)):
            compare(name, both)
    note(healthy(servers[1], client()) == ("TLSv1.3", "available"), "after all of them BINARY answers")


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
    compare("TLS 1.2", [healthy(s, client(newest=ssl.TLSVersion.TLSv1_2)) for s in (theirs, secure)])
    clients((theirs, secure))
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
