#!/usr/bin/env python3
"""Elasticsearch against sic on many records of OpenAlex, with the same words, the same scores and the same records.

    race.py questions FILE...                    make WORK/questions.json from the titles in FILE
    race.py long WORDS FILE...                   make WORK/questions.json from the abstracts, WORDS words each, as if pasted
    race.py load elastic|plain|sic FILE...       load files (lines of JSON, also packed as .zst or .gz)
    race.py merge elastic|plain                  make one segment of it
    race.py check elastic|plain                  compare its answers with those of sic
    race.py warm|cold|many elastic|plain|sic     search times, one question at a time or, with `many`, 16
    race.py once elastic|plain|sic FIRST         counting filters that never come again, with one client and with 16. FIRST is
                                                 the first filter to use, 0 or what an earlier run says is next

`elastic` gets each record with sic's own words for it as `text`, those of the title also as `title_words`, at the places sic
gives them, so that both sides find and score the same. `plain` gets the records as they are and splits them itself. Both stay
the way Elasticsearch leaves them until `merge`, which needs room for the index a second time. The words of `plain` aren't quite
those of sic, so for questions with words `check` says how far the totals are apart.
sic answers over HTTP, except for what it can't do there yet: scores as Lucene has them come from the program that
bench/bm25/build.sh makes, without HTTP.

WORK, SIC and LUCENE in the environment are the folder to work in and the two programs. MEMORY (bytes), HEAP (such as 4g),
CLIENTS, BULK (megabytes) and SETTINGS (JSON, for the index of Elasticsearch) change how it's run. With ROOM (gigabytes)
Elasticsearch gets nothing new while it takes more than that and still merges. With RECORDS=papers the records are those that
bench/papers.json describes. Linux, as root or with LOOSE=1, see machine.py. Results go to WORK/results.json.

After a stop, `load elastic|plain` with the same files goes on with those that weren't taken in whole. Its times are
those of the last run. If Elasticsearch was killed, a few seconds are lost, which the number of records tells.
"""
import atexit, http.client, json, math, multiprocessing, os, random, signal, statistics, subprocess, sys, threading, time
import machine
from engines import Elasticsearch, Http, Sic, marked

WORK = os.environ.get("WORK", os.path.expanduser("~/.cache/sic/work/engines/race"))
LUCENE = os.environ.get("LUCENE", os.path.expanduser("~/.cache/sic/work/engines/lucene/lucene"))
HEAP, CLIENTS, BULK = os.environ.get("HEAP", "4g"), int(os.environ.get("CLIENTS", 8)), int(os.environ.get("BULK", 10)) << 20
ROOM = float(os.environ.get("ROOM", 0)) * 1e9
PAPERS = os.environ.get("RECORDS") == "papers"
if PAPERS:
    YEAR, OPEN, CITED, FIELD, SOURCE, AUTHOR = "year", "open_access", "citations", "fields", "venue", "authors"
    FILTERABLE = [YEAR, OPEN, CITED, FIELD, "doi", SOURCE, AUTHOR]
    # Two fields with few values, and some of them to filter by.
    KIND, OTHER = (FIELD, ["Medicine", "Biology", "Chemistry", "Engineering"]), (FIELD, ["Computer Science", "Physics", "Psychology", "Art", "History"])
else:
    YEAR, TYPE, LANGUAGE, OPEN, CITED = "publication_year", "type", "language", "open_access.is_oa", "cited_by_count"
    FIELD, SOURCE, AUTHOR = "primary_topic.field.display_name", "primary_location.source.display_name", "authorships.author.display_name"
    FILTERABLE = [YEAR, TYPE, LANGUAGE, OPEN, CITED, FIELD, "doi", SOURCE, AUTHOR]
    KIND, OTHER = (TYPE, ["article", "book-chapter", "dataset", "preprint"]), (LANGUAGE, ["en", "de", "fr", "es", "pt"])
SEARCHABLE = ["title", "abstract", AUTHOR]
WORDS = [LUCENE, "words", *SEARCHABLE]

# What is asked: which words count, if any, and what is wanted. The first six are ranked by BM25.
ROWS = {
    "any": {"any": True, "top": True}, "all": {"any": False, "top": True},
    "any, total": {"any": True, "top": True, "total": True}, "all, total": {"any": False, "top": True, "total": True},
    "any, filter": {"any": True, "top": True, "filter": True}, "all, filter": {"any": False, "top": True, "filter": True},
    "words: total": {"any": False, "total": True}, "words: sorted": {"any": False, "sort": True},
    "words: grouped": {"any": False, "groups": [KIND[0], YEAR]},
    "filter: total": {"filter": True, "total": True}, "filter: sorted": {"filter": True, "sort": True},
    "groups: types and years": {"groups": [KIND[0], YEAR]}, "groups: sources": {"groups": [SOURCE]}, "groups: authors": {"groups": [AUTHOR]},
}


class Refused(Exception):
    """An answer that isn't one, such as running out of memory."""


def opened(file):
    """The lines of a file, unpacked by another process."""
    return subprocess.Popen({".zst": ["zstd", "-dcq"], ".gz": ["gzip", "-dc"]}.get(os.path.splitext(file)[1], ["cat"]) + [file], stdout=subprocess.PIPE)


def split(lines):
    text = subprocess.run(WORDS, input=lines, stdout=subprocess.PIPE, check=True).stdout
    return [[w for w in json.loads(l)["title_words"].split("\n")[:-1] if w != "."] for l in text.split(b"\n")[:-1]]


def make_questions(files):
    """Pieces of 2 to 5 words of titles, and a filter for each. The first 200 are timed, all are checked."""
    chance, titles = random.Random(1), []
    for file in files:
        titles += [t for line in opened(file).stdout if (t := json.loads(line).get("title")) and t.isascii()]
    out, seen = [], set()
    for words in split(b"".join(json.dumps({"title": t}).encode() + b"\n" for t in chance.sample(titles, min(len(titles), 5000)))):
        n = chance.randint(2, 5)
        if len(words) < n or not all(w.isalnum() for w in words):
            continue
        at = chance.randint(0, len(words) - n)
        words = words[at:at + n]
        if tuple(words) in seen:
            continue
        seen.add(tuple(words))
        out.append({"words": words, "filter": chance.choice([
            [(YEAR, ">=", chance.randint(1980, 2024)), (KIND[0], "=", chance.choice(KIND[1]))],
            [(OPEN, "=", chance.random() < 0.5), (OTHER[0], "=", chance.choice(OTHER[1])), (CITED, ">=", chance.choice([1, 5, 10, 50]))],
            [(YEAR, ">=", chance.randint(1980, 2024)), (CITED, ">=", chance.choice([1, 5, 10, 50]))]])})
    json.dump(out[:1000], open(WORK + "/questions.json", "w"), indent=1)
    print(len(out[:1000]), "questions")


def make_long_questions(count, files):
    """The words of abstracts, one abstract after another, until there are `count`. Each word is there once: of a word that comes
    again Elasticsearch counts every time for the share of the words that a record needs, sic only one."""
    chance, texts, out = random.Random(1), [], []
    for file in files:
        texts += [a for line in opened(file).stdout if (a := json.loads(line).get("abstract"))]
    chance.shuffle(texts)
    words = {}
    for part in split(b"".join(json.dumps({"title": t}).encode() + b"\n" for t in texts)):
        words |= dict.fromkeys(w for w in part if w.isascii() and w.isalnum())
        if len(words) >= count:
            out.append({"words": list(words)[:count], "filter": []})
            words = {}
        if len(out) == 200:
            break
    json.dump(out, open(WORK + "/questions.json", "w"), indent=1)
    print(len(out), "questions")


def new_filters(count):
    """Filters that all differ: years, citations and mostly one more. Their parts do come again, most of all the years."""
    chance, seen = random.Random(2), set()
    while len(seen) < count:
        years = sorted(chance.randint(1980, 2024) for _ in range(2))
        some = [(YEAR, "TO", years), (CITED, ">=", round(1000 ** chance.random()))] + chance.choice([
            [], [(KIND[0], "=", chance.choice(KIND[1]))], [(OTHER[0], "=", chance.choice(OTHER[1]))], [(OPEN, "=", chance.random() < 0.5)]])
        if (name := json.dumps(some)) not in seen:
            seen.add(name)
            yield {"words": [], "filter": some}


def keep(name, what):
    """What was measured. Each result has the version that gave it, see `marked`."""
    path = WORK + "/results.json"
    all = json.load(open(path)) if os.path.exists(path) else {}
    all.setdefault(name, {}).update(what)
    json.dump(all, open(path, "w"), indent=1)


class Elastic(Elasticsearch):
    ranks = True
    kind = "elastic"

    def __init__(self):
        super().__init__("openalex", f"{WORK}/{self.kind}")
        open(self.folder + "/config/jvm.options.d/heap.options", "w").write(f"-Xms{HEAP}\n-Xmx{HEAP}\n")

    def fields(self):
        """Words that end in an end of line each, some with spaces in them, and dots where there is none."""
        return {f: {"type": "text", "analyzer": "lines"} for f in ("text", "title_words")}, {"excludes": ["text", "title_words"]}

    def setup(self):
        text, source = self.fields()
        for f in FILTERABLE:
            *way, last = f.split(".")
            at = text
            for w in way:
                at = at.setdefault(w, {"properties": {}})["properties"]
            kind = {YEAR: "integer", CITED: "integer", OPEN: "boolean"}.get(f, "keyword")
            # sic takes names that differ in their capitals for one, like Meilisearch.
            at[last] = {**at.get(last, {}), "type": kind, **({"normalizer": "lowercase"} if kind == "keyword" else {})}
        self.names(text)
        self.http.ask("PUT", "/docs", {
            "settings": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "-1", "codec": "best_compression",
                         "translog.durability": "async", "translog.flush_threshold_size": "2gb", **json.loads(os.environ.get("SETTINGS", "{}")),
                         "analysis": {"tokenizer": {"lines": {"type": "char_group", "tokenize_on_chars": ["\n"], "max_token_length": 8191}},
                                      "filter": {"dots": {"type": "stop", "stopwords": ["."]}},
                                      "analyzer": {"lines": {"type": "custom", "tokenizer": "lines", "filter": ["dots"]}}}},
            "mappings": {"dynamic": False, "_source": source, "properties": text}})

    def names(self, properties):
        """Both sides keep the start of the few names that are too long for a term."""
        for f in (SOURCE, AUTHOR, "doi"):
            at = properties
            *way, last = f.split(".")
            for w in way:
                at = at[w]["properties"]
            at[last]["ignore_above"] = 8000

    def lines(self, file):
        """The records of a file as a client sends them."""
        first = opened(file)
        return subprocess.Popen(WORDS, stdin=first.stdout, stdout=subprocess.PIPE).stdout

    def key(self, line):
        if PAPERS:
            return str(json.loads(line)["id"]).encode()
        at = line.index(b'","id":"') + 8
        return line[at:line.index(b'"', at)]

    def send(self, files, go):
        http = Http(self.port)
        for file in iter(files.get, None):
            lines = self.lines(file)
            while part := lines.readlines(BULK):
                go.wait()
                body = b"".join(b'{"index":{"_id":"' + self.key(l) + b'"}}\n' + l for l in part)
                answer = http.raw("POST", "/docs/_bulk?filter_path=errors,items.*.error", body, "application/x-ndjson")
                if answer != (200, b'{"errors":false}'):
                    raise SystemExit(str(answer)[:2000])
            with open(self.folder + "/taken", "a") as f:
                f.write(os.path.basename(file) + "\n")

    def taken(self):
        path = self.folder + "/taken"
        return set(open(path).read().split("\n")[:-1]) if os.path.exists(path) else set()

    def load(self, files):
        files = [f for f in files if os.path.basename(f) not in self.taken()]
        queue, go = multiprocessing.Queue(), multiprocessing.Event()
        for f in files + [None] * CLIENTS:
            queue.put(f)
        go.set()
        clients = [multiprocessing.Process(target=self.send, args=(queue, go), daemon=True) for _ in range(CLIENTS)]
        [c.start() for c in clients]
        while ROOM and any(c.is_alive() for c in clients):
            time.sleep(0.5)
            if sum(machine.sizes(self.files()).values()) < ROOM:
                go.set()
                continue
            go.clear()
            self.quiet()
            go.set()
        [c.join() for c in clients]
        if any(c.exitcode for c in clients):
            raise SystemExit("a client failed")

    def segments(self):
        return len(self.http.ask("GET", "/_cat/segments/docs?format=json"))

    def quiet(self):
        """Waits for the merges Elasticsearch starts by itself."""
        self.http.ask("POST", "/docs/_flush?force=true&wait_if_ongoing=true")
        while self.http.ask("GET", "/docs/_stats/merge")["_all"]["total"]["merges"]["current"]:
            time.sleep(0.2)
        # Until then the files of merged segments stay, for searches that could still need them and to start again from.
        self.refresh()
        self.http.ask("POST", "/docs/_flush?force=true&wait_if_ongoing=true")

    def words(self, q):
        return {"query": "\n".join(q["words"]) + "\n"}

    def request(self, row, q, tell=False):
        """The path and body for a question. With `tell` the answer has keys, scores and a total."""
        body, parts = {"size": 0 if "groups" in row else 10, "track_total_hits": bool(row.get("total") or tell)}, {}
        if "any" in row:
            share = {"minimum_should_match": f"{row['share']}%"} if "share" in row else {}
            match = {"match": {"text": {**self.words(q), "operator": "or" if row["any"] else "and", **share}}}
            parts["must" if row.get("top") else "filter"] = [match]
        if row.get("filter"):
            parts.setdefault("filter", []).extend({"range": {f: {"gte": v}}} if op == ">=" else {"range": {f: {"gte": v[0], "lte": v[1]}}} if op == "TO" else {"term": {f: v}} for f, op, v in q["filter"])
        body["query"] = {"bool": parts} if parts else {"match_all": {}}
        if row.get("sort"):
            body["sort"] = [{CITED: "desc"}]
        if "groups" in row:
            body["aggs"] = {f: {"terms": {"field": f, "size": 100}} for f in row["groups"]}
        if row.get("total") and not row.get("top"):
            body["size"] = 0
        if tell:
            body["_source"] = [CITED]
        return "POST", "/docs/_search?request_cache=false", json.dumps(body)

    def told(self, row, data):
        """What an answer says, in the same shape for both sides: total, what the hits are ranked by, keys, groups."""
        a = json.loads(data)
        by = [h["sort"][0] if "sort" in h else h.get("_score") for h in a["hits"]["hits"]]
        groups = {f: {str(b["key"]): b["doc_count"] for b in v["buckets"]} for f, v in a.get("aggregations", {}).items()}
        return a["hits"]["total"]["value"], by, [h["_id"] for h in a["hits"]["hits"]], groups

    def asker(self):
        http = Http(self.port)

        def ask(row, q):
            request = self.request(row, q)
            began = machine.now()
            status, data = http.raw(*request)
            took = (machine.now() - began) * 1000
            if status != 200:
                raise Refused(data[:500])
            return took
        return ask

    def prepare(self):
        pass


class Plain(Elastic):
    kind = "plain"

    def fields(self):
        copied = lambda: {"type": "text", "index": False, "norms": False, "copy_to": "text"}
        names = {"copy_to": "text"}
        first, *more = AUTHOR.split(".")
        for f in reversed(more):
            names = {"properties": {f: names}}
        return {"text": {"type": "text"}, "title": copied(), "abstract": copied(), first: names}, {}

    def lines(self, file):
        return opened(file).stdout

    def key(self, line):
        return super().key(line) if PAPERS else line[7:line.index(b'"', 7)]

    def words(self, q):
        return {"query": " ".join(q["words"])}


class Ours(Sic):
    """sic over HTTP, and the program that ranks as Lucene does over the same files."""
    kind, program = "sic", os.environ.get("SIC", Sic.program)

    def __init__(self):
        super().__init__("openalex", f"{WORK}/{self.kind}")
        os.makedirs(self.folder, exist_ok=True)

    def setup(self):
        self.wait(self.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        self.wait(self.http.ask("PATCH", "/indexes/docs/settings", {
            "searchableAttributes": SEARCHABLE, "filterableAttributes": FILTERABLE, "sortableAttributes": [YEAR, CITED],
            "rankingRules": ["sort"], "pagination": {"maxTotalHits": 1 << 30},
            "faceting": {"maxValuesPerFacet": 100, "sortFacetValuesBy": {"*": "count"}}}))

    def load(self, files):
        """Eight files wait at most: the server keeps each on disk, unpacked, until it has been taken in."""
        sent = []
        for file in files:
            sent.append(json.loads(self.http.raw("POST", "/indexes/docs/documents", opened(file).stdout, "application/x-ndjson")[1]))
            if len(sent) > 8:
                self.wait(sent[-9])
        self.wait(sent[-1])

    def refresh(self):
        pass

    def quiet(self):
        """Merges go on after the last task."""
        return self.settle()

    def segments(self):
        return sum(f.endswith(".seg") for f in os.listdir(self.store()))

    def store(self):
        return next(d for d, _, files in os.walk(self.data) if "manifest" in files)

    def prepare(self):
        """Lengths and block maxima, which the index doesn't hold yet. They count as part of its files."""
        if not os.path.exists(self.data + "/side"):
            subprocess.run([LUCENE, "prepare", self.store(), self.data + "/side"], check=True)

    def filter(self, q):
        return " AND ".join(f"{f} {v[0]} TO {v[1]}" if op == "TO" else f"{f} {op} {json.dumps(v)}" for f, op, v in q["filter"])

    def request(self, row, q, tell=False):
        body = {"q": " ".join(f'"{w}"' for w in q["words"]) if "any" in row else "", "limit": 10, "matchingStrategy": "all"}
        if row.get("filter"):
            body["filter"] = self.filter(q)
        if row.get("sort"):
            body["sort"] = [CITED + ":desc"]
        if "groups" in row:
            body |= {"facets": row["groups"], "limit": 0}
        if row.get("total") and not row.get("top"):
            body["limit"] = 0
        return "POST", "/indexes/docs/search", json.dumps(body)

    def told(self, row, data):
        a = json.loads(data)
        for h in a["hits"]:
            h["by"] = h[CITED] if row.get("sort") else None
        return a["estimatedTotalHits"], [h["by"] for h in a["hits"]], [str(h["id"]) for h in a["hits"]], a.get("facetDistribution", {})

    def program_asker(self):
        """Starts the program, which answers one question at a time. Asking returns the answer and the time until it was there."""
        p = subprocess.Popen([LUCENE, "answer", self.store(), self.data + "/side", json.dumps(FILTERABLE)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True, preexec_fn=self.group.enter)
        p.stdout.readline()

        def ask(row, q, tell=False):
            p.stdin.write(json.dumps({"text": " ".join(q["words"]), "any": row["any"], "count": bool(row.get("total") or tell), "tell": tell,
                                      "filter": self.filter(q) if row.get("filter") else None}) + "\n")
            began = machine.now()
            p.stdin.flush()
            answer = p.stdout.readline()
            took = (machine.now() - began) * 1000
            return json.loads(answer), took
        return ask

    def asker(self):
        over, inside = super_asker(self), self.program_asker()
        return lambda row, q: inside(row, q)[1] if row.get("top") else over(row, q)


super_asker = Elastic.asker
SIDES = {"elastic": Elastic, "plain": Plain, "sic": Ours}


def load(side, files):
    side.start()
    if side.kind == "sic" or side.http.raw("GET", "/docs")[0] == 404:
        side.setup()
    peak, over = [0], threading.Event()

    def watch():
        while not over.wait(1):
            peak[0] = max(peak[0], sum(machine.sizes(side.files()).values()))
    threading.Thread(target=watch, daemon=True).start()
    began = machine.now()
    side.load(files)
    out = {"files": len(files), "heap": HEAP, "clients": CLIENTS, "bulk": BULK, "settings": os.environ.get("SETTINGS"), "sent": machine.now() - began}
    side.refresh()
    out["searchable"] = machine.now() - began
    out |= {"settled": (side.quiet() or machine.now()) - began, "disk": sum(machine.sizes(side.files()).values()), "cpu": side.group.cpu(), "sent_peak": peak[0]}
    print(json.dumps(out), flush=True)
    if side.kind != "sic":
        out |= {"segments": side.segments(), "records": side.http.ask("GET", "/docs/_count")["count"]}
        side.rest()
        out |= {"rested_disk": sum(machine.sizes(side.files()).values()),
                "usage": side.http.ask("POST", "/docs/_disk_usage?run_expensive_tasks=true")["docs"]}
    over.set()
    out |= {"disk_peak": peak[0], **{k + "_used": v for k, v in side.stop().items()}}
    side.prepare()
    keep(side.kind, marked(side, {f"load {len(files)} files, {CLIENTS} clients, {BULK >> 20} MB, heap {HEAP} {os.environ.get('SETTINGS', '')}".strip(): out}))
    print(json.dumps({k: v for k, v in out.items() if k != "usage"}))


def merge(side):
    side.start()
    # What isn't in the stored record, here the words, makes Elasticsearch keep the whole record a second time, for copies of the
    # index to catch up from. A merge drops that, but not in the first minute.
    time.sleep(70)
    began, used = machine.now(), side.group.cpu()
    Elasticsearch.settle(side)
    out = {"seconds": machine.now() - began, "cpu": side.group.cpu() - used}
    side.rest()
    out |= {"segments": side.segments(), "disk": sum(machine.sizes(side.files()).values()),
            "usage": side.http.ask("POST", "/docs/_disk_usage?run_expensive_tasks=true")["docs"]}
    keep(side.kind, marked(side, {"merge": out}))
    print(json.dumps({k: v for k, v in out.items() if k != "usage"}))


def check(kind):
    """Totals, scores, sort values and counts have to agree; hits that tie at the edge may differ and are counted."""
    asked, out = json.load(open(WORK + "/questions.json")), {}
    ours, theirs = Ours(), SIDES[kind]()
    # Also if something goes wrong on the way.
    atexit.register(ours.stop), atexit.register(theirs.stop)
    ours.start(), theirs.start()
    inside, ok = ours.program_asker(), True
    for name, row in ROWS.items():
        wrong, ties, ratio, near = [], 0, None, []
        for q in asked if "any" in row or "filter" in row else asked[:1]:
            total, by, keys, groups = theirs.told(row, theirs.http.raw(*theirs.request(row, q, True))[1])
            if row.get("top"):
                a = inside(row, q, True)[0]
                mine = a["count"], [s for _, s in a["hits"]], [k for k, _ in a["hits"]], {}
                if by and ratio is None:
                    ratio = by[0] / mine[1][0] if mine[1] else 1
                by = [b / ratio for b in by]
            else:
                mine = ours.told(row, ours.http.raw(*ours.request(row, q, True))[1])
            if kind == "plain" and "any" in row:
                near.append([total, mine[0], len(set(keys) & set(mine[2]))])
                continue
            fine = total == mine[0] and len(by) == len(mine[1]) and all(a == b or (a or 0) and abs(a - b) <= 1e-5 * abs(a) for a, b in zip(by, mine[1]))
            if fine and groups:
                fine = all(sorted(groups[f].values()) == sorted(mine[3][f].values()) for f in groups)
            if fine and by and keys != mine[2]:
                above = {k for k, b in zip(keys, by) if (b or 0) > (by[-1] or 0) * 1.00001}
                fine, ties = above <= set(mine[2]), ties + (set(keys) != set(mine[2]))
            if not fine:
                wrong.append({"question": q, "elastic": [total, by, keys, groups], "sic": mine})
        out[name] = {"asked": len(asked) if "any" in row or "filter" in row else 1, "wrong": len(wrong), "ties": ties, "ratio": ratio, "examples": wrong[:5]}
        if near:
            apart = sorted(abs(a - b) / max(a, b, 1) for a, b, _ in near)
            out[name] = {"asked": len(near), "same_totals": sum(a == b for a, b, _ in near), "apart_p50": apart[len(apart) // 2],
                         "apart_p95": apart[len(apart) * 95 // 100], "elastic": sum(a for a, _, _ in near), "sic": sum(b for _, b, _ in near),
                         "shared_hits": statistics.fmean(n for _, _, n in near)}
        ok = ok and not wrong
        print(name, {k: v for k, v in out[name].items() if k != "examples"}, *map(json.dumps, wrong[:2]), flush=True)
    ours.stop(), theirs.stop()
    keep("check " + kind, {**out, "versions": {"sic": ours.version, kind: theirs.version}})
    sys.exit(not ok)


def summary(times):
    times = sorted(times)
    return {"p50": times[len(times) // 2], "p95": times[len(times) * 95 // 100], "mean": statistics.fmean(times)}


def begin(side):
    side.prepare()
    side.start()
    floor = []
    for _ in range(500):
        began = machine.now()
        side.floor()
        floor.append((machine.now() - began) * 1000)
    return {"start": side.took, "floor": statistics.median(floor)}


def each_row(out, measure):
    """Measures every row and notes those that fail, as they may with little memory."""
    for name, row in ROWS.items():
        try:
            out[name] = measure(row)
            print(f"{name:26} {out[name]['p50']:9.3f} {out[name]['p95']:9.3f} ms", *(f"{k} {v:.0f}" for k, v in out[name].items() if k not in ("p50", "p95", "mean")), flush=True)
        except (Refused, OSError, ValueError, http.client.HTTPException) as e:
            out[name] = {"failed": repr(e)}
            print(f"{name:26} failed: {e!r}", flush=True)
    return out


def warm_up(ask, row, some, limit=30):
    """Asks these questions over and over until their typical time changes by less than 3% from one three seconds to the next, for at
    most 30 seconds. Java compiles what it runs often a little at a time: Elasticsearch's first kind of search took 6.4 ms after
    eight seconds and 4.2 after twenty. Gives how long it took and whether it settled."""
    began, before = machine.now(), None
    while True:
        part, times = machine.now(), []
        while not times or machine.now() - part < 3:
            times += [ask(row, q) for q in some]
        now, took = statistics.median(times), machine.now() - began
        if before and abs(now - before) < 0.03 * before:
            return {"warmed": took, "settled": True}
        if took >= limit:
            return {"warmed": took, "settled": False}
        before = now


def warm(side, asked):
    def measure(row):
        some = asked if "any" in row or "filter" in row else asked[:1] * 20
        settled = warm_up(ask, row, some if some[0] is not some[-1] else some[:1])
        rounds = [[ask(row, q) for q in some] for _ in range(5)]
        return {**summary([statistics.median(t) for t in zip(*rounds)]), **settled}
    out = begin(side)
    ask = side.asker()
    return each_row(out, measure)


def cold(side, asked):
    """Files out of memory, but after other questions of the same row: Java is slow until it has compiled what it runs often. Rows
    that are the same request for every question have no others."""
    def measure(row):
        times, reads, left, differ = [], [], 0, "any" in row or "filter" in row
        some = asked[-50:] if differ else asked[:10]
        if differ:
            warm_up(ask, row, [q for q in asked if q not in some])
        for q in some:
            left = max(left, side.evict())
            before = side.read()
            times.append(ask(row, q))
            reads.append([b - a for a, b in zip(before, side.read())])
        return {**summary(times), "read": statistics.median(r[0] for r in reads), "reads": statistics.median(r[1] for r in reads), "left": left}
    out = begin(side)
    ask = side.asker()
    return each_row(out, measure)


def many(side, asked, warmed=False):
    """Sixteen clients, each with its own process, as fast as they are answered. First one asks alone, unless the server is `warmed` up already."""
    def client(row, seed, seconds, results):
        try:
            ask, chance, times = side.asker(), random.Random(seed), []
            for q in chance.sample(asked, min(20, len(asked))):
                ask(row, q)
            began = machine.now()
            while machine.now() - began < seconds:
                times.append(ask(row, chance.choice(asked)))
            results.put((times, machine.now() - began))
        except Exception as e:
            results.put((repr(e), 0))

    def measure(row):
        if not warmed:
            warm_up(side.asker(), row, asked if "any" in row or "filter" in row else asked[:1])
        results = multiprocessing.Queue()
        clients = [multiprocessing.Process(target=client, args=(row, i, 5, results)) for i in range(16)]
        [c.start() for c in clients]
        found = [results.get() for _ in clients]
        [c.join() for c in clients]
        if failed := [t for t, s in found if not s]:
            raise Refused(failed[0])
        return {**summary([t for times, _ in found for t in times]), "a_second": sum(len(times) / s for times, s in found)}
    return each_row(begin(side), measure)


def once(side, first):
    """Each filter is sent once, so nothing kept for a whole filter helps. Both sides get the same ones in the same order."""
    row, all = ROWS["filter: total"], list(new_filters(400_000))

    def client(own, results):
        ask, times = side.asker(), []
        for q in own[:20]:
            ask(row, q)
        began = machine.now()
        for q in own[20:]:
            times.append(ask(row, q))
            if machine.now() - began > 5:
                break
        else:
            raise SystemExit("not enough filters")
        results.put((times, machine.now() - began))

    out = begin(side)
    warm_up(side.asker(), row, all[-400:-200])  # which nobody sends again
    http = Http(side.port)
    for clients in (1, 16):
        results, some = multiprocessing.Queue(), all[first:]
        running = [multiprocessing.Process(target=client, args=(some[i::clients], results)) for i in range(clients)]
        [c.start() for c in running]
        found = [results.get() for _ in running]
        [c.join() for c in running]
        first += clients * (20 + max(len(times) for times, _ in found))
        out[f"{clients} clients"] = {**summary([t for times, _ in found for t in times]), "a_second": sum(len(times) / s for times, s in found)}
        print(clients, "clients", {k: round(v, 3) for k, v in out[f"{clients} clients"].items()}, flush=True)
    # To compare the two sides, on filters that no run uses.
    out["found"] = sum(side.told(row, http.raw(*side.request(row, q))[1])[0] for q in all[-200:])
    out["next"] = first
    print("found", out["found"], "next", first)
    return out


def main():
    os.makedirs(WORK, exist_ok=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so that the engine is stopped as well
    step, rest = sys.argv[1], sys.argv[2:]
    if step == "questions":
        return make_questions(rest)
    if step == "long":
        return make_long_questions(int(rest[0]), rest[1:])
    if step == "check":
        return check(rest[0])
    side = SIDES[rest[0]]()
    try:
        if step == "load":
            return load(side, rest[1:])
        if step == "merge":
            return merge(side)
        if step == "once":
            out = once(side, int(rest[1]))
            return keep(side.kind, marked(side, {f"once from {rest[1]}, {machine.MEMORY / (1 << 30):g} GB, {side.segments()} segments": out}))
        asked = json.load(open(WORK + "/questions.json"))[:200]
        out = {"warm": warm, "cold": cold, "many": many}[step](side, asked)
        if sum("failed" in v for v in out.values() if isinstance(v, dict)) > len(ROWS) / 2:
            raise SystemExit("most questions failed")
        keep(side.kind, marked(side, {f"{step}, {machine.MEMORY / (1 << 30):g} GB, {side.segments()} segments": {**out, "used": side.stop()}}))
    finally:
        side.stop()


if __name__ == "__main__":
    main()
