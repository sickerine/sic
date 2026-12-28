#!/usr/bin/env python3
"""Whether joining segments stays within the memory it's given, whatever the fields are like.

    joins.py SERVER [--memory 32,128] [--records 12000000] [--over 4] [--only large,many,distinct]

Loads records of three kinds, and then has a server join them that may use so many MB for indexing:
  large      one field with several values a record, which takes more than all others together
  many       sixty fields with few different values, for a twentieth of the records
  distinct   a field in which every record has a value of its own
The server is started again before it joins, with nothing left in memory from loading. What it holds then besides files
may be at most `--over` MB more than it was given. With far fewer records every join fits, and a wrong estimate goes
unnoticed. The C library is told to give freed blocks of a megabyte back at once: by itself it keeps some, 15 to 20 MB here,
which says nothing about the join. It needs Linux.
"""
import argparse, glob, http.client, json, os, random, re, shutil, signal, subprocess, sys, tempfile, time

p = argparse.ArgumentParser()
p.add_argument("server"); p.add_argument("--memory", default="32,128"); p.add_argument("--records", type=int, default=12_000_000); p.add_argument("--over", type=float, default=4)
p.add_argument("--only", default="large,many,distinct"); p.add_argument("--port", type=int, default=7761); p.add_argument("--batches", type=int, default=120)
a = p.parse_args()


def large(r, i): return {"id": i, "people": ["%s %d" % (r.choice(("Ana", "Ben", "Cleo", "Dan")), int(r.paretovariate(0.3)) % 2_000_000) for _ in range(r.randint(1, 8))], "year": r.randint(1950, 2030)}
def many(r, i): return {"id": i, **{f"f{k}": r.randint(0, 3 + k * 5) if k % 2 else f"kind {r.randint(0, 3 + k)}" for k in range(60) if r.random() < 0.7}}
def distinct(r, i): return {"id": i, "code": "%016x" % r.getrandbits(64), "number": r.random()}


KINDS = {"large": (large, ["people", "year"]), "many": (many, [f"f{k}" for k in range(60)]), "distinct": (distinct, ["code", "number"])}


def ask(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", a.port, timeout=120)
    c.request(method, path, body, {"Content-Type": "application/x-ndjson" if isinstance(body, bytes) else "application/json"})
    r = c.getresponse(); text = r.read(); c.close()
    if r.status >= 300: raise SystemExit(f"{method} {path}: {r.status} {text[:300]!r}")
    return json.loads(text or b"null")


def family(pid):
    """A process and all it started: the server may be a child of the program."""
    own = []
    for f in glob.glob(f"/proc/{pid}/task/*/children"):
        try: own += open(f).read().split()
        except OSError: pass
    return [pid] + [q for c in own for q in family(int(c))]


def held(pid):
    # The figures in `status` can be several MB off with many threads.
    total = 0
    for q in family(pid):
        try: total += int(re.search(r"Anonymous:\s+(\d+)", open(f"/proc/{q}/smaps_rollup").read())[1]) / 1024
        except (OSError, TypeError): pass
    if not total: raise SystemExit("can't see what the server holds")
    return total


def left():
    """How many bytes are still to be joined."""
    return ask("GET", "/indexes/i/stats?showInternalDatabaseSizes=true")["internalDatabaseSizes"]["segmentsToMerge"]


def start(folder, memory):
    server = subprocess.Popen([a.server, "--db-path", folder + "/data", "--http-addr", f"127.0.0.1:{a.port}", "--no-analytics", "--max-indexing-memory", f"{memory}MiB"], cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "MALLOC_MMAP_THRESHOLD_": "1048576", "MALLOC_TRIM_THRESHOLD_": "1048576"})
    for _ in range(400):
        try: ask("GET", "/health"); return server
        except OSError: time.sleep(0.05)
    raise SystemExit("the server doesn't answer")


def stop(server): server.terminate(); server.wait()


def wait(task):
    while (t := ask("GET", f"/tasks/{task['taskUid']}"))["status"] in ("enqueued", "processing"): time.sleep(0.02)
    if t["status"] != "succeeded": raise SystemExit(str(t))


def run(kind, memory):
    """The most the server held while it only joined, and how many segments there were before and after."""
    make, fields = KINDS[kind]
    folder, r = tempfile.mkdtemp(prefix="joins-"), random.Random(1)
    server = None
    try:
        # Loaded with so little memory that few segments are joined before it counts.
        server = start(folder, 16)
        ask("POST", "/indexes", json.dumps({"uid": "i", "primaryKey": "id"}))
        last = ask("PATCH", "/indexes/i/settings", json.dumps({"searchableAttributes": ["year"], "filterableAttributes": fields}))
        size = (a.records // 20 if kind == "many" else a.records) // a.batches
        for k in range(a.batches):
            last = ask("POST", "/indexes/i/documents", "\n".join(json.dumps(make(r, i)) for i in range(k * size, (k + 1) * size)).encode())
        segments = lambda: len(glob.glob(folder + "/data/**/*.seg", recursive=True))
        wait(last)
        # A join that an upload interrupted is only tried again after a while. A new process doesn't wait, and holds nothing from before.
        stop(server); server = start(folder, memory)
        # It opens the index for this and joins afterwards.
        wait(ask("POST", "/indexes/i/documents", b'{"id": 1000000000}')); before = segments()
        most, asked, end = 0, time.time(), time.time() + 1800
        while True:
            most = max(most, held(server.pid))
            if time.time() - asked > 2:
                if left() == 0: break
                if time.time() > end: raise SystemExit("half an hour of joining, and still not done")
                asked = time.time()
            time.sleep(0.005)
        return most, before, segments()
    finally:
        if server: stop(server)
        shutil.rmtree(folder)


signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
bad = 0
for kind in a.only.split(","):
    for memory in map(int, a.memory.split(",")):
        most, before, after = run(kind, memory)
        ok = most <= memory + a.over; bad += not ok or after >= before
        print(f"{kind:9} {memory:4} MB given, {most:6.0f} MB held at most, {before} segments became {after}{'' if ok else '   TOO MUCH'}{'' if after < before else '   nothing was joined'}", flush=True)
sys.exit(1 if bad else 0)
