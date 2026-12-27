#!/usr/bin/env python3
"""Measures the queue of tasks and the start of servers that speak Meilisearch's API, in turns.

    tasks.py SERVER... [--rounds N] [--tasks N] [--waiting N] [--folder FOLDER]

A round starts each server on an empty folder and gives it tasks of one small document each. Shown are
medians of the rounds, in the order of the servers. The folders go below FOLDER, or where temporary files go.
"""
import argparse, json, multiprocessing, os, shutil, signal, socket, statistics, subprocess, tempfile, time


class Line:
    """A connection that sends a request and reads the answer with as little of its own as Python allows."""

    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port))
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def ask(self, method, path, body=b""):
        self.s.sendall(b"%s %s HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s" % (method, path, len(body), body))
        got = b""
        while b"\r\n\r\n" not in got:
            more = self.s.recv(1 << 16)
            if not more:
                raise ConnectionError
            got += more
        head, _, rest = got.partition(b"\r\n\r\n")
        size = next(int(x.split(b":")[1]) for x in head.lower().split(b"\r\n") if x.startswith(b"content-length"))
        while len(rest) < size:
            rest += self.s.recv(1 << 16)
        return rest


class Server:
    def __init__(self, program, folder):
        self.program, self.folder = os.path.abspath(program), folder
        os.makedirs(folder, exist_ok=True)

    def start(self):
        """Starts it and returns how long it took until it answered."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        began = time.perf_counter()
        with open(f"{self.folder}/output", "ab") as out:
            self.process = subprocess.Popen([self.program, "--db-path", "data", "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics", "--log-level", "ERROR"],
                                            cwd=self.folder, stdout=out, stderr=out, start_new_session=True)
        while True:
            try:
                self.line = Line(self.port)
                self.line.ask(b"GET", b"/health")
                return time.perf_counter() - began
            except OSError:
                if self.process.poll() is not None or time.perf_counter() - began > 300:
                    raise SystemExit(f"{self.program} didn't start: {open(f'{self.folder}/output').read()[-2000:]}")
                time.sleep(0.0002)

    def stop(self, how):
        (os.killpg if how == signal.SIGKILL else os.kill)(self.process.pid, how)
        self.process.wait()
        time.sleep(0.05)

    def left(self):
        return json.loads(self.line.ask(b"GET", b"/tasks?statuses=enqueued,processing&limit=1"))["total"]

    def memory(self):
        """MB that its processes hold and share with nobody."""
        total = 0
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                if os.getpgid(int(pid)) == self.process.pid:
                    total += sum(int(x.split()[1]) for x in open(f"/proc/{pid}/smaps_rollup") if x.startswith("Private"))
            except OSError:
                pass
        return total / 1024


def send(port, first, count, ready, go):
    line = Line(port)
    ready.release()
    go.wait()
    for i in range(first, first + count):
        line.ask(b"POST", b"/indexes/films/documents", b'[{"id":%d,"title":"a film about %d"}]' % (i, i))


def together(port, lines, count, first):
    """How long it takes until that many connections have sent all their tasks."""
    ready, go = multiprocessing.Semaphore(0), multiprocessing.Event()
    senders = [multiprocessing.Process(target=send, args=(port, first + i * count, count, ready, go)) for i in range(lines)]
    for p in senders:
        p.start()
    for _ in senders:
        ready.acquire()
    began = time.perf_counter()
    go.set()
    for p in senders:
        p.join()
    return time.perf_counter() - began


def median_ms(line, path, n=50):
    took = []
    for _ in range(n):
        began = time.perf_counter()
        line.ask(b"GET", path)
        took.append(time.perf_counter() - began)
    return statistics.median(took) * 1e3


def measure(program, folder, options):
    out, s = {}, Server(program, folder)
    out["start, empty (ms)"] = s.start() * 1e3
    s.line.ask(b"POST", b"/indexes", b'{"uid":"films","primaryKey":"id"}')
    one = []
    for i in range(50):
        began = time.perf_counter()
        uid = json.loads(s.line.ask(b"POST", b"/indexes/films/documents", b'[{"id":%d,"title":"first"}]' % i))["taskUid"]
        while b'"succeeded"' not in s.line.ask(b"GET", b"/tasks/%d" % uid):
            pass
        one.append(time.perf_counter() - began)
    out["one document until done (ms)"] = statistics.median(one) * 1e3
    n, first = options.tasks, 1000
    for lines in (1, 16):
        began = time.perf_counter()
        out[f"accepted a second, {lines} connections"] = n / together(s.port, lines, n // lines, first)
        while s.left():
            time.sleep(0.002)
        out[f"done a second, {lines} connections"] = n / (time.perf_counter() - began)
        first += n
    out["newest 20 tasks (ms)"] = median_ms(s.line, b"/tasks")
    out["tasks that failed (ms)"] = median_ms(s.line, b"/tasks?statuses=failed")
    out["memory after these tasks (MB)"] = s.memory()
    s.stop(signal.SIGTERM)
    out["disk after these tasks (MB)"] = int(subprocess.check_output(["du", "-sk", f"{folder}/data"]).split()[0]) / 1024
    out[f"start, {2 * n} tasks (ms)"] = s.start() * 1e3
    # A big task holds the queue while others wait behind it.
    s.line.ask(b"POST", b"/indexes/big/documents", json.dumps([{"id": i, "text": f"words {i} and {i * 7919 % 100003}" * 5} for i in range(200_000)]).encode())
    together(s.port, 16, options.waiting // 16, first)
    s.stop(signal.SIGKILL)
    out[f"start, killed with {options.waiting} waiting (ms)"] = s.start() * 1e3
    out["of which still wait then"] = s.left()
    while s.left():
        time.sleep(0.01)
    found = json.loads(s.line.ask(b"GET", b"/indexes/films/stats"))["numberOfDocuments"]
    if found != 50 + 2 * (n // 16 * 16) + options.waiting // 16 * 16:
        raise SystemExit(f"{program} has {found} documents")
    s.stop(signal.SIGTERM)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("servers", nargs="+")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--tasks", type=int, default=16_000)
    parser.add_argument("--waiting", type=int, default=16_000)
    parser.add_argument("--folder")
    options = parser.parse_args()
    results = [[] for _ in options.servers]
    for _ in range(options.rounds):
        for program, all in zip(options.servers, results):
            folder = tempfile.mkdtemp(dir=options.folder)
            try:
                all.append(measure(program, folder, options))
            finally:
                shutil.rmtree(folder, ignore_errors=True)
    for name in results[0][0]:
        print(f"{name:45}" + "".join(f"{statistics.median(r[name] for r in all):14,.2f}" for all in results))


if __name__ == "__main__":
    main()
