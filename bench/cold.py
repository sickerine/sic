#!/usr/bin/env python3
"""Shows what a cold search reads: which parts of the files, and how often it has to wait for the disk.

    cold.py SERVER STORE SET DATA [--index NAME] [--files N] [--searches N] [--kinds A,B] [--out FILE]

SERVER is a sic binary, STORE a folder it wrote (its --db-path) that no other process uses, SET and DATA as for bench.py,
whose questions it asks. All files leave the cache before each question. It goes through them twice:

- With readahead off. `pages` of 4 KB the search needed, and `waits` for one that hadn't been asked for in time, each
  per part of the segments and for all segments together. The first row has the size of each part.
- As it normally runs. Milliseconds, KB and number of reads, and `rounds`: how many of them came one after another. A
  read that is asked for after another has come back begins a new round, so reads asked for together count as one.

Linux, as root, with perf, a C compiler and numpy. CGROUP names a control group to run under, as in engines/machine.py.
The parts follow the format that index/segment.blood, lists.blood and dictionary.blood describe.
"""
import argparse, bisect, collections, ctypes, glob, http.client, json, mmap, os, random, re, signal, statistics, struct, subprocess, sys, tempfile, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "engines"))
import machine
from bench import SETS, clock, questions

FORMATS = {b"SIC.S6.1", b"SIC.N6.1", b"SIC.SEG7", b"SIC.NUM7", b"SIC.SEG8", b"SIC.NUM8", b"SIC.SEV8", b"SIC.NUV8", b"SIC.S9.1", b"SIC.N9.1", b"SIC.S9.2", b"SIC.N9.2", b"SIC.S9.3", b"SIC.N9.3", b"SIC.S9.5", b"SIC.N9.5"}
SHIM = """
#define _GNU_SOURCE
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>
void *mmap(void *at, size_t size, int protection, int flags, int fd, off_t from) {
    void *p = (void *)syscall(SYS_mmap, at, size, protection, flags, fd, from);
    if (p != MAP_FAILED && fd >= 0 && !(protection & (PROT_WRITE | PROT_EXEC))) madvise(p, size, MADV_RANDOM);
    return p;
}
void *mmap64(void *at, size_t size, int protection, int flags, int fd, off_t from) { return mmap(at, size, protection, flags, fd, from); }
"""


def parts(path):
    """Where each part of a segment starts, in order."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        def u64s(at, n):
            f.seek(at)
            return struct.unpack(f"<{n}Q", f.read(8 * n))
        f.seek(size - 8)
        magic = f.read(8)
        if magic not in FORMATS:
            raise SystemExit(f"{path}: another format than this script knows")
        documents, columns, words, vectors, _ = u64s(size - 40, 5)
        table = u64s(columns - 8, 1)[0]
        inside = [words + x for x in u64s(vectors - 56, 6)]
        header = u64s(inside[0], 1)[0]
        rows = header & ((1 << 63) - 1)
        prefix = u64s(inside[0] + 8, 1)[0] if rows else 0
        if header >> 63:
            prefix >>= 30
        spans = 0
        start, zero, ends, rest = u64s(inside[0] + 8, 4) if inside[1] - inside[0] >= 48 else (0, 1, 0, 0)
        columns_of_counts = zero == 0
        if columns_of_counts:
            prefix, spans = ends, ends - start
        elif prefix and not magic.endswith(b"6.1"):
            f.seek(words + 2)
            if struct.unpack("<H", f.read(2))[0] == 3:
                spans = rows + (rows + 7) // 8
        ranking = [(inside[0] - rows - 17, "ranking")] if magic.endswith(b"9.5") else []
        if spans > prefix or words + prefix > (ranking[0][0] if ranking else inside[0]):
            raise SystemExit(f"{path}: invalid start of word counts")
        sums = u64s(size - 56, 1)[0] if magic in (b"SIC.S9.2", b"SIC.N9.2", b"SIC.S9.3", b"SIC.N9.3", b"SIC.S9.5", b"SIC.N9.5") else size - 40
    names = ["count table", "lists", "positions", "spellings", "heads", "directory"]
    return [(0, "keys"), (documents, "records"), (documents + table, "record table"), (columns, "columns"),
            (words, "prefixes"), (words + prefix - spans, "field spans"),
            *([(words + ends, "field ends"), (words + rest, "word counts")] if columns_of_counts else [(words + prefix, "word counts")]),
            *ranking, *zip(inside, names), (vectors, "vectors"), (sums, "sums, footer")]


class Store:
    def __init__(self, folder):
        self.folder, self.starts, self.sizes = folder, {}, collections.Counter()
        for path in machine.files(folder):
            found = parts(path) if path.endswith(".seg") else [(0, "document model" if path.endswith(".part") else "other files")]
            self.starts[path] = ([a for a, _ in found], [n for _, n in found])
            for (a, name), b in zip(found, [a for a, _ in found[1:]] + [os.path.getsize(path)]):
                self.sizes[name] += b - a

    def part(self, path, at):
        starts, names = self.starts[path]
        return names[bisect.bisect(starts, at) - 1]

    def cached(self):
        """Pages in the cache by part. One that belongs to two parts counts for the first."""
        out = collections.Counter()
        for path in self.starts:
            if size := os.path.getsize(path):
                with open(path, "rb") as f, mmap.mmap(f.fileno(), size, prot=mmap.PROT_READ) as m:
                    view = np.frombuffer(m, np.uint8)
                    seen = np.zeros((size + 4095) // 4096, np.uint8)
                    machine.libc.mincore(ctypes.c_void_p(view.ctypes.data), ctypes.c_size_t(size), ctypes.c_void_p(seen.ctypes.data))
                    del view
                for page in np.flatnonzero(seen & 1):
                    out[self.part(path, int(page) * 4096)] += 1
        return out


class Server:
    def __init__(self, program, store, extra={}):
        self.group = machine.Group("cold")
        self.port = random.randrange(20000, 30000)
        machine.evict(store)
        self.process = subprocess.Popen([program, "--db-path", store, "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics"], cwd=tempfile.mkdtemp(),
                                        preexec_fn=self.group.enter, env={**os.environ, **extra}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while True:
            try:
                self.http = http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
                self.http.request("GET", "/health")
                if self.http.getresponse().read():
                    break
            except OSError:
                if self.process.poll() is not None:
                    raise SystemExit("the server ended")
                time.sleep(0.01)

    def search(self, index, body):
        self.http.request("POST", f"/indexes/{index}/search", json.dumps(body), {"Content-Type": "application/json"})
        answer = self.http.getresponse()
        data = answer.read()
        if answer.status != 200:
            raise SystemExit(data)

    def maps(self, store):
        """Mapped files of the store, for each process: start, end, place in the file, path."""
        out = {}
        for p in self.group.processes():
            for line in open(f"/proc/{p}/maps"):
                w = line.split(maxsplit=5)
                if len(w) == 6 and w[5].startswith(store):
                    out.setdefault(p, []).append((*(int(x, 16) for x in w[0].split("-")), int(w[2], 16), w[5].strip()))
        return out

    def close(self):
        self.process.send_signal(signal.SIGTERM)
        self.process.wait()
        self.group.close()


class Watch:
    """Records events of the kernel on the whole machine, with the times of time.monotonic()."""

    def __init__(self, *what):
        self.folder = tempfile.TemporaryDirectory()
        self.perf = sorted(glob.glob("/usr/lib/linux-tools*/*/perf"))[-1:] or ["perf"]
        self.process = subprocess.Popen([*self.perf, "record", "-q", "-a", "-k", "CLOCK_MONOTONIC", "-c", "1", *what, "-o", self.folder.name + "/events"], stderr=subprocess.DEVNULL)
        time.sleep(8)

    def events(self, fields):
        """Ends it and returns a list of words for each event."""
        self.close()
        said = subprocess.run([*self.perf, "script", "-i", self.folder.name + "/events", "-F", fields], capture_output=True, text=True, check=True).stdout
        return [line.split() for line in said.splitlines() if line.strip()]

    def close(self):
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
            self.process.wait()


def alone(program, store, index, asked):
    """Pages and waits per part, for each kind of question."""
    with tempfile.TemporaryDirectory() as t:
        open(t + "/shim.c", "w").write(SHIM)
        subprocess.run(["cc", "-shared", "-fPIC", "-O1", "-o", t + "/shim.so", t + "/shim.c"], check=True)
        server = Server(program, store.folder, {"LD_PRELOAD": t + "/shim.so"})
        watch = Watch("-e", "major-faults", "-d")
        try:
            server.search(index, {"q": "a"})
            log, left = [], 0
            for kind, bodies in asked.items():
                for body in bodies:
                    left = max(left, machine.evict(store.folder, server.group))
                    began = time.monotonic()
                    server.search(index, body)
                    log.append((kind, began, time.monotonic(), server.maps(store.folder), store.cached()))
            if left:
                print(f"up to {left // 1024} KB stayed in the cache\n")
            faults = sorted((float(w[1].rstrip(":")), int(w[0]), int(w[2], 16)) for w in watch.events("pid,time,addr") if len(w) >= 3)
        finally:
            watch.close()
            server.close()
    times, out = [f[0] for f in faults], {}
    for kind, began, ended, maps, pages in log:
        waits = collections.Counter()
        for _, pid, at in faults[bisect.bisect(times, began):bisect.bisect(times, ended)]:
            for start, end, place, path in maps.get(pid, []):
                if start <= at < end:
                    waits[store.part(path, at - start + place)] += 1
        out.setdefault(kind, []).append((pages, waits))
    return out


def rounds(events, ours):
    """Rounds among events (time, process, whether it's an answer, device, first sector, sectors) of one search."""
    count, asked, back = 0, set(), True
    for _, pid, answer, device, sector, length in events:
        if answer:
            came = {(d, s) for d, s in asked if d == device and sector <= s < sector + length}
            asked -= came
            back = back or bool(came)
        elif pid in ours:
            if back:
                count, asked, back = count + 1, set(), False
            asked.add((device, sector))
    return count


def together(program, store, index, asked):
    """Milliseconds, bytes, reads and rounds of each search."""
    server, watch, log = Server(program, store.folder), Watch("-e", "block:block_bio_queue", "-e", "block:block_rq_complete"), []
    try:
        server.search(index, {"q": "a"})
        ours = set(server.group.processes())
        for kind, bodies in asked.items():
            for body in bodies:
                machine.evict(store.folder, server.group)
                before, began, start = server.group.read(), time.monotonic(), clock()
                server.search(index, body)
                took, ended = clock() - start, time.monotonic()
                log.append((kind, began, ended, took * 1000, *(b - a for a, b in zip(before, server.group.read()))))
        events = []
        for w in watch.events("pid,time,event,trace"):
            # 812 1234.567890: block:block_bio_queue: 8,48 RA 123456 + 256 [sic]
            if w[4].startswith("R"):
                plus = w.index("+")
                events.append((float(w[1].rstrip(":")), int(w[0]), "complete" in w[2], w[3], int(w[plus - 1]), int(w[plus + 1])))
    finally:
        watch.close()
        server.close()
    events.sort()
    times, out = [e[0] for e in events], {}
    for kind, began, ended, ms, size, reads in log:
        out.setdefault(kind, []).append((ms, size, reads, rounds(events[bisect.bisect(times, began):bisect.bisect(times, ended)], ours)))
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("server"), p.add_argument("store"), p.add_argument("set", choices=SETS), p.add_argument("data")
    p.add_argument("--index", default="docs"), p.add_argument("--searches", type=int, default=25), p.add_argument("--out")
    p.add_argument("--files", type=int, help="ask about the first of the files only, for a store that was made of those")
    p.add_argument("--kinds", default="empty,word,typing,words,misspelled,phrase,filter,sort,facets,common")
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
    program, store = os.path.abspath(a.server), Store(os.path.abspath(a.store))
    files = sorted(glob.glob(os.path.join(a.data, SETS[a.set]["files"])), key=lambda f: int(re.sub(r"\D", "", os.path.basename(f)) or 0))[:a.files]
    asked = {k: v for k, v in questions(SETS[a.set], files, a.searches).items() if k in a.kinds.split(",")}
    segments = sum(f.endswith(".seg") for f in store.starts)
    print(f"{segments} segments, {sum(map(os.path.getsize, store.starts)) / 1e6:.1f} MB; medians of {a.searches} questions\n")
    single, normal, middle = alone(program, store, a.index, asked), together(program, store, a.index, asked), statistics.median
    names = [n for n in store.sizes if any(pages[n] for rows in single.values() for pages, _ in rows)]
    print("| pages / waits | all | " + " | ".join(names) + " |\n|---|" + "---:|" * (len(names) + 1))
    print(f"| size, MB | {sum(store.sizes.values()) / 1e6:.2f} | " + " | ".join(f"{store.sizes[n] / 1e6:.2f}" for n in names) + " |")
    for kind, rows in single.items():
        cell = lambda get: f"{middle(get(pages) for pages, _ in rows):.0f} / {middle(get(waits) for _, waits in rows):.0f}"
        print(f"| {kind} | {cell(lambda c: sum(c.values()))} | " + " | ".join(cell(lambda c: c[n]) for n in names) + " |")
    print("\n| | ms | slowest ms | KB | reads | rounds |\n|---|" + "---:|" * 5)
    for kind, rows in normal.items():
        ms, size, reads, waited = zip(*rows)
        print(f"| {kind} | {middle(ms):.1f} | {max(ms):.1f} | {middle(size) / 1024:.0f} | {middle(reads):.0f} | {middle(waited):.0f} |")
    if a.out:
        json.dump({"segments": segments, "single": {k: [[dict(x) for x in r] for r in rows] for k, rows in single.items()}, "normal": normal}, open(a.out, "w"), indent=1)


main()
