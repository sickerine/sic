#!/usr/bin/env python3
"""Holds many requests open that clients never finish, and looks whether the others still get answers.

    held.py SERVER [--held 200] [--limit SECONDS]

The held ones are uploads in every format and packing, short and long, settings, and clients that ask for a lot
and don't read it. Meanwhile there are searches, uploads and settings that have to be answered in time. Then the
held uploads are finished, and every document has to be there. In the end some clients hang up halfway, and the
server is killed halfway, after which no file of theirs may be left. It works for Meilisearch too, except for
the files and the memory.
"""

import argparse
import gzip
import http.client
import json
import os
import random
import signal
import socket
import struct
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
p.add_argument("--held", type=int, default=200)
p.add_argument("--limit", type=float, default=3, help="seconds in which an answer has to come")
a = p.parse_args()
folder = tempfile.mkdtemp(prefix="held-")
port, wrong = 0, []


def start():
    global port
    port = free_port()
    server = subprocess.Popen([a.server, "--http-addr", f"127.0.0.1:{port}", "--db-path", f"{folder}/db", "--no-analytics"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(200):
        try:
            return ask("GET", "/health") and server
        except OSError:
            time.sleep(0.05)
    sys.exit("the server doesn't start")


def ask(method, path, body=None, kind="application/json", wait=60):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=wait)
    try:
        c.request(method, path, body if body is None or isinstance(body, bytes) else json.dumps(body).encode(), {"content-type": kind})
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"null")
    finally:
        c.close()


def done(answer):
    while True:
        task = ask("GET", f"/tasks/{answer[1]['taskUid']}")[1]
        if task["finishedAt"]:
            return task
        time.sleep(0.02)


def note(what, good, more=""):
    print(f"{'ok ' if good else 'BAD'} {what} {more}")
    if not good:
        wrong.append(what)


def family(pid):
    """A process and its children: how much memory they have to themselves, in bytes."""
    rows = [r.split() for r in subprocess.run(["ps", "-axo", "pid=,ppid=,rss="], capture_output=True, text=True).stdout.splitlines()]
    mine = {str(pid)}
    for _ in range(3):
        mine |= {r[0] for r in rows if r[1] in mine}
    return sum(int(r[2]) for r in rows if r[0] in mine) * 1024


def files():
    """The uploads on disk. Segments come and go on their own."""
    return len(os.listdir(f"{folder}/db/files"))


def upload(i, rows):
    """A request that adds `rows` documents: its head, and its body as it's sent."""
    docs = [{"id": i * 100_000 + n, "from": i, "text": f"held {i} row {n} " + "lorem ipsum " * 8} for n in range(rows)]
    shape = i % 3
    if shape == 0:
        kind, body = "application/json", json.dumps(docs).encode()
    elif shape == 1:
        kind, body = "application/x-ndjson", b"".join(json.dumps(d).encode() + b"\n" for d in docs)
    else:
        kind, body = "text/csv", b"id:number,from:number,text\n" + b"".join(f"{d['id']},{d['from']},\"{d['text']}\"\n".encode() for d in docs)
    head = f"POST /indexes/held/documents HTTP/1.1\r\nhost: a\r\ncontent-type: {kind}\r\n"
    if i // 3 % 3 == 1:
        body = gzip.compress(body, 1)
        head += "content-encoding: gzip\r\n"
    if i // 3 % 3 == 2:
        cuts = range(0, len(body), 5000)
        body = b"".join(b"%x\r\n%s\r\n" % (len(body[c : c + 5000]), body[c : c + 5000]) for c in cuts) + b"0\r\n\r\n"
        head += "transfer-encoding: chunked\r\n"
    else:
        head += f"content-length: {len(body)}\r\n"
    return head.encode() + b"\r\n", body


def hold(rows):
    """Sends all but the end of an upload on every connection."""
    out = []

    def one(i):
        head, body = upload(i, rows)
        s = socket.create_connection(("127.0.0.1", port), timeout=30)
        cut = random.Random(i).randrange(len(body) // 2, len(body) - 8)
        try:
            s.sendall(head + body[:cut])
            out.append((s, body[cut:]))
        except OSError:
            note(f"upload {i} can be sent", False)

    threads = [threading.Thread(target=one, args=(i,)) for i in range(a.held)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return out


def others(when):
    """What other clients ask for in the meantime, several at once."""
    asked = [("GET", "/health", None), ("POST", "/indexes/films/search", {"q": "film 7"}), ("GET", "/indexes/films/documents?limit=3", None), ("POST", "/indexes/films/documents/fetch", {"limit": 3}), ("GET", "/stats", None),
             ("GET", "/tasks?limit=1", None), ("POST", "/indexes/films/documents", [{"id": 5000, "title": "new"}]), ("PATCH", "/indexes/films/settings", {"sortableAttributes": ["title"]}), ("GET", "/indexes/films/settings", None)]
    slow = {}

    def one(q):
        begin = time.monotonic()
        try:
            status = ask(*q, wait=a.limit)[0]
        except OSError as x:
            status = type(x).__name__
        took = time.monotonic() - begin
        if status not in (200, 202) or took > a.limit:
            slow[f"{q[0]} {q[1]}"] = status
        worst[0] = max(worst[0], took)

    worst = [0]
    for _ in range(3):
        threads = [threading.Thread(target=one, args=(q,)) for q in asked for _ in range(3)]
        [t.start() for t in threads]
        [t.join() for t in threads]
    note(f"others are answered {when}", not slow, f"the slowest took {worst[0] * 1000:.0f} ms" if not slow else str(slow))


server = start()
done(ask("POST", "/indexes/films/documents", [{"id": i, "title": f"film {i}", "text": "word " * 200} for i in range(4000)]))
others("at rest")

for rows, name in ((20, "short"), (20_000, "long")):
    if rows > 20 and a.held > 60:
        rows = 3000 if a.held > 400 else 9000
    before = family(server.pid)
    held = hold(rows)
    time.sleep(1)
    print(f"    {len(held)} {name} uploads are held, {(family(server.pid) - before) / max(len(held), 1) / 1024:.0f} KB of memory for each")
    others(f"while {name} uploads are held")
    good = 0
    for s, rest in held:
        s.settimeout(30)
        try:
            for at in range(0, len(rest), max(1, len(rest) // 3)):
                s.sendall(rest[at : at + max(1, len(rest) // 3)])
            answer = s.recv(4000)
            good += answer.startswith(b"HTTP/1.1 202")
        except OSError:
            pass
        s.close()
    note(f"held {name} uploads are taken in the end", good == a.held, f"{good} of {a.held}")
    while ask("GET", "/tasks?statuses=enqueued,processing&limit=1")[1]["total"]:
        time.sleep(0.1)
    count = ask("GET", "/indexes/held/stats")[1]["numberOfDocuments"]
    note("every document is there", count == a.held * rows, f"{count} of {a.held * rows}")
    done(ask("DELETE", "/indexes/held"))
    time.sleep(1)
    left = len(os.listdir(f"{folder}/db/indexes"))
    note("a deleted index leaves no files", left == 1, f"{left} left with one index")

held = []
for i in range(a.held):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    s.connect(("127.0.0.1", port))
    s.sendall(b"GET /indexes/films/documents?limit=4000 HTTP/1.1\r\nhost: a\r\n\r\n")
    held.append(s)
    # macOS resets connections beyond the 128 that the server hasn't accepted yet.
    time.sleep(0.001)
time.sleep(1)
others("while clients don't read their answers")
for s in held:
    s.close()

stop = threading.Event()


def vanish():
    """Connects and is gone at once, again and again."""
    while not stop.wait(0.001):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            try:
                s.connect(("127.0.0.1", port))
            except OSError:
                pass


vanishing = [threading.Thread(target=vanish) for _ in range(4)]
[t.start() for t in vanishing]
others("while clients connect and vanish")
stop.set()
[t.join() for t in vanishing]

time.sleep(1)
before = files()
held = hold(300)
time.sleep(0.5)
for s, _ in held:
    s.close()
time.sleep(1.5)
note("nothing is left of clients that hang up", files() == before, f"{files() - before} files")
others("after that")
time.sleep(1)
before = files()
held = hold(300)
time.sleep(0.5)
between = files()
server.send_signal(signal.SIGKILL)
server.wait()
time.sleep(1)
server = start()
time.sleep(0.5)
note("nothing is left after a kill", files() <= before, f"{between - before} files before the start, {files() - before} after it")
others("after the kill")
server.terminate()
server.wait()
subprocess.run(["rm", "-rf", folder])
print("all good" if not wrong else f"{len(wrong)} wrong")
sys.exit(bool(wrong))
