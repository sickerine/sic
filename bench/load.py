#!/usr/bin/env python3
"""What sic, Meilisearch and Elasticsearch take while nobody asks, how long they take to start, and how many clients at once they serve.

    bash engines/setup.sh load                fetches the other two into WORK/app, and a Python for these scripts into WORK/env
    WORK/env/bin/python load.py all SIC       does all of this, one step after the other:

    load.py fill SIC    fetches a million Hacker News records into DATA and loads them into each; SIC is sic's program.
                        Removes the results from before and writes down the versions
    load.py loaded      memory once a server has loaded all that and has nothing left to do
    load.py rest        starting, then memory and processor time while nobody asks
    load.py many        1 to 4,000 clients, each asking the next question when its answer is there
    load.py open        what 4,000 connections cost that have asked once and then say nothing
    load.py table       writes load.json beside this file, medians of all rounds. readme.py makes the tables from it

The engines take turns, and each step has --rounds, usually five. Results are added to WORK/load/STEP.json. The last quarter of the
processors this may use is for the clients, the others are for the servers. Linux, as root, see engines/machine.py. It needs 8 GB of
memory and 8 GB of disk and takes about half an hour.
"""
import argparse, datetime, functools, gc, glob, heapq, json, multiprocessing, os, re, resource, select, shutil, signal, socket, statistics, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, HERE + "/engines"]
if "WORK" in os.environ:
    os.environ.setdefault("ENGINES", os.environ["WORK"] + "/app")  # where setup.sh puts them
from engines import APPS, ENGINES
WORK = os.environ.setdefault("WORK", os.path.dirname(APPS))
DATA = os.environ.get("DATA", WORK + "/data")
import bench, flat, machine, same

SET, NAMES = "hackernews", ("meilisearch", "elasticsearch", "sic")
# The files that Meilisearch's own measurements use.
STORIES = "https://milli-benchmarks.fra1.digitaloceanspaces.com/bench/datasets/hackernews/"
LEVELS = {"typos": [1, 4, 16, 64, 256, 4000], "exact": [256]}


def servers():
    return {name: ENGINES[name](SET, f"{WORK}/run/{name}-{SET}-10") for name in NAMES}


def turns(all, round):
    """The engines, in another order each round."""
    names = list(all)
    at = round % len(names)
    return [(name, all[name]) for name in names[at:] + names[:at]]


@functools.cache
def asked(count):
    """Two to four words that stand together in a title."""
    found = bench.questions(bench.SETS[SET], sorted(glob.glob(f"{DATA}/{bench.SETS[SET]['files']}")), count)["words"]
    return [{"words": w} for q in found if (w := flat.words(q["q"]).split())]


def request(engine, way, q):
    """A search for ten whole records with all words in them. `typos` is what sic and Meilisearch do by themselves, `exact` what
    Elasticsearch does. Those two are set to one or the other by `arrange`."""
    if isinstance(engine, ENGINES["elasticsearch"]):
        method, path, body = same.Theirs.request(engine, same.ROWS[way], q)
        return method, path, json.dumps({**json.loads(body), "_source": ["source"]})
    return "POST", "/indexes/docs/search", json.dumps({"q": " ".join(q["words"]), "limit": 10, "matchingStrategy": "all"})


def found(answer):
    """The keys and the total of an answer."""
    hits = answer["hits"]
    if isinstance(hits, dict):
        return [h["_id"] for h in hits["hits"]], hits["total"]["value"]
    return [str(h["id"]) for h in hits], answer["estimatedTotalHits"]


def arrange(engine, way):
    """Switches typos and unfinished words on or off where that's a setting of the index."""
    if isinstance(engine, ENGINES["meilisearch"]):
        engine.wait(engine.http.ask("PATCH", "/indexes/docs/settings", {"typoTolerance": {"enabled": way == "typos"}, "prefixSearch": "indexingTime" if way == "typos" else "disabled"}))


def keep(step, row):
    path = f"{WORK}/load/{step}.json"
    rows = json.load(open(path)) if os.path.exists(path) else []
    os.makedirs(WORK + "/load", exist_ok=True)
    json.dump(rows + [row], open(path, "w"), indent=1)


# ---- loading

def fill(a):
    if not a.sic:
        raise SystemExit("fill SIC: which program?")
    os.makedirs(f"{DATA}/{SET}", exist_ok=True), os.makedirs(APPS + "/sic", exist_ok=True)
    for n in range(100, 1100, 100):
        name = f"hackernews-{'1_000' if n == 1000 else n}_000.ndjson"
        if not os.path.exists(path := f"{DATA}/{SET}/{name}"):
            urllib.request.urlretrieve(STORIES + name, path + ".part")
            os.rename(path + ".part", path)
    if not glob.glob(f"{WORK}/flat/{SET}/*"):
        subprocess.run([sys.executable, HERE + "/engines/flat.py", DATA, WORK + "/flat", SET], check=True)
    shutil.copyfile(a.sic, APPS + "/sic/new")
    os.chmod(APPS + "/sic/new", 0o755)
    os.rename(APPS + "/sic/new", APPS + "/sic/sic")
    loads = []
    for name in NAMES:
        shutil.rmtree(f"{WORK}/run/{name}-{SET}-10", ignore_errors=True)
        if os.path.exists(old := f"{WORK}/results/{name}-{SET}-10.json"):
            os.remove(old)
        loads.append(subprocess.Popen([sys.executable, HERE + "/engines/run.py", name, SET, "load", "--work", WORK, "--flat", WORK + "/flat", "--raw", DATA]))
    if any([l.wait() for l in loads]):
        raise SystemExit("not all could be loaded")
    # sic writes its files once more when it has nothing else to do, and an answer from before says nothing about a server at rest.
    versions = {}
    for name, e in servers().items():
        e.start()
        versions[name] = e.version
        calm(e, 5)
        e.stop()
    # What was measured before was with other programs or other data.
    shutil.rmtree(WORK + "/load", ignore_errors=True)
    os.makedirs(WORK + "/load")
    json.dump(versions, open(WORK + "/load/versions.json", "w"))


def unjoined(engine):
    """How many bytes sic still has to join. It can pause before it does, and looks as if it had nothing to do."""
    return bench.to_merge(engine.http) if isinstance(engine, ENGINES["meilisearch"]) else 0


def settled(engine, patience=0):
    until = time.time() + patience
    while left := unjoined(engine):
        if time.time() > until:
            raise SystemExit(f"sic still has {left} bytes to join: nothing measured now counts")
        time.sleep(1)


def calm(engine, seconds):
    """Waits until a server has had next to nothing to do for so long, and nothing is left to join."""
    used, quiet, until = engine.group.cpu(), 0, time.time() + 1800
    while quiet < seconds or unjoined(engine):
        if time.time() > until:
            raise SystemExit("still at work after half an hour")
        time.sleep(1)
        before, used = used, engine.group.cpu()
        quiet = quiet + 1 if used - before < 0.05 else 0


def loaded(a):
    """Each loads everything into a new folder. All three at once: nothing here is timed."""
    def one(name):
        engine = ENGINES[name](SET, f"{WORK}/run/loaded-{name}")
        files = sorted(glob.glob(f"{DATA}/{SET}/*.ndjson" if getattr(engine, "raw", False) else f"{WORK}/flat/{SET}/*.ndjson"), key=lambda f: int(re.sub(r"\D", "", os.path.basename(f))))
        engine.start()
        try:
            engine.setup()
            for file in files:
                engine.load(file)
            engine.refresh(), engine.settle(), calm(engine, 25)
            if (count := found(engine.http.ask(*request(engine, "typos", asked(40)[0])))[1]) == 0:
                raise SystemExit(f"{name} finds nothing")
            time.sleep(5)
            row = {**memory(engine), "found": count}
            settled(engine)
            return row
        finally:
            engine.stop()
            shutil.rmtree(engine.folder, ignore_errors=True)
    for _ in range(a.rounds):
        for name in NAMES:
            shutil.rmtree(f"{WORK}/run/loaded-{name}", ignore_errors=True)
            os.makedirs(f"{WORK}/run/loaded-{name}")
        with ThreadPoolExecutor() as pool:
            row = dict(zip(NAMES, pool.map(one, NAMES)))
        print(json.dumps(row), flush=True)
        keep("loaded", row)


# ---- starting, and at rest

def memory(engine):
    """Bytes: what only the server has, and what the kernel holds for it. Files in memory aren't counted, the system can take them back."""
    s = {k: int(v) for k, v in (l.split() for l in engine.group.text("memory.stat").splitlines())}
    return {"own": s["anon"] + s["shmem"], "kernel": s["kernel"]}


def looks(engine):
    """Milliseconds of processor time so far, and how many pages of files it had to get back from the disk. Where a machine is short
    of memory, a server at rest does that again and again: such a round says nothing."""
    return engine.group.cpu() * 1000, int(re.search(r"^pgmajfault (\d+)", engine.group.text("memory.stat"), re.M)[1])


def program(name, engine):
    return machine.files(engine.home if name == "elasticsearch" else f"{APPS}/{name}")


def rest(a):
    all = servers()
    for round in range(a.rounds):
        row = {name: {"installed": sum(machine.sizes(program(name, e)).values())} for name, e in all.items()}
        try:
            for name, e in turns(all, round):
                ask, first = request(e, "typos", asked(40)[0]), []

                def up():
                    try:
                        first[:] = found(e.http.ask(*ask))[0]
                    except (OSError, ValueError, KeyError, SystemExit):
                        pass
                    return bool(first)
                e.up, e.cold = up, False
                left = sum(machine.evict(folder) for folder in {e.data, *map(os.path.dirname, program(name, e))})
                if left > machine.FEW:
                    sys.exit(f"{left / 1e6:,.1f} MB of {name} stay in memory")
                e.start()
                row[name] |= {"nothing in memory": e.took, "left": left}
                e.stop()
                first.clear()
                e.start()
                row[name] |= {"files in memory": e.took, "answer": list(first)}
            time.sleep(a.settle)
            before, began = {name: looks(e) for name, e in all.items()}, machine.now()
            time.sleep(a.seconds or 60)
            took = machine.now() - began
            for name, e in all.items():
                cpu, back = (b - x for x, b in zip(before[name], looks(e)))
                row[name] |= {**memory(e), "ms a minute": cpu * 60 / took, "read back": back}
                if found(e.http.ask(*request(e, "typos", asked(40)[0])))[0] != row[name].pop("answer"):
                    raise SystemExit(f"{name} gave another answer at first")
                settled(e)
        finally:
            [e.stop() for e in all.values()]
        print(json.dumps(row), flush=True)
        keep("rest", row)


# ---- many clients

def wire(method, path, body=""):
    body = body.encode()
    return f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body


def connect(port, count):
    """Opens connections, at most a hundred at a time so that nobody is turned away for coming in a crowd."""
    socks = []
    for i in range(count):
        s = socket.create_connection(("127.0.0.1", port), 10)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.setblocking(False)
        socks.append(s)
        if i % 100 == 99:
            time.sleep(0.02)
    return socks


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
    os.sched_setaffinity(0, ASKERS)
    socks = connect(port, count)
    poll, state, at = select.epoll(), {}, number * 7919 % len(requests)
    for s in socks:
        poll.register(s.fileno(), select.EPOLLIN)
    gc.disable()
    ready.put(None)
    began = go.get()
    first, last = began + ramp, began + ramp + seconds
    while machine.now() < began:
        time.sleep(0.001)
    times, refused, broken, waiting, used = [], 0, 0, [], None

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
                ask(s)
            else:
                refused += now >= first
                heapq.heappush(waiting, (now + 1, fd))
        now = machine.now()
        while waiting and waiting[0][0] <= now:
            ask(state[heapq.heappop(waiting)[1]][0])
        if used is None and now >= first:
            used = time.process_time(), now
    busy = (time.process_time() - used[0]) / (machine.now() - used[1]) if used else 0
    results.put({"times": times, "refused": refused, "broken": broken, "busy": busy})


def cuts(engine):
    """How many searches ran out of time since the start, or None if the server doesn't tell. No answer says that it was cut. Meilisearch
    has the same metric, but only for chats."""
    if not isinstance(engine, ENGINES["meilisearch"]):
        return None
    engine.http.ask("PATCH", "/experimental-features", {"metrics": True})
    text = engine.http.ask("GET", "/metrics")
    engine.http.ask("PATCH", "/experimental-features", {"metrics": False})
    n = re.search(rb"^meilisearch_degraded_search_requests (\d+)", text, re.M)
    return int(n[1]) if n else None


def cut_one(engine):
    """Has a search cut: the metric is only there from the first one on."""
    if isinstance(engine, ENGINES["meilisearch"]):
        path = "/indexes/docs/settings/search-cutoff-ms"
        usual = engine.http.ask("GET", path)
        engine.wait(engine.http.ask("PUT", path, "0"))
        engine.http.ask(*request(engine, "typos", asked(40)[0]))
        engine.wait(engine.http.ask("PUT", path, usual))


def crowd(engine, requests, count, ramp, seconds):
    """`count` clients at once, spread over a process for each processor they have. "cut short" is among all searches, those before and
    after the time measured too."""
    ready, go, results = (multiprocessing.Queue() for _ in range(3))
    n = min(count, len(ASKERS))
    clients = [multiprocessing.Process(target=client, args=(i, engine.port, requests, (count + n - 1 - i) // n, ramp, seconds, ready, go, results)) for i in range(n)]
    before = cuts(engine)
    [c.start() for c in clients]
    [ready.get(timeout=60) for _ in clients]
    began = machine.now() + 0.2
    [go.put(began) for _ in clients]
    time.sleep(max(0, began + ramp - machine.now()))
    cpu, then, engine.group.peak = engine.group.cpu(), machine.now(), 0
    time.sleep(max(0, began + ramp + seconds - machine.now()))
    cores = (engine.group.cpu() - cpu) / (machine.now() - then)
    said = [results.get(timeout=60) for _ in clients]
    [c.join() for c in clients]
    short = "not known" if before is None else cuts(engine) - before
    times = sorted(t * 1000 for r in said for t in r["times"])
    at = lambda share: round(times[min(len(times) - 1, int(len(times) * share))], 3) if times else None
    return {"a second": round(len(times) / seconds, 1), "typical": at(.5), "slow": at(.95), "longest": at(1), **{k: sum(r[k] for r in said) for k in ("refused", "broken")},
            "cut short": short, "cores": round(cores, 2), "memory": engine.group.peak, "clients busy": round(max(r["busy"] for r in said), 2)}


def many(a):
    all, qs = servers(), asked(10000)
    try:
        for e in all.values():
            e.start()
            cut_one(e)
        for way, levels in LEVELS.items():
            for e in all.values():
                arrange(e, way)
                settled(e, 300)
            requests = {name: [request(e, way, q) for q in qs] for name, e in all.items()}
            wires = {name: [wire(*r) for r in rs] for name, rs in requests.items()}
            answers = {name: [found(e.http.ask(*r)) for r in requests[name][:300]] for name, e in all.items()}
            if answers["sic"] != answers["meilisearch"]:
                raise SystemExit("sic and Meilisearch find different records")
            print(way, "found something:", {name: sum(bool(keys) for keys, _ in x) for name, x in answers.items()}, "of 300", flush=True)
            # Java gets fast only after a while.
            with ThreadPoolExecutor() as pool:
                list(pool.map(lambda name: crowd(all[name], wires[name], 16, 1, a.warm), all))
            for round in range(a.rounds):
                row = {"way": way}
                for count in levels:
                    for name, e in turns(all, round):
                        row.setdefault(str(count), {})[name] = got = crowd(e, wires[name], count, 2 if count > 1000 else 1, a.seconds or (5 if count > 1000 else 3))
                        print(f"{way} {count:5} {name:14}", json.dumps(got), flush=True)
                keep("many", row)
        [settled(e) for e in all.values()]
        # What the clients can do at most: a request that's no work.
        keep("limit", crowd(all["sic"], [wire("GET", "/health")], 256, 1, 3))
        for e in all.values():
            arrange(e, "typos")
    finally:
        [e.stop() for e in all.values()]


# ---- connections that say nothing

def open_(a):
    """A connection counts once it has had an answer. It asks at once, because Meilisearch closes those that don't within seconds."""
    all, count = servers(), 4000
    wires = {name: [wire(*request(e, "typos", q)) for q in asked(1000)] for name, e in all.items()}

    def answered(s, ask):
        s.setblocking(True), s.settimeout(30), s.sendall(ask)
        data = b""
        while whole(data) is None:
            part = s.recv(1 << 18)
            if not part:
                return False
            data += part
        return whole(data) == 200

    def one(name):
        e = all[name]
        e.start()
        try:
            settled(e)
            crowd(e, wires[name], 16, 1, 5)
            time.sleep(5)
            before, socks = memory(e), []
            for i in range(count):
                socks += connect(e.port, 1)
                if not answered(socks[-1], wires[name][i % 1000]):
                    raise SystemExit(f"{name} closed a connection")
            time.sleep(5)
            cost = {k: (v - before[k]) / count for k, v in memory(e).items()}
            cost["answered later"] = sum(answered(s, wires[name][i % 1000]) for i, s in enumerate(socks))
            [s.close() for s in socks]
            return cost
        finally:
            e.stop()
    for _ in range(a.rounds):
        # All at once: nothing here is timed.
        with ThreadPoolExecutor() as pool:
            row = dict(zip(all, pool.map(one, all)))
        print(json.dumps(row), flush=True)
        keep("open", row)


# ---- the results

def middle(rows):
    """The median of each number over rows of the same shape."""
    if isinstance(rows[0], dict):
        return {k: middle([r[k] for r in rows]) for k in rows[0]}
    if "not known" in rows:
        return "not known"
    return round(statistics.median(rows), 3)


def table(a):
    rows = lambda step: json.load(open(f"{WORK}/load/{step}.json"))
    out = {"versions": rows("versions"), "date": datetime.date.today().isoformat(),
           "rounds": min(len(rows("loaded")), len(rows("rest")), len(rows("open")), len([r for r in rows("many") if r["way"] == "typos"])), "loaded": middle(rows("loaded")), "rest": middle(rows("rest")), "open": middle(rows("open")), "limit": middle(rows("limit"))["a second"]}
    for way in LEVELS:
        out[way] = middle([{k: v for k, v in r.items() if k != "way"} for r in rows("many") if r["way"] == way])
    json.dump(out, open(HERE + "/load.json", "w"), indent=1)


def main():
    global ASKERS
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = {"fill": fill, "loaded": loaded, "rest": rest, "many": many, "open": open_, "table": table}
    p.add_argument("step", choices=["all", *steps]), p.add_argument("sic", nargs="?", metavar="SIC")
    p.add_argument("--rounds", type=int, default=5), p.add_argument("--seconds", type=float, help="how long is measured, if not 60 at rest and 3 or 5 with clients")
    p.add_argument("--settle", type=float, default=25, help="seconds after a start before `rest` measures")
    p.add_argument("--warm", type=float, default=40, help="seconds of searches before `many` measures")
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(65536, resource.getrlimit(resource.RLIMIT_NOFILE)[1]),) * 2)
    mine = sorted(os.sched_getaffinity(0))
    ASKERS = mine[-max(1, len(mine) // 4):]
    os.sched_setaffinity(0, mine[:-len(ASKERS)] or mine)
    for step in steps if a.step == "all" else [a.step]:
        steps[step](a)


if __name__ == "__main__":
    main()
