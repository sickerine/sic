#!/usr/bin/env python3
"""Counts how many of the truly nearest vectors other engines find among millions, and what they look at for that.

    nearest.py make FOLDER ROWS PAPERS...            makes the set, see below
    nearest.py graph FOLDER ROWS LINKS               a graph (HNSW, of faiss) over the vectors in full
    nearest.py meilisearch FOLDER ROWS PROGRAM
    nearest.py sic FOLDER ROWS PROGRAM               the same requests, as both have the same interface
    nearest.py elasticsearch FOLDER ROWS HOME [sorted]
                                                     HOME is its unpacked download. It refuses to run as root. For `sorted` see below
    nearest.py show FOLDER                           what's been found so far

Each is one job for a machine of its own. Started again after it was ended, it goes on where it was: with the vectors that are
already loaded, and without the questions that were already asked. What it finds goes into FOLDER/found.json and is printed
at the end. Nothing here is timed, so that other work on the machine does no harm. THREADS says how many processors faiss and
numpy may use, else they take all. HEAP is Elasticsearch's, 4g if not given. QUESTIONS asks only so many, for a trial.

FOLDER has the set: `rows.f16`, vectors of 384 half floats in an order that chance made, so that the first ROWS are a fair
sample of all, and `questions.f32`, 1,250 vectors of floats. `make` makes it from public sources only:

    openalex.py --sample 5000000 PAPERS              papers of OpenAlex's free snapshot, 6 GB to download
    nearest.py make FOLDER 5000000 PAPERS/*.gz       needs sentence-transformers and datasets, and should have a graphics card

Its rows are the documents of five public sets of questions (retrieval.py's SCIENCE), then title and abstract of papers, up
to ROWS. The questions are the first 300 of each of those sets. The model is mdbr-leaf-ir, as in retrieval.py. 5,000,000 rows
need 4 GB. They depend a little on the day of the snapshot.

An answer counts as found if it's as near as the 20th of the true 20, which come from comparing with all: papers that are in
twice are equally right. Each engine is asked as it comes, and then in dearer ways, up to what sic finds when it has settled,
TARGET. Printed are the first way, those that find more than every cheaper one, and at the end the cheapest that gets to TARGET,
or the one that found the most. found.json has them all. Needs numpy and orjson, and faiss-cpu for `graph`.

Elasticsearch stores one bit for each number. That works if all numbers weigh about the same, as in the vectors of most models,
and retrieval.py turns ours by chance so that they do. With `sorted` it gets the same vectors as they were before that turn, with
the numbers that carry most of the length in front, as those of a model reduced to its main directions come. All distances
are the same, but not what the bits say about them.
"""
import glob, gzip, itertools, json, os, shutil, subprocess, sys, time

if "THREADS" in os.environ:
    os.environ["OMP_NUM_THREADS"] = os.environ["OPENBLAS_NUM_THREADS"] = os.environ["THREADS"]
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from bench import Client, free_port, named, start, stop

WIDTH, WANTED, TARGET, PART = 384, 20, 98.5, 8192


def unit(x):
    x = np.asarray(x, "f4")
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-20)


def make(folder, count, papers):
    if os.path.exists(folder + "/rows.f16"):
        raise SystemExit("it's made")
    os.environ.setdefault("VECTORS", folder + "/sets")
    import orjson, retrieval
    os.makedirs(folder + "/parts", exist_ok=True)
    retrieval.vectors([s for s in retrieval.SCIENCE if not os.path.exists(f"{retrieval.VECTORS}/{s}.questions.npy")])
    read = lambda s, kind: np.load(f"{retrieval.VECTORS}/{s}.{kind}.npy", mmap_mode="r")
    directions = np.load(retrieval.VECTORS + "/directions.npy")

    def texts():
        for file in papers:
            with gzip.open(file) as lines:
                for work in map(orjson.loads, lines):
                    if title := (work.get("title") or "").strip():
                        yield (title + " " + (work.get("abstract") or "")).strip()

    judged = [read(s, "documents") for s in retrieval.SCIENCE]
    left = count - sum(map(len, judged))
    if left < 0:
        raise SystemExit(f"the judged sets alone have {count - left:,} documents")
    encode, parts, source = None, [], itertools.islice(texts(), left)
    for i in range(0, left, PART):
        parts.append(f"{folder}/parts/{i}.npy")
        some = list(itertools.islice(source, PART))
        if len(some) < min(PART, left - i):
            raise SystemExit(f"only {i + len(some):,} papers have a title, {left:,} are needed")
        if not os.path.exists(parts[-1]):
            encode = encode or retrieval.encoder()
            np.save(folder + "/part.npy", unit(encode(some) @ directions).astype("<f2"))
            os.replace(folder + "/part.npy", parts[-1])
            print(f"{i + len(some):,} of {left:,} papers", flush=True)
    place, at = np.random.default_rng(5).permutation(count), 0
    out = np.memmap(folder + "/rows.part", "<f2", "w+", shape=(count, WIDTH))
    for block in itertools.chain(judged, map(np.load, parts)):
        out[place[at:at + len(block)]] = unit(block)
        at += len(block)
    out.flush()
    unit(np.concatenate([read(s, "questions")[:300] for s in retrieval.SCIENCE])).astype("<f4").tofile(folder + "/questions.f32")
    os.replace(folder + "/rows.part", folder + "/rows.f16")
    shutil.rmtree(folder + "/parts")
    print(f"{count:,} rows", flush=True)


class Set:
    def __init__(self, folder, count):
        self.rows = np.memmap(folder + "/rows.f16", "<f2", "r").reshape(-1, WIDTH)[:count]
        self.asked = unit(np.fromfile(folder + "/questions.f32", "<f4").reshape(-1, WIDTH))
        if len(self.rows) < count:
            raise SystemExit(f"there are only {len(self.rows):,} rows")
        self.asked = self.asked[::max(1, len(self.asked) // int(os.environ.get("QUESTIONS", len(self.asked))))]
        file = f"{folder}/nearest-{count}-{len(self.asked)}.npz"
        if not os.path.exists(file):
            scores, names = np.zeros((len(self.asked), 0), "f4"), np.zeros((len(self.asked), 0), "i8")
            for at in range(0, count, 65536):
                s = self.asked @ unit(self.rows[at:at + 65536]).T
                scores, names = np.hstack([scores, s]), np.hstack([names, np.broadcast_to(np.arange(at, at + s.shape[1]), s.shape)])
                best = np.argpartition(-scores, WANTED - 1, axis=1)[:, :WANTED]
                scores, names = np.take_along_axis(scores, best, 1), np.take_along_axis(names, best, 1)
            np.savez(file, names=names, last=scores.min(1))
        with np.load(file) as f:
            self.true, self.last = f["names"], f["last"]

    def share(self, i, ids):
        """How much of the true 20 of question `i` the answer has, 0 to 1."""
        ids = np.asarray(sorted({int(x) for x in ids if x >= 0}), "i8")
        return (unit(self.rows[ids]) @ self.asked[i] >= self.last[i] - 1e-5).sum() / WANTED if len(ids) else 0.0


class Found:
    """What's known already, by job and by the way it was asked. Several jobs may write into one folder."""
    def __init__(self, folder, job):
        self.file = f"{folder}/found.{job.replace(' ', '-')}.json"
        self.known = json.load(open(self.file)) if os.path.exists(self.file) else {"job": job, "about": {}, "ways": {}}

    def keep(self):
        with open(self.file + ".part", "w") as f:
            json.dump(self.known, f, indent=1)
        os.replace(self.file + ".part", self.file)

    def about(self, **more):
        self.known["about"] |= more
        self.keep()

    def way(self, name, cost, ask, set):
        """Asks every question with `ask`, which gives ids and a number of vectors looked at, or None for it. `cost` turns that
        number into what ways are compared by."""
        if name not in self.known["ways"]:
            shares, looked = [], []
            for i in range(len(set.asked)):
                ids, n = ask(i)
                shares.append(set.share(i, ids))
                looked.append(n)
            seen = None if looked[0] is None else round(float(np.mean(looked)))
            self.known["ways"][name] = {"found": round(100 * float(np.mean(shares)), 2), "under a quarter": round(100 * float(np.mean(np.array(shares) < 0.25)), 1), "looked at": seen, "cost": cost(seen)}
            self.keep()
        return self.known["ways"][name]["found"]


def show(known):
    lines = [known["job"], *(f"{k}: {v}" for k, v in known["about"].items()), "way | true 20 found | questions with less than 5 of them | vectors looked at"]
    row = lambda name, w: f"{name} | {w['found']}% | {w['under a quarter']}% | {'' if w['looked at'] is None else format(w['looked at'], ',')}"
    ways = known["ways"]
    more = [n for n, w in ways.items() if all(o["found"] < w["found"] for o in ways.values() if o is not w and o["cost"] <= w["cost"])]
    lines += [row(n, w) for i, (n, w) in enumerate(ways.items()) if i == 0 or n in more]
    if len(more) < len(ways):
        lines.append(f"{len(ways)} ways asked, without those that find no more than a cheaper one")
    enough = {n: w for n, w in ways.items() if w["found"] >= TARGET}
    if enough:
        lines.append(f"cheapest with {TARGET}%: " + row(*min(enough.items(), key=lambda w: w[1]["cost"])))
    elif ways:
        lines.append(f"none finds {TARGET}%, the most: " + row(*max(ways.items(), key=lambda w: w[1]["found"])))
    print("\n".join(lines), flush=True)


def graph(folder, count, links):
    import faiss
    links = int(links)
    if "THREADS" in os.environ:
        faiss.omp_set_num_threads(int(os.environ["THREADS"]))
    set, found, file = Set(folder, count), Found(folder, f"graph {count} {links}"), f"{folder}/graph-{count}-{links}"
    if os.path.exists(file):
        g = faiss.read_index(file)
    else:
        g = faiss.IndexHNSWFlat(WIDTH, links // 2, faiss.METRIC_INNER_PRODUCT)
        g.hnsw.efConstruction = 200
    step = 100_000
    while g.ntotal < count:
        g.add(unit(set.rows[g.ntotal:min(count, g.ntotal + step)]))
        if g.ntotal % (10 * step) == 0 or g.ntotal == count:
            faiss.write_index(g, file + ".part")
            os.replace(file + ".part", file)
        print(f"{g.ntotal:,} rows", flush=True)
    if not found.known["about"]:
        # What a walk along the lowest level can get to, where every vector is, from the entry point and from all that the levels
        # above it hold. A search goes down only from the first.
        h = g.hnsw
        at, near, levels = faiss.vector_to_array(h.offsets).astype("i8")[:-1], faiss.vector_to_array(h.neighbors), faiss.vector_to_array(h.levels)

        def reached(now):
            seen = np.zeros(count, bool)
            seen[now] = True
            while len(now):
                now = np.unique(np.concatenate([near[at[some][:, None] + np.arange(links)].ravel() for some in np.array_split(now, len(now) // 100_000 + 1)]))
                now = now[now >= 0]
                now = now[~seen[now]]
                seen[now] = True
            return seen
        for name, begin in ("the entry point", np.array([h.entry_point])), ("any upper level", np.flatnonzero(levels > 1)):
            lost = ~reached(begin)
            found.about(**{f"out of reach from {name}": f"{lost.sum():,} vectors, {100 * lost[set.true].mean():.2f}% of the true 20"})
        found.about(**{"bytes of links a vector at the lowest level": 4 * links})
    stats = faiss.cvar.hnsw_stats
    for effort in (100, 200, 500, 1000, 2000, 5000, 10000, 20000):
        g.hnsw.efSearch = effort

        def ask(i):
            stats.reset()
            ids = g.search(set.asked[i:i + 1], WANTED)[1][0]
            return ids, stats.ndis
        if found.way(f"effort {effort}", lambda seen: seen, ask, set) >= 99.8:
            break
    show(found.known)


def segments(home):
    """The files of sic's segments."""
    return {f for _, _, files in os.walk(home) for f in files if f.endswith(".seg")}


def settled(home, still=60, most=1200):
    """Waits until sic has joined what it wants to join: no segment came or went for a minute. How many there are then."""
    began = changed = time.monotonic()
    was = None
    while time.monotonic() - changed < still:
        if time.monotonic() - began > most:
            raise SystemExit("it still joins segments")
        now = segments(home)
        if now != was:
            was, changed = now, time.monotonic()
        time.sleep(1)
    return len(was)


def meilisearch(folder, count, program, name="meilisearch"):
    import orjson
    set, found, home = Set(folder, count), Found(folder, f"{name} {count}"), f"{folder}/{name}-{count}"
    os.makedirs(home, exist_ok=True)
    process, client, _ = start(os.path.abspath(program), home)
    try:
        index = "/indexes/docs"
        if not client.ask("GET", "/indexes")["results"]:
            client.wait(client.ask("POST", "/indexes", orjson.dumps({"uid": "docs", "primaryKey": "id"}))["taskUid"])
        # Asked for more than 1,000, it gives 1,000, unless this is raised.
        client.wait(client.ask("PATCH", index + "/settings", orjson.dumps({"embedders": {"mine": {"source": "userProvided", "dimensions": WIDTH}}, "pagination": {"maxTotalHits": 20000}}))["taskUid"])
        at = client.ask("GET", index + "/stats")["numberOfDocuments"]  # That task was the last, so all before it are done.
        while at < count:
            some = range(at, min(count, at + 10_000))
            body = b"\n".join(orjson.dumps({"id": i, "_vectors": {"mine": v}}, option=orjson.OPT_SERIALIZE_NUMPY) for i, v in zip(some, np.asarray(set.rows[some.start:some.stop], "f4")))
            client.wait(client.ask("POST", index + "/documents", body, "application/x-ndjson")["taskUid"])
            at = some.stop
            print(f"{at:,} rows", flush=True)
        found.about(version=named(program) if name == "sic" else client.ask("GET", "/version")["pkgVersion"], documents=client.ask("GET", index + "/stats")["numberOfDocuments"])
        # Meilisearch has no setting for the effort: it looks for ten candidates for each hit that's asked for, at least 100.

        if name == "sic":
            found.about(**{"segments right after loading": len(segments(home))})

        def asking(limit):
            def ask(i):
                a = client.send("POST", index + "/search", orjson.dumps({"vector": set.asked[i], "hybrid": {"embedder": "mine", "semanticRatio": 1.0}, "limit": limit, "attributesToRetrieve": ["id"]}, option=orjson.OPT_SERIALIZE_NUMPY))
                return [h["id"] for h in orjson.loads(a)["hits"][:WANTED]], None
            return ask
        for limit in (20, 100, 200, 500, 1000, 2000, 5000, 10000):
            if found.way("as it comes, 20 hits asked for" if limit == 20 else f"{limit} hits asked for", lambda _: limit, asking(limit), set) >= TARGET:
                break
        if name == "sic":
            # It goes on joining segments after a load, and finds more in fewer of them.
            found.about(**{"segments once it has joined them": settled(home)})
            found.way("as it comes, 20 hits asked for, once its segments are joined", lambda _: 20, asking(20), set)
    finally:
        stop(process)
    show(found.known)


def elasticsearch(folder, count, program, order=""):
    import base64, orjson
    job = f"elasticsearch {count} {order}".strip()
    set, found, home = Set(folder, count), Found(folder, job), os.path.abspath(f"{folder}/{job.replace(' ', '-')}")
    turn = np.eye(WIDTH, dtype="f4")
    if order == "sorted":
        import retrieval
        turn = retrieval.turn().T
    asked = set.asked @ turn
    program = os.path.abspath(program)
    ports = [free_port(), free_port()]
    os.makedirs(home, exist_ok=True)
    shutil.rmtree(home + "/config", ignore_errors=True)
    shutil.copytree(program + "/config", home + "/config")
    heap = os.environ.get("HEAP", "4g")
    with open(home + "/config/jvm.options.d/heap.options", "w") as f:
        f.write(f"-Xms{heap}\n-Xmx{heap}\n")
    with open(home + "/config/elasticsearch.yml", "w") as f:
        f.write(f"discovery.type: single-node\nhttp.port: {ports[0]}\ntransport.port: {ports[1]}\npath.data: {home}/data\npath.logs: {home}/logs\n"
                "xpack.security.enabled: false\nxpack.ml.enabled: false\ningest.geoip.downloader.enabled: false\ncluster.routing.allocation.disk.threshold_enabled: false\n")
    process = subprocess.Popen([program + "/bin/elasticsearch"], stdout=open(home + "/log", "w"), stderr=subprocess.STDOUT,
                               env={**os.environ, "ES_PATH_CONF": home + "/config", "ES_JAVA_HOME": program + "/jdk", "AWS_EC2_METADATA_DISABLED": "true"})
    client = Client(ports[0])
    try:
        while True:
            try:
                client.ask("GET", "/_cluster/health?wait_for_status=yellow&timeout=60s")
                break
            except OSError:
                if process.poll() is not None:
                    raise SystemExit(open(home + "/log").read()[-3000:])
                time.sleep(0.5)
        if not client.ask("GET", "/_cat/indices/docs*?format=json"):
            client.ask("PUT", "/docs", orjson.dumps({"settings": {"number_of_shards": 1, "number_of_replicas": 0}, "mappings": {"properties": {"v": {"type": "dense_vector", "dims": WIDTH}}}}))
        client.ask("POST", "/docs/_open")
        client.ask("POST", "/docs/_refresh")

        def send(at):
            """`create` leaves alone what's there already, from before a stop."""
            rows = (np.asarray(set.rows[at:at + 1000], "f4") @ turn).astype(">f4")
            body = b"".join(b'{"create":{"_id":"%d"}}\n{"v":"%s"}\n' % (at + i, base64.b64encode(r.tobytes())) for i, r in enumerate(rows))
            a = Client(ports[0]).ask("POST", "/docs/_bulk?filter_path=items.*.status,items.*.error.reason", body, "application/x-ndjson")
            if wrong := [x for x in a["items"] if x["create"]["status"] not in (201, 409)]:
                raise SystemExit(str(wrong[0]))
            return at + len(rows)
        begin = max(0, client.ask("GET", "/docs/_count")["count"] // 1000 - 20) * 1000
        with ThreadPoolExecutor(4) as pool:
            for at in pool.map(send, range(begin, count, 1000)):
                if at % 100_000 == 0:
                    print(f"{at:,} rows", flush=True)
        client.ask("POST", "/docs/_refresh")
        calm = 0
        while calm < 5:
            time.sleep(2)
            state = client.ask("GET", "/docs/_stats/merge,segments")["_all"]["primaries"]
            calm = calm + 1 if state["merges"]["current"] == 0 else 0
        chosen = client.ask("GET", "/docs/_mapping/field/v?include_defaults=true")["docs"]["mappings"]["v"]["mapping"]["v"]["index_options"]
        found.about(version=client.ask("GET", "/")["version"]["number"], documents=client.ask("GET", "/docs/_count")["count"], segments=state["segments"]["count"], kind=json.dumps(chosen))

        def way(name, originals, **more):
            def ask(i):
                a = client.ask("POST", "/docs/_search?request_cache=false", orjson.dumps({"knn": {"field": "v", "query_vector": asked[i], **more}, "size": WANTED, "_source": False, "profile": True}, option=orjson.OPT_SERIALIZE_NUMPY))
                return [int(h["_id"]) for h in a["hits"]["hits"]], sum(k.get("vector_operations_count", 0) for s in a["profile"]["shards"] for k in s["dfs"]["knn"])
            # In bytes: a bit for each number with what belongs to it, and the originals in full.
            return found.way(name, lambda seen: seen * 64 + originals * WIDTH * 4, ask, set)
        # Since 9.3 a walk along its graph ends early by itself. How many candidates are asked for then says little.
        for early in (True, False):
            client.ask("POST", "/docs/_close")
            client.ask("PUT", "/docs/_settings", json.dumps({"index.dense_vector.hnsw_enable_early_termination": early}))
            client.ask("POST", "/docs/_open")
            client.ask("GET", "/_cluster/health/docs?wait_for_status=yellow&timeout=60s")
            if early:
                way("as it comes", 60)
            for originals in (60, 200, 1000, 2000):
                for candidates in (100, 300, 1000, 3000, 10000):
                    if candidates >= originals and way(f"{candidates} candidates, {originals} in full" + ", no early end" * (not early), originals, k=WANTED, num_candidates=candidates, rescore_vector={"oversample": originals / WANTED}) >= TARGET:
                        break
    finally:
        process.terminate()
        process.wait()
    show(found.known)


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("make", "graph", "meilisearch", "sic", "elasticsearch", "show"):
        raise SystemExit(__doc__)
    what, folder, *rest = sys.argv[1:]
    if what == "show":
        for file in sorted(glob.glob(folder + "/found.*.json")):
            show(json.load(open(file)))
    elif what == "make":
        make(folder, int(rest[0]), rest[1:])
    else:
        {"graph": graph, "meilisearch": meilisearch, "sic": lambda *a: meilisearch(*a, "sic"), "elasticsearch": elasticsearch}[what](folder, int(rest[0]), *rest[1:])
