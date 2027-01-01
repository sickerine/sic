#!/usr/bin/env python3
"""A shop whose prices and stock change while people search. See README.md for what's asked and promised.

    race.py load ENGINE STORE FOLDER PRODUCTS
    race.py run ENGINE STORE FOLDER PRODUCTS [options]     prints one JSON object; STORE is changed

Linux, as root, for the control groups of ../engines/machine.py. With LOOSE=1 it needs neither, but then nothing limits the memory.
SIC and MEILISEARCH name the programs.
"""
import argparse, array, collections, concurrent.futures, json, multiprocessing as mp, os, queue, random, signal, socket, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../engines"))
import machine
from engines import Elasticsearch, Http, Meilisearch, Sic

# No product has an offer at first. Changes of the kind `field` bring one and take it away again.
TEXTS = ["title", "brand", "color", "points", "offer"]
# What changes, and the field that tells whether a search sees it. A product that's deleted has to be gone.
KINDS = {"mix": "price", "price": "price", "label": "color", "text": "points", "field": "offer", "whole": "price", "delete": None}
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
        # Without the last one Java leaves a folder in /tmp.
        out["ES_JAVA_OPTS"] = f"-Xms{machine.MEMORY >> 21}m -Xmx{machine.MEMORY >> 21}m -XX:-UsePerfData"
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
                "id": {"type": "keyword"}, "title": words, "brand": name, "color": name, "points": words, "offer": words, "locale": {"type": "keyword"},
                "price": {"type": "double"}, "stock": {"type": "integer"}, "in_stock": {"type": "boolean"}, "rating": {"type": "double"}, "reviews": {"type": "integer"}}}})

    def fill(self, file):
        self.load(file)
        self.refresh()

    def open_up(self):
        self.http.ask("PUT", "/docs/_settings", {"index": {"refresh_interval": self.refreshes, "translog.durability": "request"}})

    def body(self, kind, rows):
        one = {"delete": lambda k, d: f'{{"delete":{{"_id":"{k}"}}}}\n', "whole": lambda k, d: f'{{"index":{{"_id":"{k}"}}}}\n{json.dumps(d)}\n'}
        update = lambda k, d: f'{{"update":{{"_id":"{k}"}}}}\n{{"doc":{json.dumps(d)}}}\n'
        return "".join(one.get(kind, update)(k, d) for k, d in rows).encode()

    def send(self, http, kind, body, more=""):
        answer = http.ask("POST", "/docs/_bulk?filter_path=errors" + more, body, "application/x-ndjson")
        if answer != {"errors": False}:
            raise SystemExit(answer)

    def send_urgent(self, http, kind, body):
        self.send(http, kind, body, "&refresh=true" if self.asked else "")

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

    def values(self, http, ids, field):
        a = http.ask("POST", "/docs/_search?request_cache=false", {"query": {"bool": {"filter": [{"terms": {"id": ids}}]}}, "size": len(ids), "_source": [field]})
        return {h["_id"]: h["_source"].get(field) for h in a["hits"]["hits"]}

    def having(self, http, word):
        a = http.ask("POST", "/docs/_search?request_cache=false", {"query": {"multi_match": {"query": word, "fields": TEXTS}}, "size": 2, "_source": False})
        return [h["_id"] for h in a["hits"]["hits"]]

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

    def body(self, kind, rows):
        if kind == "delete":
            return json.dumps([k for k, _ in rows]).encode()
        return "".join(json.dumps({"id": k, **d}) + "\n" for k, d in rows).encode()

    def send(self, http, kind, body):
        if kind == "delete":
            http.ask("POST", "/indexes/docs/documents/delete-batch", body)
        else:
            http.ask("POST" if kind == "whole" else "PUT", "/indexes/docs/documents", body, "application/x-ndjson")

    def send_urgent(self, http, kind, body):
        self.send(http, kind, body)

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

    def values(self, http, ids, field):
        a = http.ask("POST", "/indexes/docs/search", {"filter": f"id IN {json.dumps(ids)}", "limit": len(ids), "attributesToRetrieve": ["id", field]})
        return {str(h["id"]): h.get(field) for h in a["hits"]}

    def having(self, http, word):
        return [h["id"] for h in http.ask("POST", "/indexes/docs/search", {"q": f'"{word}"', "limit": 2, "attributesToRetrieve": ["id"]})["hits"]]

    def count(self, most):
        a = self.http.ask("POST", "/indexes/docs/search", {"filter": f"price <= {most}", "limit": 0, "facets": ["in_stock"]})
        return a["facetDistribution"]["in_stock"].get("true", 0)

    def product(self, k):
        return self.http.ask("GET", f"/indexes/docs/documents/{k}")

    def has(self, table):
        """The same table with what the store has now, once all that was sent is done. After a run that was stopped in the middle nobody else knows."""
        while self.waiting(self.http):
            time.sleep(0.1)
        found, at, same = {}, 0, {}
        while rows := self.http.ask("POST", "/indexes/docs/documents/fetch", {"offset": at, "limit": 20000, "fields": ["id", "price", "stock", "offer"]})["results"]:
            for d in rows:
                found[str(d["id"])] = (d["price"], d["stock"], {"offer": d["offer"]} if d.get("offer") else same)
            at += len(rows)
        return {k: found.get(k) for k in table}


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
        self.began, self.first, self.mine, self.held = now(), self.ticks(), os.times(), self.throttled()
        self.look(True, pages=True)
        self.base = sum(self.user.values()), sum(self.system.values())
        self.thread = threading.Thread(target=self.follow, daemon=True)
        self.thread.start()

    def ticks(self):
        """Of our cores together: programs, the kernel with interrupts, and what the machine's host took."""
        x = [list(map(int, line.split()[1:9])) for line in open("/proc/stat") if line.startswith("cpu") and line[3].isdigit() and int(line[3:].split()[0]) in CORES]
        return [sum(c[0] + c[1] for c in x), sum(c[2] + c[5] + c[6] for c in x), sum(c[7] for c in x)]

    def throttled(self):
        """Seconds that the group this runs in, or one above it, was made to wait because it had used up its share of the processors."""
        most = 0
        for line in open("/proc/self/cgroup"):
            _, kinds, path = line.rstrip("\n").split(":", 2)
            if kinds and "cpu" not in kinds.split(","):
                continue
            top = f"/sys/fs/cgroup/{kinds}" if kinds else "/sys/fs/cgroup"
            while True:
                try:
                    x = dict(l.split() for l in open(f"{top}{path.rstrip('/')}/cpu.stat"))
                    most = max(most, int(x.get("throttled_usec", 0)) / 1e6, int(x.get("throttled_time", 0)) / 1e9)
                except (OSError, ValueError):
                    pass
                if path in ("", "/"):
                    break
                path = os.path.dirname(path)
        return most

    def look(self, files=False, *, pages=False):
        began, pss, disk = now(), 0, sum(machine.sizes(self.engine.files()).values()) if files else 0
        for pid in self.engine.group.processes():
            try:
                x = open(f"/proc/{pid}/stat").read().rpartition(")")[2].split()
                self.user[pid], self.system[pid] = int(x[11]), int(x[12])
                high = [line for line in open(f"/proc/{pid}/status") if line.startswith("VmHWM")]
                self.high[pid] = int(high[0].split()[1]) << 10 if high else 0
                # Walking the pages holds the engine's mapping lock. Do it only before and after the timed work.
                if pages:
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
        # Each second, but going through many files may take long. It shouldn't take more than a hundredth of the time.
        while not self.over.wait(max(1, 100 * self.look(self.looks % 10 == 0))):
            pass

    def result(self):
        self.over.set()
        self.thread.join()
        self.look(True, pages=True)
        t, mine = os.times(), self.mine
        all = (now() - self.began) * os.sysconf("SC_CLK_TCK") * len(CORES)
        programs, kernel, stolen = (b - a for a, b in zip(self.first, self.ticks()))
        hz = os.sysconf("SC_CLK_TCK")
        ours = sum(self.user.values()) - self.base[0] + (t.user + t.children_user - mine.user - mine.children_user) * hz
        own = sum(self.system.values()) - self.base[1] + (t.system + t.children_system - mine.system - mine.children_system) * hz
        return {"PSS": self.pss, "VmHWM": sum(self.high.values()), "disk": self.disk, "looks": self.looks, "slowest look": round(self.slowest, 3),
                "load": {"mean": round(sum(self.loads) / len(self.loads), 1), "most": max(self.loads)}, "cores": len(CORES), "of the processor": len(FIRST),
                "others": round((programs - ours) / all, 4), "kernel besides ours": round((kernel - own) / all, 4), "stolen": round(stolen / all, 4),
                "throttled": round((self.throttled() - self.held) / (now() - self.began) / len(CORES), 4)}


def make(name, folder):
    return ENGINES[name]("shop", os.path.abspath(folder))


def start(engine):
    server, clients = cores()
    os.sched_setaffinity(0, server)
    engine.start()
    os.sched_setaffinity(0, clients)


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
    begin, out, cpu, b = now() + 0.3, mp.Queue(), engine.group.cpu(), machine.written(engine.group)
    jobs = [mp.Process(target=idle_tasks, args=(engine, i, a.seconds, begin, out)) for i in range(a.senders)]
    [j.start() for j in jobs]
    n = sum(out.get() for _ in jobs)
    [j.join() for j in jobs]
    while engine.waiting(engine.http):
        time.sleep(0.002)
    took, cpu = now() - begin, engine.group.cpu() - cpu
    return {"tasks": n, "a second": round(n / took), "cpu us each": round(cpu / n * 1e6), "bytes each": round((machine.written(engine.group) - b) / n)}


def shares(times):
    t = sorted(times)
    at = lambda p: round(t[min(len(t) - 1, int(len(t) * p))] * 1000, 2)
    return {"p50": at(.5), "p95": at(.95), "p99": at(.99), "slowest": at(1), "of": len(t)} if t else {"of": 0}


class Products:
    """What the file of products has, by the place in it, which is also a product's place in the table."""

    def __init__(self, path):
        self.file, self.at = open(path, "rb"), array.array("Q", [0])
        for line in self.file:
            self.at.append(self.at[-1] + len(line))

    def __getitem__(self, j):
        return json.loads(os.pread(self.file.fileno(), self.at[j + 1] - self.at[j], self.at[j]))

    def words(self, r, field):
        """What some product has there."""
        return self[r.randrange(len(self.at) - 1)][field].split() or ["new"]


def change(kind, r, products, j, state, word=None):
    """What a product is next, and what's sent for that: the fields that change, all of it, or nothing if it's deleted. With a word it's one that's
    looked for, and what it gets differs from what it had."""
    price, stock, more = state
    if kind == "delete":
        return None, None
    if kind == "mix" and not word and r.random() >= 0.7:
        # Seven changes in ten are a new price, the others a new stock.
        stock = 0 if stock and r.random() < 0.15 else r.randint(1, 400)
        return (price, stock, more), {"stock": stock, "in_stock": stock > 0}
    if KINDS[kind] == "price":
        price = round(price + 0.03 if word else max(0.49, price * r.uniform(0.8, 1.25)), 2)
        d = {"price": price}
        if kind == "whole":
            d = {**products[j], **more, **d, "stock": stock, "in_stock": stock > 0}
        return (price, stock, more), d
    if kind == "label":
        d = {"color": word or " ".join(products.words(r, "color"))}
    elif kind == "text":
        text = (more.get("points") or products[j]["points"]).split() or [""]
        text[r.randrange(len(text))] = word or r.choice(products.words(r, "title"))
        d = {"points": " ".join(text)}
    else:
        d = {"offer": None if more.get("offer") else " ".join([word or r.choice(products.words(r, "title")), r.choice(products.words(r, "title"))])}
    return (price, stock, {**more, **d}), d


def sender(engine, me, senders, a, table, products, kind, rate, seconds, begin, sent, most, stop, out):
    """Changes its share of the products. With a rate it sends at fixed times, late or not; without one as fast as `most` allows."""
    r, http = random.Random(f"{a.seed} {me} {begin}"), Http(engine.port, engine.headers)
    mine, last, i, late = [(j, k) for j, (k, state) in enumerate(table.items()) if j % senders == me and j % 97 and state], {}, 0, []
    r.shuffle(mine)
    if kind == "field":
        # The same ones again and again, so that soon as many lose it as get it.
        mine = mine[:max(2 * a.batch, len(mine) // 100)]
    every = a.batch * senders / rate if rate else 0
    wait_until(begin + every * me / senders)
    while True:
        t = begin + every * (i + me / senders) if rate else now()
        if t - begin >= seconds or (not rate and now() - begin >= seconds) or stop.is_set():
            break
        rows = {}
        if kind == "delete":
            some, mine = mine[:a.batch], mine[a.batch:]
            if len(some) < a.batch:
                raise SystemExit("there are no more products to delete")
        else:
            some = r.sample(mine, a.batch)
        for j, k in some:
            last[k], rows[k] = change(kind, r, products, j, last.get(k) or table[k])
        body = engine.body(kind, rows.items())
        wait_until(t)
        # Asking costs the server something too, so not before each of many small requests.
        if not rate and most and i % max(1, most // senders // 2) == 0:
            while engine.waiting(http) > most:
                time.sleep(0.002)
        engine.send(http, kind, body)
        late.append(now() - t)
        with sent.get_lock():
            sent.value += a.batch
        i += 1
    out.put((last, late))


def many_senders(engine, me, senders, a, *rest, out):
    """Several senders in one process, each with a connection of its own, so that they share the table."""
    done = queue.SimpleQueue()
    jobs = [threading.Thread(target=sender, args=(engine, me + i * senders, senders * a.connections, a, *rest, done)) for i in range(a.connections)]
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


def prober(engine, a, table, products, kind, begin, seconds, stop, out):
    """Changes single products at fixed times, however long the ones before take, and asks for all that weren't seen yet until a search has
    what they are now. One after another would look least often while the server is slow. After GIVE_UP seconds it gives up on one.
    A new word also has to find its product, and one that was taken away nothing."""
    http, r, took, last, waits, answered = Http(engine.port, engine.headers), random.Random(f"{a.seed} {begin}"), [], {}, {}, {}
    mine = [(j, k) for j, (k, state) in enumerate(table.items()) if j % 97 == 0 and state]
    r.shuffle(mine)
    turns, own = iter([begin + 0.5 + (i + r.random()) / a.looks for i in range(int((seconds - 1.5) * a.looks))]), threading.local()
    words, with_offer, again, unseen, field = {}, collections.deque(), collections.deque(), 0, KINDS[kind]

    def change_one(t, body):
        if not hasattr(own, "http"):
            own.http = Http(engine.port, engine.headers)
        engine.send_urgent(own.http, kind, body)
        answered[t] = now() - t

    def seen_of(some):
        """Those of them that searches see as they are now."""
        have = engine.values(http, [k for _, k in some], field or "id")
        for j, k in some:
            if last[k] is None:
                right = k not in have
            elif field == "price":
                right = have.get(k) == last[k][0]
            else:
                right = k in have and have[k] == last[k][2][field] and engine.having(http, words[k]) == ([k] if have[k] else [])
            if right:
                yield j, k

    with concurrent.futures.ThreadPoolExecutor(64) as pool:
        coming, sent = next(turns, None), []
        while coming or waits:
            if stop.is_set():
                coming = None
            while coming and now() >= coming:
                # Every other one loses the offer that an earlier one got.
                if len(sent) % 2 and with_offer:
                    j, k = with_offer.popleft()
                elif mine or again:
                    # Once all had their turn they come again, each with a new word. What was deleted can't.
                    j, k = mine.pop() if mine else again.popleft()
                    words.pop(k, None)
                else:
                    coming = next(turns, None)
                    continue
                words.setdefault(k, "zxq" + "".join(r.choice("bdfgklmnprst") + r.choice("aeiou") for _ in range(6)))
                last[k], d = change(kind, r, products, j, last.get(k) or table[k], words[k])
                waits[j, k] = coming
                sent.append(pool.submit(change_one, coming, engine.body(kind, [(k, d)])))
                coming = next(turns, None)
            # Meilisearch and sic give at most 1,000 at a time by themselves.
            some = list(waits)
            for part in (some[i:i + 1000] for i in range(0, len(some), 1000)):
                for one in seen_of(part):
                    took.append((waits.pop(one), now()))
                    if kind == "field" and last[one[1]][2]["offer"]:
                        with_offer.append(one)
                    elif kind != "delete":
                        again.append(one)
            for one in [one for one, t in waits.items() if now() - t > GIVE_UP]:
                took.append((waits.pop(one), now()))
                unseen += 1
            time.sleep(0.0005)
        for x in sent:
            x.result()
    out.put((last, [(t - begin, seen - t, answered[t]) for t, seen in took], unseen))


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

# After so many seconds a changed product is no longer looked for. It counts as seen then, and how many there were is told.
GIVE_UP = 60


def piles_up(behind, rate):
    """Whether changes pile up. If they do from the start, half as many more wait after three thirds of the time as after two. Where they don't, but
    are done many together, it's about as many. So it's drawn halfway between, and what's within LATE seconds isn't looked at."""
    third = len(behind) // 3
    return third > 0 and max(behind) > rate * LATE and max(behind[2 * third:]) > 1.25 * max(behind[third:2 * third])


def falls_behind(minutes, rate):
    """Whether the changes that waited, by minute, say that an engine can't keep up."""
    last = minutes[-GROWS - 1:]
    return len(last) == GROWS + 1 and all(x < y for x, y in zip(last, last[1:])) and last[-1] > rate * LATE


def timed(what, args, more, out, counted):
    """One client, which says in the end how many seconds of processor time it took. Then it stays until its memory has been counted."""
    began = time.process_time()
    what(*args, **more)
    out.put(time.process_time() - began)
    counted.wait()


def held_by(processes):
    """Bytes of memory these have together, each page counted once."""
    total = 0
    for p in processes:
        try:
            total += sum(int(line.split()[1]) << 10 for line in open(f"/proc/{p.pid}/smaps_rollup") if line.startswith("Pss:"))
        except OSError:
            pass
    return total


def phase(engine, a, table, products, questions, seconds, kind="mix", rate=None, updates=True, searches=False, probe=False, most=None):
    begin, sent, out = now() + 0.3, mp.Value("q", 0), {k: mp.Queue() for k in "usp"}
    jobs, spent, counted = [], mp.Queue(), mp.Event()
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
        jobs.append((kind, mp.Process(target=timed, args=(what, args, more, spent, counted))))
    for i in range(a.senders if updates else 0):
        client("u", many_senders, engine, i, a.senders, a, table, products, kind, rate, seconds, begin, sent, most, stop, out=out["u"])
    for i in range(a.clients if searches else 0):
        client("s", searcher, engine, i, a, questions, begin, seconds, stop, out["s"])
    if probe:
        client("p", prober, engine, a, table, products, kind, begin, seconds, stop, out["p"])
    cpu, b, http = engine.group.cpu(), machine.written(engine.group), Http(engine.port, engine.headers)
    for _, j in jobs:
        j.start()
    behind, result, minutes, reads, clock = [], {}, [], [], time.time() - now() + begin
    wait_until(begin)
    while updates and now() < begin + seconds:
        time.sleep(1)
        if failed := [j.exitcode for _, j in jobs if j.exitcode]:
            raise SystemExit(f"a client failed, see the log: {failed}")
        if a.times:
            reads.append((round(now() - begin, 2), machine.loaded(engine.group)))
        # Changes that were due but aren't done.
        due = min(now() - begin, seconds) * rate if rate else sent.value
        behind.append(round(due - sent.value + still() * a.batch))
        if (now() - begin) // MINUTE > len(minutes):
            engine.group.look()
            of = behind[-round(MINUTE):]
            waited.append(sum(of) / len(of))
            minutes.append({"behind": max(of), "behind on average": round(waited[-1]), "cpu": round(engine.group.cpu() - cpu), "written": machine.written(engine.group) - b,
                            "disk": sum(machine.sizes(engine.files()).values())})
            if ruled and falls_behind(waited, rate):
                ended = now()
                stop.set()
                break
    if ruled and not ended:
        giving_up = threading.Timer(max(0, begin + seconds + GROWS * MINUTE - now()), stop.set)
        giving_up.start()
    while ended and still() and now() < ended + FINISH * MINUTE:
        time.sleep(0.002)
    got = {k: [] for k in "usp"}

    def told(by):
        """What a client says in the end. One that failed says nothing, and would be waited for without end."""
        while True:
            try:
                return by.get(timeout=1)
            except queue.Empty:
                if failed := [j.exitcode for _, j in jobs if j.exitcode]:
                    raise SystemExit(f"a client failed, see the log: {failed}")
    for k, _ in jobs:
        got[k].append(told(out[k]))
    took = [told(spent) for _ in jobs]
    over = now()
    result["clients"] = {"cores": len(cores()[1]), "busy": round(sum(took) / (over - begin) / len(cores()[1]), 3), "busiest": round(max(took) / (over - begin), 3)}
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
        if rate:
            result["piles up"] = piles_up(behind, rate)
        result.setdefault("done a second", round(sent.value / (now() - begin)))
        result["answered"] = shares([x for _, late in got["u"] for x in late])
        for last, _ in got["u"]:
            table.update(last)
    result["cpu until done"], result["written until done"] = round(engine.group.cpu() - cpu, 2), machine.written(engine.group) - b
    if updates and not searches:
        quiet(engine)
        result["cpu"], result["written"] = round(engine.group.cpu() - cpu, 2), machine.written(engine.group) - b
    # Only now that nothing is timed any more, as it would hold up a client too.
    result["clients"]["memory"] = held_by([mp.current_process(), *(j for _, j in jobs)])
    counted.set()
    for _, j in jobs:
        j.join()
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
        last, took, result["never seen"] = got["p"][0]
        table.update(last)
        result["visible"] = shares([x for _, x, _ in took])
        result["visible change answered"] = shares([x for *_, x in took])
        for i, m in enumerate(minutes):
            m["visible"] = shares([x for at_, x, _ in took if at_ // MINUTE == i])
    if minutes:
        result["minute by minute"] = minutes
    if a.times:
        # When each was due, in seconds since the part began, and the milliseconds it took.
        short = lambda some: sorted((round(at_, 2), round(x * 1000, 2)) for at_, x in some)
        result["times"] = {"began": round(clock, 2), "read": reads, "searches": short(x for t in all.values() for x in t) if searches else [],
                           "visible": short((at_, x) for at_, x, _ in took) if probe else []}
    print(f"{now() - begin:.0f} s: {rate or 'most'} changes a second, {result.get('changes', 0)} made", file=sys.stderr, flush=True)
    return result


def check(engine, table, r):
    """Compares what the engine has with what was loaded and sent."""
    engine.refresh()
    if (w := engine.waiting(engine.http)) != 0:
        raise SystemExit(f"{w} still wait")
    wrong = 0
    there, gone = [k for k, state in table.items() if state], [k for k, state in table.items() if not state]
    for k in r.sample(there, 300):
        d, (price, stock, more) = engine.product(k), table[k]
        wrong += any(d.get(f) != x for f, x in {"price": price, "stock": stock, "in_stock": stock > 0, **more}.items())
    wrong += len(engine.values(engine.http, r.sample(gone, min(300, len(gone))), "price")) if gone else 0
    for most in (5, 20, 50.49, 9999):
        want = sum(1 for state in table.values() if state and state[1] > 0 and state[0] <= most)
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
    table, same = {}, {}
    for line in open(f"{a.folder}/numbers-{a.products}.tsv"):
        k, price, stock = line.rstrip("\n").split("\t")
        table[k] = (float(price), int(stock), same)
    products = Products(f"{a.folder}/products-{a.products}.ndjson")
    questions = json.load(open(f"{a.folder}/questions-{a.products}.json"))
    engine, r = make(a.engine, a.store), random.Random(a.seed)
    result = {"engine": a.engine, "products": a.products, "batch": a.batch, "searches a second": a.searches}
    try:
        start(engine)
        if a.unfinished:
            table = engine.has(table)
        elif a.changed and os.path.exists(a.changed):
            table = {k: v and tuple(v) for k, v in json.load(open(a.changed)).items()}
        # Changes from an earlier run leave other prices and more segments, and then its times would be those of another race.
        if wrong := check(engine, table, random.Random(a.seed)):
            raise SystemExit(f"The store doesn't have what it was loaded with ({wrong} differences found): load it anew, or name the file of the run before with --changed")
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
        result["version"], result["searched"] = engine.version, engine.searched()
        if isinstance(engine, Lucene):
            if a.refresh == "asked":
                engine.asked, engine.refreshes = True, "1s"
                engine.open_up()
            result["refresh"] = a.refresh
        go = lambda **how: phase(engine, a, table, products, questions, **how)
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
            if a.warm:
                # Kept, but never counted: a server that has just started is slow with whatever comes first.
                result["warm"] = go(seconds=a.warm, kind="price", rate=a.rates[0], searches=True, probe=True)
            for kind in a.kinds:
                for rate in a.rates:
                    quiet(engine, 60)
                    x = go(seconds=a.seconds, kind=kind, rate=rate, searches=True, probe=True)
                    result.setdefault("both", []).append({"kind": kind, "a second": rate, "held": x["most behind"] <= rate * LATE, **x})
                    if "fell behind after" in x or x["piles up"]:
                        break
                # The next kind goes on once all is done. If it isn't after that long, there's nothing more to learn.
                if "fell behind after" in x and engine.waiting(engine.http):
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
        # Also what there is if it was ended early, which then has no `wrong`. Clients that still wait to be counted would wait for ever.
        for child in mp.active_children():
            child.kill()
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
    x.add_argument("--kinds", nargs="*", choices=KINDS, default=["mix"], help="what changes while people search, one kind after the other: seven prices in ten and else the stock, only prices, "
                   "colors, a word in the bullet points, an offer that comes and goes, all of a product, or it's deleted, which has to come last")
    x.add_argument("--rates", type=float, nargs="*", default=[1000], help="changes a second while people search, from the lowest up: it stops at the first at which they pile up")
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
    x.add_argument("--warm", type=float, default=0, help="seconds of price changes with searches beside them before the first kind, at the first rate, which don't count")
    x.add_argument("--times", action="store_true", help="keep when each search and each change that was looked for was due and how long it took, and the bytes read from the disk by second")
    x.add_argument("--changed", help="a file that keeps what the store has now, for a further run on it")
    x.add_argument("--unfinished", action="store_true", help="sic and Meilisearch: a run on this store was stopped in the middle, so ask the engine what it has")
    a = p.parse_args()
    a.go(a)


if __name__ == "__main__":
    main()
