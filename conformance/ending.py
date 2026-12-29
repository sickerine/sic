"""Checks that a server ends when it's told to, whatever it's doing and whichever of its two processes is told, that
nothing is missing after the next start, which breakdowns end it for good, and what it doesn't try again."""
import argparse
import glob
import http.client
import json
import os
import random
import select
import shutil
import signal
import socket
import ssl
import subprocess
import tempfile
import time

from ask import Client
from engine import Engine, free_port, spawn

# A server that's asked to end while it's open needs a tenth of a second. A busy machine may take longer.
PATIENCE = 10
# Nothing can end a process while it waits for the disk, so that time doesn't count. It may be so much altogether.
DISK = 120


def child_of(process):
    """The process that does the work. The shell that `spawn` uses leaves another one."""
    until = time.monotonic() + PATIENCE
    while time.monotonic() < until and process.poll() is None:
        for pid in subprocess.run(["pgrep", "-P", str(process.pid)], capture_output=True, text=True).stdout.split():
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as command:
                    if b"--kept" in command.read():
                        return int(pid)
            except (FileNotFoundError, ProcessLookupError):
                pass
        time.sleep(0.02)
    raise SystemExit("the server has no child")


def runs(pid):
    try:
        with open(f"/proc/{pid}/stat") as stat:
            return stat.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False


def children_in(folder):
    """Whether a server's second process still works in this folder."""
    return subprocess.run(["pgrep", "-f", f"^[^ ]* --kept.*{folder}/data"], stdout=subprocess.DEVNULL).returncode == 0


def waits_for_disk(pid):
    """Whether a thread of this process or of its children does."""
    for each in [pid, *subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()]:
        try:
            for thread in os.listdir(f"/proc/{each}/task"):
                with open(f"/proc/{each}/task/{thread}/stat") as stat:
                    if stat.read().rsplit(")", 1)[1].split()[0] == "D":
                        return True
        except (FileNotFoundError, ProcessLookupError):
            pass
    return False


def in_time(ended, *pids):
    """Waits until they've ended. False if they haven't after PATIENCE, not counting what they waited for the disk."""
    began = last = time.monotonic()
    disk = 0
    while not ended() and last - began - disk < PATIENCE and disk < DISK:
        time.sleep(0.005)
        now = time.monotonic()
        # That a disk is slow is only of interest once it takes long.
        if now - began > 1 and any(waits_for_disk(pid) for pid in pids):
            disk += now - last
        last = now
    if disk > 1:
        print(f"  waited {disk:.0f} s for the disk")
    return ended()


def ends(what, process, tell, code):
    """Tells it, and checks that both processes end in time, with this code."""
    child = child_of(process)
    began = time.monotonic()
    tell(child)
    in_time(lambda: process.poll() is not None and not runs(child), process.pid, child)
    left = [pid for pid in (process.pid, child) if runs(pid)]
    for pid in left:
        os.kill(pid, signal.SIGKILL)
    assert not left, f"{what}: still there after {PATIENCE} s"
    assert process.wait() == code, f"{what}: ended with {process.wait()} instead of {code}"
    print(f"{what}: ended after {(time.monotonic() - began) * 1000:.0f} ms")


def open_servers(binary, folder):
    snapshots = ["--schedule-snapshot=1"]
    for options in [], snapshots:
        for name, sent, code in ("TERM", signal.SIGTERM, 0), ("INT", signal.SIGINT, 130):
            for whom in "parent", "child":
                engine = Engine(binary, tempfile.mkdtemp(dir=folder), *options)
                ends(f"{name} to the {whom} {' '.join(options)}", engine.process,
                     lambda child: os.kill(child if whom == "child" else engine.process.pid, sent), code)
    engine = Engine(binary, tempfile.mkdtemp(dir=folder), *snapshots)
    ends("a parent that's killed", engine.process, lambda _: engine.process.kill(), -signal.SIGKILL)


def begin_upload(engine):
    """A request that the server has begun with and never answers, as one that breaks it down."""
    asked = socket.create_connection(("127.0.0.1", engine.port), PATIENCE)
    asked.sendall(b"POST /indexes/docs/documents HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                  b"Content-Length: 5000000\r\nExpect: 100-continue\r\n\r\n")
    assert b"100 Continue" in asked.recv(100)
    return asked


def broken_down(binary, folder):
    """A server that breaks down again and again ends after five times, unless somebody has asked it something since."""
    for what, ask, lasts in ("health checks", lambda _: None, False), ("a request each time", begin_upload, True):
        engine = Engine(binary, tempfile.mkdtemp(dir=folder))
        times, last = 0, None
        while times < 12 and engine.process.poll() is None:
            child = child_of(engine.process)
            if child == last or not engine.healthy():
                time.sleep(0.005)
                continue
            asked = ask(engine)
            os.kill(child, signal.SIGKILL)
            times, last = times + 1, child
            if asked:
                asked.close()
            until = time.monotonic() + PATIENCE
            while runs(child) and time.monotonic() < until:
                time.sleep(0.005)
            if times == 5 and not lasts:
                engine.process.wait(PATIENCE)
        code = engine.process.poll()
        assert (times, code) == ((12, None) if lasts else (5, 128 + signal.SIGKILL)), f"{what}: broke down {times} times, ended with {code}"
        engine.stop()
        print(f"{what}: {'goes on after' if lasts else 'ended after'} {times} breakdowns")


def wait_until(what, done):
    until = time.monotonic() + 30
    while not done():
        assert time.monotonic() < until, what
        time.sleep(0.0005)


def learns(folder):
    """How often in a row a server has begun to learn how to pack the documents of its first index, or 0 if it isn't at it."""
    try:
        with open(f"{folder}/data/indexes/0/joining") as file:
            note = json.load(file)
            return note["tries"] if 0 in note["now"] else 0
    except FileNotFoundError:
        return 0


def ended_while_it_learns(binary, folder):
    """At rest a server learns to pack its documents. If it's killed then, and its parent too, the next one tries again, but not
    for ever. If it's told to end that's no try."""
    rng = random.Random(1)
    papers = [{"id": i, "text": " ".join(f"{rng.getrandbits(40):x}" for _ in range(400))} for i in range(2000)]
    for story, packs in (("TERM", "KILL"), True), (("KILL", "TERM", "KILL", "KILL"), False):
        home = tempfile.mkdtemp(dir=folder)
        engine = Engine(binary, home)
        for first in range(0, len(papers), 200):
            Client(engine).call("POST", "/indexes/docs/documents?primaryKey=id", papers[first:first + 200], 202)
        kills = 0
        for end in story:
            child = child_of(engine.process)
            wait_until(f"{story}: doesn't learn before {end}", lambda: learns(home) == kills + 1)
            if end == "TERM":
                ends("TERM while it learns", engine.process, lambda _: engine.process.terminate(), 0)
                assert not learns(home), "TERM while it learns: left like a breakdown"
            else:
                kills += 1
                engine.process.kill()
                try:
                    os.kill(child, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                wait_until("a killed server is still there", lambda: not runs(child))
            engine.stop()
            engine = Engine(binary, home)
            Client(engine).call("POST", "/indexes/docs/search", {}, 200)
        told = lambda: "times while it learned" in engine.log()
        models = lambda: glob.glob(f"{home}/data/indexes/0/*.part")
        wait_until(f"{story}: neither learns nor says why not", lambda: models() or told())
        assert bool(models()) == packs and told() != packs, story
        wait_until(f"{story}: segments aren't joined", lambda: len(glob.glob(f"{home}/data/indexes/0/*.seg")) == 1)
        engine.stop()
        print(f"{', '.join(story)} while it learns: {'learns after that' if packs else 'gives up learning, and joins segments'}")


def start(binary, folder, *options, **how):
    """A server that can't answer yet, or not in plain HTTP."""
    port = free_port()
    command = [str(binary), "--http-addr", f"127.0.0.1:{port}", "--no-analytics", "--db-path", f"{folder}/data", *options]
    with open(f"{folder}/log", "ab") as log:
        return port, spawn(command, stdout=log, stderr=log, **how)


def make_papers(folder):
    """A certificate, its key, and a pipe that a key can come through."""
    chain, key, pipe = f"{folder}/chain.pem", f"{folder}/key.pem", f"{folder}/pipe"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2",
                    "-keyout", key, "-out", chain, "-subj", "/CN=localhost", "-addext", "basicConstraints=critical,CA:FALSE",
                    "-addext", "subjectAltName=DNS:localhost"], check=True, stderr=subprocess.DEVNULL)
    os.mkfifo(pipe)
    return chain, key, pipe


def told_together(binary, folder):
    """A signal to a whole group reaches both processes, and the parent passes its own on. That's not somebody who asks again."""
    for name, sent, code in ("INT", signal.SIGINT, 130), ("TERM", signal.SIGTERM, 0), ("HUP", signal.SIGHUP, 129):
        home = tempfile.mkdtemp(dir=folder)
        port, process = start(binary, home, start_new_session=True)
        assert answer(process, port, time.monotonic() + PATIENCE), "didn't start"
        child = child_of(process)
        # The last thing it writes goes nowhere, so that it can't end in order.
        os.mkfifo(f"{home}/data/attempt.new")
        os.killpg(process.pid, sent)
        time.sleep(0.5)
        assert runs(child), f"{name} to the group: ended at once, and not in order"
        began = time.monotonic()
        ends(f"{name} to the group, and once more after half a second", process, lambda _: process.send_signal(sent), code)
        assert time.monotonic() - began < 2, f"{name}: a second one didn't end it at once"
    home = tempfile.mkdtemp(dir=folder)
    port, process = start(binary, home, start_new_session=True, preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
    assert answer(process, port, time.monotonic() + PATIENCE), "didn't start"
    child = child_of(process)
    os.killpg(process.pid, signal.SIGHUP)
    time.sleep(0.5)
    assert runs(child), "one that's to outlive its terminal has ended with it"
    os.kill(child, signal.SIGKILL)
    wait_until("one that has outlived its terminal isn't started again", lambda: process.poll() is not None or child_of(process) != child)
    ends("TERM to one that has outlived its terminal", process, lambda _: process.terminate(), 0)


def unreadable_key(binary, folder):
    chain, _, pipe = make_papers(folder)
    for what, key in ("gone", f"{folder}/none"), ("wrong", pipe):
        _, process = start(binary, folder, "--ssl-cert-path", chain, "--ssl-key-path", key)
        if key == pipe:
            with open(pipe, "wb") as target:
                target.write(b"no key")
        assert process.wait(PATIENCE) == 1, what
        with open(f"{folder}/log") as log:
            assert "private key file" in log.read().splitlines()[-1], what
    print("a key that's gone or wrong: ended with a message")


def opening_one(binary, folder):
    """A key that doesn't come keeps a server from being open, as a large dump does for an hour."""
    chain, _, pipe = make_papers(folder)
    for what, tell, code in [("TERM while a server opens", lambda process: process.terminate(), 0),
                             ("a parent that's killed while it opens", lambda process: process.kill(), -signal.SIGKILL)]:
        _, process = start(binary, folder, "--ssl-cert-path", chain, "--ssl-key-path", pipe)
        # This waits until the server reads.
        with open(pipe, "wb"):
            ends(what, process, lambda _: tell(process), code)


def one_with_tls(binary, folder):
    """The key comes through a pipe, so it can be read once."""
    chain, key, pipe = make_papers(folder)
    port, process = start(binary, folder, "--ssl-cert-path", chain, "--ssl-key-path", pipe)
    with open(key, "rb") as source, open(pipe, "wb") as target:
        target.write(source.read())
    trust = ssl.create_default_context(cafile=chain)
    answered = False
    until = time.monotonic() + PATIENCE
    while not answered and time.monotonic() < until:
        try:
            connection = http.client.HTTPSConnection("localhost", port, timeout=2, context=trust)
            connection.request("GET", "/health")
            answered = connection.getresponse().status == 200
        except OSError:
            time.sleep(0.02)
    ends("TERM to one with TLS", process, lambda _: process.terminate(), 0)
    assert answered, "one with TLS: no answer"


def fill(binary, folder, count, wait):
    """Gives a server documents in many small tasks, and kills it as soon as the last is accepted, or done
    and in a dump."""
    engine = Engine(binary, folder)
    c = Client(engine)
    words = [f"word{i}" for i in range(500)]
    rng = random.Random(count)
    for first in range(0, count, 50):
        some = [{"id": i, "text": " ".join(rng.choices(words, k=30))} for i in range(first, min(first + 50, count))]
        last = c.call("POST", "/indexes/docs/documents?primaryKey=id", some, 202)["taskUid"]
    dump = None
    if wait:
        last = c.call("POST", "/dumps", None, 202)["taskUid"]
        while (task := c.call("GET", f"/tasks/{last}"))["status"] != "succeeded":
            assert task["status"] in ("enqueued", "processing"), task
            time.sleep(0.02)
        dump = f"{folder}/dumps/{task['details']['dumpUid']}.dump"
    engine.process.kill()
    engine.stop()
    return dump


def answer(process, port, until):
    """Whether a server answers before this moment. The port listens long before that."""
    asked = None
    while (left := until - time.monotonic()) > 0 and process.poll() is None:
        if asked is None:
            asked = socket.socket()
            if asked.connect_ex(("127.0.0.1", port)):
                asked.close()
                asked = None
                time.sleep(min(left, 0.0005))
                continue
            asked.sendall(b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")
        if select.select([asked], [], [], left)[0]:
            break
    answered = asked is not None and bool(select.select([asked], [], [], 0)[0])
    if asked is not None:
        asked.close()
    return answered


def cut_short(what, binary, make, count, options, rng, rounds, twice=False):
    """Ends a server at random moments of its start, several times in one folder, and then lets it start."""
    folder = make()
    began = time.monotonic()
    port, process = start(binary, folder, *options)
    assert answer(process, port, began + 300), f"{what}: didn't start"
    whole = time.monotonic() - began
    ends(f"{what}, once it's open", process, lambda _: process.terminate(), 0)
    cuts = early = 0
    for _ in range(rounds):
        folder = make()
        for _ in range(rng.randint(1, 3)):
            began = time.monotonic()
            port, process = start(binary, folder, *options)
            moment = began + rng.uniform(0, whole * 1.1)
            early += not answer(process, port, moment)
            time.sleep(max(moment - time.monotonic(), 0))
            sent = rng.choice([signal.SIGTERM, signal.SIGINT])
            process.send_signal(sent)
            if twice:
                time.sleep(rng.uniform(0, 0.01))
                if process.poll() is None:
                    process.send_signal(sent)
            assert in_time(lambda: process.poll() is not None and not children_in(folder), process.pid), f"{what}: still there after {PATIENCE} s"
            # One that doesn't listen for signals yet is ended by the signal itself.
            assert process.wait() in (130 if sent == signal.SIGINT else 0, 128 + sent, -sent), f"{what}: ended with {process.wait()}"
            cuts += 1
        engine = Engine(binary, folder, *options)
        c = Client(engine)
        until = time.monotonic() + 60
        while (n := c.call("GET", "/indexes/docs/stats")["numberOfDocuments"]) != count and time.monotonic() < until:
            time.sleep(0.05)
        assert n == count, f"{what}: {n} of {count} documents"
        failed = c.call("GET", "/tasks?statuses=failed,canceled")["total"]
        assert failed == 0, f"{what}: {failed} tasks failed"
        for i in rng.sample(range(count), 20):
            assert c.call("GET", f"/indexes/docs/documents/{i}")["id"] == i, what
        engine.stop()
        shutil.rmtree(folder)
    print(f"{what}: {cuts} times cut short at some moment of {whole * 1000:.0f} ms, {early} times before it was open, nothing is missing")


def long_starts(binary, root, seed, older, count):
    rng = random.Random(seed)

    def folder():
        return tempfile.mkdtemp(dir=root)

    def copy_of(source):
        def copy():
            target = folder()
            shutil.copytree(f"{source}/data", f"{target}/data")
            return target
        return copy

    source = folder()
    dump = fill(binary, source, count, True)
    cut_short("a dump", binary, folder, count, ["--import-dump", dump, "--ignore-dump-if-db-exists"], rng, 12)
    source = folder()
    fill(binary, source, count, False)
    cut_short("a log with much to do", binary, copy_of(source), count, [], rng, 12)
    cut_short("two signals", binary, copy_of(source), count, [], rng, 12, True)
    if older:
        source = folder()
        fill(older, source, count, True)
        cut_short("a folder of an older version", binary, copy_of(source), count, [], rng, 12)
        source = folder()
        fill(older, source, count, False)
        cut_short("one of an older version with much to do", binary, copy_of(source), count, [], rng, 12)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server")
    parser.add_argument("--older", help="a server of an older version, whose folders are opened too")
    parser.add_argument("--seed", type=int, default=random.randrange(1 << 32))
    parser.add_argument("--documents", type=int, default=20_000, help="how many there are in the folders that are opened")
    options = parser.parse_args()
    binary = os.path.abspath(options.server)
    print("seed", options.seed)
    with tempfile.TemporaryDirectory() as root:
        for check in unreadable_key, opening_one, one_with_tls, open_servers, told_together, broken_down, ended_while_it_learns:
            check(binary, tempfile.mkdtemp(dir=root))
        long_starts(binary, root, options.seed, options.older and os.path.abspath(options.older), options.documents)
