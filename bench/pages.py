#!/usr/bin/env python3
"""Paper pages over persistent HTTP on Linux. See pages.md for the protocol.

    pages.py prepare WORK COUNT SAMPLE FILE... [--vectors ROWS.f16]
    pages.py load WORK ENGINE [--tuned]
    pages.py tune WORK ENGINE [--hnsw]
    pages.py run WORK ENGINE ROUND [--tuned] [--cold] [--profile]
    pages.py report WORK [WORK...]

Use an empty WORK for each collection. ENGINE is sic, meilisearch or elasticsearch.
SIC and MEILISEARCH name executables, ENGINES the folder from engines/setup.sh.
MEMORY (bytes) includes the file cache. crawl.c is the client. Requires cgroup v2, a C compiler, numpy and orjson.
"""
import argparse, concurrent.futures, datetime, hashlib, http.client, io, math, os, random, signal, statistics, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path
import numpy as np
import orjson
from bench import to_merge
from fetch import FIELDS, same
from load import wire
from nearest import WANTED, WIDTH
sys.path.insert(0, str(Path(__file__).resolve().parent / "engines"))
import engines, machine, race

KINDS = ("paper", "references", "similar", "page")
NAMES = ("sic", "meilisearch", "elasticsearch")
WHOLE = ("sic", "elasticsearch", "elasticsearch-compressed")  # for whole records, whose stores differ most in size
CLIENTS = (1, 16, 64, 256)
GOAL = .95  # of the twenty nearest, for the settings that `tune` looks for
TUNING = 400  # questions that only `tune` asks
INDEX = "/indexes/docs"
now = machine.now


def save(file, value):
    part = file.with_suffix(".part")
    part.write_bytes(orjson.dumps(value, option=orjson.OPT_INDENT_2) + b"\n")
    part.replace(file)


def records(files):
    for file in files:
        with race.opened(file) as source:
            yield from source.stdout
            if source.wait():
                raise ValueError(f"reading {file} failed")


def card(doc, fields):
    data = orjson.dumps({k: doc[k] for k in fields if k in doc}, option=orjson.OPT_SORT_KEYS)
    return hashlib.blake2b(data, digest_size=16).digest()


def units(rows):
    values = rows.astype("f8")
    return values / np.linalg.norm(values, axis=-1, keepdims=True)


def truth(rows, ids):
    """The twentieth cosine, leaving the question itself out. Bound memory even with a million rows."""
    result = []
    for start in range(0, len(ids), 256):
        some = ids[start:start + 256]
        queries = units(rows[some])
        best = np.full((len(some), WANTED), -np.inf)
        for at in range(0, len(rows), 16384):
            scores = queries @ units(rows[at:at + 16384]).T
            where = np.flatnonzero((some >= at) & (some < at + scores.shape[1]))
            scores[where, some[where] - at] = -np.inf
            block = np.concatenate((best, scores), axis=1)
            best = np.partition(block, -WANTED, axis=1)[:, -WANTED:].copy()
        result.extend(best.min(axis=1).tolist())
    if not np.isfinite(result).all():
        raise ValueError("missing or zero vectors")
    return result


def prepare(a):
    """One pass over the input. Keep whole records for a sample and fingerprints of list fields for everyone."""
    a.work.mkdir(parents=True, exist_ok=True)
    if (a.work / "runs").exists():
        raise ValueError("choose a new folder, this one already has measurements")
    rng = random.Random(728)
    selected = rng.sample(range(a.count), a.sample)
    positions = set(selected)
    ids = np.empty(a.count, dtype="S24")
    cards = np.empty(a.count, dtype="V16")
    fields = ["id", "title", "year"] if a.short else FIELDS
    with open(a.work / "sample", "wb") as out:
        for i, line in enumerate(records(a.files)):
            doc = orjson.loads(line)
            key = doc["id"]
            if len(key) > ids.itemsize or not key.isalnum() or not key.isascii():
                raise ValueError(key)
            ids[i], cards[i] = key, card(doc, fields)
            if i in positions:
                out.write(line.rstrip(b"\n") + b"\n")
    if i + 1 != a.count:
        raise ValueError(f"expected {a.count} papers, read {i + 1}")
    order = np.argsort(ids)
    keys = ids[order]
    if np.any(keys[1:] == keys[:-1]):
        raise ValueError("duplicate paper IDs")
    np.save(a.work / "keys", keys)
    np.save(a.work / "cards", cards[order])
    questions = [[ids[i].decode()] for i in selected]
    info = dict(count=a.count, fields=fields, sample=a.sample, exact=a.exact if a.vectors else 0, vectors=bool(a.vectors))
    print(info, flush=True)
    if a.vectors:
        # The compact input uses its row numbers as keys, even if uploaded out of order.
        if a.short and not np.array_equal(np.sort(ids.astype("i8")), np.arange(a.count)):
            raise ValueError("vector keys are not the row numbers")
        row = ([int(q[0]) for q in questions] if a.short else selected)[:a.exact]
        vectors = np.memmap(a.vectors, "<f2", "r", shape=(a.count, WIDTH))
        np.save(a.work / "rows", np.array([int(k) for k in keys]) if a.short else order)
        limits = truth(vectors, np.array(row))
        for q, limit in zip(questions, limits):
            q.append(limit)
    save(a.work / "questions.json", questions)
    save(a.work / "input.json", dict(files=[os.path.abspath(f) for f in a.files],
                                     vectors=os.path.abspath(a.vectors) if a.vectors else None))
    save(a.work / "plan.json", info)


class Papers:
    def __init__(self, work):
        self.plan = orjson.loads((work / "plan.json").read_bytes())
        self.source = orjson.loads((work / "input.json").read_bytes())
        self.questions = orjson.loads((work / "questions.json").read_bytes())
        self.keys, self.cards = (np.load(work / f"{name}.npy", mmap_mode="r") for name in ("keys", "cards"))
        # Most references of a paper aren't in a part of OpenAlex, so its list is as many other papers from all over the store.
        for q in self.questions:
            some = random.Random(q[0]).sample(range(len(self.keys)), WANTED + 1)
            q.insert(1, [key for at in some if (key := self.keys[at].decode()) != q[0]][:WANTED])
        if self.source["vectors"]:
            self.rows = np.load(work / "rows.npy", mmap_mode="r")
            self.vectors = np.memmap(self.source["vectors"], "<f2", "r", shape=(len(self.keys), WIDTH))
        self.docs = {orjson.loads(line)["id"]: line for line in open(work / "sample", "rb")}

    def places(self, keys):
        wanted = np.array(keys, dtype=self.keys.dtype)
        at = np.searchsorted(self.keys, wanted)
        if not np.array_equal(self.keys[at], wanted):
            raise ValueError(f"unknown keys {keys}")
        return at

    def vector(self, key):
        return self.vectors[self.rows[self.places([key])[0]]]

    def check(self, kind, q, data, es, limit, cutoff):
        key, refs, *threshold = q
        if kind == "paper":
            if not same(self.docs[key], data):
                raise ValueError(f"whole record differs for {key}")
            return 0
        answer = orjson.loads(data)
        if kind == "references":
            if es:
                items = answer["docs"]
                if [h["_id"] for h in items] != refs or not all(h.get("found") for h in items):
                    raise ValueError("incomplete multi-get")
                docs = [h["_source"] for h in items]
            else:
                docs = answer["results"]
                if answer["total"] != len(refs):
                    raise ValueError("wrong fetch total")
            if sorted(d["id"] for d in docs) != sorted(refs):
                raise ValueError(f"wrong references for {key}")
        else:
            if es:
                if answer["timed_out"] or answer["_shards"]["failed"]:
                    raise ValueError("partial search")
                docs = [h["_source"] for h in answer["hits"]["hits"]]
            else:
                if answer["processingTimeMs"] >= cutoff:
                    raise ValueError("possible search cutoff")
                docs = answer["hits"]
            if len(docs) != limit or len({d["id"] for d in docs}) != limit:
                raise ValueError(f"{len(docs)} hits instead of {limit} distinct papers")
        if any(set(d).difference(self.plan["fields"]) for d in docs):
            raise ValueError("unexpected fields in list")
        places = self.places([d["id"] for d in docs])
        if any(card(doc, self.plan["fields"]) != self.cards[i].tobytes() for i, doc in zip(places, docs)):
            raise ValueError(f"list fields differ for {key}")
        if kind == "references":
            return 0
        others = [self.rows[i] for i, doc in zip(places, docs) if doc["id"] != key][:WANTED]
        scores = units(self.vectors[others]) @ units(self.vector(key))
        return int((scores >= threshold[0] - 1e-6).sum())


def requests(papers, kind, q, es, more, limit):
    """A page waits for its paper, then asks for both lists. The vector is already known to the client."""
    key, refs = q[:2]
    fields = papers.plan["fields"]
    out = []
    if kind in ("paper", "page"):
        path = f"/docs/_source/{key}?realtime=false" if es else f"{INDEX}/documents/{key}"
        out.append(("paper", path, None))
    if kind in ("references", "page"):
        path = "/docs/_mget?realtime=false&_source_includes=" + ",".join(fields) if es else INDEX + "/documents/fetch"
        body = {"ids": refs}
        if not es:
            body.update(fields=fields, limit=len(refs))
        out.append(("references", path, orjson.dumps(body)))
    if kind in ("similar", "page"):
        vector = papers.vector(key).astype("f4").tolist()
        if es:
            path = "/docs/_search?request_cache=false"
            knn = {"field": "v", "query_vector": vector, "k": limit, **more}
            body = {"size": limit, "_source": fields, "track_total_hits": False, "knn": knn}
        else:
            path = INDEX + "/search"
            body = {"vector": vector, "hybrid": {"embedder": "v", "semanticRatio": 1},
                    "limit": limit, "attributesToRetrieve": fields}
        out.append(("similar", path, orjson.dumps(body)))
    return [(name, wire("POST", path, data.decode()) if data else wire("GET", path)) for name, path, data in out]


class Reply:
    """Let the HTTP library remove chunk framing after the clock has stopped."""

    def __init__(self, raw):
        self.raw = raw

    def makefile(self, mode):
        return io.BytesIO(self.raw)

    def body(self):
        response = http.client.HTTPResponse(self)
        response.begin()
        return response.read()


class Crawl:
    """The compiled client for one kind of page and one number of clients. All replies are checked after the clock has stopped."""

    def __init__(self, a, side, papers, kind, clients, queries):
        self.a, self.side, self.papers, self.kind, self.queries = a, side, papers, kind, queries
        self.folder = tempfile.TemporaryDirectory(dir="/dev/shm")  # in memory, so that nothing of ours is on the disk while it's timed
        self.names = []
        with open(self.folder.name + "/questions", "wb") as f:
            f.write(struct.pack("<I", len(queries)))
            for q in queries:
                parts = requests(papers, kind, q, a.es, a.more, a.limit)
                self.names.append([name for name, _ in parts])
                f.write(struct.pack("<I", len(parts)) + b"".join(struct.pack("<I", len(packet)) + packet for _, packet in parts))
        self.command = [program(), str(side.port), str(clients), ",".join(map(str, a.client)), *(f"{self.folder.name}/{x}" for x in ("questions", "pages", "replies"))]

    def __enter__(self):
        self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.line("ready")
        return self

    def __exit__(self, *_):
        self.process.stdin.close()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.folder.cleanup()

    def line(self, word):
        got = self.process.stdout.readline().split()
        if not got or got[0] != word:
            raise RuntimeError(f"the client stopped: {got}")
        return [float(x) for x in got[1:]]

    def order(self, text, ramp=0, seconds=0):
        """One timed stretch. The server's processor time is read at its start and its end."""
        group = self.side.group
        cpu, faults = group.cpu(), group.faults()
        self.process.stdin.write(text + "\n")
        self.process.stdin.flush()
        began, = self.line("began")
        if seconds:
            time.sleep(max(0, began + ramp - now()))
            cpu, faults, first = group.cpu(), group.faults(), now()
            time.sleep(max(0, began + ramp + seconds - now()))
            cpu, faults, last = group.cpu() - cpu, group.faults() - faults, now()
            cpu *= seconds / (last - first)
        start, end, count, busy = self.line("done")
        if not seconds:
            cpu, faults = group.cpu() - cpu, group.faults() - faults
        return dict(seconds=end - start, completed=int(count), busy=busy, cpu=cpu, faults=faults, memory=int(group.text("memory.current")))

    def times(self):
        """Which page, and the milliseconds it took."""
        rows = np.fromfile(self.folder.name + "/pages", dtype=[("page", "<u4"), ("took", "<f8")])
        return rows["page"], 1000 * rows["took"]

    def check(self):
        """Reads the first replies to every page that was asked for. Returns the pages, reply bytes per page and neighbours found."""
        data = memoryview(open(self.folder.name + "/replies", "rb").read())
        at, sizes, seen, found = 0, {}, {}, 0
        while at < len(data):
            page, part, size = struct.unpack_from("<III", data, at)
            body = Reply(bytes(data[at + 12:at + 12 + size])).body()
            at += 12 + size
            found += self.papers.check(self.names[page][part], self.queries[page], body, self.a.es, self.a.limit, cutoff(self.a))
            sizes[page] = sizes.get(page, 0) + len(body)
            seen.setdefault(page, set()).add(part)
        if any(len(parts) != len(self.names[page]) for page, parts in seen.items()):
            raise ValueError("missing reply")
        return seen.keys(), statistics.mean(sizes.values()), found


def program():
    """crawl.c, compiled anew when it changed."""
    source = Path(__file__).with_name("crawl.c")
    built = Path(tempfile.gettempdir()) / f"crawl-{hashlib.sha256(source.read_bytes()).hexdigest()[:16]}"
    if not built.exists():
        part = built.with_suffix(f".{os.getpid()}")
        subprocess.run(["cc", "-O2", "-Wall", "-pthread", "-o", part, source], check=True)
        part.replace(built)
    return str(built)


def server(a):
    folder = a.work / (a.engine + ("-hnsw" if a.hnsw else "-compressed" if a.compressed else ""))
    if a.action == "load":
        folder.mkdir()
    elif not (folder / "data").is_dir():
        raise ValueError(f"load {folder.name} first")
    if folder.is_symlink() or any(p.is_symlink() or (p.is_file() and p.stat().st_nlink > 1) for p in folder.rglob("*")):
        raise ValueError("use a private copy of the store")
    if a.es:
        config = folder / "config/elasticsearch.yml"
        if config.exists() and f"path.data: {folder}/data\n" not in config.read_text():
            raise ValueError("copy just the data, never another server's configuration")
        side = engines.Elasticsearch("openalex", str(folder))
    else:
        side = (engines.Sic if a.engine == "sic" else engines.Meilisearch)("openalex", str(folder))
        side.command += ["--log-level", "WARN"]
        side.program = side.command[0] = os.path.abspath(os.environ.get(a.engine.upper(), side.program))
    side.command = ["taskset", "-c", ",".join(map(str, a.server)), *side.command]
    return side


class Watch:
    """The most a store holds on the disk while it's loaded, looked at twice a second."""

    def __init__(self, folder):
        self.folder, self.most, self.over = folder, 0, threading.Event()
        self.thread = threading.Thread(target=self.follow, daemon=True)
        self.thread.start()

    def size(self):
        total = 0
        for path, _, names in os.walk(self.folder):
            for name in names:
                try:
                    total += os.stat(os.path.join(path, name)).st_blocks * 512
                except FileNotFoundError:
                    pass  # merged meanwhile
        return total

    def follow(self):
        while not self.over.wait(.5):
            self.most = max(self.most, self.size())

    def end(self):
        self.over.set()
        self.thread.join()
        return max(self.most, self.size())


def merged(side):
    """Waits until Elasticsearch has no merge left, and returns when that was."""
    quiet = None
    while True:
        node, = side.http.ask("GET", "/_nodes/stats/indices/merge")["nodes"].values()
        if node["indices"]["merges"]["current"]:
            quiet = None
        elif quiet is None:
            quiet = now()
        elif now() - quiet > 3:
            return quiet
        time.sleep(.2)


def load(a, side, source, info):
    ask, group = side.http.ask, side.group
    watch, started, cpu, starved = Watch(side.data), datetime.datetime.now(datetime.timezone.utc).isoformat(), group.cpu(), 0
    began = now()
    if a.es:
        year = info["fields"][-1]
        properties = {"title": {"type": "text"}, "text" if year == "year" else "abstract": {"type": "text"}, year: {"type": "integer"}}
        if info["vectors"]:
            properties["v"] = {"type": "dense_vector", "dims": WIDTH}
            if a.hnsw:
                properties["v"]["index_options"] = {"type": "hnsw", "m": 32, "ef_construction": 200}
        ask("PUT", "/docs", {"settings": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "-1",
                                          "translog.durability": "async", "merge.scheduler.auto_throttle": False, "codec": "best_compression" if a.compressed else "default"},
                             "mappings": {"dynamic": False, "properties": properties}})
    else:
        side.wait(ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        settings = {"searchableAttributes": ["title", "text" if info["fields"][-1] == "year" else "abstract"]}
        if info["vectors"]:
            settings["embedders"] = {"v": {"source": "userProvided", "dimensions": WIDTH}}
        side.wait(ask("PATCH", INDEX + "/settings", settings))

    def send(batch):
        if a.es:
            http = engines.Http(side.port)
            reply = http.ask("POST", "/docs/_bulk?filter_path=errors,items.*.error", batch, "application/x-ndjson")
            http.connection.close()
            if reply["errors"]:
                raise ValueError(str(reply)[:500])
        else:
            return ask("POST", INDEX + "/documents", batch, "application/x-ndjson")

    if info["vectors"]:
        vectors = np.memmap(source["vectors"], "<f2", "r", shape=(info["count"], WIDTH))
    # Elasticsearch indexes each request with one thread and gets eight at a time. The others take a batch with all of theirs, and the
    # next one is there when they're done.
    pool, waiting, tasks, size = concurrent.futures.ThreadPoolExecutor(8), set(), [], (8 if a.es else 64 if info["vectors"] else 256) << 20

    def later(batch):
        """`starved` is at most how long the server had nothing to do because we weren't quick enough."""
        nonlocal waiting, starved
        if not a.es:
            if tasks and ask("GET", f"/tasks/{tasks[-1]['taskUid']}")["status"] not in ("enqueued", "processing"):
                starved += now() - made
            tasks.append(send(batch))
            if len(tasks) > 1:
                side.wait(tasks.pop(0))
            return
        if waiting and all(one.done() for one in waiting):
            starved += now() - made
        done, waiting = concurrent.futures.wait(waiting, return_when="FIRST_COMPLETED") if len(waiting) >= 8 else ((), waiting)
        for one in done:
            one.result()
        waiting.add(pool.submit(send, batch))

    batch, made = bytearray(), now()
    for i, line in enumerate(records(source["files"])):
        if not info["vectors"]:
            # The record as it is in the file, which begins with its ID.
            if a.es:
                if line[:7] != b'{"id":"':
                    raise ValueError("a record that doesn't begin with its ID")
                batch += b'{"index":{"_id":"' + line[7:line.index(b'"', 7)] + b'"}}\n'
            batch += line
            if len(batch) >= size:
                later(bytes(batch))
                batch.clear()
                made = now()
            continue
        doc = orjson.loads(line)
        if info["vectors"]:
            row = int(doc["id"]) if info["fields"][-1] == "year" else i
            v = np.asarray(vectors[row], dtype="f4")
            doc.update({"v": v} if a.es else {"_vectors": {"v": v}})
        if a.es:
            batch.extend(orjson.dumps({"index": {"_id": doc["id"]}}) + b"\n")
        batch.extend(orjson.dumps(doc, option=orjson.OPT_SERIALIZE_NUMPY | orjson.OPT_APPEND_NEWLINE))
        if len(batch) >= size:
            later(bytes(batch))
            batch.clear()
            made = now()
    if batch:
        later(bytes(batch))
    for one in waiting:
        one.result()
    for task in tasks:
        side.wait(task)
    if a.es:
        side.refresh()
    searchable = now()
    settled = merged(side) if a.es else side.settle() if a.engine == "sic" else searchable
    row = dict(engine=a.engine + ("-hnsw" if a.hnsw else "-compressed" if a.compressed else ""), version=side.version, count=info["count"], began=started,
               utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), searchable=searchable - began, settled=settled - began, starved=starved,
               cpu=group.cpu() - cpu, memory=group.peak, most_disk=watch.end(), disk=watch.size(), budget=machine.MEMORY, server_threads=len(a.server))
    if a.es:
        ask("POST", "/docs/_flush?force=true&wait_if_ongoing=true")  # or its log of writes, up to 10 GB, stays while it merges
        side.settle()  # one segment, which the race asks. The load is over before.
        row["one_segment_disk"] = watch.size()
    print(orjson.dumps(row).decode(), flush=True)
    save(a.work / f"load-{row['engine']}.json", row)


def cutoff(a):
    """After how many milliseconds a search gives up and answers with what it has. A cold one in Meilisearch can pass its usual limit."""
    return 600_000 if a.engine == "meilisearch" else 1500


def ready(a, side, info):
    ask = side.http.ask
    if a.es:
        settings = {"index.refresh_interval": "-1"}
        if info["vectors"]:
            settings["index.dense_vector.hnsw_enable_early_termination"] = not a.hnsw
        ask("PUT", "/docs/_settings", settings)
        side.refresh()
        parts = ask("GET", "/_cat/segments/docs?format=json&h=segment,docs.count,size")
        index = ask("GET", "/docs/_settings?include_defaults=true&flat_settings=true")["docs"]  # a codec that was asked for is among the settings, not the defaults
        print("segments", len(parts), "codec", index["settings"].get("index.codec") or index["defaults"].get("index.codec"), flush=True)
        count = ask("GET", "/docs/_count")["count"]
        if info["vectors"]:
            mapping = ask("GET", "/docs/_mapping/field/v?include_defaults=true")["docs"]["mappings"]["v"]["mapping"]["v"]
            print("vector mapping", mapping, flush=True)
            if a.hnsw and mapping["index_options"]["type"] != "hnsw":
                raise ValueError("expected the unquantized HNSW index")
    else:
        if a.engine == "meilisearch" and info["vectors"]:
            pagination = {"maxTotalHits": a.limit} if a.limit > 1000 else None
            side.wait(ask("PATCH", INDEX + "/settings", {"pagination": pagination, "searchCutoffMs": cutoff(a)}))
        stats = ask("GET", INDEX + "/stats")
        if stats["isIndexing"] or (a.engine == "sic" and to_merge(side.http)):
            raise ValueError("store still changing")
        count = stats["numberOfDocuments"]
        if info["vectors"] and stats["numberOfEmbeddedDocuments"] != count:
            raise ValueError("not all papers have vectors")
    if count != info["count"]:
        raise ValueError(f"found {count} papers, expected {info['count']}")
    print(side.version, count, "papers", flush=True)


def warm(side):
    """Charge the file reads to this server's memory budget. Returns the share of the store that stayed."""
    subprocess.run([sys.executable, "-c", """
import os, sys
for path, _, files in os.walk(sys.argv[1]):
    for name in files:
        with open(os.path.join(path, name), 'rb') as f:
            while f.read(1 << 20):
                pass
""", side.data], preexec_fn=side.group.enter, check=True)
    return cached(side)


def cached(side):
    files = machine.files(side.data)
    size = sum(machine.sizes(files).values())
    return sum(machine.cached_by_kind(side.data).values()) / size


def measure(a, side, papers, kind, clients, queries):
    """Warm, every client asks again and again for a fixed time. Cold, each asks once after an eviction, until all pages are used."""
    def cache():
        stats = side.http.ask("GET", "/docs/_stats/refresh,request_cache,query_cache")["_all"]["primaries"]
        return [stats["refresh"]["total"], stats["request_cache"]["hit_count"], stats["query_cache"]["hit_count"]]

    before = cache() if a.es else None
    left, began = [], datetime.datetime.now(datetime.timezone.utc).isoformat()
    with Crawl(a, side, papers, kind, clients, queries) as crawl:
        if a.cold:
            stretches = []
            for _ in range(len(queries) // clients):
                left.append(side.evict())
                stretches.append(crawl.order(f"once {clients}"))
        else:
            stretches = [crawl.order(f"run {a.ramp} {a.seconds}", a.ramp, a.seconds)]
        pages, times = crawl.times()
        checked, size, found = crawl.check()
        n = len(times)
        if n != sum(s["completed"] for s in stretches) or not n or not set(pages.tolist()) <= checked or (a.cold and n != len(queries)):
            raise ValueError(f"{n} pages, {len(checked)} of them checked")
        asked = sum(len(crawl.names[page]) for page in pages.tolist())
    times.sort()
    total = lambda field: sum(s[field] for s in stretches)
    seconds = total("seconds")
    row = dict(engine=a.engine + ("-compressed" if a.compressed else ""), version=side.version, clients=clients, kind=kind, cold=a.cold, round=a.round,
               tuned=a.tuned, more=a.more, limit=a.limit, hnsw=a.hnsw, count=len(papers.keys), completed=n, distinct=len(checked), requests=asked,
               draw=draw(queries), began=began, utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
               seconds=seconds, rate=n / seconds, median_ms=float(np.median(times)), p95_ms=float(times[math.ceil(n * .95) - 1]),
               cpu_ms=1000 * total("cpu") / n, memory=max(s["memory"] for s in stretches), bytes=size, faults=total("faults"),
               busiest=max(s["busy"] for s in stretches), left=max(left) if a.cold else None, cached=None if a.cold else cached(side),
               server_threads=len(a.server), client_threads=len(a.client), budget=machine.MEMORY, disk=sum(machine.sizes(machine.files(side.data)).values()))
    if a.es:
        row["refreshes"], row["request_hits"], row["query_hits"] = [y - x for x, y in zip(before, cache())]
    if kind in ("similar", "page"):
        row["found"] = found / (WANTED * len(checked))
    print(orjson.dumps(row).decode(), flush=True)
    return row


def draw(queries):
    return hashlib.sha256(orjson.dumps(queries)).hexdigest()


def pool(a, papers, kind):
    """What this kind of page is drawn from: papers with known neighbours only where they're needed, and none that `tune` asked."""
    exact = papers.plan["exact"]
    if kind in ("paper", "references"):
        some = papers.questions[exact:][("paper", "references").index(kind)::2]
    else:
        some = papers.questions[TUNING:exact][("similar", "page").index(kind)::2]
    some = some.copy()
    random.Random(100 + 2 * a.round + a.cold).shuffle(some)
    return some


def run(a, side, papers):
    if not a.cold:
        print("share of the store in memory", warm(side), flush=True)
    for kind in a.kinds or (KINDS if papers.plan["vectors"] else KINDS[:2]):
        some, at, warmed = pool(a, papers, kind), a.pages, False
        for clients in a.clients:
            if a.cold:
                # Every page once, at least two groups of requests.
                count = max(2, math.ceil(a.waves / clients)) * clients
                part, at = some[at:at + count], at + count
                if len(part) < count:
                    raise ValueError(f"too few {kind} questions, increase the sample")
            else:
                part = some[:a.pages]
            out = a.work / ("profiles" if a.profile else "runs")
            out.mkdir(exist_ok=True)
            label = f"{a.engine}{'-compressed' if a.compressed else ''}-{a.tuned}-{a.cold}-{a.round}-{kind}-{clients}"
            file = out / (label + ".json")
            if file.exists():
                old = orjson.loads(file.read_bytes())
                if [old[k] for k in ("draw", "version", "budget", "server_threads", "client_threads", "limit", "more")] != [
                        draw(part), side.version, machine.MEMORY, len(a.server), len(a.client), a.limit, a.more]:
                    raise ValueError(f"settings changed for {label}")
                print("already measured", label, flush=True)
                continue
            if not warmed:
                # Java compiles what runs often, so every engine first answers this kind of page for a while.
                with Crawl(a, side, papers, kind, 16, some[:a.pages]) as crawl:
                    crawl.order(f"run 0 {a.warm}", 0, a.warm)
                warmed = True
            if a.profile:
                data = out / (label + ".perf")
                proc = subprocess.Popen([os.environ.get("PERF", "perf"), "record", "-o", str(data), "-e", "cpu-clock:u",
                                         "-F", "997", "-p", ",".join(map(str, side.group.processes()))])
                time.sleep(.15)
            try:
                row = measure(a, side, papers, kind, clients, part)
            finally:
                if a.profile:
                    proc.send_signal(signal.SIGINT)
                    if proc.wait() not in (0, -signal.SIGINT, 130) or not data.stat().st_size:
                        raise ValueError("profile failed")
            save(file, row)


def ladder(a):
    """What to try, from little work to much: groups of settings, each until one of them finds enough. Elasticsearch looks at more
    candidates and, in its default index, compares more of them by their whole vectors. For Meilisearch a longer list is all there is."""
    counts = [50, 100, 200, 400, 800, 1600, 3200, 10000]
    if a.engine == "meilisearch":
        return [[({}, n) for n in [WANTED + 1, *counts[:-1]]]]
    if not a.es:
        return [[({}, WANTED + 1)]]
    if a.hnsw:
        return [[({"num_candidates": n}, WANTED + 1) for n in counts]]
    return [[({}, WANTED + 1)]] + [[({"num_candidates": n, "rescore_vector": {"oversample": over}}, WANTED + 1) for n in counts if n >= over * (WANTED + 1)]
                                   for over in (3, 6, 12, 25, 50)]


def tune(a, side, papers):
    """Tries the settings on questions of its own. A `--tuned` run takes the fastest that finds GOAL of the neighbours."""
    warm(side)
    some, tried = papers.questions[:TUNING], []
    for group in ladder(a):
        for a.more, a.limit in group:
            if a.engine == "meilisearch":
                ready(a, side, papers.plan)
            with Crawl(a, side, papers, "similar", 16, some) as crawl:
                seconds = a.warm if tried else 10
                crawl.order(f"run {seconds} 1", seconds, 1)
                rate = crawl.order(f"once {len(some)}")
                found = crawl.check()[2] / (WANTED * len(some))
            tried.append(dict(more=a.more, limit=a.limit, hnsw=a.hnsw, rate=rate["completed"] / rate["seconds"], found=found))
            print(tried[-1], flush=True)
            if found >= GOAL:
                break
    file = a.work / "tuned.json"
    known = orjson.loads(file.read_bytes()) if file.exists() else {}
    known[a.engine] = [t for t in known.get(a.engine, []) if t["hnsw"] != a.hnsw] + tried
    save(file, known)


def settings(a):
    """What a `--tuned` run asks for: the fastest of the settings that `tune` found good enough."""
    a.more, a.limit = {}, WANTED + 1
    if a.tuned:
        good = [t for t in orjson.loads((a.work / "tuned.json").read_bytes())[a.engine] if t["found"] >= GOAL]
        if not good:
            raise ValueError(f"nothing found {GOAL:.0%}")
        best = max(good, key=lambda t: t["rate"])
        a.more, a.limit, a.hnsw = best["more"], best["limit"], best["hnsw"]
        if not (a.more or a.hnsw or a.limit > WANTED + 1):
            sys.exit(print(a.engine, "gets there with its defaults"))


def report(folders, held=None):
    """Only combine measurements of the same draws, versions and resource limits, and none from when memory was held back."""
    periods = [tuple(map(float, line.split())) for line in open(held)] if held else []
    collections = []
    for folder in folders:
        versions, dates = {}, []
        plan = orjson.loads((folder / "plan.json").read_bytes())
        rows = [orjson.loads(f.read_bytes()) for f in sorted((folder / "runs").glob("*.json"))]
        names = NAMES if plan["vectors"] else WHOLE
        limits, draws, groups = set(), {}, {}
        for row in rows:
            engine = row["engine"]
            first, last = (datetime.datetime.fromisoformat(row[k]).timestamp() for k in ("began", "utc"))
            if any(start < last and end > first - 60 for start, end in periods):  # with the minute that warms up
                raise ValueError(f"{folder.name}, {engine} {row['kind']} {row['clients']}, round {row['round']}: memory was held back")
            if versions.setdefault(engine.split("-")[0], row["version"]) != row["version"] or plan["count"] != row["count"]:
                raise ValueError("different builds or collections")
            limits.add((row["budget"], row["server_threads"], row["client_threads"]))
            case = row["kind"], row["clients"], row["cold"], row["round"]
            if draws.setdefault(case, row["draw"]) != row["draw"]:
                raise ValueError(f"different questions for {case}")
            if row.get("request_hits") or row.get("query_hits") or row.get("refreshes"):
                raise ValueError(f"check refreshes and cache hits for {engine} {case}")
            if not row["cold"] and row["cached"] > .99 and row["faults"] > .001 * row["completed"]:
                raise ValueError(f"check major faults for {engine} {case}")
            if row["cold"] and row["left"] > machine.FEW:
                raise ValueError(f"cold files still in memory for {engine} {case}")
            if row["busiest"] >= .8:
                raise ValueError(f"repeat {engine} {case} with more client CPUs")
            dates.append(row["utc"][:16].replace("T", " "))
            groups.setdefault((engine, row["tuned"], *case[:3]), []).append(row["round"])
        if len(limits) != 1:
            raise ValueError("different limits or no results")
        for kind in KINDS if plan["vectors"] else KINDS[:2]:
            for clients in CLIENTS:
                for cold in (False, True):
                    for engine in names:
                        groups.setdefault((engine, False, kind, clients, cold), [])
                    if kind in ("similar", "page"):
                        groups.setdefault(("elasticsearch", True, kind, clients, cold), [])
        for group, rounds in groups.items():
            if sorted(rounds) != [1, 2, 3, 4, 5]:
                raise ValueError(f"incomplete {group}: {rounds}")
        loads = [orjson.loads(f.read_bytes()) for f in sorted(folder.glob("load-*.json"))]
        for row in loads:
            if row["version"] != versions[row["engine"].split("-")[0]] or row["count"] != plan["count"]:
                raise ValueError(f"{folder.name}: {row['engine']} was loaded with another version")
            first, last = (datetime.datetime.fromisoformat(row[k]).timestamp() for k in ("began", "utc"))
            if any(start < last and end > first for start, end in periods):
                raise ValueError(f"{folder.name}: memory was held back while {row['engine']} was loaded")
        collections.append(dict(versions=versions, start=min(dates), end=max(dates), plan=plan, loads=loads, rows=rows))
    # A line for each measurement, so that the file stays short and a change to it can be read.
    parts = [orjson.dumps({k: v for k, v in c.items() if k != "rows"}).decode()[:-1] + ', "rows": [\n' + ",\n".join(orjson.dumps(r).decode() for r in c["rows"]) + "]}"
             for c in collections]
    Path(__file__).with_suffix(".json").write_text('{"collections": [\n' + ",\n".join(parts) + "]}\n")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = p.add_subparsers(dest="action", required=True)
    cmd = commands.add_parser("report")
    cmd.add_argument("folders", type=Path, nargs="+")
    cmd.add_argument("--held", help="a file with the start and the end, in seconds since 1970, of each time that something held memory back")
    prep = commands.add_parser("prepare")
    prep.add_argument("work", type=Path)
    prep.add_argument("count", type=int)
    prep.add_argument("sample", type=int)
    prep.add_argument("files", nargs="+")
    prep.add_argument("--short", action="store_true", help="compact records keyed by vector row")
    prep.add_argument("--vectors")
    prep.add_argument("--exact", type=int, default=6000, help="how many of the sample get their true neighbours")
    for action in ("load", "tune", "run"):
        cmd = commands.add_parser(action)
        cmd.add_argument("work", type=Path)
        cmd.add_argument("engine", choices=NAMES)
        cmd.add_argument("--hnsw", action="store_true", help="Elasticsearch's index with whole vectors and 32 links")
        cmd.add_argument("--compressed", action="store_true", help="Elasticsearch's index with best_compression")
        cmd.add_argument("--client-threads", type=int, default=4)
        cmd.add_argument("--warm", type=float, default=2 if action == "tune" else 10, help="seconds that nobody counts, before each kind of page or setting")
    cmd.add_argument("round", type=int)
    cmd.add_argument("--tuned", action="store_true", help="with the settings that `tune` found")
    cmd.add_argument("--seconds", type=float, default=2)
    cmd.add_argument("--ramp", type=float, default=.5, help="seconds before those")
    cmd.add_argument("--pages", type=int, default=2000, help="different pages that warm clients go round and round")
    cmd.add_argument("--waves", type=int, default=64, help="cold pages at least")
    cmd.add_argument("--clients", type=int, nargs="+", default=CLIENTS)
    cmd.add_argument("--kinds", choices=KINDS, nargs="+")
    cmd.add_argument("--cold", action="store_true")
    cmd.add_argument("--profile", action="store_true")
    a = p.parse_args()
    if a.action == "report":
        return report(a.folders, a.held)
    a.work = a.work.resolve()
    if a.action == "prepare":
        return prepare(a)
    if os.getenv("LOOSE"):
        raise ValueError("these comparisons require control groups")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
    cpus = sorted(os.sched_getaffinity(0))
    if not 0 < a.client_threads < len(cpus):
        raise ValueError("reserve at least one CPU for each of client and server")
    a.server, a.client = cpus[:-a.client_threads], cpus[-a.client_threads:]
    a.es = a.engine == "elasticsearch"
    info = orjson.loads((a.work / "plan.json").read_bytes())
    source = orjson.loads((a.work / "input.json").read_bytes())
    a.tuned = getattr(a, "tuned", False)
    if (a.hnsw or a.compressed) and not a.es:
        raise ValueError("only Elasticsearch has these indexes")
    settings(a)
    side = server(a)
    try:
        side.start()
        expected = {"elasticsearch": "9.5.5", "meilisearch": "1.60.2"}.get(a.engine)
        if expected and side.version != expected:
            raise ValueError(f"{side.version} instead of {expected}")
        if a.action == "load":
            load(a, side, source, info)
        ready(a, side, info)
        if a.action != "load":
            os.sched_setaffinity(0, a.client)
            (run if a.action == "run" else tune)(a, side, Papers(a.work))
    finally:
        side.stop()
        machine.evict(side.data)  # or its files stay in memory beside the next engine's


if __name__ == "__main__":
    main()
