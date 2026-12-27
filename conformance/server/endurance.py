#!/usr/bin/env python3
"""Uses a server for an hour as a site would, and tells whether anything grows, gets slower or goes wrong.

    endurance.py BINARY [--minutes 60] [--records 50000] [--clients 8] [--out FILE]

Records come and go, but their number and their kind stay the same, so whatever keeps growing is a leak. Every minute the load
pauses for a fixed set of searches. In the end every document is compared with what was sent. A second server with the same records
gets nothing but a minute of searches at the start and at the end: what gets slower there too is the machine. BINARY may be Meilisearch."""
import argparse, collections, http.client, json, os, random, re, shutil, socket, statistics, struct, subprocess, sys, tempfile, threading, time

p = argparse.ArgumentParser()
p.add_argument("server"); p.add_argument("--minutes", type=float, default=60); p.add_argument("--records", type=int, default=50_000)
p.add_argument("--clients", type=int, default=8); p.add_argument("--rate", type=float, default=10, help="searches per second and client"); p.add_argument("--port", type=int, default=7741)
p.add_argument("--out"); p.add_argument("--seed", type=int, default=1)
a = p.parse_args()
R = random.Random(a.seed)
WORDS = ["".join(R.choice("bcdfghklmnprstvz") + R.choice("aeiou") for _ in range(R.randint(1, 4))) + R.choice(["", "n", "s", "r"]) for _ in range(20_000)]
GENRES = [w.title() for w in WORDS[:20]]
folder = tempfile.mkdtemp(prefix="endurance-")
wrong, took, count = collections.Counter(), [], collections.Counter()
calm, over = threading.Event(), threading.Event()  # whether the load may go on, and whether it's over
calm.set()


def word(r): return WORDS[min(int(r.paretovariate(0.6)) - 1, len(WORDS) - 1)]
def vector(r): return [round(r.uniform(-1, 1), 3) for _ in range(8)]


def record(r, i):
    return {"id": i, "group": i % (a.records // 10), "title": " ".join(word(r) for _ in range(r.randint(2, 6))), "text": " ".join(word(r) for _ in range(r.randint(10, 60))),
            "genres": r.sample(GENRES, r.randint(1, 3)), "price": r.randint(1, 1000), "_geo": {"lat": round(r.uniform(-60, 60), 3), "lng": round(r.uniform(-180, 180), 3)},
            "_vectors": {"own": vector(r) if i % 10 == 0 else None}}


class Client:
    """A connection that says what went wrong. `good` are the answers that are right."""
    def __init__(self, port=a.port): self.c, self.port = None, port
    def ask(self, method, path, body=None, good=(200, 201, 202, 204), note=True):
        begin = time.perf_counter()
        try:
            self.c = self.c or http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
            self.c.request(method, path, None if body is None else json.dumps(body), {"content-type": "application/json"})
            r = self.c.getresponse(); data = r.read(); status = r.status
        except (OSError, http.client.HTTPException) as x:
            self.c = None; data, status = b"", type(x).__name__
        if status not in good and note: wrong[f"{method} {re.sub(r'[0-9]+', 'N', path)} {status} {data[:200].decode('utf-8', 'replace')}"] += 1
        return json.loads(data) if data[:1] in (b"{", b"[") else None, time.perf_counter() - begin


def search(r):
    """A search of any kind: its path and its body."""
    w = word(r); q = r.choice([w, w[:2], w[:4], f"{w} {word(r)}", w[:2] + "x" + w[2:], f'"{w} {word(r)}"', f"{w} -{word(r)}", ""])
    b = {"q": q}; live = "/indexes/live"
    kind = r.randrange(14)
    if kind == 0: b |= {"filter": f"price < {r.randint(1, 1000)} AND genres = {r.choice(GENRES)}", "facets": ["genres", "price"]}
    if kind == 1: b |= {"sort": [r.choice(["price:asc", "price:desc", f"_geoPoint({r.randint(-50, 50)}, {r.randint(-90, 90)}):asc"])], "hitsPerPage": 10, "page": r.randint(1, 5)}
    if kind == 2: b |= {"attributesToHighlight": ["*"], "attributesToCrop": ["text"], "showMatchesPosition": True, "showRankingScoreDetails": True}
    if kind == 3: b |= {"vector": vector(r), "hybrid": {"embedder": "own", "semanticRatio": r.choice([0.5, 1])}}
    if kind == 4: b |= {"distinct": "price", "matchingStrategy": "all", "rankingScoreThreshold": 0.4}
    if kind == 5: return "POST", "/multi-search", {"queries": [{"indexUid": u, "q": word(r)} for u in ("live", "one", "two")]}
    if kind == 6: return "POST", "/multi-search", {"federation": {}, "queries": [{"indexUid": u, "q": word(r)} for u in ("live", "live", "one")]}
    if kind == 7: return "POST", live + "/facet-search", {"facetName": "genres", "facetQuery": r.choice(GENRES)[:1], "q": q}
    if kind == 8: return "POST", live + "/documents/fetch", {"filter": f"group = {r.randrange(a.records // 10)}", "limit": 5}
    if kind == 9: return "GET", r.choice(["/stats", "/tasks?limit=5", "/batches?limit=2", live + "/settings", "/health", "/indexes", live + "/search?q=" + w]), None
    if kind == 10: return "POST", r.choice(["/indexes/one", "/indexes/two"]) + "/search", b
    return "POST", live + "/search", b


def searcher(n, port, took, over):
    r, c = random.Random(a.seed * 1000 + n), Client(port)
    while not over.is_set():
        calm.wait(); begin = time.time()
        took.append(c.ask(*search(r))[1]); count["searches"] += 1
        if r.random() < 0.01: c = Client(port)
        time.sleep(max(0, r.uniform(0, 2 / a.rate) - (time.time() - begin)))


def quiet_minute(when):
    """The same searches on both servers while nothing else happens, the used one first and last."""
    for name, port in (("used", a.port), ("idle", a.port + 1), ("idle", a.port + 1), ("used", a.port)):
        end, times = threading.Event(), []
        clients = [threading.Thread(target=searcher, args=(n, port, times, end)) for n in range(a.clients)]
        [t.start() for t in clients]; time.sleep(30); end.set(); [t.join() for t in clients]; times.sort()
        print(f"{when}, {name} server: p50 {times[len(times) // 2] * 1000:.1f} ms, p95 {times[len(times) * 95 // 100] * 1000:.1f} ms of {len(times)} searches", flush=True)


def vanisher():
    """Clients that are gone at once, in the middle of an upload, or before their answer."""
    r = random.Random(a.seed + 7); post = b"POST /indexes/live/documents HTTP/1.1\r\nhost: a\r\ncontent-type: application/json\r\ncontent-length: 900000\r\n\r\n[" + b" " * 300_000
    while not over.wait(r.uniform(0, 1)):
        try:
            with socket.create_connection(("127.0.0.1", a.port), timeout=5) as s:
                s.sendall(r.choice([b"", b"GET /hea", post, b"GET /indexes/live/documents?limit=2000 HTTP/1.1\r\nhost: a\r\n\r\n"]))
                if r.random() < 0.5: s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                time.sleep(r.choice([0, 0.05])); count["vanished"] += 1
        except OSError: pass


def writer(model):
    """All writes, one after the other, with a model of what has to be there."""
    r, c, gone, turn = random.Random(a.seed + 8), Client(), set(), 0
    while not over.wait(1):
        calm.wait(); turn += 1; kind = r.random()
        if kind < 0.6:
            new = [record(r, i) for i in {*list(gone)[:50], *(r.randrange(a.records) for _ in range(r.randint(1, 50)))}]
            gone -= {d["id"] for d in new}; model.update((d["id"], d) for d in new); c.ask("POST", "/indexes/live/documents", new)
        elif kind < 0.8:
            new = [{"id": i, "price": r.randint(1, 1000)} for i in r.sample(sorted(model), 20)]
            for d in new: model[d["id"]] = model[d["id"]] | d
            c.ask("PUT", "/indexes/live/documents", new)
        elif kind < 0.9:
            old = r.sample(sorted(model), r.randint(1, 20)); c.ask("POST", "/indexes/live/documents/delete-batch", old); gone |= set(old); [model.pop(i) for i in old]
        else:
            g = r.randrange(a.records // 10); old = [i for i in model if i % (a.records // 10) == g]; c.ask("POST", "/indexes/live/documents/delete", {"filter": f"group = {g}"}); gone |= set(old); [model.pop(i) for i in old]
        if turn % 30 == 0: c.ask("PATCH", "/indexes/live/settings", {"synonyms": {word(r): [word(r)] for _ in range(5)}, "stopWords": r.sample(WORDS[:50], 3)})
        if turn % 45 == 0: c.ask("PATCH", "/indexes/one/settings", {"searchableAttributes": r.choice([["*"], ["text", "title"], ["title"]]), "typoTolerance": {"enabled": r.random() < 0.5}})
        if turn % 60 == 0: c.ask("POST", "/swap-indexes", [{"indexes": ["one", "two"]}])
        if turn % 100 == 0: c.ask("POST", "/indexes/brief/documents", [record(r, i) for i in range(100)])
        if turn % 100 == 50 and turn > 100: c.ask("DELETE", "/indexes/brief")
        if turn % 300 == 150: c.ask("POST", "/dumps")
        if turn % 300 == 290: c.ask("POST", "/snapshots")
        count["writes"] += 1


def run(*line): return subprocess.run(line, capture_output=True, text=True).stdout


def state(pid):
    """What the server and its children hold: MB of memory, files, connections, threads, and what's on the disk."""
    pids = [pid]
    for q in pids: pids += [int(x) for x in run("pgrep", "-P", str(q)).split()]
    memory = files = conns = threads = 0
    for q in pids:
        if sys.platform == "darwin":
            m = re.search(r"phys_footprint: (\d+) (\w+)", run("/usr/bin/footprint", str(q))); memory += int(m[1]) / {"KB": 1024, "MB": 1, "GB": 1 / 1024}[m[2]] if m else 0
            threads += len(run("ps", "-M", str(q)).splitlines()) - 1; rows = [x.split() for x in run("lsof", "-nP", "-p", str(q)).splitlines()[1:]]
            conns += sum(x[4] in ("IPv4", "IPv6") for x in rows); files += sum(x[3][:1].isdigit() for x in rows)
        else:
            text = open(f"/proc/{q}/status").read(); memory += int(re.search(r"RssAnon:\s+(\d+)", text)[1]) / 1024; threads += int(re.search(r"Threads:\s+(\d+)", text)[1])
            fds = [os.readlink(f"/proc/{q}/fd/{x}") for x in os.listdir(f"/proc/{q}/fd") if os.path.lexists(f"/proc/{q}/fd/{x}")]; files += len(fds); conns += sum(x.startswith("socket") for x in fds)
    sizes = {}
    for base, _, names in os.walk(f"{folder}/used/data"):
        for n in names:
            try: sizes[os.path.join(base, n)] = os.stat(os.path.join(base, n)).st_blocks / 2048
            except OSError: pass
    return {"memory": memory, "files": files, "conns": conns, "threads": threads, "disk": sum(sizes.values()), "indexes": sum(v for k, v in sizes.items() if "/indexes/" in k), "pieces": sum("/indexes/" in k for k in sizes)}


def settled(c, limit=600):
    end = time.time() + limit
    while time.time() < end:
        if c.ask("GET", "/tasks?statuses=enqueued,processing&limit=1")[0]["total"] == 0: return
        time.sleep(0.2)
    wrong["tasks don't end"] += 1


def start(name, port):
    d = f"{folder}/{name}"; os.makedirs(d)
    return subprocess.Popen([a.server, "--db-path", f"{d}/data", "--http-addr", f"127.0.0.1:{port}", "--no-analytics", "--dump-dir", f"{folder}/dumps", "--snapshot-dir", f"{folder}/snapshots"], cwd=d, stdout=subprocess.DEVNULL, stderr=open(f"{d}/log", "w"))


server, idle = start("used", a.port), start("idle", a.port + 1)
try:
    c = Client(); model = {i: record(R, i) for i in range(a.records)}; some = list(model.values())
    for x in (Client(a.port + 1), c):
        while x.ask("GET", "/health", note=False)[0] is None: time.sleep(0.05)
        for uid, docs in (("live", some), ("one", some[:5000]), ("two", some[5000:10_000])):
            x.ask("PATCH", f"/indexes/{uid}/settings", {"filterableAttributes": ["group", "genres", "price", "_geo"], "sortableAttributes": ["price", "_geo"], "embedders": {"own": {"source": "userProvided", "dimensions": 8}}})
            for i in range(0, len(docs), 5000): x.ask("POST", f"/indexes/{uid}/documents?primaryKey=id", docs[i : i + 5000])
        settled(x)
    quiet_minute("at the start"); count.clear()
    r = random.Random(3); fixed = []
    while len(fixed) < 100:
        x = search(r)
        if x[1].startswith(("/indexes/live/s", "/multi")) and x[0] == "POST": fixed.append(x)
    threads = [threading.Thread(target=searcher, args=(n, a.port, took, over), daemon=True) for n in range(a.clients)] + [threading.Thread(target=vanisher, daemon=True), threading.Thread(target=writer, args=(model,), daemon=True)]
    [t.start() for t in threads]
    rows, alone, begin = [], [], time.time()
    print("minute  " + "".join(f"{x:>9}" for x in ("memory", "files", "conns", "threads", "disk", "indexes", "pieces", "queued", "p50 ms", "p95 ms", "load p95", "searches", "writes", "wrong")), flush=True)
    while time.time() - begin < a.minutes * 60:
        time.sleep(max(0, min(60, a.minutes * 60) - (time.time() - begin) % 60))
        queued = c.ask("GET", "/tasks?statuses=enqueued,processing&limit=1")[0]["total"]; row = state(server.pid) | {"queued": queued}
        calm.clear(); time.sleep(0.5); settled(c, 120)
        each = [statistics.median(c.ask(*x)[1] for _ in range(5)) * 1000 for x in fixed]; times, now, took[:] = sorted(each), sorted(took), []
        row |= {"p50": times[50], "p95": times[95], "load": now[len(now) * 95 // 100] * 1000 if now else 0}
        for f in ("dumps", "snapshots"): shutil.rmtree(f"{folder}/{f}", ignore_errors=True); os.makedirs(f"{folder}/{f}")
        calm.set(); rows.append(row); alone.append(each)
        print(f"{(time.time() - begin) / 60:6.1f}  " + "".join(f"{x:9.1f}" if isinstance(x, float) else f"{x:9}" for x in row.values()) + f"{count['searches']:9}{count['writes']:9}{sum(wrong.values()):9}", flush=True)
    over.set(); calm.set(); [t.join(70) for t in threads]; settled(c)
    quiet_minute("at the end")
    failed = c.ask("GET", "/tasks?statuses=failed&limit=1000")[0]
    for t in failed["results"]: wrong[f"task {t['type']}: {t['error']['message'][:200]}"] += 1
    there = {}
    while len(got := c.ask("GET", f"/indexes/live/documents?limit=5000&offset={len(there)}")[0]["results"]): there.update((d["id"], d) for d in got)
    plain = {i: {k: v for k, v in d.items() if k != "_vectors"} for i, d in model.items()}
    bad = [i for i in plain.keys() | there.keys() if plain.get(i) != there.get(i)]
    if bad: wrong[f"documents that aren't as they were sent: {len(bad)}, such as {bad[:3]}"] += 1
    time.sleep(30); print("at rest  " + ", ".join(f"{k} {v:.0f}" for k, v in state(server.pid).items()))
    part = max(1, len(rows) // 4); print("median of the first and the last quarter: " + ", ".join(f"{k} {statistics.median(x[k] for x in rows[:part]):.1f} -> {statistics.median(x[k] for x in rows[-part:]):.1f}" for k in rows[0]))
    if server.poll() is not None: wrong["the server is gone"] += 1
    for k, n in wrong.most_common(): print(f"WRONG {n} times: {k}")
    if a.out: json.dump({"rows": rows, "fixed": fixed, "times": alone}, open(a.out, "w"))
finally:
    over.set(); calm.set(); [(x.terminate(), x.wait()) for x in (server, idle)]
    if wrong: print("the log is", shutil.copy(f"{folder}/used/log", tempfile.mkdtemp(prefix="endurance-log-")))
    shutil.rmtree(folder, ignore_errors=True)
sys.exit(bool(wrong))
