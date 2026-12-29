#!/usr/bin/env python3
"""A shop whose prices and stock change while people search. See README.md for what's asked and promised.

    race.py load ENGINE STORE FOLDER PRODUCTS
    race.py run ENGINE STORE FOLDER PRODUCTS [options]     prints one JSON object; STORE is changed

Linux, as root, for the control groups of ../engines/machine.py. With LOOSE=1 it needs neither, but then nothing limits the memory.
SIC and MEILISEARCH name the programs.
"""
import argparse, concurrent.futures, json, multiprocessing as mp, os, queue, random, signal, socket, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../engines"))
import machine
from engines import Elasticsearch, Http, Meilisearch, Sic

TEXTS = ["title", "brand", "color", "points"]
now = machine.now


def wait_until(t):
    while (left := t - now()) > 0:
        time.sleep(left if left > 0.0005 else 0)


class Lucene(Elasticsearch):
    """A change is on the disk when it's answered, and searches see it at the next refresh, or with `asked` at the one it asks for."""
    refreshes, asked = "100ms", False

    def env(self):
        """Half of its memory is for the heap, as its documentation advises. And it doesn't start where the machine's own name leads nowhere, as
        in a container without a network. Then Java is told."""
        out, name = super().env(), socket.gethostname()
        out["ES_JAVA_OPTS"] = f"-Xms{machine.MEMORY >> 21}m -Xmx{machine.MEMORY >> 21}m"
        try:
            socket.getaddrinfo(name, None)
        except OSError:
            hosts = self.folder + "/hosts"
            with open(hosts, "w") as f:
                f.write(f"127.0.0.1 localhost {name}\n")
            out["CLI_JAVA_OPTS"] = f"-Djdk.net.hosts.file={hosts}"
            out["ES_JAVA_OPTS"] += " " + out["CLI_JAVA_OPTS"]
        return out

    def searched(self):
        return TEXTS

    def setup(self):
        words, name = {"type": "text"}, {"type": "text", "fields": {"is": {"type": "keyword", "ignore_above": 8000}}}
        self.http.ask("PUT", "/docs", {
            "settings": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "-1", "translog.durability": "async"},
            "mappings": {"dynamic": "strict", "properties": {
                "id": {"type": "keyword"}, "title": words, "brand": name, "color": name, "points": words, "locale": {"type": "keyword"},
                "price": {"type": "double"}, "stock": {"type": "integer"}, "in_stock": {"type": "boolean"}, "rating": {"type": "double"}, "reviews": {"type": "integer"}}}})

    def fill(self, file):
        self.load(file)
        self.refresh()

    def open_up(self):
        self.http.ask("PUT", "/docs/_settings", {"index": {"refresh_interval": self.refreshes, "translog.durability": "request"}})

    def body(self, rows):
        return "".join(f'{{"update":{{"_id":"{k}"}}}}\n{{"doc":{json.dumps(d)}}}\n' for k, d in rows).encode()

    def send(self, http, body, more=""):
        answer = http.ask("POST", "/docs/_bulk?filter_path=errors" + more, body, "application/x-ndjson")
        if answer != {"errors": False}:
            raise SystemExit(answer)

    def send_urgent(self, http, body):
        self.send(http, body, "&refresh=true" if self.asked else "")

    def waiting(self, http):
        return 0  # an answered change is done, but for the refresh

    def search(self, http, q):
        # A word at a time, each in any field and with typos, the last one also as a beginning: what Meilisearch does.
        words, must = q["text"].split(), []
        for i, w in enumerate(words):
            one = {"multi_match": {"query": w, "fields": TEXTS, "fuzziness": "AUTO:5,9"}}
            if i + 1 == len(words):
                one = {"bool": {"should": [one, {"multi_match": {"query": w, "fields": TEXTS, "type": "bool_prefix"}}]}}
            must.append(one)
        kind, filters = q["kind"], []
        if kind != "plain":
            filters.append({"term": {"in_stock": True}})
        if kind == "brand":
            filters += [{"term": {"brand.is": q["brand"]}}, {"range": {"price": {"lte": q["most"]}}}]
        body = {"query": {"bool": {"must": must, "filter": filters}}, "size": 20, "track_total_hits": 1000, "_source": ["id", "title", "brand", "price", "stock", "in_stock", "rating"]}
        if kind == "price":
            body["sort"] = [{"price": "asc"}]
        if kind == "facets":
            body["aggs"] = {f: {"terms": {"field": f, "size": 100}} for f in ("brand.is", "color.is", "rating")}
        return [h["_id"] for h in http.ask("POST", "/docs/_search?request_cache=false", body)["hits"]["hits"]]

    def prices(self, http, ids):
        a = http.ask("POST", "/docs/_search?request_cache=false", {"query": {"bool": {"filter": [{"terms": {"id": ids}}]}}, "size": len(ids), "_source": ["price"]})
        return {h["_id"]: h["_source"]["price"] for h in a["hits"]["hits"]}

    def count(self, most):
        self.refresh()
        q = {"query": {"bool": {"filter": [{"term": {"in_stock": True}}, {"range": {"price": {"lte": most}}}]}}}
        return self.http.ask("POST", "/docs/_count", q)["count"]

    def product(self, k):
        return self.http.ask("GET", f"/docs/_doc/{k}")["_source"]


class Tasks:
    """A change is on the disk when its task is answered, and searches see it once the task is done."""
    named = True

    def searched(self):
        return self.http.ask("GET", "/indexes/docs/settings/searchable-attributes")

    def setup(self):
        self.wait(self.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        self.wait(self.http.ask("PATCH", "/indexes/docs/settings", {
            "searchableAttributes": TEXTS if self.named else ["*"], "sortableAttributes": ["price", "rating"], "filterableAttributes": ["id", "brand", "color", "price", "stock", "in_stock", "rating"]}))

    def fill(self, file):
        with open(file, "rb") as f:
            while part := f.readlines(200 << 20):
                self.wait(self.http.ask("POST", "/indexes/docs/documents", b"".join(part), "application/x-ndjson"))

    def open_up(self):
        pass

    def body(self, rows):
        return "".join(json.dumps({"id": k, **d}) + "\n" for k, d in rows).encode()

    def send(self, http, body):
        http.ask("PUT", "/indexes/docs/documents", body, "application/x-ndjson")

    def send_urgent(self, http, body):
        self.send(http, body)

    def waiting(self, http):
        return http.ask("GET", "/tasks?limit=1&statuses=enqueued,processing")["total"]

    def search(self, http, q):
        kind, filters = q["kind"], []
        body = {"q": q["text"], "limit": 20, "matchingStrategy": "all", "attributesToRetrieve": ["id", "title", "brand", "price", "stock", "in_stock", "rating"]}
        if kind != "plain":
            filters.append("in_stock = true")
        if kind == "brand":
            filters += [f"brand = {json.dumps(q['brand'], ensure_ascii=False)}", f"price <= {q['most']}"]
        if filters:
            body["filter"] = filters
        if kind == "price":
            body["sort"] = ["price:asc"]
        if kind == "facets":
            body["facets"] = ["brand", "color", "rating"]
        return [h["id"] for h in http.ask("POST", "/indexes/docs/search", body)["hits"]]

    def prices(self, http, ids):
        a = http.ask("POST", "/indexes/docs/search", {"filter": f"id IN {json.dumps(ids)}", "limit": len(ids), "attributesToRetrieve": ["id", "price"]})
        return {str(h["id"]): h["price"] for h in a["hits"]}

    def count(self, most):
        a = self.http.ask("POST", "/indexes/docs/search", {"filter": f"price <= {most}", "limit": 0, "facets": ["in_stock"]})
        return a["facetDistribution"]["in_stock"].get("true", 0)

    def product(self, k):
        return self.http.ask("GET", f"/indexes/docs/documents/{k}")


# By themselves both take two thirds of the machine's memory for indexing, whatever this is allowed. So it's two thirds of that.
ROOM = ["--max-indexing-memory", f"{machine.MEMORY * 2 // 3 >> 20}MiB"]


class Meili(Tasks, Meilisearch):
    program = os.environ.get("MEILISEARCH", Meilisearch.program)

    def __init__(self, *a):
        super().__init__(*a)
        self.command += ROOM


class Own(Tasks, Sic):
    program = os.environ.get("SIC", Sic.program)

    def __init__(self, *a):
        super().__init__(*a)
        self.command += ROOM


ENGINES = {"elasticsearch": Lucene, "meilisearch": Meili, "sic": Own}


def siblings(core):
    """The threads of the same core of the processor, which are given to the same side."""
    try:
        return open(f"/sys/devices/system/cpu/cpu{core}/topology/thread_siblings_list").read().strip()
    except OSError:
        return str(core)


# A start leaves this process only the clients' cores, so what there is to share out is noted before the first one.
CORES = sorted(os.sched_getaffinity(0))
FIRST = {}
for core in CORES:
    FIRST.setdefault(siblings(core), core)
CORES.sort(key=lambda core: (FIRST[siblings(core)], core))


def cores():
    """The server gets three quarters of the cores this was given and the clients the rest, or as many as SERVER and CLIENTS say. Then some
    may be left to nobody."""
    n = int(os.environ.get("CLIENTS", 0)) or max(1, len(CORES) // 4)
    m = int(os.environ.get("SERVER", 0)) or len(CORES) - n
    if m + n > len(CORES) > 1:
        raise SystemExit(f"there are only {len(CORES)} cores for {m} and {n}")
    return set(CORES[:m] or CORES), set(CORES[-n:])


class Watch:
    """What an engine uses while it runs, and what else runs on the cores of this race. A group's limit isn't needed for it, nor root."""

    def __init__(self, engine):
        self.engine, self.over, self.high, self.user, self.system = engine, threading.Event(), {}, {}, {}
        self.pss, self.disk, self.loads, self.looks, self.slowest = 0, 0, [], 0, 0
        self.began, self.first, self.mine = now(), self.ticks(), os.times()
        self.look(True)
        self.base = sum(self.user.values()), sum(self.system.values())
        self.thread = threading.Thread(target=self.follow, daemon=True)
        self.thread.start()

    def ticks(self):
        """Of our cores together: programs, the kernel with interrupts, and what the machine's host took."""
        x = [list(map(int, line.split()[1:9])) for line in open("/proc/stat") if line.startswith("cpu") and line[3].isdigit() and int(line[3:].split()[0]) in CORES]
        return [sum(c[0] + c[1] for c in x), sum(c[2] + c[5] + c[6] for c in x), sum(c[7] for c in x)]

    def look(self, files=False):
        began, pss, disk = now(), 0, sum(machine.sizes(self.engine.files()).values()) if files else 0
        for pid in self.engine.group.processes():
            try:
                x = open(f"/proc/{pid}/stat").read().rpartition(")")[2].split()
                self.user[pid], self.system[pid] = int(x[11]), int(x[12])
                high = [line for line in open(f"/proc/{pid}/status") if line.startswith("VmHWM")]
                self.high[pid] = int(high[0].split()[1]) << 10 if high else 0
                pss += next(int(line.split()[1]) << 10 for line in open(f"/proc/{pid}/smaps_rollup") if line.startswith("Pss:"))
                if files:
                    # Files without a name any more take room as well.
                    for f in os.scandir(f"/proc/{pid}/fd"):
                        if os.readlink(f.path).startswith("/") and os.readlink(f.path).endswith(" (deleted)"):
                            disk += os.stat(f.path).st_blocks * 512
            except (OSError, StopIteration):
                pass
        self.pss, self.disk = max(self.pss, pss), max(self.disk, disk)
        self.loads.append(float(open("/proc/loadavg").read().split()[0]))
        self.looks += 1
        self.slowest = max(self.slowest, now() - began)
        return now() - began

    def follow(self):
        # Each second, but going through the pages of a large engine may take long. It shouldn't take more than a hundredth of the time.
        while not self.over.wait(max(1, 100 * self.look(self.looks % 10 == 0))):
            pass

    def result(self):
        self.over.set()
        self.thread.join()
        self.look(True)
        t, mine = os.times(), self.mine
        all = (now() - self.began) * os.sysconf("SC_CLK_TCK") * len(CORES)
        programs, kernel, stolen = (b - a for a, b in zip(self.first, self.ticks()))
        hz = os.sysconf("SC_CLK_TCK")
        ours = sum(self.user.values()) - self.base[0] + (t.user + t.children_user - mine.user - mine.children_user) * hz
        own = sum(self.system.values()) - self.base[1] + (t.system + t.children_system - mine.system - mine.children_system) * hz
        return {"PSS": self.pss, "VmHWM": sum(self.high.values()), "disk": self.disk, "looks": self.looks, "slowest look": round(self.slowest, 3),
                "load": {"mean": round(sum(self.loads) / len(self.loads), 1), "most": max(self.loads)}, "cores": len(CORES), "of the processor": len(FIRST),
                "others": round((programs - ours) / all, 4), "kernel besides ours": round((kernel - own) / all, 4), "stolen": round(stolen / all, 4)}


class Loose:
    """Does what machine.Group does where control groups can't be made: a session of its own, whose processes are looked up. No limits."""

    def __init__(self, name):
        self.born, self.tell = os.pipe()
        self.session, self.peak, self.over, self.one = None, 0, False, threading.Lock()
        threading.Thread(target=self.follow, daemon=True).start()

    def enter(self):
        os.setsid()
        os.write(self.tell, b"%d" % os.getpid())

    def stats(self):
        """What /proc says of each process: its number, state, session, and time with that of the children it waited for."""
        with self.one:
            if self.session is None:
                self.session = int(os.read(self.born, 20))
                os.close(self.born), os.close(self.tell)
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                x = open(f"/proc/{pid}/stat").read().rpartition(")")[2].split()
            except OSError:
                continue
            if int(x[3]) == self.session and x[0] not in "ZX":
                yield int(pid), sum(map(int, x[11:15])) / os.sysconf("SC_CLK_TCK")

    def processes(self):
        return [pid for pid, _ in self.stats()]

    def cpu(self):
        return sum(t for _, t in self.stats())

    def look(self):
        now_ = 0
        for pid in self.processes():
            try:
                now_ += sum(int(line.split()[1]) << 10 for line in open(f"/proc/{pid}/status") if line.startswith(("RssAnon", "RssShmem")))
            except OSError:
                pass
        self.peak = max(self.peak, now_)

    def follow(self):
        # The process is started right after this, and nobody else reads the pipe before it is.
        time.sleep(1)
        while not self.over:
            self.look()
            time.sleep(0.5)

    def result(self):
        self.look()
        return {"cpu": self.cpu(), "peak": self.peak, "resident": self.peak}

    def close(self):
        self.over = True
        while left := self.processes():
            for pid in left:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            time.sleep(0.01)


if os.environ.get("LOOSE"):
    machine.Group = Loose


def make(name, folder):
    return ENGINES[name]("shop", os.path.abspath(folder))


def start(engine):
    server, clients = cores()
    os.sched_setaffinity(0, server)
    engine.start()
    os.sched_setaffinity(0, clients)


def written(engine):
    """Bytes its processes had written to the disk, less those of files removed before."""
    total = 0
    for pid in engine.group.processes():
        try:
            x = dict(line.split(": ") for line in open(f"/proc/{pid}/io").read().splitlines())
            total += int(x["write_bytes"]) - int(x["cancelled_write_bytes"])
        except PermissionError:
            raise SystemExit("may not read what the engine writes: run as root with all rights, or as the same user as the engine")
        except OSError:
            pass
    return total


def quiet(engine, most=20):
    """Waits until its processes together take less than a fifth of a core for three seconds, and returns when that began. Elasticsearch
    never takes much less than a tenth as long as it looks for changes ten times a second."""
    began = since = now()
    before = engine.group.cpu()
    while now() - since < 3 and now() - began < most:
        time.sleep(0.1)
        if (c := engine.group.cpu()) - before > 0.2 * max(now() - since, 1):
            since, before = now(), c
    return since


def idle_tasks(engine, me, seconds, begin, out):
    """Tasks that find nothing to do: each deletes a document that isn't there from an index that's empty."""
    http, n = Http(engine.port, engine.headers), 0
    wait_until(begin)
    while now() < begin + seconds:
        while n % 50 == 0 and engine.waiting(http) > 1000:
            time.sleep(0.002)
        http.ask("DELETE", f"/indexes/empty/documents/{me}-{n}")
        n += 1
    out.put(n)


def tasks_alone(engine, a):
    engine.wait(engine.http.ask("POST", "/indexes", {"uid": "empty", "primaryKey": "id"}))
    quiet(engine)
    begin, out, cpu, b = now() + 0.3, mp.Queue(), engine.group.cpu(), written(engine)
    jobs = [mp.Process(target=idle_tasks, args=(engine, i, a.seconds, begin, out)) for i in range(a.senders)]
    [j.start() for j in jobs]
    n = sum(out.get() for _ in jobs)
    [j.join() for j in jobs]
    while engine.waiting(engine.http):
        time.sleep(0.002)
    took, cpu = now() - begin, engine.group.cpu() - cpu
    return {"tasks": n, "a second": round(n / took), "cpu us each": round(cpu / n * 1e6), "bytes each": round((written(engine) - b) / n)}


def shares(times):
    t = sorted(times)
    at = lambda p: round(t[min(len(t) - 1, int(len(t) * p))] * 1000, 2)
    return {"p50": at(.5), "p95": at(.95), "p99": at(.99), "slowest": at(1), "of": len(t)} if t else {"of": 0}


def change(r, now_):
    """Seven changes in ten are a new price, the others a new stock."""
    price, stock = now_
    if r.random() < 0.7:
        price = round(max(0.49, price * r.uniform(0.8, 1.25)), 2)
        return (price, stock), {"price": price}
    stock = 0 if stock and r.random() < 0.15 else r.randint(1, 400)
    return (price, stock), {"stock": stock, "in_stock": stock > 0}


def sender(engine, me, senders, a, table, rate, seconds, begin, sent, most, stop, out):
    """Changes its share of the products. With a rate it sends at fixed times, late or not; without one as fast as `most` allows."""
    r, http = random.Random(f"{a.seed} {me} {begin}"), Http(engine.port, engine.headers)
    mine, last, i, late = [k for j, k in enumerate(table) if j % senders == me and j % 97], {}, 0, []
    every = a.batch * senders / rate if rate else 0
    wait_until(begin + every * me / senders)
    while True:
        t = begin + every * (i + me / senders) if rate else now()
        if t - begin >= seconds or (not rate and now() - begin >= seconds) or stop.is_set():
            break
        rows = {}
        for k in r.sample(mine, a.batch):
            state, d = change(r, last.get(k) or table[k])
            last[k], rows[k] = state, d
        body = engine.body(rows.items())
        wait_until(t)
        # Asking costs the server something too, so not before each of many small requests.
        if not rate and most and i % max(1, most // senders // 2) == 0:
            while engine.waiting(http) > most:
                time.sleep(0.002)
        engine.send(http, body)
        late.append(now() - t)
        with sent.get_lock():
            sent.value += a.batch
        i += 1
    out.put((last, late))


def many_senders(engine, me, senders, a, table, *rest, out):
    """Several senders in one process, each with a connection of its own, so that they share the table."""
    done = queue.SimpleQueue()
    jobs = [threading.Thread(target=sender, args=(engine, me + i * senders, senders * a.connections, a, table, *rest, done)) for i in range(a.connections)]
    [j.start() for j in jobs], [j.join() for j in jobs]
    last, late = {}, []
    for _ in jobs:
        x = done.get()
        last.update(x[0]), late.extend(x[1])
    out.put((last, late))


def searcher(engine, me, a, questions, begin, seconds, stop, out):
    http, took, i = Http(engine.port, engine.headers), {}, 0
    every = a.clients / a.searches
    empty = 0
    while (t := begin + every * (i + me / a.clients)) < begin + seconds and not stop.is_set():
        wait_until(t)
        q = questions[(i * a.clients + me) % len(questions)]
        empty += not engine.search(http, q)
        # From when it was due, so that a server that falls behind can't hide it.
        took.setdefault(q["kind"], []).append((t - begin, now() - t))
        i += 1
    out.put((took, empty))


def prober(engine, a, table, begin, seconds, stop, out):
    """Changes single products at fixed times, however long the ones before take, and asks for all that weren't seen yet until a search has
    their new price. One after another would look least often while the server is slow. After a minute it gives up on one."""
    http, r, took, last, waits, answered = Http(engine.port, engine.headers), random.Random(a.seed), [], {}, {}, {}
    mine = [k for j, k in enumerate(table) if j % 97 == 0]
    r.shuffle(mine)
    due = [begin + 0.5 + (i + r.random()) / a.looks for i in range(int((seconds - 1.5) * a.looks))]
    turns, own = iter(list(zip(due, mine))), threading.local()

    def change_one(t, k):
        if not hasattr(own, "http"):
            own.http = Http(engine.port, engine.headers)
        engine.send_urgent(own.http, engine.body([(k, {"price": last[k][0]})]))
        answered[k] = now() - t

    with concurrent.futures.ThreadPoolExecutor(64) as pool:
        coming, sent = next(turns, None), []
        while coming or waits:
            if stop.is_set():
                coming = None
            while coming and now() >= coming[0]:
                t, k = coming
                last[k] = (round(table[k][0] + 0.03, 2), table[k][1])
                waits[k] = t
                sent.append(pool.submit(change_one, t, k))
                coming = next(turns, None)
            if waits:
                have = engine.prices(http, list(waits))
                seen = now()
                for k in [k for k, t in waits.items() if have.get(k) == last[k][0] or seen - t > GIVE_UP]:
                    took.append((k, waits.pop(k), seen))
            time.sleep(0.0005)
        for x in sent:
            x.result()
    out.put((last, [(t - begin, seen - t, answered[k]) for k, t, seen in took]))


# An engine keeps up when it's never more than so many seconds behind. Some gather changes for seconds and do them together.
# The rule before was at most one second behind at the end. What came of that is told too.
LATE = 5

# While people search, an engine can't keep up once more has waited in each of so many minutes than in the one before, on average, and more than
# LATE seconds' worth. Then its run ends. So it does if the last changes aren't done so many minutes after they were due.
# This was set before any engine had run with it.
GROWS = 5
# So many minutes it has to do what was sent until then, which only counts for the rate it reached: a batch in the works counts once it's done.
FINISH = 15
MINUTE = float(os.environ.get("MINUTE", 60))  # shorter only for trying the rule

# After so many seconds a changed product is no longer looked for.
GIVE_UP = 60


def falls_behind(minutes, rate):
    """Whether the changes that waited, by minute, say that an engine can't keep up."""
    last = minutes[-GROWS - 1:]
    return len(last) == GROWS + 1 and all(x < y for x, y in zip(last, last[1:])) and last[-1] > rate * LATE


def timed(what, args, more, out):
    """One client, which says in the end how many seconds of processor time it took."""
    began = time.process_time()
    what(*args, **more)
    out.put(time.process_time() - began)


def held_by(processes):
    """Bytes of memory these have together, each page counted once."""
    total = 0
    for p in processes:
        try:
            total += sum(int(line.split()[1]) << 10 for line in open(f"/proc/{p.pid}/smaps_rollup") if line.startswith("Pss:"))
        except OSError:
            pass
    return total


def phase(engine, a, table, questions, seconds, rate=None, updates=True, searches=False, probe=False, most=None):
    begin, sent, out = now() + 0.3, mp.Value("q", 0), {k: mp.Queue() for k in "usp"}
    jobs, spent, memory = [], mp.Queue(), 0
    # The rule is for the rate that's asked for while people search. The search for the most a second has steps of its own.
    stop, ruled, waited, ended, giving_up = mp.Event(), bool(rate and searches), [], None, None
    # When more changes were done the last time that was looked, and how many. A batch in the works counts once it's done.
    reached = (begin, 0)

    def still():
        nonlocal reached
        w = engine.waiting(http)
        if sent.value - w * a.batch > reached[1]:
            reached = (now(), sent.value - w * a.batch)
        return w

    def client(kind, what, *args, **more):
        jobs.append((kind, mp.Process(target=timed, args=(what, args, more, spent))))
    for i in range(a.senders if updates else 0):
        client("u", many_senders, engine, i, a.senders, a, table, rate, seconds, begin, sent, most, stop, out=out["u"])
    for i in range(a.clients if searches else 0):
        client("s", searcher, engine, i, a, questions, begin, seconds, stop, out["s"])
    if probe:
        client("p", prober, engine, a, table, begin, seconds, stop, out["p"])
    cpu, b, http = engine.group.cpu(), written(engine), Http(engine.port, engine.headers)
    for _, j in jobs:
        j.start()
    behind, result, minutes = [], {}, []
    wait_until(begin)
    while updates and now() < begin + seconds:
        time.sleep(1)
        if not memory and now() > begin + seconds * 0.8:
            memory = held_by([mp.current_process(), *(j for _, j in jobs)])
        # Changes that were due but aren't done.
        due = min(now() - begin, seconds) * rate if rate else sent.value
        behind.append(round(due - sent.value + still() * a.batch))
        if (now() - begin) // MINUTE > len(minutes):
            engine.group.look()
            of = behind[-round(MINUTE):]
            waited.append(sum(of) / len(of))
            minutes.append({"behind": max(of), "behind on average": round(waited[-1]), "cpu": round(engine.group.cpu() - cpu), "written": written(engine) - b,
                            "disk": sum(machine.sizes(engine.files()).values())})
            if ruled and falls_behind(waited, rate):
                ended = now()
                stop.set()
                memory = memory or held_by([mp.current_process(), *(j for _, j in jobs)])
                break
    if ruled and not ended:
        giving_up = threading.Timer(max(0, begin + seconds + GROWS * MINUTE - now()), stop.set)
        giving_up.start()
    while ended and still() and now() < ended + FINISH * MINUTE:
        time.sleep(0.002)
    got = {k: [] for k in "usp"}
    for k, _ in jobs:
        got[k].append(out[k].get())
    for _, j in jobs:
        j.join()
    over = now()
    took = [spent.get() for _ in jobs]
    result["clients"] = {"cores": len(cores()[1]), "busy": round(sum(took) / (over - begin) / len(cores()[1]), 3), "busiest": round(max(took) / (over - begin), 3), "memory": memory}
    over = ended or begin + seconds
    while left := still():
        if ruled and not ended and now() > over + GROWS * MINUTE:
            ended = now()
            stop.set()
        if ended and now() > over + FINISH * MINUTE:
            break
        time.sleep(0.002)
    if giving_up:
        giving_up.cancel()
    if stop.is_set():
        result["fell behind after"], result["still waiting"] = round((ended or now()) - begin), left * a.batch
        result["done"], result["done a second"] = reached[1], round(reached[1] / max(1, reached[0] - begin))
    if updates:
        result["changes"], result["seconds until done"] = sent.value, round(now() - begin, 2)
        result["behind"], result["most behind"] = behind[:: max(1, len(behind) // 20)], max(behind)
        result["behind at the end"] = behind[-1]
        result.setdefault("done a second", round(sent.value / (now() - begin)))
        result["answered"] = shares([x for _, late in got["u"] for x in late])
        for last, _ in got["u"]:
            table.update(last)
    result["cpu until done"], result["written until done"] = round(engine.group.cpu() - cpu, 2), written(engine) - b
    if updates and not searches:
        quiet(engine)
        result["cpu"], result["written"] = round(engine.group.cpu() - cpu, 2), written(engine) - b
    if searches:
        all = {}
        for took, _ in got["s"]:
            for kind, t in took.items():
                all.setdefault(kind, []).extend(t)
        result["searches"] = {"all": shares([x for t in all.values() for _, x in t])} | {k: shares([x for _, x in t]) for k, t in sorted(all.items())}
        for i, m in enumerate(minutes):
            m["searches"] = shares([x for t in all.values() for at_, x in t if at_ // MINUTE == i])
        result["empty"] = sum(e for _, e in got["s"])
    if probe:
        last, took = got["p"][0]
        table.update(last)
        result["visible"] = shares([x for _, x, _ in took])
        result["visible change answered"] = shares([x for *_, x in took])
        for i, m in enumerate(minutes):
            m["visible"] = shares([x for at_, x, _ in took if at_ // MINUTE == i])
    if minutes:
        result["minute by minute"] = minutes
    print(f"{now() - begin:.0f} s: {rate or 'most'} changes a second, {result.get('changes', 0)} made", file=sys.stderr, flush=True)
    return result


def check(engine, table, r):
    """Compares what the engine has with what was sent."""
    if (w := engine.waiting(engine.http)) != 0:
        raise SystemExit(f"{w} still wait")
    wrong = 0
    for k in r.sample(list(table), 300):
        d = engine.product(k)
        wrong += (d["price"], d["stock"], d["in_stock"]) != (*table[k], table[k][1] > 0)
    for most in (5, 20, 50.49, 9999):
        want = sum(1 for p, s in table.values() if s > 0 and p <= most)
        if (have := engine.count(most)) != want:
            wrong += 1
            print(f"under {most}: {have} instead of {want}", file=sys.stderr)
    return wrong


def say(**what):
    print(json.dumps(what), flush=True)


def load(a):
    os.makedirs(a.store, exist_ok=True)
    engine = make(a.engine, a.store)
    engine.named = a.searched == "texts"
    try:
        start(engine)
        watch = Watch(engine)
        engine.setup()
        began = now()
        engine.fill(f"{a.folder}/products-{a.products}.ndjson")
        ready = now() - began
        engine.open_up()
        quiet(engine, 120)
        engine.group.look()
        say(load=a.engine, products=a.products, searched=engine.searched(), seconds=round(ready, 1), cpu=round(engine.group.cpu()), memory=engine.group.peak, disk=sum(machine.sizes(engine.files()).values()), used=watch.result())
    finally:
        engine.stop()


def run(a):
    table = {}
    for line in open(f"{a.folder}/numbers-{a.products}.tsv"):
        k, price, stock = line.rstrip("\n").split("\t")
        table[k] = (float(price), int(stock))
    questions = json.load(open(f"{a.folder}/questions-{a.products}.json"))
    engine, r = make(a.engine, a.store), random.Random(a.seed)
    result = {"engine": a.engine, "products": a.products, "batch": a.batch, "searches a second": a.searches}
    try:
        start(engine)
        if a.changed and os.path.exists(a.changed):
            table = {k: tuple(v) for k, v in json.load(open(a.changed)).items()}
        began = now()

        def warm(i):
            http = Http(engine.port, engine.headers)
            for q in questions[-1000 + i :: 8]:
                engine.search(http, q)
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(warm, range(8)))
        print(f"{now() - began:.0f} s: 1,000 searches to warm up", file=sys.stderr, flush=True)
        quiet(engine)
        watch = Watch(engine)
        result["searched"] = engine.searched()
        if isinstance(engine, Lucene):
            if a.refresh == "asked":
                engine.asked, engine.refreshes = True, "1s"
                engine.open_up()
            result["refresh"] = a.refresh
        go = lambda **how: phase(engine, a, table, questions, **how)
        if "searches" in a.parts:
            result["alone"] = go(seconds=a.alone or a.seconds, updates=False, searches=True)
        if "tasks" in a.parts and isinstance(engine, Tasks):
            result["tasks alone"] = tasks_alone(engine, a)
        if "most" in a.parts:
            x = result["most"] = go(seconds=a.most or a.seconds, most=a.window)
            rate = x["changes"] / x["seconds until done"]
            result["most"]["a second"] = round(rate)
            for part in (0.9, 0.7, 0.5, 0.3) if a.hold else ():
                x = go(seconds=a.hold, rate=rate * part)
                held = x["most behind"] <= rate * part * LATE
                strictly = x["behind at the end"] <= rate * part and x["seconds until done"] <= a.hold + 1.5
                result.setdefault("held", []).append({"a second": round(rate * part), "held": held, "one second at the end": strictly, **x})
                if held and strictly:
                    break
        if "both" in a.parts:
            for rate in a.rates:
                result.setdefault("both", []).append({"a second": rate, **go(seconds=a.seconds, rate=rate, searches=True, probe=True)})
                if "fell behind after" in result["both"][-1]:
                    break
        result["used"] = watch.result()
        # Nobody waits for what an engine that fell behind still has to do, so there's nothing to compare.
        if "both" in result and "fell behind after" in result["both"][-1] and engine.waiting(engine.http):
            result["wrong"] = "not compared, changes still wait"
            engine.group.look()
            engine.process.kill()
        else:
            result["wrong"] = check(engine, table, r)
        engine.group.look()
        result["memory"] = engine.group.peak
        if a.changed:
            json.dump(table, open(a.changed, "w"))
    finally:
        # Also what there is if it was ended early, which then has no `wrong`.
        engine.stop()
        say(**result)


def ended(*_):
    for child in mp.active_children():
        child.kill()
    sys.exit("ended early")


def main():
    # So that being told to end stops the server as well.
    signal.signal(signal.SIGTERM, ended)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="what", required=True)
    for name, go in (("load", load), ("run", run)):
        x = s.add_parser(name)
        x.add_argument("engine", choices=ENGINES), x.add_argument("store"), x.add_argument("folder"), x.add_argument("products", type=int)
        x.set_defaults(go=go)
        if name == "load":
            x.add_argument("--searched", choices=["texts", "all"], default="texts", help="the four texts, or every field as sic and Meilisearch do by themselves")
    x.add_argument("--batch", type=int, default=100, help="changes in one request")
    x.add_argument("--rates", type=float, nargs="*", default=[1000], help="changes a second while people search")
    x.add_argument("--searches", type=float, default=100, help="searches a second")
    x.add_argument("--clients", type=int, default=8), x.add_argument("--senders", type=int, default=4)
    x.add_argument("--connections", type=int, default=1, help="how many each sender has, to send as many shops at once do")
    x.add_argument("--refresh", choices=["100ms", "asked"], default="100ms", help="Elasticsearch: every 100 ms, or every second and at once for a change that asks for it")
    x.add_argument("--looks", type=float, default=18, help="changes a second of single products that are looked for until a search shows them")
    x.add_argument("--window", type=int, default=20, help="requests that may wait while looking for the most changes a second")
    x.add_argument("--seconds", type=float, default=30), x.add_argument("--hold", type=float, default=30)
    x.add_argument("--most", type=float, help="seconds of looking for the most changes a second, if not --seconds")
    x.add_argument("--alone", type=float, help="seconds of searches without changes, if not --seconds")
    x.add_argument("--parts", nargs="*", default=["searches", "most", "both"]), x.add_argument("--seed", type=int, default=1)
    x.add_argument("--changed", help="a file that keeps what the store has now, for a further run on it")
    a = p.parse_args()
    a.go(a)


if __name__ == "__main__":
    main()
