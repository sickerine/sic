#!/usr/bin/env python3
"""What a server takes while nobody asks, and what it does when many ask at once.

    load.py idle ENGINE SET     memory and processor a minute after the start, empty and loaded
    load.py rested ENGINE SET   ten searches before and after a rest
    load.py start ENGINE SET    from starting the process to the first right answer, with its files in memory and without
    load.py many ENGINE SET     1 to 4,096 connections, each asking the next question when its answer is there
    load.py open ENGINE SET     10,000 connections that have asked once and then say nothing
    load.py mixed ENGINE SET    16 clients while 1,000 records a second are added, to a copy
    load.py table NAME          writes load.json here from all results, medians where there are several; NAME is sic's commit

ENGINE is one of engines/engines.py that runs as a server, SET `movies`, `hackernews` or `papers`. The first two have to be loaded
with engines/run.py into the same WORK. `papers` are the 10.3 million of engines/race.py, in WORK/papers/sic and WORK/papers/elastic.
Results are added to WORK/load/STEP-ENGINE-SET.json, those of Elasticsearch with another HEAP than 2g beside them. ASKERS in the environment are the processors for the clients, such as 12-15;
the server gets those of `taskset`. Linux, as root, see engines/machine.py.
"""
import argparse, gc, glob, heapq, json, multiprocessing, os, re, resource, select, shutil, signal, socket, statistics, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, HERE + "/engines"]
WORK = os.environ.setdefault("WORK", os.path.expanduser("~/.cache/sic/work/engines"))
DATA = os.environ.get("DATA", os.path.expanduser("~/.cache/sic/data"))
import bench, flat, machine, questions, race, same
from engines import APPS, ENGINES, HEAP, Http

LEVELS = {"typos": [1, 4, 16, 64, 256, 1024, 4096], "exact": [1, 16, 256, 1024]}
ROWS = {way: same.ROWS[way] for way in ("typos", "exact")}


class Papers(same.Theirs):
    """Elasticsearch with sic's own words for each record, which end in an end of line each."""
    kind = "elastic"

    def request(self, row, q, limit=10):
        return super().request(row, {"words": ["\n".join(q["words"])] if row["name"] == "exact" else q["words"]}, limit)


def engine_of(name, set):
    if set == "papers":
        race.WORK = WORK + "/papers"
        return Papers() if name == "elasticsearch" else same.Copy(race.WORK + "/sic")
    folders = glob.glob(f"{WORK}/run/{name}-{set}-*")
    if len(folders) != 1:
        raise SystemExit(f"{name} has to be loaded with run.py first: {folders}")
    return ENGINES[name](set, folders[0])


def asked(set, count):
    """Two to four words that stand together in a title."""
    if set == "papers":
        return json.load(open(os.environ["QUESTIONS"]))[:count]
    plan = bench.SETS[set]
    found = bench.questions(plan, sorted(glob.glob(f"{DATA}/{plan['files']}")), count)["words"]
    return [{"words": w} for q in found if (w := flat.words(q["q"]).split())]


def request(engine, set, way, q):
    """A question as an engine takes it: all words, 10 records. `typos` is what sic and Meilisearch do by themselves, `exact` what
    Elasticsearch does. See same.py; sic and Meilisearch are set to one or the other before."""
    if set == "papers":
        method, path, body = engine.request(ROWS[way], q)
    elif isinstance(engine, ENGINES["elasticsearch"]):
        method, path, body = same.Theirs.request(engine, ROWS[way], q)
        body = json.dumps({**json.loads(body), "_source": ["source"]})
    else:
        method, path, body = "POST", "/indexes/docs/search", json.dumps({"q": " ".join(q["words"]), "limit": 10, "matchingStrategy": "all"})
    return method, path, body


def wire(method, path, body=None):
    body = (body or "").encode()
    return (f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body


def found(answer):
    """The keys and the total of an answer."""
    hits = answer["hits"]
    if isinstance(hits, dict):
        return [h["_id"] for h in hits["hits"]], hits["total"]["value"]
    return [str(h.get("id")) for h in hits], answer["estimatedTotalHits"]


def arrange(engine, set, way):
    """Switches typos and unfinished words on or off where that's a setting of the index."""
    if not isinstance(engine, ENGINES["meilisearch"]):
        return
    settings = {} if way == "typos" else same.EXACT
    if set == "papers":
        settings = {**same.USUAL, **settings}
    engine.wait(engine.http.ask("PATCH", "/indexes/docs/settings", {"typoTolerance": {"enabled": True}, "prefixSearch": "indexingTime", **settings}))


# ---- memory and processor

def memory(engine):
    """Bytes: what only the server has, what the kernel holds for it, and files, of which some are mapped."""
    s = {k: int(v) for k, v in (l.split() for l in engine.group.text("memory.stat").splitlines())}
    return {"private": s["anon"] + s["shmem"], "kernel": s["kernel"], "sockets": s["sock"], "files": s["file"] - s["shmem"], "mapped": s["file_mapped"]}


def switches(engine):
    """How often each of its threads has been woken so far, or has given way."""
    found = {}
    for pid in engine.group.processes():
        for path in glob.glob(f"/proc/{pid}/task/*/status"):
            try:
                found[path] = sum(map(int, re.findall(r"ctxt_switches:\s*(\d+)", open(path).read())))
            except OSError:
                pass
    return found


def rest(engine, seconds):
    """What it uses while nobody asks. Threads that end meanwhile aren't in the wakeups. Where the machine is short of memory, a
    process at rest works to get its own program back from the disk again and again: `read back` counts those pages."""
    stat = lambda file, name: int(re.search(rf"^{name} (\d+)", engine.group.text(file), re.M)[1])
    looks = lambda: (stat("cpu.stat", "usage_usec"), stat("cpu.stat", "system_usec"), stat("memory.stat", "pgmajfault"))
    use, before, began = looks(), switches(engine), machine.now()
    time.sleep(seconds)
    took = machine.now() - began
    cpu, system, back = (b - a for a, b in zip(use, looks()))
    woken = sum(n - before.get(path, 0) for path, n in switches(engine).items())
    return {"seconds": took, "cpu_ms_a_minute": cpu * 60 / took, "kernel_ms_a_minute": system * 60 / took, "read back": back, "wakeups_a_second": woken / took}


def simple(engine, q):
    """A search that every engine can do, and what it finds."""
    if isinstance(engine, race.Elastic) or isinstance(engine, same.Copy):
        method, path, body = request(engine, "papers", "exact", q)
        return found(engine.http.ask(method, path, body))[0]
    return engine.ask(q)[0]


def idle(engine, set, a):
    out = {}
    if set == "movies":
        empty = type(engine)(set, f"{WORK}/run/empty-{a.engine}")
        os.makedirs(empty.folder, exist_ok=True)
        try:
            empty.start()
            time.sleep(60)
            out["empty"] = {"memory": memory(empty), **rest(empty, a.rest)}
            print(a.engine, "empty", json.dumps(out["empty"]), flush=True)
        finally:
            empty.stop()
            shutil.rmtree(empty.folder, ignore_errors=True)
    engine.start()
    simple(engine, asked(set, 40)[0])
    time.sleep(60)
    out["loaded"] = {"memory": memory(engine), **rest(engine, a.rest)}
    print(a.engine, "loaded", json.dumps(out["loaded"]), flush=True)
    return out


def rested(engine, set, a):
    qs = asked(set, 40)[:10]
    engine.start()

    def once():
        read, times = engine.read()[0], []
        for q in qs:
            began = machine.now()
            simple(engine, q)
            times.append((machine.now() - began) * 1000)
        return {"first": times[0], "median": statistics.median(times), "times": times, "read": engine.read()[0] - read, "memory": memory(engine)}
    for _ in range(50):
        once()
    out = {"before": once()}
    time.sleep(a.rest)
    out |= {"after": once(), "again": once(), "rested": a.rest}
    print(a.engine, {k: (round(out[k]["first"], 2), round(out[k]["median"], 2), out[k]["read"]) for k in ("before", "after", "again")}, flush=True)
    return out


# ---- starting

def programs(engine):
    """The files it consists of, as they were unpacked."""
    name = "es" if isinstance(engine, ENGINES["elasticsearch"]) else "sic" if isinstance(engine, ENGINES["sic"]) else type(engine).__name__.lower()
    if name == "manticore":
        return [f for f in subprocess.check_output(["dpkg", "-L", "manticore-server-core", "manticore-columnar-lib"], text=True).split("\n") if os.path.isfile(f)]
    if name == "vespa":
        return [f for part in ("vespa", "vespa-deps") for f in machine.files(f"{APPS}/vespa/root/opt/{part}") if "/opt/vespa/var/" not in f]
    return machine.files(f"{APPS}/{name}")


def start(engine, set, a):
    q = asked(set, 40)[0]
    engine.start()
    right = simple(engine, q)
    engine.stop()
    if not right:
        raise SystemExit("the question finds nothing")
    engine.cold = False

    def up():
        try:
            return simple(engine, q) == right
        except (OSError, ValueError, KeyError, SystemExit):
            return False
    engine.up = up
    mine = programs(engine)
    out = {"installed": sum(machine.sizes(mine).values()), "in memory": [], "nothing in memory": [], "left": 0}
    for _ in range(a.rounds):
        for how in ("in memory", "nothing in memory"):
            if how == "in memory":
                for f in mine + machine.files(engine.data):
                    with open(f, "rb") as f:
                        while f.read(1 << 22):
                            pass
            else:
                for folder in {engine.data, *map(os.path.dirname, mine)}:
                    out["left"] = max(out["left"], machine.evict(folder))
            engine.start()
            out[how].append(engine.took)
            engine.stop()
    for how in ("in memory", "nothing in memory"):
        print(how, round(statistics.median(out[how]), 3), [round(t, 3) for t in out[how]], flush=True)
    print("installed", out["installed"], "left", out["left"], flush=True)
    return out


# ---- many clients

def processors(text):
    return {n for part in text.split(",") for a, _, b in [part.partition("-")] for n in range(int(a), int(b or a) + 1)}


def connect(port, count):
    """Opens connections, at most a hundred at a time so that nobody is turned away for coming in a crowd."""
    socks, failed = [], 0
    for _ in range(count):
        s = socket.socket()
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.settimeout(10)
        try:
            s.connect(("127.0.0.1", port))
        except OSError:
            failed += 1
            continue
        s.setblocking(False)
        socks.append(s)
        if len(socks) % 100 == 0:
            time.sleep(0.02)
    return socks, failed


def whole(data):
    """The status of an answer once all of it is there."""
    head = data.find(b"\r\n\r\n")
    if head < 0:
        return None
    top = data[:head].lower()
    at = top.find(b"content-length:")
    if at >= 0:
        end = top.find(b"\r", at)
        if len(data) < head + 4 + int(top[at + 15:end if end >= 0 else None]):
            return None
    elif not data.endswith(b"0\r\n\r\n"):
        return None
    return int(data[9:12])


def client(number, port, requests, count, ramp, seconds, ready, go, results):
    """Asks over `count` connections, and tells the times of the answers that came after `ramp` seconds and within `seconds`.
    Who is refused waits a second."""
    if "ASKERS" in os.environ:
        os.sched_setaffinity(0, processors(os.environ["ASKERS"]))
    socks, failed = connect(port, count)
    poll, state, at = select.epoll(), {}, number * 7919 % len(requests)
    for s in socks:
        poll.register(s.fileno(), select.EPOLLIN)
    gc.disable()
    ready.put(failed)
    began = go.get()
    first, last = began + ramp, began + ramp + seconds
    while machine.now() < began:
        time.sleep(0.001)
    times, refused, broken, short, example, waiting, used = [], {}, 0, 0, None, [], None

    def ask(s):
        nonlocal at
        at = (at + 1) % len(requests)
        state[s.fileno()] = [s, machine.now(), b""]
        s.send(requests[at])
    for s in socks:
        ask(s)
    now = machine.now()
    while now < last:
        for fd, _ in poll.poll(max(0, min(last, waiting[0][0] if waiting else last) - now)):
            s, sent, data = state[fd]
            try:
                part = s.recv(1 << 18)
            except OSError:
                part = b""
            if not part:
                broken += 1
                poll.unregister(fd)
                s.close()
                continue
            data = data + part if data else part
            status = whole(data)
            if status is None:
                state[fd][2] = data
                continue
            now = machine.now()
            if status == 200:
                if now >= first:
                    times.append(now - sent)
                    short += b'"degraded":true' in data
                ask(s)
            else:
                if now >= first:
                    refused[status] = refused.get(status, 0) + 1
                example = example or data[:600].decode(errors="replace")
                heapq.heappush(waiting, (now + 1, fd))
        now = machine.now()
        while waiting and waiting[0][0] <= now:
            ask(state[heapq.heappop(waiting)[1]][0])
        if used is None and now >= first:
            used = time.process_time(), now
    busy = (time.process_time() - used[0]) / (machine.now() - used[1]) if used else 0
    results.put({"times": times, "refused": refused, "broken": broken, "short": short, "example": example, "busy": busy, "failed": failed})


def crowd(engine, requests, count, ramp, seconds, askers, during=None):
    """`count` clients at once, spread over a few processes."""
    ready, go, results = (multiprocessing.Queue() for _ in range(3))
    n = min(count, askers)
    clients = [multiprocessing.Process(target=client, args=(i, engine.port, requests, (count + n - 1 - i) // n, ramp, seconds, ready, go, results)) for i in range(n)]
    [c.start() for c in clients]
    [ready.get() for _ in clients]
    began = machine.now() + 0.3
    engine.group.peak = 0
    [go.put(began) for _ in clients]
    time.sleep(max(0, began + ramp - machine.now()))
    cpu, then = engine.group.cpu(), machine.now()
    if during:
        during()
    time.sleep(max(0, began + ramp + seconds - machine.now()))
    cpu = (engine.group.cpu() - cpu) / (machine.now() - then)
    said = [results.get() for _ in clients]
    [c.join() for c in clients]
    times = sorted(t * 1000 for r in said for t in r["times"])
    refused = {}
    for r in said:
        for k, v in r["refused"].items():
            refused[k] = refused.get(k, 0) + v
    at = lambda share: round(times[min(len(times) - 1, int(len(times) * share))], 3) if times else None
    return {"clients": count, "a_second": len(times) / seconds, "p50": at(.5), "p95": at(.95), "p99": at(.99), "max": times[-1] if times else None,
            "refused": refused, "broken": sum(r["broken"] for r in said), "not connected": sum(r["failed"] for r in said), "cut short": sum(r["short"] for r in said),
            "example": next((r["example"] for r in said if r["example"]), None), "cores": cpu, "private": engine.group.peak, "askers_busy": max(r["busy"] for r in said)}


def told(row):
    print(f"{row['clients']:5} {row['a_second']:9.0f}/s  p50 {row['p50'] or 0:9.2f}  p95 {row['p95'] or 0:9.2f}  p99 {row['p99'] or 0:9.2f} ms  refused {row['refused']} broken {row['broken']}"
          f" not connected {row['not connected']} cut {row['cut short']}  {row['cores']:5.2f} cores  {row['private'] / 1e6:6.0f} MB  askers {row['askers_busy']:.2f}", flush=True)


def many(engine, set, a):
    out, qs = {}, asked(set, 1000 if set == "papers" else 10000)
    engine.start()
    nothing = [wire("GET", engine.ready if isinstance(engine, ENGINES["meilisearch"]) else "/")]
    out["nothing"] = []
    for count in (16, 1024):
        out["nothing"].append(crowd(engine, nothing, count, 1, 3, a.askers))
        told(out["nothing"][-1])
    for way in a.ways.split(","):
        arrange(engine, set, way)
        requests = [request(engine, set, way, q) for q in qs]
        out[way + " found"] = [found(engine.http.ask(*r)) for r in requests[:300]]
        wires = [wire(*r) for r in requests]
        crowd(engine, wires, 16, 1, a.warm, a.askers)
        out[way] = []
        print("==", a.engine, set, way, flush=True)
        for count in a.levels or LEVELS[way]:
            out[way].append(crowd(engine, wires, count, 3, a.seconds, a.askers))
            told(out[way][-1])
            time.sleep(1)
    arrange(engine, set, "typos")
    return out


# ---- open connections

def open_(engine, set, a):
    out = {"steps": []}
    engine.start()
    asks = [wire(*request(engine, set, "typos", q)) for q in asked(set, 1000)]
    crowd(engine, asks, 16, 1, 5, a.askers)
    time.sleep(10)
    socks = []

    def answered(s, ask):
        s.setblocking(True)
        s.settimeout(30)
        try:
            s.sendall(ask)
            data = b""
            while whole(data) is None:
                part = s.recv(1 << 18)
                if not part:
                    return False
                data += part
            return whole(data) == 200
        except OSError:
            return False
    before = memory(engine)
    for count in (1000, 5000, 10000):
        # A connection counts once it has had an answer. It asks at once, because Meilisearch closes those that don't within seconds.
        missing, failed = count - len(socks), 0
        for i in range(missing):
            new = connect(engine.port, 1)[0]
            if new and answered(new[0], asks[i % len(asks)]):
                socks += new
            else:
                failed += 1
        time.sleep(10)
        now = memory(engine)
        out["steps"].append({"wanted": count, "open": len(socks), "failed": failed, **{k: now[k] - before[k] for k in ("private", "kernel", "sockets")}})
        print(json.dumps(out["steps"][-1]), flush=True)
    out["rest"] = rest(engine, 60)
    left = sum(answered(s, asks[i % len(asks)]) for i, s in enumerate(socks))
    out["still answered after a minute"] = left
    print(json.dumps(out["rest"]), "still answered", left, flush=True)
    [s.close() for s in socks]
    time.sleep(10)
    out["closed"] = {k: v - before[k] for k, v in memory(engine).items()}
    print("closed", json.dumps(out["closed"]), flush=True)
    return out


# ---- searching while records are added

def mixed(engine, set, a):
    """Every second a request with 1,000 new records, whether the last one is done or not."""
    source = engine.folder
    copy = f"{WORK}/run/mixed-{a.engine}"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(source + "/data", copy + "/data")
    side = type(engine)(set, copy)
    elastic, out = isinstance(side, ENGINES["elasticsearch"]), {}
    files = sorted(glob.glob(f"{os.environ['FLAT']}/{set}/*.ndjson" if elastic else f"{DATA}/{bench.SETS[set]['files']}"))
    seconds = 60
    with open(files[0], "rb") as f:
        lines = [json.loads(next(f)) for _ in range(seconds * 1000)]
    for i, d in enumerate(lines):
        d["id"] = str(10 ** 9 + i) if elastic else 10 ** 9 + i
    batches = [lines[i:i + 1000] for i in range(0, len(lines), 1000)]
    if elastic:
        bodies = ["".join(f'{{"index":{{"_id":"{d["id"]}"}}}}\n{json.dumps(d)}\n' for d in b) for b in batches]
    else:
        bodies = ["".join(json.dumps(d) + "\n" for d in b) for b in batches]
    try:
        side.start()
        if elastic:
            side.http.ask("PUT", "/docs/_settings", {"index": {"refresh_interval": "1s"}})
        wires = [wire(*request(side, set, "typos", q)) for q in asked(set, 10000)]
        crowd(side, wires, 16, 1, a.warm, a.askers)
        out["alone"] = crowd(side, wires, 16, 2, 30, a.askers)
        told(out["alone"])
        late, over = [], threading.Event()

        def feed():
            http, began, last = Http(side.port, side.headers), machine.now(), None
            for i, body in enumerate(bodies):
                time.sleep(max(0, began + i - machine.now()))
                sent = machine.now()
                last = http.ask("POST", "/docs/_bulk?filter_path=errors" if elastic else "/indexes/docs/documents", body, "application/x-ndjson")
                late.append(machine.now() - sent)
            out["sent"] = machine.now() - began
            if elastic:
                while http.ask("POST", "/docs/_count", {"query": {"match_all": {}}})["count"] < out["before"] + len(lines):
                    time.sleep(0.05)
            else:
                Http.__init__(waiter := Http(side.port), side.port)
                while waiter.ask("GET", f"/tasks/{last['taskUid']}")["status"] in ("enqueued", "processing"):
                    time.sleep(0.05)
            out["searchable"] = machine.now() - began
            over.set()
        if elastic:
            out["before"] = side.http.ask("POST", "/docs/_count", {"query": {"match_all": {}}})["count"]
        out["adding"] = crowd(side, wires, 16, 2, seconds, a.askers, threading.Thread(target=feed, daemon=True).start)
        told(out["adding"])
        if not over.wait(300):
            raise SystemExit("the records didn't get in")
        out["taking one request"] = statistics.median(late), max(late)
        print(f"sent in {out['sent']:.1f} s, searchable after {out['searchable']:.1f} s", flush=True)
    finally:
        side.stop()
        shutil.rmtree(copy, ignore_errors=True)
    return out


# ---- the results

def middle(runs, *keys):
    """The median over all runs that have it."""
    found = []
    for r in runs:
        for k in keys:
            r = r.get(k) if r else None
        if r is not None:
            found.append(statistics.median(r) if isinstance(r, list) else r)
    return round(statistics.median(found), 3) if found else None


def table(name):
    runs = {}
    for path in glob.glob(WORK + "/load/*.json"):
        step, engine, set = os.path.basename(path)[:-5].split("-")
        runs.setdefault(step, {}).setdefault(set, {})[engine] = json.load(open(path))
    out = {"sic": name, "idle": {}, "start": {}, "rested": {}, "open": {}, "many": {}, "mixed": {}}
    for set, engines in runs.get("idle", {}).items():
        # Without records it's the same server in each set.
        for state in ("empty", "loaded") if set == "movies" else ("loaded",):
            rows = {e: {**{k: middle(rs, state, "memory", k) for k in ("private", "kernel", "files")}, **{k: middle(rs, state, k) for k in ("cpu_ms_a_minute", "wakeups_a_second")}}
                    for e, rs in engines.items() if middle(rs, state, "seconds")}
            if rows:
                out["idle"][set if state == "loaded" else "empty"] = rows
    for set, engines in runs.get("start", {}).items():
        out["start"][set] = {e: {k: middle(rs, k) for k in ("installed", "in memory", "nothing in memory", "left")} for e, rs in engines.items()}
    for set, engines in runs.get("rested", {}).items():
        out["rested"][set] = {e: {k: [middle(rs, k, "first"), middle(rs, k, "median")] for k in ("before", "after", "again")} for e, rs in engines.items()}
    for set, engines in runs.get("open", {}).items():
        out["open"][set] = {e: {**{k: rs[-1]["steps"][-1][k] for k in ("open", "private", "kernel")}, "answered later": rs[-1]["still answered after a minute"]} for e, rs in engines.items()}
    for set, engines in runs.get("many", {}).items():
        for way in ROWS:
            for e, rs in engines.items():
                for row in (row for r in rs for row in r.get(way, [])):
                    out["many"].setdefault(set, {}).setdefault(way, {}).setdefault(e, {}).setdefault(str(row["clients"]), []).append({**row, "refused": sum(row["refused"].values())})
            for by in out["many"].get(set, {}).get(way, {}).values():
                for count in sorted(by, key=int):
                    by[count] = {k: middle(by[count], k) for k in ("a_second", "p50", "p95", "p99", "max", "refused", "broken", "not connected", "cut short", "cores", "private", "askers_busy")}
    for set, engines in runs.get("mixed", {}).items():
        out["mixed"][set] = {e: {how: {k: middle(rs, how, k) for k in ("a_second", "p50", "p95", "p99")} for how in ("alone", "adding")}
                             | {"searchable": middle(rs, "searchable")} for e, rs in engines.items()}
    json.dump(out, open(HERE + "/load.json", "w"), indent=1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = {"idle": idle, "rested": rested, "start": start, "many": many, "open": open_, "mixed": mixed}
    p.add_argument("step", choices=steps), p.add_argument("engine", choices=ENGINES), p.add_argument("set", choices=["movies", "hackernews", "papers"])
    p.add_argument("--rest", type=float, default=300, help="seconds without a request")
    p.add_argument("--rounds", type=int, default=5), p.add_argument("--ways", default="typos,exact"), p.add_argument("--askers", type=int, default=4)
    p.add_argument("--seconds", type=float, default=10, help="how long each number of clients is measured")
    p.add_argument("--warm", type=float, default=8), p.add_argument("--levels", type=lambda t: list(map(int, t.split(","))), help="numbers of clients, if not the usual ones")
    if sys.argv[1:2] == ["table"]:
        return table(sys.argv[2])
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(65536, resource.getrlimit(resource.RLIMIT_NOFILE)[1]),) * 2)
    engine = engine_of(a.engine, a.set)
    try:
        out = steps[a.step](engine, a.set, a)
    finally:
        engine.stop()
    os.makedirs(WORK + "/load", exist_ok=True)
    path = f"{WORK}/load/{a.step}-{a.engine}{f' {HEAP}' if a.engine == 'elasticsearch' and HEAP != '2g' else ''}-{a.set}.json"
    runs = json.load(open(path)) if os.path.exists(path) else []
    json.dump(runs + [out], open(path, "w"), indent=1)


if __name__ == "__main__":
    main()
