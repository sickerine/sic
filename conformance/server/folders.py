#!/usr/bin/env python3
"""Starts our server on folders that aren't its own, or that are damaged or in use, and compares every file before and after.

    folders.py MEILISEARCH SIC
"""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import free_port  # noqa: E402

MEILISEARCH, SIC = (str(Path(p).resolve()) for p in sys.argv[1:3])
DOCUMENTS = [{"id": i, "title": f"film {i}"} for i in range(200)]


class Server:
    def __init__(self, program, data, *args):
        self.port = free_port()
        self.said = tempfile.TemporaryFile()
        env = {"PATH": os.environ["PATH"], "MEILI_NO_ANALYTICS": "true"}
        self.process = subprocess.Popen([program, f"--db-path={data}", f"--http-addr=127.0.0.1:{self.port}", *args], cwd=data.parent, env=env, stdout=self.said, stderr=self.said)

    def ask(self, method, path, body=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"}, method=method)
        with urllib.request.urlopen(r, timeout=10) as answer:
            return json.load(answer)

    def runs(self):
        """Whether it gets as far as answering."""
        while self.process.poll() is None:
            try:
                self.ask("GET", "/health")
                return True
            except OSError:
                time.sleep(0.05)
        return False

    def idle(self):
        while self.ask("GET", "/tasks?statuses=enqueued,processing")["total"]:
            time.sleep(0.05)

    def end(self, how=signal.SIGTERM):
        # The server is a child of the one that was started, and would go on for a moment without it.
        children = subprocess.run(["pgrep", "-P", str(self.process.pid)], capture_output=True, text=True).stdout.split() if how == signal.SIGKILL else []
        self.process.send_signal(how)
        self.process.wait()
        for child in map(int, children):
            try:
                while True:
                    os.kill(child, how)
                    time.sleep(0.002)
            except ProcessLookupError:
                pass

    def text(self):
        self.said.seek(0)
        return self.said.read().decode()


def fill(program, data, *requests):
    s = Server(program, data)
    assert s.runs(), s.text()
    s.ask("POST", "/indexes/films/documents", DOCUMENTS)
    s.idle()
    for r in requests:
        s.ask("POST", r)
        s.idle()
    s.end()


def state(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "" for p in folder.rglob("*")}


failed = 0


def check(name, good, why=""):
    global failed
    failed += not good
    print("ok    " if good else "FAILED", name, "" if good else why)


def untouched(name, original, says, *args):
    """A start that has to be refused and leave everything as it was."""
    data = original.parent / "copy"
    shutil.copytree(original, data)
    before = state(data)
    s = Server(SIC, data, *args)
    ran = s.runs()
    if ran:
        s.end()
    after = state(data)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    check(name, not ran and s.process.returncode == 1 and says in s.text() and not changed, f"runs: {ran}, changed: {changed[:5]}, says: {s.text()[-300:]}")
    shutil.rmtree(data)


with tempfile.TemporaryDirectory(prefix="folders-") as at:
    at = Path(at)
    theirs, ours = at / "theirs", at / "ours"
    fill(MEILISEARCH, theirs, "/dumps", "/snapshots")
    dump = next((at / "dumps").iterdir()).rename(at / "good.dump")
    (at / "snapshots").rename(at / "their-snapshots")
    fill(SIC, ours, "/snapshots")
    snapshot = next((at / "snapshots").iterdir()).rename(at / "good.snapshot")
    # A dump that's whole until its middle.
    (at / "bad.dump").write_bytes(dump.read_bytes()[: dump.stat().st_size // 2])
    (at / "bad.snapshot").write_bytes(snapshot.read_bytes()[: snapshot.stat().st_size // 2])

    ways = {"plainly": [], "with --upgrade-db": ["--upgrade-db"]}
    for kind in ["dump", "snapshot"]:
        for file in ["good", "bad", "missing"]:
            ways[f"from a {file} {kind}"] = [f"--import-{kind}={at / file}.{kind}"]
            ways[f"from a {file} {kind}, with leave"] = [f"--import-{kind}={at / file}.{kind}", f"--ignore-{kind}-if-db-exists", f"--ignore-missing-{kind}"]

    letters = at / "letters"
    (letters / "indexes").mkdir(parents=True)
    (letters / "indexes/a.txt").write_text("hello")
    no_log, blank_log, bad_log, old_no_log = (shutil.copytree(ours, at / x) for x in ["no-log", "blank-log", "bad-log", "old-no-log"])
    (no_log / "log").unlink()
    (blank_log / "log").write_bytes(b"")
    (bad_log / "log").write_bytes(b"\xff" * 40 + (ours / "log").read_bytes()[40:])
    (old_no_log / "log").unlink()
    (old_no_log / "VERSION").unlink(missing_ok=True)
    for name, folder, says in [("Meilisearch's data", theirs, "is Meilisearch's"), ("a folder of something else", letters, "isn't sic's"), ("our data without its log", no_log, "is missing, but"),
                               ("our data with an empty log", blank_log, "ends at byte 0, but"), ("our data with a damaged log", bad_log, "is damaged at byte 0"), ("our data without its log and VERSION", old_no_log, "isn't sic's")]:
        for way, args in ways.items():
            # With a log, whatever is in it, an import only goes on to read it if it's told to leave a database that exists.
            taken = folder in [blank_log, bad_log] and "from a" in way and "with leave" not in way
            untouched(f"{name}, started {way}", folder, "database already exists" if taken else says, *args)

    # An import that fails in a folder of ours leaves what was there.
    for kind in ["dump", "snapshot"]:
        for name, original in [("a new folder", None), ("our data", ours)]:
            data = at / "tried"
            if original:
                shutil.copytree(original, data)
            before = state(data)
            s = Server(SIC, data, f"--import-{kind}={at}/bad.{kind}")
            check(f"a bad {kind} into {name} is refused", not s.runs() and s.process.returncode == 1, s.text()[-300:])
            check(f"a bad {kind} into {name} leaves what was there", original is None or state(data) == before)
            s = Server(SIC, data, *([] if original else [f"--import-{kind}={at}/good.{kind}"]))
            check(f"after a bad {kind} into {name} everything's there", s.runs() and s.ask("GET", "/indexes/films/stats")["numberOfDocuments"] == len(DOCUMENTS), s.text()[-300:])
            s.end()
            shutil.rmtree(data)

    # Folders made before there was a `VERSION`.
    (ours / "VERSION").unlink(missing_ok=True)
    first = Server(SIC, ours)
    check("our data without VERSION", first.runs() and first.ask("GET", "/indexes/films/stats")["numberOfDocuments"] == len(DOCUMENTS), first.text()[-300:])
    second = Server(SIC, ours)
    check("a second server on the same data is refused", not second.runs() and second.process.returncode == 1 and "another server" in second.text(), second.text()[-300:])
    check("and the first goes on", first.ask("GET", "/health")["status"] == "available")
    first.end(signal.SIGKILL)
    third = Server(SIC, ours)
    check("a start right after kill -9", third.runs(), third.text()[-300:])
    # Those of the server that answers, which the keeper that was started looks after.
    child = int(subprocess.run(["pgrep", "-P", str(third.process.pid)], capture_output=True, text=True).stdout.split()[0])
    os.kill(child, signal.SIGKILL)
    time.sleep(0.5)
    check("the keeper starts it again after kill -9", third.runs() and third.ask("GET", "/indexes/films/stats")["numberOfDocuments"] == len(DOCUMENTS), third.text()[-300:])
    third.end()

    # An import that's killed can be started again, and a start without it says so.
    data = at / "tried"
    for kind, wait in [(kind, wait) for kind in ["dump", "snapshot"] for wait in [None, 0.002, 0.005, 0.01, 0.02, 0.04]]:
        s = Server(SIC, data, f"--import-{kind}={at}/good.{kind}")
        if wait is None:
            until = time.monotonic() + 10
            while not (data / "importing").exists() and time.monotonic() < until:
                pass
        else:
            time.sleep(wait)
        s.end(signal.SIGKILL)
        when = f"killed after {wait} s" if wait else "killed once it had begun"
        half = (data / "importing").exists() and not (data / "log").exists()
        if half:
            untouched(f"half an import of a {kind}, {when}, started plainly", data, "was cut short")
            untouched(f"half an import of a {kind}, {when}, started with a missing one", data, "was cut short", f"--import-{kind}={at}/missing.{kind}", f"--ignore-missing-{kind}")
        s = Server(SIC, data, f"--import-{kind}={at}/good.{kind}", f"--ignore-{kind}-if-db-exists")
        check(f"an import of a {kind}, {when}, is done by the next start{' after half of it' if half else ''}", s.runs() and s.ask("GET", "/indexes/films/stats")["numberOfDocuments"] == len(DOCUMENTS), s.text()[-300:])
        s.end()
        shutil.rmtree(data)

print(f"{failed} failed" if failed else "all fine")
sys.exit(failed > 0)
