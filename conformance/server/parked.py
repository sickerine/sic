#!/usr/bin/env python3
"""Uploads whose tasks wait for the disk, many more than the server has threads for them.

    parked.py BINARY [--clients 80]

The disk is held up on purpose: BINARY runs with its own `fdatasync` and `fsync`, which wait while a file exists, or
fail while another one does. While it's held up nobody may hear that an upload is taken, and everything else has to be
answered as always. Then the disk goes on, or refuses, or is full, or the server is killed or told to stop. Each client
has to hear of its own task, whatever comes behind an upload on the same connection is answered after it, and every task
that was promised has to be there after a restart, with its documents. All of it runs plainly and with TLS.
It needs `cc`, `openssl`, and for the full disk `unshare` and `nsenter`: Linux only.
"""

import argparse
import json
import os
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import free_port, spawn  # noqa: E402

SHIM = """
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdlib.h>
#include <unistd.h>
static int is(const char *name) { const char *path = getenv(name); return path && !access(path, F_OK); }
static int go(const char *name, int fd) {
  int (*real)(int) = dlsym(RTLD_NEXT, name);
  while (is("HELD")) usleep(2000);
  if (is("BROKEN")) { errno = ENOSPC; return -1; }
  return real(fd);
}
int fdatasync(int fd) { return go("fdatasync", fd); }
int fsync(int fd) { return go("fsync", fd); }
"""

o = argparse.ArgumentParser()
o.add_argument("binary")
o.add_argument("--clients", type=int, default=80)
o = o.parse_args()
binary = str(Path(o.binary).resolve())
room = Path(tempfile.mkdtemp(prefix="parked-"))
held, broken = room / "held", room / "broken"
wrong = 0


def note(good, what, more=""):
    global wrong
    wrong += not good
    print("ok    " if good else "WRONG ", what, "" if good else more, flush=True)


class Server:
    def __init__(self, folder, secure, inside=None):
        self.folder, self.secure, self.inside = folder, secure, inside
        self.context = ssl.create_default_context(cafile=room / "cert.pem") if secure else None
        self.start()

    def start(self):
        self.port = free_port()
        command = ["env", f"LD_PRELOAD={room}/shim.so", f"HELD={held}", f"BROKEN={broken}", binary]
        command += ["--http-addr", f"127.0.0.1:{self.port}", "--no-analytics", "--db-path", f"{self.folder}/data"]
        if self.secure:
            command += ["--ssl-cert-path", f"{room}/cert.pem", "--ssl-key-path", f"{room}/key.pem"]
        if self.inside:
            command = ["nsenter", "--preserve-credentials", "-U", "-m", "-t", str(self.inside), *command]
        with open(f"{self.folder}.log", "ab") as log:
            self.process = spawn(command, stdout=log, stderr=log)
        until = time.monotonic() + 20
        while time.monotonic() < until:
            try:
                if self.ask("GET", "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.02)
        raise SystemExit("the server didn't start:\n" + Path(f"{self.folder}.log").read_text(errors="replace")[-2000:])

    def connect(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=20)
        return self.context.wrap_socket(s, server_hostname="127.0.0.1") if self.secure else s

    def ask(self, method, path, body=None):
        with self.connect() as s:
            s.sendall(message(method, path, body))
            return Reader(s).answer()

    def settle(self):
        """Waits until no task is left to do."""
        until = time.monotonic() + 60
        while self.ask("GET", "/tasks?statuses=enqueued,processing&limit=1")[1]["total"]:
            if time.monotonic() > until:
                return False
            time.sleep(0.02)
        return True

    def sockets(self):
        """Connections it has open, of all its processes."""
        ids = [self.process.pid]
        for pid in ids:
            for task in Path(f"/proc/{pid}/task").glob("*/children"):
                ids += map(int, task.read_text().split())
        count = 0
        for pid in ids:
            for fd in Path(f"/proc/{pid}/fd").iterdir():
                try:
                    count += os.readlink(fd).startswith("socket:")
                except OSError:
                    pass
        return count

    def end(self, how=signal.SIGKILL):
        """Whether it ended within 20 seconds."""
        self.process.send_signal(how)
        try:
            self.process.wait(20)
            return True
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            return False


def message(method, path, body=None):
    body = b"" if body is None else json.dumps(body).encode()
    return f"{method} {path} HTTP/1.1\r\nhost: a\r\ncontent-type: application/json\r\ncontent-length: {len(body)}\r\n\r\n".encode() + body


class Reader:
    """Answers from a connection, one after the other."""

    def __init__(self, s):
        self.s, self.got = s, b""

    def more(self):
        some = self.s.recv(65536)
        if not some:
            raise ConnectionError("closed")
        self.got += some

    def answer(self):
        while b"\r\n\r\n" not in self.got:
            self.more()
        head, _, self.got = self.got.partition(b"\r\n\r\n")
        size = next(int(line.split(b":")[1]) for line in head.lower().split(b"\r\n") if line.startswith(b"content-length:"))
        while len(self.got) < size:
            self.more()
        body, self.got = self.got[:size], self.got[size:]
        return int(head.split()[1]), json.loads(body or b"null")


class Client(threading.Thread):
    """Sends an upload to an index of its own and something else right behind it, and notes the answers."""

    def __init__(self, server, name, size=1):
        super().__init__(daemon=True)
        self.name, self.first, self.second, self.x = name, None, None, None
        self.s = server.connect()
        rows = [{"id": n, "of": name, "text": "x" * 200} for n in range(size)]
        self.s.sendall(message("POST", f"/indexes/{name}/documents", rows) + message("GET", "/version"))
        self.start()

    def run(self):
        try:
            r = Reader(self.s)
            self.first = r.answer()
            self.second = r.answer()
        except (OSError, ValueError) as x:
            self.x = x

    def leave(self):
        """Hangs up at once, without a word."""
        raw = self.s
        raw.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\1\0\0\0\0\0\0\0")
        raw.shutdown(socket.SHUT_RDWR)
        raw.close()

    def promised(self):
        return self.first is not None and self.first[0] == 202


def uploads(server, name, size=1):
    held.touch()
    out = [Client(server, f"{name}-{i}", size) for i in range(o.clients)]
    time.sleep(1)
    return out


def finish(clients):
    held.unlink(missing_ok=True)
    for c in clients:
        c.join(30)


def check_answers(what, clients):
    """Everybody hears of its own task, then gets the second answer."""
    bad = [(c.name, c.first, c.second, c.x) for c in clients if not c.promised() or c.first[1]["indexUid"] != c.name or not c.second or "pkgVersion" not in c.second[1]]
    note(not bad, f"{what}: everybody hears of its own task, and what came behind it is answered next", f"{len(bad)} of {len(clients)}, such as {bad[:2]}")
    ids = [c.first[1]["taskUid"] for c in clients if c.promised()]
    note(len(set(ids)) == len(ids), f"{what}: no task is promised twice")


def check_kept(what, server, clients, size=1):
    """Every task that was promised is there and done, with its documents. Nobody was told no whose task is there."""
    lost = []
    note(server.settle(), f"{what}: all tasks end")
    for c in clients:
        if c.promised():
            task = server.ask("GET", f"/tasks/{c.first[1]['taskUid']}")[1]
            found = server.ask("GET", f"/indexes/{c.name}/documents?limit=1")[1]
            if task.get("indexUid") != c.name or task.get("status") != "succeeded" or found.get("total") != size:
                lost.append((c.name, task, found))
        elif c.first:
            tasks = server.ask("GET", f"/tasks?indexUids={c.name}")[1]
            if tasks["total"]:
                lost.append((c.name, c.first, tasks))
    kept = sum(c.promised() for c in clients)
    note(not lost, f"{what}: the {kept} tasks that were promised are there with their documents, and none that was refused", f"{len(lost)}, such as {lost[:2]}")


def held_up(server, how):
    """The disk takes its time, and some hang up."""
    what = f"{how}, disk held up"
    server.ask("POST", "/indexes/films/documents", [{"id": 1, "title": "a film"}])
    server.settle()
    before = server.sockets()
    clients = uploads(server, "held")
    note(not any(c.first for c in clients), f"{what}: nobody hears anything before the task is safe")
    slow = []
    for ask in [("POST", "/indexes/films/search", {"q": "film"}), ("GET", "/health"), ("GET", "/indexes/films/documents?limit=1"), ("GET", "/indexes/films/settings"), ("GET", "/stats")] * 4:
        begun = time.monotonic()
        try:
            status = server.ask(*ask)[0]
        except OSError as x:
            status = x
        if status != 200 or time.monotonic() - begun > 2:
            slow.append((*ask, status, round(time.monotonic() - begun, 2)))
    note(not slow, f"{what}: everything else is answered meanwhile", str(slow[:3]))
    gone, stay = clients[::4], [c for i, c in enumerate(clients) if i % 4]
    for c in gone:
        c.leave()
    time.sleep(0.3)
    finish(stay)
    check_answers(what, stay)
    check_kept(what, server, stay)
    total = server.ask("GET", "/tasks?limit=0")[1]["total"]
    note(total == len(clients) + 1, f"{what}: the tasks of those who hung up are there too", f"{total} tasks")
    for c in stay:
        c.s.close()
    until = time.monotonic() + 5
    while server.sockets() > before and time.monotonic() < until:
        time.sleep(0.05)
    note(server.sockets() <= before, f"{what}: no connection is left over", f"{before} before, {server.sockets()} after")


def refused(server, how):
    """The disk refuses to make them safe."""
    what = f"{how}, disk refuses"
    clients = uploads(server, "refused")
    broken.touch()
    finish(clients)
    yes = sum(c.promised() for c in clients)
    heard = [c for c in clients if c.first and c.first[0] == 422 and c.first[1]["code"] in ("no_space_left_on_device", "io_error") and c.second]
    note(not yes and len(heard) == len(clients), f"{what}: everybody is told no, and what came behind it is answered", f"{yes} were promised, {len(heard)} refused, such as {[(c.first, c.x) for c in clients][:2]}")
    broken.unlink()
    again = uploads(server, "after")
    finish(again)
    check_answers(f"{what}, then not any more", again)
    check_kept(f"{what}, then not any more", server, clients + again)
    server.end()
    server.start()
    check_kept(f"{what}, after a restart", server, clients + again)


def ended(server, how, name, signal_):
    """The server is killed or told to stop while uploads wait, some of them already answered."""
    what = f"{how}, {name}"
    early = uploads(server, f"early-{name}")
    finish(early)
    late = uploads(server, f"late-{name}")
    if signal_ == signal.SIGTERM:
        threading.Timer(0.5, lambda: held.unlink(missing_ok=True)).start()
    note(server.end(signal_), f"{what}: it ends")
    finish(late)
    note(signal_ == signal.SIGTERM or not any(c.first for c in late), f"{what}: nobody was promised a task that wasn't safe")
    server.start()
    check_answers(f"{what}, before", early)
    check_kept(what, server, early + late)


def full(secure, how):
    """The disk is full: some fit and some don't."""
    what = f"{how}, disk full"
    folder = room / f"small-{how}"
    folder.mkdir()
    space = subprocess.Popen(["unshare", "-rm", "sh", "-c", 'mount -t tmpfs -o size=64m tmpfs "$0" && echo ready && exec sleep 600', str(folder)], stdout=subprocess.PIPE)
    server = None
    try:
        if space.stdout.readline() != b"ready\n":
            return note(False, f"{what}: a small disk can be made")
        server = Server(folder, secure, space.pid)
        filler = Path(f"/proc/{space.pid}/root{folder}/filler")
        disk = os.statvfs(filler.parent)
        # Room for about a third of what comes. The log takes its space in advance, so much has to come.
        size = 400
        room_for = o.clients * size * 240 // 3
        with open(filler, "wb") as f:
            f.write(b"\1" * max(0, disk.f_bavail * disk.f_frsize - room_for))
        clients = uploads(server, "full", size)
        finish(clients)
        yes, no = [c for c in clients if c.promised()], [c for c in clients if c.first and c.first[0] >= 400]
        note(len(yes) + len(no) == len(clients) and no, f"{what}: everybody is told, some no", f"{len(yes)} yes, {len(no)} no, such as {[(c.first, c.x) for c in clients if c not in yes and c not in no][:2]}")
        print(f"       {len(yes)} fit, {len(no)} didn't: {no[0].first if no else ''}")
        note(all(c.second for c in clients), f"{what}: what came behind them is answered")
        filler.unlink()
        # What was promised may have failed for want of room, but it has to be there.
        there = [c for c in yes if server.ask("GET", f"/tasks/{c.first[1]['taskUid']}")[1].get("indexUid") == c.name]
        note(len(there) == len(yes), f"{what}: what was promised is there")
        again = uploads(server, "room", 1)
        finish(again)
        check_answers(f"{what}, then with room", again)
        check_kept(f"{what}, then with room", server, again)
        server.end()
        server.start()
        check_kept(f"{what}, after a restart", server, again)
        there = [c for c in yes if server.ask("GET", f"/tasks/{c.first[1]['taskUid']}")[1].get("indexUid") == c.name]
        note(len(there) == len(yes), f"{what}: what was promised is there after a restart")
        ghosts = [c.name for c in no if server.ask("GET", f"/tasks?indexUids={c.name}")[1]["total"]]
        note(not ghosts, f"{what}: what was refused isn't", str(ghosts[:3]))
    finally:
        if server:
            server.end()
        space.kill()
        space.wait()


def main():
    (room / "shim.c").write_text(SHIM)
    subprocess.run(["cc", "-shared", "-fPIC", "-O1", "-o", room / "shim.so", room / "shim.c", "-ldl"], check=True)
    # A certificate that isn't an authority's: sic refuses one that signs itself and says it is.
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-keyout", room / "key.pem", "-out", room / "cert.pem", "-subj", "/CN=localhost", "-days", "30", "-addext", "subjectAltName=IP:127.0.0.1", "-addext", "basicConstraints=critical,CA:FALSE"], check=True, capture_output=True)
    with ProcessPoolExecutor(2) as pool:
        bad = sum(pool.map(attempt, (False, True), ("plain", "TLS")))
    print("all good" if not bad else f"{bad} wrong")
    return bad


def attempt(secure, how):
    """All of it, with files of its own. Tells how much was wrong."""
    global held, broken
    held, broken = room / f"held-{how}", room / f"broken-{how}"
    folder = room / how
    folder.mkdir()
    server = Server(folder, secure)
    try:
        held_up(server, how)
        refused(server, how)
        ended(server, how, "killed", signal.SIGKILL)
        ended(server, how, "stopped", signal.SIGTERM)
    finally:
        held.unlink(missing_ok=True)
        broken.unlink(missing_ok=True)
        server.end()
    full(secure, how)
    return wrong


try:
    bad = main()
finally:
    shutil.rmtree(room, ignore_errors=True)
sys.exit(bool(bad))
