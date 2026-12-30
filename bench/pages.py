#!/usr/bin/env python3
"""Paper pages over persistent HTTP on Linux. See pages.md for the protocol.

    pages.py prepare WORK COUNT SAMPLE FILE... [--vectors ROWS.f16]
    pages.py load WORK ENGINE [--tuned]
    pages.py run WORK ENGINE ROUND [--tuned] [--cold] [--profile]
    pages.py report WORK [WORK...]

Use an empty WORK for each collection. ENGINE is sic, meilisearch or elasticsearch.
SIC and MEILISEARCH name executables, ENGINES the folder from engines/setup.sh.
MEMORY (bytes) includes the file cache. Requires cgroup v2, numpy and orjson.
"""
import argparse, datetime, hashlib, http.client, io, select, math, multiprocessing, os, random, signal, statistics, subprocess, sys, time
from pathlib import Path
import numpy as np
import orjson
from bench import to_merge
from fetch import FIELDS, same
from load import connect, whole, wire
from nearest import WANTED, WIDTH
sys.path.insert(0, str(Path(__file__).resolve().parent / "engines"))
import engines, machine, race

KINDS = ("paper", "references", "similar", "page")
NAMES = ("sic", "meilisearch", "elasticsearch")
CLIENTS = (1, 16, 64, 256)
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
    refs, present, edges = {}, 0, 0
    linked = orjson.loads(Path(a.references).read_bytes()) if a.references else {}
    if a.references and not linked:
        raise ValueError("the supplied reference map is empty")
    with open(a.work / "sample", "wb") as out:
        for i, line in enumerate(records(a.files)):
            doc = orjson.loads(line)
            key = doc["id"]
            if len(key) > ids.itemsize or not key.isalnum() or not key.isascii():
                raise ValueError(key)
            ids[i], cards[i] = key, card(doc, fields)
            links = linked.get(key, doc.get("referenced_works")) or []
            present += bool(links)
            edges += len(links)
            if i in positions:
                refs[i] = list(dict.fromkeys(v.rsplit("/", 1)[-1] for v in links))
                out.write(line.rstrip(b"\n") + b"\n")
    if i + 1 != a.count:
        raise ValueError(f"expected {a.count} papers, read {i + 1}")
    order = np.argsort(ids)
    keys = ids[order]
    if np.any(keys[1:] == keys[:-1]):
        raise ValueError("duplicate paper IDs")
    np.save(a.work / "keys", keys)
    np.save(a.work / "cards", cards[order])
    questions = []
    if linked:
        save(a.work / "references.json", [[key, list(dict.fromkeys(values))[:WANTED]] for key, values in linked.items() if values])
    for i in selected:
        key = ids[i].decode()
        if present:
            wanted = np.asarray(refs[i], dtype=keys.dtype)
            at = np.searchsorted(keys, wanted)
            hits = keys[np.minimum(at, len(keys) - 1)] == wanted
            names = [k.decode() for k in wanted[hits][:WANTED]]
        else:
            names = [ids[j + (j >= i)].decode() for j in rng.sample(range(a.count - 1), WANTED)]
        questions.append([key, names])
    info = dict(count=a.count, fields=fields, with_references=present, links=edges,
                mapped=bool(linked), sample=a.sample, lists=sum(bool(q[1]) for q in questions), vectors=bool(a.vectors))
    print(info, flush=True)
    if a.vectors:
        # The compact input uses its row numbers as keys, even if uploaded out of order.
        if a.short and not np.array_equal(np.sort(ids.astype("i8")), np.arange(a.count)):
            raise ValueError("vector keys are not the row numbers")
        row = [int(q[0]) for q in questions] if a.short else selected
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
        self.references = orjson.loads((work / "references.json").read_bytes()) if self.plan["mapped"] else None
        self.keys, self.cards = (np.load(work / f"{name}.npy", mmap_mode="r") for name in ("keys", "cards"))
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

    def check(self, kind, q, data, es, limit):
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
                if answer["processingTimeMs"] >= 1500:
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


def requests(papers, kind, q, es, tuned, limit):
    """A page waits for its paper, then asks for both lists. The vector is already known to the client."""
    key, refs = q[:2]
    fields = papers.plan["fields"]
    out = []
    if kind in ("paper", "page"):
        path = f"/docs/_source/{key}?realtime=false" if es else f"{INDEX}/documents/{key}"
        out.append(("paper", path, None))
    if kind in ("references", "page") and refs:
        path = "/docs/_mget?realtime=false&_source_includes=" + ",".join(fields) if es else INDEX + "/documents/fetch"
        body = {"ids": refs}
        if not es:
            body.update(fields=fields, limit=len(refs))
        out.append(("references", path, orjson.dumps(body)))
    if kind in ("similar", "page"):
        vector = papers.vector(key).astype("f4").tolist()
        if es:
            path = "/docs/_search?request_cache=false"
            knn = {"field": "v", "query_vector": vector, "k": limit}
            if tuned:
                knn["num_candidates"] = 10000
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


def transfer(port, clients, batches, pipe, es):
    """One or two persistent connections per page. No retries or parsing of documents on the clock."""
    waiting, answers, active = iter(batches), [], {}
    connections = 2 if len(batches[0]) > 2 else 1
    sockets = connect(port, clients * connections)
    groups = [sockets[i:i + connections] for i in range(0, len(sockets), connections)]
    poll = select.epoll()

    def send(sock, request, page):
        kind, packet = request
        if sock.send(packet) != len(packet):
            raise ConnectionError("short write")
        active[sock.fileno()] = [sock, kind, page, b""]

    def start(group):
        item = next(waiting, None)
        if item:
            q, first, *rest = item
            send(group[0], first, (group, now(), q, rest, []))

    def drive():
        while active:
            events = poll.poll(120)
            if not events:
                raise TimeoutError("no replies for two minutes")
            for fd, _ in events:
                sock, kind, page, previous = active[fd]
                part = sock.recv(1 << 18)
                if not part:
                    raise ConnectionError("server closed a persistent connection")
                data = previous + part
                code = whole(data)
                if code is None:
                    active[fd][3] = data
                    continue
                end = now()
                del active[fd]
                if not page:
                    if code != 200:
                        raise ValueError(("connect", code, data[:250]))
                    continue
                group, began, q, rest, replies = page
                replies.append((kind, code, data))
                if rest and code == 200:
                    for handle, request in zip(group, rest):
                        send(handle, request, page)
                    rest.clear()
                elif not any(h.fileno() in active for h in group):
                    answers.append((q, end - began, replies))
                    start(group)

    try:
        health = wire("GET", "/" if es else "/health")
        for sock in sockets:
            poll.register(sock.fileno(), select.EPOLLIN)
            send(sock, ("connect", health), None)
        drive()
        pipe.send("ready")
        pipe.recv()
        cpu, began = time.process_time(), now()
        for group in groups:
            start(group)
        drive()
        pipe.send((began, now(), time.process_time() - cpu))
        pipe.recv()
        return answers
    finally:
        poll.close()
        for sock in sockets:
            sock.close()


def worker(pipe, core, port, count, papers, kind, queries, es, tuned, limit):
    try:
        os.sched_setaffinity(0, [core])
        batches = [(q, *requests(papers, kind, q, es, tuned, limit)) for q in queries]
        answers = transfer(port, count, batches, pipe, es)
        times, sizes, found, lists, failed, total = [], [], 0, 0, [], 0
        for q, seconds, replies in answers:
            total += len(replies)
            replies = [(part, code, Reply(raw).body()) for part, code, raw in replies]
            errors = [str(code) for _, code, _ in replies if code != 200]
            hits = 0
            for part, code, data in replies:
                if code == 200:
                    hits += papers.check(part, q, data, es, limit)
            if errors:
                failed.extend(errors)
                continue
            if len(replies) != (2 + bool(q[1]) if kind == "page" else 1):
                raise ValueError("missing reply")
            times.append(1000 * seconds)
            sizes.append(sum(len(data) for _, _, data in replies))
            lists += any(part == "references" for part, _, _ in replies)
            found += hits
        pipe.send((times, sizes, found, lists, failed, total, len(answers)))
    except BaseException as error:
        pipe.send(error)
        raise


def receive(pipe):
    value = pipe.recv()
    if isinstance(value, BaseException):
        raise value
    return value


def wave(a, side, papers, kind, clients, queries):
    """Warm runs are closed loop. Cold runs send exactly one page per client after eviction."""
    context = multiprocessing.get_context("fork")
    n = min(len(a.client), clients)
    pipes, jobs = [], []
    try:
        for i in range(n):
            here, there = context.Pipe()
            count = len(range(i, clients, n))
            args = (there, a.client[i], side.port, count, papers, kind, queries[i::n], a.es, a.tuned, a.limit)
            job = context.Process(target=worker, args=args)
            job.start()
            there.close()
            jobs.append(job)
            pipes.append(here)
        for pipe in pipes:
            if receive(pipe) != "ready":
                raise RuntimeError("no connection")
        left = side.evict() if a.cold else None
        group = side.group
        faults, cpu = group.faults(), group.cpu()
        for pipe in pipes:
            pipe.send(True)
        spans = [receive(pipe) for pipe in pipes]
        cpu, faults = group.cpu() - cpu, group.faults() - faults
        memory = int(group.text("memory.current"))
        for pipe in pipes:
            pipe.send(True)
        checked = [receive(pipe) for pipe in pipes]
        times, sizes, found, lists, failures, requests, pages = zip(*checked)
        if sum(pages) != len(queries):
            raise ValueError("lost a page")
        starts, ends, costs = zip(*spans)
        return dict(seconds=max(ends) - min(starts), cpu=cpu, memory=memory, faults=faults, left=left,
                    client=sum(costs), busy=max(c / (y - x) for c, x, y in zip(costs, starts, ends)),
                    times=sum(times, []), sizes=sum(sizes, []), found=sum(found), lists=sum(lists),
                    requests=sum(requests), failed=sum(failures, []))
    finally:
        for job in jobs:
            job.join(0.1)
            if job.is_alive():
                job.terminate()
                job.join()


def server(a):
    folder = a.work / (a.engine + ("-hnsw" if a.es and a.tuned else ""))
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


def load(a, side, source, info):
    ask = side.http.ask
    if a.es:
        properties = {"title": {"type": "text"}, info["fields"][-1]: {"type": "integer"}}
        if info["vectors"]:
            properties["v"] = {"type": "dense_vector", "dims": WIDTH}
            if a.tuned:
                properties["v"]["index_options"] = {"type": "hnsw", "m": 32, "ef_construction": 200}
        ask("PUT", "/docs", {"settings": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "-1"},
                             "mappings": {"dynamic": False, "properties": properties}})
    else:
        side.wait(ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        settings = {"searchableAttributes": ["title", "text" if info["fields"][-1] == "year" else "abstract"]}
        if info["vectors"]:
            settings["embedders"] = {"v": {"source": "userProvided", "dimensions": WIDTH}}
        side.wait(ask("PATCH", INDEX + "/settings", settings))

    def send(batch):
        if a.es:
            reply = ask("POST", "/docs/_bulk?filter_path=errors,items.*.error", bytes(batch), "application/x-ndjson")
            if reply["errors"]:
                raise ValueError(str(reply)[:500])
        else:
            side.wait(ask("POST", INDEX + "/documents", bytes(batch), "application/x-ndjson"))

    if info["vectors"]:
        vectors = np.memmap(source["vectors"], "<f2", "r", shape=(info["count"], WIDTH))
    batch = bytearray()
    for i, line in enumerate(records(source["files"])):
        doc = orjson.loads(line)
        if info["vectors"]:
            row = int(doc["id"]) if info["fields"][-1] == "year" else i
            v = np.asarray(vectors[row], dtype="f4")
            doc.update({"v": v} if a.es else {"_vectors": {"v": v}})
        if a.es:
            batch.extend(orjson.dumps({"index": {"_id": doc["id"]}}) + b"\n")
        batch.extend(orjson.dumps(doc, option=orjson.OPT_SERIALIZE_NUMPY | orjson.OPT_APPEND_NEWLINE))
        if len(batch) >= 64 << 20:
            send(batch)
            batch.clear()
    if batch:
        send(batch)
    if a.es:
        side.refresh()
        side.settle()
    elif a.engine == "sic":
        side.settle()


def ready(a, side, info):
    ask = side.http.ask
    if a.es:
        settings = {"index.refresh_interval": "-1"}
        if info["vectors"]:
            settings["index.dense_vector.hnsw_enable_early_termination"] = not a.tuned
        ask("PUT", "/docs/_settings", settings)
        side.refresh()
        count = ask("GET", "/docs/_count")["count"]
        if info["vectors"]:
            mapping = ask("GET", "/docs/_mapping/field/v?include_defaults=true")["docs"]["mappings"]["v"]["mapping"]["v"]
            print("vector mapping", mapping, flush=True)
            if a.tuned and mapping["index_options"]["type"] != "hnsw":
                raise ValueError("expected the unquantized HNSW index")
    else:
        if a.engine == "meilisearch" and info["vectors"]:
            hits = a.meili_hits if a.action == "run" and a.tuned else WANTED + 1
            pagination = {"maxTotalHits": hits} if hits > 1000 else None
            side.wait(ask("PATCH", INDEX + "/settings", {"pagination": pagination, "searchCutoffMs": None}))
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
    """Charge the file reads to this server's memory budget. Reject unsupported cache measurements."""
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
    have = sum(machine.cached_by_kind(side.data).values())
    if have < 0.99 * size:
        raise ValueError(f"only {have:,} of {size:,} bytes cached")
    return have


def measure(a, side, papers, kind, clients, queries):
    def cache():
        stats = side.http.ask("GET", "/docs/_stats/refresh,request_cache,query_cache")["_all"]["primaries"]
        return [stats["refresh"]["total"], stats["request_cache"]["hit_count"], stats["query_cache"]["hit_count"]]

    before = cache() if a.es else None
    size = clients if a.cold else len(queries)
    waves = [wave(a, side, papers, kind, clients, queries[i:i + size]) for i in range(0, len(queries), size)]
    times = sorted(t for w in waves for t in w["times"])
    n = len(times)
    failures = [error for w in waves for error in w["failed"]]
    if not n:
        raise ValueError(f"every page failed, {len(failures)} errors: {set(failures)}")
    total = lambda field: sum(w[field] for w in waves)
    seconds = total("seconds")
    row = dict(engine=a.engine, version=side.version, clients=clients, kind=kind, cold=a.cold, round=a.round,
               tuned=a.tuned, limit=a.limit, count=len(papers.keys), asked=len(queries), completed=n,
               requests=total("requests"), failed={code: failures.count(code) for code in set(failures)},
               draw=hashlib.sha256(orjson.dumps(queries)).hexdigest(), utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
               seconds=seconds, rate=n / seconds, median_ms=statistics.median(times), p95_ms=times[math.ceil(n * .95) - 1],
               cpu_ms=1000 * total("cpu") / n, memory=max(w["memory"] for w in waves),
               lists=total("lists"), bytes=sum(sum(w["sizes"]) for w in waves) / n, faults=total("faults"),
               client_cpu=total("client") / seconds, busiest=max(w["busy"] for w in waves),
               left=max(w["left"] for w in waves) if a.cold else None,
               cached=None if a.cold else cached(side), server_threads=len(a.server), client_threads=len(a.client), budget=machine.MEMORY, disk=sum(machine.sizes(machine.files(side.data)).values()))
    if a.es:
        row["refreshes"], row["request_hits"], row["query_hits"] = [y - x for x, y in zip(before, cache())]
    if kind in ("similar", "page"):
        row["found"] = total("found") / (WANTED * n)
    print(orjson.dumps(row).decode(), flush=True)
    return row


def run(a, side, papers):
    questions = papers.questions.copy()
    random.Random(100 + 2 * a.round + a.cold).shuffle(questions)
    kinds = a.kinds or (KINDS if papers.plan["vectors"] else KINDS[:2])
    if not a.cold:
        warm(side)
    for kind in kinds:
        # Disjoint draws for the full record, neighbours and whole page on one server.
        if kind == "references":
            usable = (papers.references or [q for q in questions if q[1]]).copy()
            random.Random(200 + 2 * a.round + a.cold).shuffle(usable)
        elif papers.plan["vectors"] and not a.profile:
            usable = questions[("paper", "similar", "page").index(kind)::3]
        else:
            usable = questions
        if len(usable) < max(a.clients) + a.prime:
            raise ValueError(f"only {len(usable)} usable {kind} questions, increase the sample")
        if a.prime:
            prime = wave(a, side, papers, kind, min(a.prime, 16), usable[:a.prime])
            if prime["failed"]:
                raise ValueError(f"warm-up failed: {prime['failed']}")
        at = a.prime
        for clients in a.clients:
            count = (max(1, math.ceil(a.pages / clients)) * clients if a.cold else max(clients, a.pages))
            if at + count > len(usable):
                raise ValueError(f"need at least {at + count} {kind} questions")
            part = usable[at:at + count]
            at += count
            out = a.work / ("profiles" if a.profile else "runs")
            out.mkdir(exist_ok=True)
            label = f"{a.engine}-{a.tuned}-{a.cold}-{a.round}-{kind}-{clients}"
            file = out / (label + ".json")
            if file.exists():
                old = orjson.loads(file.read_bytes())
                if (old["draw"] != hashlib.sha256(orjson.dumps(part)).hexdigest() or old["version"] != side.version
                        or old["budget"] != machine.MEMORY or old["server_threads"] != len(a.server)
                        or old["client_threads"] != len(a.client) or old["limit"] != a.limit):
                    raise ValueError(f"settings changed for {label}")
                print("already measured", label, flush=True)
                continue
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


def report(folders):
    """Only combine measurements of the same draws, versions and resource limits."""
    collections, versions, dates = [], {}, []
    for folder in folders:
        plan = orjson.loads((folder / "plan.json").read_bytes())
        rows = [orjson.loads(f.read_bytes()) for f in sorted((folder / "runs").glob("*.json"))]
        names = NAMES if plan["vectors"] else ("sic", "elasticsearch")
        limits, draws, groups = set(), {}, {}
        for row in rows:
            engine = row["engine"]
            if versions.setdefault(engine, row["version"]) != row["version"] or plan["count"] != row["count"]:
                raise ValueError("different builds or collections")
            limits.add((row["budget"], row["server_threads"], row["client_threads"]))
            case = row["kind"], row["clients"], row["cold"], row["round"]
            if draws.setdefault(case, row["draw"]) != row["draw"]:
                raise ValueError(f"different questions for {case}")
            if row.get("request_hits") or row.get("query_hits") or row.get("refreshes"):
                raise ValueError(f"check refreshes and cache hits for {engine} {case}")
            if not row["cold"] and row["faults"]:
                raise ValueError(f"check major faults for {engine} {case}")
            if row["cold"] and row["left"] > machine.FEW:
                raise ValueError(f"cold files still in memory for {engine} {case}")
            if row["busiest"] >= .9:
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
        collections.append(dict(plan=plan, rows=rows))
    save(Path(__file__).with_suffix(".json"), dict(versions=versions, start=min(dates), end=max(dates), collections=collections))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = p.add_subparsers(dest="action", required=True)
    commands.add_parser("report").add_argument("folders", type=Path, nargs="+")
    prep = commands.add_parser("prepare")
    prep.add_argument("work", type=Path)
    prep.add_argument("count", type=int)
    prep.add_argument("sample", type=int)
    prep.add_argument("files", nargs="+")
    prep.add_argument("--short", action="store_true", help="compact records keyed by vector row")
    prep.add_argument("--vectors")
    prep.add_argument("--references", help="JSON mapping of compact keys to references in the same collection")
    for action in ("load", "run"):
        cmd = commands.add_parser(action)
        cmd.add_argument("work", type=Path)
        cmd.add_argument("engine", choices=NAMES)
        cmd.add_argument("--tuned", action="store_true")
        cmd.add_argument("--client-threads", type=int, default=4)
    cmd.add_argument("round", type=int)
    cmd.add_argument("--pages", type=int, default=1024, help="per kind and client count")
    cmd.add_argument("--clients", type=int, nargs="+", default=CLIENTS)
    cmd.add_argument("--kinds", choices=KINDS, nargs="+")
    cmd.add_argument("--prime", type=int, default=256)
    cmd.add_argument("--cold", action="store_true")
    cmd.add_argument("--profile", action="store_true")
    cmd.add_argument("--meili-hits", type=int, default=WANTED + 1)
    a = p.parse_args()
    if a.action == "report":
        return report(a.folders)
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
    side = server(a)
    try:
        side.start()
        expected = {"elasticsearch": "9.5.5", "meilisearch": "1.60.2"}.get(a.engine)
        if expected and side.version != expected:
            raise ValueError(f"{side.version} instead of {expected}")
        if a.action == "load":
            load(a, side, source, info)
        ready(a, side, info)
        if a.action == "run":
            os.sched_setaffinity(0, a.client)
            a.limit = a.meili_hits if a.tuned and a.engine == "meilisearch" else WANTED + 1
            run(a, side, Papers(a.work))
    finally:
        side.stop()


if __name__ == "__main__":
    main()
