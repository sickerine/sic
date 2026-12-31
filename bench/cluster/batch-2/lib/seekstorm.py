#!/usr/bin/env python3
"""sic against SeekStorm on the same words of the same papers, ten hits with their ids, ranked by BM25, every match counted.

    seekstorm.py run OUT WORK TURNS SECONDS MINUTES FILE...
    seekstorm.py show OUT

SeekStorm is set up as its author advises: one part for each core that it gets, every kind of ready pairs, its list of common English words,
`Adaptive` with one who asks and `Tokio` with sixteen. With one core it has one part. Its default pairs are loaded too, for size and work only.
Title, abstract and authors are one field there, and it gets sic's own words, for its own splitting would find other papers. It keeps only the
ids, sic the whole papers. sic is asked at /ask, without word forms, typos or beginnings, as SeekStorm has none in the search.

First every question is asked of both: the totals have to be the same, and it's told how many aren't. Then they take turns, with new servers.
`any, not counted` is the only kind that isn't the same work: SeekStorm counts nothing there, and sic up to 1,000.
"""
import base64, hashlib, json, multiprocessing, os, random, re, shutil, signal, statistics, subprocess, sys, threading, time
import capacity, engines
from engines import Http, now

COMMON = "the of and in a for with on to study analysis effect using based".split()
PHRASES = ["quality of life", "standard of care", "point of care", "end of life", "level of evidence", "in this study", "in this paper", "this paper presents", "we present a", "a case of",
           "a study of", "an analysis of", "health related quality of life", "of the", "in vitro", "in vivo", "in situ", "ex vivo", "the effect of", "the effects of", "the impact of", "the role of",
           "the use of", "the use of the", "on the other hand", "in addition to", "as well as", "in order to", "the results of the study", "results of this study", "the development of the",
           "the analysis of the", "the structure of the"]
KINDS = ["word", "all", "any", "phrase", "common phrase", "not", "their all", "their any", "their phrase", "any, not counted"]
WAYS = {"one asks": 1, "one asks, one core": 1, "16 ask": 16}
PROGRAM, WORDS, THEIRS = (os.path.abspath(engines.PROGRAMS + x) for x in ("/seekstorm_server", "/words", "/their-questions.txt"))

# Whatever else SeekStorm takes for a space, as JSON has it. In sic's words it's no end: papers have `di\u000berent`, with a tab for a lost `ff`.
SPACES = re.compile(rb"(?i: |\\[tfr]|\\u00(?:09|0b|0c|0d|85|a0)|\\u(?:1680|200[0-9a]|202[89f]|205f|3000))|\xc2[\x85\xa0]|\xe1\x9a\x80|\xe2\x80[\x80-\x8a\xa8\xa9\xaf]|\xe2\x81\x9f|\xe3\x80\x80")


def opened(file):
    unpack = {"gz": ["gzip", "-dc"], "zst": ["zstd", "-dcq"]}.get(file.rsplit(".", 1)[1], ["cat"])
    # From its input, since neither unpacks a link by name.
    with open(file, "rb") as packed:
        return subprocess.Popen(unpack, stdin=packed, stdout=subprocess.PIPE)


def split(job):
    """sic's words of a file's papers. A dot stands where words aren't neighbours; one is enough, as SeekStorm counts each as a word."""
    file, out = job
    source, n = opened(file), 0
    p = subprocess.Popen([WORDS, "words", "title", "abstract", "authorships.author.display_name"], stdin=source.stdout, stdout=subprocess.PIPE)
    with open(out, "wb") as f:
        for line in p.stdout:
            if not line.startswith(b'{"text":"'):
                raise RuntimeError(line[:200])
            text = line[9:line.index(b'","title_words":"')].replace(b"\\n", b"\n")
            at = line.index(b'","id":"') + 8
            f.write(b'{"id":"' + line[at:line.index(b'"', at)] + b'","text":"' + re.sub(rb"(?: \.)+(?= |$)", b" .", SPACES.sub(b"_", text).replace(b"\n", b" ")).strip() + b'"}\n')
            n += 1
    if p.wait():
        raise RuntimeError(f"the words of {file} failed")
    return n


class Storm(engines.Engine):
    name, tells, parts, pairs = "seekstorm", ("/api/v1/live", r"(\d+\.\d+\.\d+)"), None, 15

    def command(self):
        return [PROGRAM, f"index_path={self.data}", f"ingest_path={self.folder}", "local_ip=127.0.0.1", f"local_port={self.port}", f"force_shard_number={self.parts or engines.CORES}"]

    def up(self):
        try:
            if self.http.raw("GET", "/api/v1/live")[0] != 200:
                return False
        except OSError:
            return False
        if os.path.exists(self.folder + "/key"):
            self.key(open(self.folder + "/key").read())
        return True

    def key(self, key):
        self.headers = {"apikey": key}
        self.http = Keyed(self.port, self.headers)

    def setup(self):
        master = Keyed(self.port, {"apikey": base64.b64encode(hashlib.sha256(b"1234").digest()).decode()})
        key = master.ask("POST", "/api/v1/apikey", {"indices_max": 10, "indices_size_max": 10 ** 12, "documents_max": 10 ** 9, "operations_max": 10 ** 12, "rate_limit": None}).decode()
        with open(self.folder + "/key", "w") as f:
            f.write(key)
        self.key(key)
        said = self.http.ask("POST", "/api/v1/index", {
            "schema": [{"field": "id", "field_type": "Text", "store": True, "index_lexical": False}, {"field": "text", "field_type": "Text", "store": False, "index_lexical": True, "longest": True}],
            "index_config": {"index_name": "docs", "lexical_similarity": "Bm25f", "tokenizer": "Whitespace", "stemmer": "None", "stop_words": "None", "frequent_words": "English",
                             "ngram_indexing": self.pairs, "document_compression": "Snappy", "access_type": "Mmap", "parallel_search": "Adaptive"}})
        if said != b"0":
            raise RuntimeError(f"the index is {said!r} instead of 0")

    def load(self, files, words, count):
        lock, left = threading.Lock(), iter([(f, part) for f in words for part in [None]])
        failed = []

        def send():
            http = Keyed(self.port, self.headers)
            while not failed:
                with lock:
                    job = next(left, None)
                if not job:
                    return
                with open(job[0], "rb") as f:
                    while part := f.readlines(10 << 20):
                        status, said = http.raw("POST", "/api/v1/index/0/doc", b"[" + b",".join(x.rstrip() for x in part) + b"]")
                        if status != 200 or b"Err" in said:
                            failed.append(f"{status} {said[:300]!r}")
                            return
        senders = [threading.Thread(target=send) for _ in range(8)]
        [t.start() for t in senders], [t.join() for t in senders]
        if failed:
            raise RuntimeError(failed[0])
        until = now() + 600
        while self.found() < count:
            if now() > until:
                raise RuntimeError(f"only {self.found()} of {count} papers are in after ten minutes")
            time.sleep(0.1)
        # Only this writes the last ones to the disk.
        self.http.ask("PATCH", "/api/v1/index/0", b"")

    def settle(self, until):
        return {}

    def found(self):
        return self.http.ask("GET", "/api/v1/index/0")["indexed_doc_count"]

    def spread(self, how):
        """How a search is spread over the parts stands in a file of the index."""
        changed = 0
        for d, _, files in os.walk(self.data):
            for f in files:
                if f == "index.json":
                    path = os.path.join(d, f)
                    text, n = re.subn(r'("parallel_search"\s*:\s*)"\w+"', rf'\1"{how}"', open(path).read())
                    with open(path, "w") as g:
                        g.write(text)
                    changed += n
        if not changed:
            raise RuntimeError("no place says how a search is spread")

    path = "/api/v1/index/0/query"

    def request(self, kind, w):
        # A phrase is asked by its kind and without quotes: this version's server refuses a quote inside of JSON.
        body = {"query": " ".join(x.replace(" ", "_") for x in w), "length": 10, "result_type": "Topk" if kind == "any, not counted" else "TopkCount", "query_type_default": "Intersection",
                "return_documents": {"fields": ["id"], "highlights": [], "distance_fields": []}}
        if "any" in kind:
            body["query_type_default"] = "Union"
        elif "phrase" in kind:
            body["query_type_default"] = "Phrase"
        elif kind == "not":
            body |= {"query": f"{w[0]} -{w[1]}", "query_type_default": "Union"}
        return body

    def told(self, data):
        a = json.loads(data)
        return a["count_total"], {str(d["id"]) for d in a["documents"]}


class One(Storm):
    parts = 1


class Usual(Storm):
    pairs = 9


class Keyed(Http):
    def __init__(self, port, headers):
        super().__init__(port)
        self.headers = headers

    def raw(self, method, path, body=None, kind="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body)
        if not self.connection:
            super().raw("GET", "/api/v1/live")
        self.connection.request(method, path, body, {"Content-Type": kind, **self.headers} if body is not None else self.headers)
        answer = self.connection.getresponse()
        return answer.status, answer.read()


class Ours(capacity.Sic):
    headers, path = {}, "/indexes/docs/ask"

    def command(self):
        return [*super().command(), "--experimental-ask"]

    def setup(self):
        self.task(self.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        self.task(self.http.ask("PATCH", "/indexes/docs/settings", {"searchableAttributes": engines.SEARCHED, "pagination": {"maxTotalHits": 1 << 30}, "searchCutoffMs": 60_000}))

    def load(self, files, words, count):
        for file in files:
            with opened(file) as p:
                while part := p.stdout.readlines(capacity.UPLOAD):
                    task = self.http.ask("POST", "/indexes/docs/documents", b"".join(part), "application/x-ndjson")["taskUid"]
        engines.follow(self.http, task)

    def limit(self, kind):
        self.task(self.http.ask("PATCH", "/indexes/docs/settings", {"pagination": {"maxTotalHits": 1000 if kind == "any, not counted" else 1 << 30}}))

    def request(self, kind, w):
        body = {"wordForms": False, "limit": 10, "attributesToRetrieve": ["id"]}
        if "phrase" in kind:
            return {**body, "boolean": '"' + " ".join(w) + '"'}
        if kind == "not":
            return {**body, "boolean": f"{w[0]} NOT {w[1]}"}
        return {**body, "q": " ".join(w), "matchingStrategy": "last" if "any" in kind else "all"}

    def told(self, data):
        a = json.loads(data)
        return a["estimatedTotalHits"], {str(h["id"]) for h in a["hits"]}


SIDES = {"seekstorm": Storm, "seekstorm-one-part": One, "seekstorm-default-pairs": Usual, "sic": Ours}


def questions(file):
    chance, titles = random.Random(7), []
    with opened(file) as p:
        for line in p.stdout:
            words = re.findall(r"[a-z]{2,}", (json.loads(line).get("title") or "").lower())
            if len(words) >= 5 and json.loads(line)["title"].isascii():
                titles.append(re.sub(r"[^a-z ]", " | ", json.loads(line)["title"].lower()))
            if len(titles) == 5000:
                break
        p.kill()
    asked = []
    while len(asked) < 200:
        run = [r.split() for r in chance.choice(titles).split("|") if len(r.split()) >= 2]
        if run and all(len(w) > 1 for w in run[0]):
            n, w = chance.randint(2, 5), max(run, key=len)
            at = chance.randrange(max(1, len(w) - n + 1))
            asked.append(w[at:at + n])
    out = {"word": [[chance.choice(w)] for w in asked], "all": [w[:4] for w in asked], "any": [w[:4] for w in asked], "phrase": asked,
           "common phrase": [p.split() for p in PHRASES], "not": [[max(w, key=len), chance.choice(COMMON)] for w in asked], "any, not counted": [w[:4] for w in asked]}
    for q in map(json.loads, open(THEIRS)):
        kind = {"intersection": "their all", "union": "their any", "phrase": "their phrase"}.get(q["tags"][0])
        w = q["query"].replace("+", "").replace('"', "").split()
        if kind and all(re.fullmatch("[a-z0-9]+", x) for x in w):
            out.setdefault(kind, []).append(w)
    return out


def asking(port, headers, path, bodies, seed, seconds, cores, whole, ready, out):
    """Asks all questions in a new order again and again. With `whole` it ends only after the last, so that each counts as often as any other."""
    try:
        os.sched_setaffinity(0, cores)
        http, chance, times = Keyed(port, headers), random.Random(seed), [[] for _ in bodies]
        http.raw("POST", path, bodies[0])
        ready.wait()
        until = now() + seconds
        while now() < until:
            for i in chance.sample(range(len(bodies)), len(bodies)):
                if not whole and now() >= until:
                    break
                began = now()
                status, data = http.raw("POST", path, bodies[i])
                times[i].append((now() - began) * 1000)
                if status != 200:
                    raise RuntimeError(f"{status} {data[:300]!r}")
        out.put(times)
    except BaseException as e:
        out.put(repr(e))


def started(name, folder, server):
    side = SIDES[name](folder)
    capacity.on(side, server)
    return side


def warm(side, asked):
    for d, _, files in os.walk(side.data):
        for f in files:
            subprocess.run(["cat", os.path.join(d, f)], stdout=subprocess.DEVNULL)


def check(work, asked, server):
    """Totals and hits of every question, both engines at once."""
    out = {}
    for other in ("seekstorm", "seekstorm-one-part"):
        ours, theirs = started("sic", f"{work}/sic", server), started(other, f"{work}/{other}", server)
        try:
            for kind in KINDS[:-1]:
                apart, shared, full = [], 0, 0
                for w in asked[kind]:
                    (a, mine), (b, hits) = (s.told(s.http.raw("POST", s.path, s.request(kind, w))[1]) for s in (ours, theirs))
                    apart += [[" ".join(w), a, b]] * (a != b)
                    shared, full = shared + len(mine & hits), full + max(len(mine), len(hits))
                out[f"{other}, {kind}"] = {"asked": len(asked[kind]), "totals apart": len(apart), "first": apart[:5], "hits shared": round(shared / max(full, 1), 3)}
        finally:
            ours.stop(), theirs.stop()
    return out


def race(name, folder, way, asked, server, people_, seed, seconds):
    side = SIDES[name](folder)
    if name != "sic":
        side.spread("Tokio" if WAYS[way] > 1 else "Adaptive")
    capacity.on(side, server)
    out, spawn = {}, multiprocessing.get_context("spawn")
    try:
        warm(side, asked)
        bare = []
        for _ in range(300):
            began = now()
            side.http.raw("GET", "/api/v1/live" if name != "sic" else "/health")
            bare.append((now() - began) * 1000)
        for kind in KINDS:
            if name == "sic":
                side.limit(kind)
            bodies = [json.dumps(side.request(kind, w)) for w in asked[kind]]
            for b in bodies:
                side.http.raw("POST", side.path, b)
            many = WAYS[way]
            ready, told = spawn.Barrier(many + 1), spawn.Queue()
            own = [spawn.Process(target=asking, args=(side.port, side.headers, side.path, bodies, seed + i, seconds, people_, many == 1, ready, told)) for i in range(many)]
            [p.start() for p in own]
            ready.wait(60)
            before, began = side.look(False), now()
            found = [told.get(timeout=600) for _ in own]
            took, after = now() - began, side.look(False)
            [p.join() for p in own]
            if wrong := [f for f in found if isinstance(f, str)]:
                raise RuntimeError(wrong[0])
            n = sum(len(t) for f in found for t in f)
            out[kind] = {"a second": round(n / took, 1), **{k: (after[k] - before[k]) / n for k in ("instructions", "cpu", "read") if k in after},
                         "ms": [round(statistics.median(t), 4) for t in found[0]] if many == 1 else None}
        return {"kinds": out, "bare": round(statistics.median(bare), 3), "memory": side.most["memory"], "version": side.version}
    finally:
        side.stop()


def run(out, work, turns, seconds, minutes, files):
    end, result, work = now() + minutes * 60, {"planned": turns, "loads": {}, "turns": []}, os.path.abspath(work)
    server, people_ = capacity.cores()
    engines.CORES = len(server)
    # One core with both its threads.
    first = min(server)
    try:
        beside = open(f"/sys/devices/system/cpu/cpu{first}/topology/thread_siblings_list").read()
        one = {int(c) for part in beside.strip().split(",") for c in range(int(part.split("-")[0]), int(part.split("-")[-1]) + 1)} & server
    except OSError:
        one = {first}
    result["processors"] = [len(server), len(one), len(people_)]

    def keep():
        with open(out + ".new", "w") as f:
            json.dump(result, f, indent=1)
        os.replace(out + ".new", out)
    os.makedirs(work + "/words")
    words = [f"{work}/words/{i:04}" for i in range(len(files))]
    with multiprocessing.Pool(len(os.sched_getaffinity(0)) // 2 or 1) as pool:
        count = sum(pool.map(split, zip(files, words), 1))
    asked = questions(files[0])
    print(f"{count:,} papers split, questions {({k: len(v) for k, v in asked.items()})}", flush=True)
    for name in ("seekstorm-default-pairs", "seekstorm", "seekstorm-one-part", "sic"):
        folder = f"{work}/{name}"
        os.makedirs(folder)
        side = started(name, folder, server)
        try:
            side.setup()
            before, began = side.look(), now()
            side.load(files, words, count)
            ready = now()
            more = side.settle(now() + 1800)
            after = side.look()
            result["loads"][name] = {"version": side.version, "papers": side.found(), "searchable": round(ready - began), "settled": round(now() - began), "disk": after["disk"],
                                     **{k: after[k] - before[k] for k in ("instructions", "cpu", "written") if k in after}, "memory": side.most["memory"], **more}
        finally:
            side.stop()
        keep()
        if name == "seekstorm-default-pairs":
            shutil.rmtree(folder)
    shutil.rmtree(work + "/words")
    result["check"] = check(work, asked, server)
    keep()
    for t in range(turns):
        for way in WAYS:
            for name in ("sic", "seekstorm")[:: -1 if t % 2 else 1]:
                if now() > end - 300:
                    continue
                alone = way == "one asks, one core"
                folder = f"{work}/{name}" + "-one-part" * (alone and name != "sic")
                got = race("seekstorm-one-part" if alone and name != "sic" else name, folder, way, asked, one if alone else server, people_, 100 * t, seconds)
                result["turns"].append({"engine": name, "way": way, "turn": t, **got})
                keep()
    shutil.rmtree(work)


def show(file):
    r = json.load(open(file))
    print("processors for the server, for one core, for those who ask:", r["processors"])
    for name, l in r["loads"].items():
        print(f"{name:32}{l['version']:>22}{l['papers']:12,} papers, searchable {l['searchable']} s, {l.get('instructions', 0) / 1e12:.2f} T instructions, {l['disk'] / 1e9:.2f} GB on disk, {l['memory'] / 1e9:.1f} GB of memory")
    wrong = [f"{k}: {v['totals apart']} of {v['asked']} totals differ, SeekStorm's last: {v['first'][:2]}" for k, v in r.get("check", {}).items() if v["totals apart"]] + ["the totals weren't compared"] * ("check" not in r)
    missing = [f"{w}, {n}" for w in WAYS for n in ("sic", "seekstorm") if sum(t["way"] == w and t["engine"] == n for t in r["turns"]) < r["planned"]]
    for way in WAYS:
        got = {n: [t for t in r["turns"] if t["way"] == way and t["engine"] == n] for n in ("seekstorm", "sic")}
        if not all(got.values()):
            continue
        print(f"\n{way}, turns {[len(g) for g in got.values()]}\n{'':20}" + (f"{'answers/s SeekStorm':>21}{'sic':>9}" if WAYS[way] > 1 else f"{'typical ms SeekStorm':>21}{'sic':>9}{'slow SeekStorm':>16}{'sic':>9}") + f"{'M instr. SeekStorm':>20}{'sic':>9}")
        for kind in KINDS:
            line = f"{kind:20}"
            if WAYS[way] > 1:
                line += "".join(f"{statistics.median(t['kinds'][kind]['a second'] for t in g):{w},.0f}" for g, w in zip(got.values(), (21, 9)))
            else:
                each = [sorted(statistics.median(x) for x in zip(*(t["kinds"][kind]["ms"] for t in g))) for g in got.values()]
                line += "".join(f"{e[len(e) * q // 100]:{w}.2f}" for q, ws in ((50, (21, 9)), (95, (16, 9))) for e, w in zip(each, ws))
            print(line + "".join(f"{statistics.median(t['kinds'][kind].get('instructions', 0) for t in g) / 1e6:{w}.2f}" for g, w in zip(got.values(), (20, 9))))
    if missing:
        print("\nINCOMPLETE, turns are missing: " + "; ".join(missing))
    if wrong:
        print("\nWRONG: " + "; ".join(wrong) + ". The times don't count before the reason is known.")
    elif not missing:
        print("\nRIGHT: every total is the same")
    sys.exit(1 if wrong else 3 if missing else 0)


if __name__ == "__main__":
    if sys.argv[1] == "show":
        show(sys.argv[2])
    else:
        run(sys.argv[2], sys.argv[3], int(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6]), sys.argv[7:])
