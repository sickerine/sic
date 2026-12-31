#!/usr/bin/env python3
"""Measures how good the answers of search engines are, on public sets of questions with judged documents.

    retrieval.py vectors SET...                 makes the vectors of documents and questions, once for all engines
    retrieval.py ask ENGINE PLAN SET            loads the set, asks every question and keeps what was found
    retrieval.py write FOUND TIMES [SET...]     writes retrieval.json

SET is one that conformance/embed/sets.py can load. PLAN names the index, see PLANS. `ask` writes to the folder RESULTS, and with
WAYS set asks only in those ways, names with commas. CLIENTS asks several questions at once and keeps no times. FOUND and TIMES are two such folders, so that times can come from a quiet
computer. The rest is as in engines/run.py.
Needs numpy and orjson, for `vectors` also sentence-transformers, and `datasets` for sets not fetched yet.
"""
import functools, json, os, random, shutil, sys, threading
from concurrent.futures import ThreadPoolExecutor
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "engines"), os.path.join(HERE, "..", "conformance", "embed")]
import engines, machine, score, sets

WORK = os.environ.get("WORK", os.path.expanduser("~/.cache/sic/work/engines"))
VECTORS = os.environ.get("VECTORS", WORK + "/vectors")
SCIENCE, OTHER = ["scifact", "nfcorpus", "scidocs", "litsearch", "trec-covid"], ["fiqa", "arguana", "cqadupstack-gaming"]
FOUND = 100
LIMIT = 60000  # milliseconds that a search of sic and Meilisearch may take
load = functools.cache(sets.load)
RATIOS = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
# Scores by words have no upper end and those by meaning lie between 0 and 1, so the second kind needs a large factor.
BOOSTS = [3, 10, 20, 30, 50, 100, 200, 500, 1000]


def encoder():
    """mdbr-leaf-ir, its first 512 tokens of every text. Gives a function that turns texts into rows of 768 numbers."""
    import torch
    from sentence_transformers import SentenceTransformer
    card = torch.cuda.is_available()
    model = SentenceTransformer("MongoDB/mdbr-leaf-ir", revision="4262131b32c3182bd06e67e92ae69d7bd66e0c5c", device="cuda" if card else "cpu",
                                model_kwargs={"dtype": torch.float16 if card else torch.float32})
    model.max_seq_length = 512

    def encode(texts, **how):
        """As many texts at a time as make 65,536 tokens, those of about the same length together."""
        texts = [t[:10000] for t in texts]  # 512 tokens are far fewer letters, and a few texts have more than 100,000.
        sizes = [len(x) for x in model.tokenizer(texts, truncation=True, max_length=512)["input_ids"]]
        order, out, at = sorted(range(len(texts)), key=lambda i: -sizes[i]), np.zeros((len(texts), 768), "f4"), 0
        while at < len(order):
            some = order[at:at + 65536 // max(sizes[order[at]], 32)]
            out[some] = model.encode([texts[i] for i in some], batch_size=len(some), normalize_embeddings=True, show_progress_bar=False, **how)
            at += len(some)
        if card:
            torch.cuda.empty_cache()  # It keeps memory for every length.
        return out
    return encode


def turn():
    """A turn of 384 numbers by chance, always the same one."""
    return np.linalg.qr(np.random.default_rng(1).normal(size=(384, 384)))[0].astype("f4")


def vectors(names):
    """The encoder's vectors in the 384 directions that its 768 numbers nearly all lie in, found in the first documents. Those come
    in the order of how much of the length lies in them. Engines that store a bit for each number suffer from that, and few
    models give such vectors. So they are turned, which leaves every distance as it is.
    A run that was ended goes on after the last 8,192 texts it finished."""
    encode = encoder() if names else None
    os.makedirs(VECTORS, exist_ok=True)
    kept = VECTORS + "/directions.npy"
    for name in names:
        s = sets.load(name)
        for kind, texts, how in ("documents", sets.texts(s), {}), ("questions", s["query"], {"prompt_name": "query"}):
            parts = [f"{VECTORS}/{name}.{kind}.{i}.npy" for i in range(0, len(texts), 8192)]
            for i, part in enumerate(parts):
                if not os.path.exists(part):
                    full = encode(texts[i * 8192:(i + 1) * 8192], **how)
                    if not os.path.exists(kept):
                        np.save(kept, np.linalg.eigh((full.T @ full).astype("f8"))[1][:, :-385:-1].astype("f4") @ turn())
                    np.save(part, full @ np.load(kept))
            made = np.concatenate([np.load(p) for p in parts])
            sizes = np.linalg.norm(made, axis=1, keepdims=True)
            np.save(f"{VECTORS}/{name}.{kind}.npy", made / sizes)
            [os.remove(p) for p in parts]
            print(name, kind, made.shape, f"at most {1 - sizes.min():.1e} of a length lost", flush=True)


class Asked:
    """A question in every form that an engine may want."""
    def __init__(self, text, vector):
        self.text, self.vector = text, vector


class Meilisearch(engines.Meilisearch):
    field = "_vectors"

    def __init__(self, plan, folder):
        super().__init__(None, folder)
        self.kind = plan

    def setup(self):
        self.wait(self.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        embedders = {"vectors": {"v": {"source": "userProvided", "dimensions": 384}},
                     "built-in": {"v": {"source": "builtIn", "documentTemplate": "{{doc.title}} {{doc.text}}", "documentTemplateMaxBytes": 10000}}}
        self.wait(self.http.ask("PATCH", "/indexes/docs/settings", {
            "searchCutoffMs": LIMIT,  # On a busy computer an answer could be cut off at the usual 1.5 s.
            "searchableAttributes": ["title", "text"], **({"embedders": {"v": embedders[self.kind]["v"]}} if self.kind in embedders else {})}))

    def load(self, file):
        with open(file, "rb") as f:
            while part := f.read(32 << 20):
                last = self.http.ask("POST", "/indexes/docs/documents", part + f.readline(), "application/x-ndjson")
        self.wait(last)

    def request(self, q, route="search", ratio=None, **more):
        body = {"q": q.text, "limit": FOUND + 1, "attributesToRetrieve": ["id"], **more}
        if ratio is not None:
            body["hybrid"] = {"embedder": "v", "semanticRatio": ratio}
            if self.kind == "vectors":
                body["vector"] = q.vector
        return "/indexes/docs/" + route, body

    def result(self, a):
        if a["processingTimeMs"] >= LIMIT:  # No reply says that it was cut off.
            raise SystemExit("maybe cut off by its time limit")
        return [int(h["id"]) for h in a["hits"]]

    def ways(self):
        """Name to what's sent. A name ends with its weight, if it has one."""
        search, often = self.request, {"matchingStrategy": "frequency"}
        if self.kind == "words":
            return {"words": search, "questions": lambda q: search(q, **often)}
        return {"meaning": lambda q: search(q, ratio=1), **{f"mixed {r}": lambda q, r=r: search(q, ratio=r, **often) for r in RATIOS}}


class Sic(Meilisearch):
    port, program = engines.Sic.port, engines.Sic.program
    says, settle = engines.Sic.says, engines.Sic.settle

    def __init__(self, *a):
        super().__init__(*a)
        self.command.append("--experimental-ask")

    def ways(self):
        """`same` marks what Meilisearch is asked too, and what has to give the same documents if no vectors are involved."""
        ask = lambda q, **more: self.request(q, "ask", **more)
        theirs = super().ways()
        if self.kind == "words":
            return {"words": theirs["words"], "plain": lambda q: ask(q, wordForms=False), "questions": ask, "same questions": theirs["questions"],
                    "all": lambda q: self.request(q, matchingStrategy="all")}
        mine = {"meaning": theirs["meaning"], **{f"mixed {r}": lambda q, r=r: ask(q, ratio=r) for r in RATIOS}}
        return mine | {"same " + name: way for name, way in theirs.items() if name != "meaning"}


class Elasticsearch(engines.Elasticsearch):
    field = "v"

    def __init__(self, plan, folder):
        super().__init__(None, folder)
        self.kind = plan

    def setup(self):
        part = {"type": "text", "index": False, "copy_to": "all"}
        p = {"id": {"type": "keyword", "index": False, "doc_values": False}, "title": part, "text": part,
             "all": {"type": "text", "analyzer": "standard" if self.kind == "standard" else "english"}}
        if self.kind == "vectors":
            p["v"] = {"type": "dense_vector", "dims": 384}
        self.http.ask("PUT", "/docs", {"settings": {"number_of_shards": 1, "number_of_replicas": 0}, "mappings": {"dynamic": "strict", "properties": p}})

    def settle(self):
        self.http.ask("POST", "/docs/_flush?force=true&wait_if_ongoing=true")

    def about(self):
        """What it chose by itself."""
        if self.kind == "vectors":
            field = self.http.ask("GET", "/docs/_mapping/field/v?include_defaults=true")["docs"]["mappings"]["v"]["mapping"]["v"]
            refused = self.http.raw("POST", "/docs/_search", {"retriever": {"rrf": {"retrievers": [{"standard": {"query": {"match_all": {}}}}, {"standard": {"query": {"match_all": {}}}}]}}})
            return {"vectors": field, "rrf": [refused[0], refused[1].decode()[:300]]}

    def ways(self):
        def send(q, words=True, boost=None):
            body = {"size": FOUND + 1, "_source": False, "track_total_hits": False}
            if words:
                body["query"] = {"match": {"all": {"query": q.text}}}
            if boost:
                body["knn"] = {"field": "v", "query_vector": q.vector, "boost": boost}
            return "/docs/_search?request_cache=false&filter_path=hits.hits._id", body
        if self.kind == "vectors":
            return {"meaning": lambda q: send(q, False, 1), **{f"mixed {b}": lambda q, b=b: send(q, boost=b) for b in BOOSTS}}
        return {"plain" if self.kind == "standard" else "questions": send}

    def result(self, a):
        return [int(h["_id"]) for h in a.get("hits", {}).get("hits", [])]


class Typesense(engines.Typesense):
    field = "v"

    def __init__(self, plan, folder):
        super().__init__(None, folder)
        self.kind = plan

    def setup(self):
        fields = [{"name": f, "type": "string", "stem": True} for f in ("title", "text")]
        fields += [{"name": "v", "type": "float[]", "num_dim": 384}] * (self.kind == "vectors")
        self.http.ask("POST", "/collections", {"name": "docs", "fields": fields})

    def ways(self):
        def send(q, text=None, **more):
            return "/multi_search", {"searches": [{"collection": "docs", "q": text or q.text, "query_by": "title,text", "per_page": FOUND + 1, "include_fields": "id",
                                                   "highlight_fields": "none", "enable_highlight_v1": False, **more}]}
        near = lambda q, more="": f"v:([{','.join(map(str, q.vector))}], k:{FOUND + 1}{more})"
        # It leaves out words until there are enough documents, not just one. Looking for typos as well, as it does unless told not to,
        # takes more than its limit of 30 s for some questions.
        often = {"drop_tokens_threshold": FOUND, "prefix": False, "num_typos": 0}
        if self.kind == "vectors":
            return {"meaning": lambda q: send(q, "*", vector_query=near(q)),
                    **{f"mixed {r}": lambda q, r=r: send(q, vector_query=near(q, f", alpha:{r}"), **often) for r in RATIOS}}
        return {"questions": lambda q: send(q, **often)}

    def result(self, a):
        return [int(h["document"]["id"]) for h in a["results"][0]["hits"]]


class Manticore(engines.Manticore):
    field = "v"

    def __init__(self, plan, folder):
        super().__init__(None, folder)
        self.kind = plan

    def setup(self):
        self.sql("CREATE TABLE docs (title text, `text` text" + ", v float_vector knn_type='hnsw' knn_dims='384' hnsw_similarity='cosine'" * (self.kind == "vectors")
                 + ")" + " morphology='stem_en'" * (self.kind != "words"))

    def convert(self, d):
        return {"insert": {"table": "docs", "id": int(d.pop("id")) + 1, "doc": d}}  # It has no id 0.

    def settle(self):
        self.sql("FLUSH RAMCHUNK docs")

    def ways(self):
        def send(q, words=True, ratio=None, **more):
            body = {"table": "docs", "limit": FOUND + 1, "_source": {"excludes": ["*"]}, **more}
            if words:
                body["query"] = {"match": {"title,text": q.text}}
            if ratio is not None:
                body["knn"] = {"field": "v", "query_vector": q.vector, "name": "near"}
            if words and ratio is not None:
                body["options"] = {"fusion_method": "rrf", "fusion_weights": {"query": 1 - ratio, "near": ratio}}
            return "/search", body
        if self.kind == "vectors":
            return {"meaning": lambda q: send(q, False, 1), **{f"mixed {r}": lambda q, r=r: send(q, ratio=r) for r in RATIOS}}
        return {"words" if self.kind == "words" else "questions": send}

    def result(self, a):
        return [int(h["_id"]) - 1 for h in a["hits"]["hits"]]


class Quickwit(engines.Quickwit):
    """It has no vectors, and this release no stemming."""
    def __init__(self, plan, folder):
        super().__init__(None, folder)
        self.kind = plan

    def setup(self):
        self.http.ask("POST", "/api/v1/indexes", {"version": "0.8", "index_id": "docs", "doc_mapping": {"field_mappings": [
            {"name": "id", "type": "text", "tokenizer": "raw"}, *({"name": f, "type": "text", "indexed": False} for f in ("title", "text")),
            {"name": "all", "type": "text", "tokenizer": "default", "record": "freq", "fieldnorms": True, "stored": False}]}})

    def convert(self, d):
        return d | {"all": d["title"] + " " + d["text"]}  # Its own way of joining fields forgets how long they are.

    def ways(self):
        return {"plain": lambda q: ("/api/v1/_elastic/docs/_search", {"query": {"match": {"all": {"query": q.text}}}, "size": FOUND + 1, "sort": [{"_score": {"order": "desc"}}]})}

    def result(self, a):
        return [int(h["_source"]["id"]) for h in a["hits"]["hits"]]


class Vespa(engines.Vespa):
    """Its own words for a question (weakAnd) and nearest neighbours, joined by rank as its tutorial on hybrid search does."""
    field = "v"

    def __init__(self, plan, folder):
        super().__init__(None, folder)
        self.kind = plan

    def schema(self):
        near = self.kind == "vectors"
        text = "".join(f"field {f} type string {{ indexing: index\n index: enable-bm25 }}\n" for f in ("title", "text"))
        vector = "field v type tensor<float>(x[384]) { indexing: attribute | index\n attribute { distance-metric: angular }\n index { hnsw { max-links-per-node: 16 neighbors-to-explore-at-insert: 200 } } }\n" * near
        both = """rank-profile near { inputs { query(e) tensor<float>(x[384]) }\n first-phase { expression: closeness(field, v) } }
            rank-profile mixed { inputs { query(e) tensor<float>(x[384])\n query(r) double: 0.5 }
                function words() { expression: bm25(title) + bm25(text) }
                first-phase { expression: closeness(field, v) }
                match-features { words closeness(field, v) }
                global-phase { rerank-count: 1000\n expression: (1 - query(r)) * reciprocal_rank(words) + query(r) * reciprocal_rank(closeness(field, v)) } }""" * near
        return f"""schema doc {{ document doc {{ field id type string {{ indexing: summary | attribute }}\n {text}{vector} }}
            fieldset default {{ fields: title, text }}
            rank-profile plain {{ first-phase {{ expression: bm25(title) + bm25(text) }} }}
            {both}
            document-summary key {{ summary id {{}} }} }}"""

    def convert(self, d):
        return {"put": "id:docs:doc::" + d["id"], "fields": d}

    def ways(self):
        def send(q, where, profile, **more):
            return "/search/", {"yql": f"select * from doc where {where}", "hits": FOUND + 1, "ranking": profile, "presentation.summary": "key", "timeout": "60s",
                                "ranking.softtimeout.enable": False, "query": q.text, "type": "weakAnd", **more}
        near = f"({{targetHits:{FOUND + 1}}}nearestNeighbor(v,e))"
        if self.kind != "vectors":
            return {"questions": lambda q: send(q, "userQuery()", "plain")}
        return {"meaning": lambda q: send(q, near, "near", **{"input.query(e)": q.vector}),
                **{f"mixed {r}": lambda q, r=r: send(q, near + " or userQuery()", "mixed", **{"input.query(e)": q.vector, "input.query(r)": r}) for r in RATIOS}}

    def result(self, a):
        return [int(h["fields"]["id"]) for h in a["root"].get("children", []) if "fields" in h and "id" in h["fields"]]


ENGINES = {"sic": Sic, "meilisearch": Meilisearch, "elasticsearch": Elasticsearch,
           "typesense": Typesense, "manticore": Manticore, "quickwit": Quickwit, "vespa": Vespa}
# Ways of asking, and the index that answers them. `words` is Meilisearch's ranking with its defaults, `plain` BM25 with words as
# they are spelled, and `questions` the best without a model.
PLANS = {"sic": {"words": "words", "plain": "words", "questions": "words", "meaning": "vectors", "mixed": "vectors", "same mixed": "vectors",
                 "built-in meaning": "built-in", "built-in mixed": "built-in"},
         "meilisearch": {"words": "words", "questions": "words", "meaning": "vectors", "mixed": "vectors"},
         "elasticsearch": {"plain": "standard", "questions": "english", "meaning": "vectors", "mixed": "vectors"},
         "typesense": {"questions": "forms", "meaning": "vectors", "mixed": "vectors"},
         "manticore": {"words": "words", "questions": "forms", "meaning": "vectors", "mixed": "vectors"},
         "quickwit": {"plain": "standard"},
         "vespa": {"questions": "forms", "meaning": "vectors", "mixed": "vectors"}}


def feed(engine, name, file):
    """Writes the documents as the engine takes them, before any clock starts."""
    import orjson
    s, given = load(name), np.load(f"{VECTORS}/{name}.documents.npy", mmap_mode="r") if engine.kind == "vectors" else None
    with open(file, "wb") as out:
        for i, (title, text) in enumerate(zip(s["title"], s["text"])):
            d = {"id": str(i), "title": title, "text": text}
            if given is not None:
                v = np.array(given[i])
                d[engine.field] = {"v": v} if engine.field == "_vectors" else v
            out.write(orjson.dumps(d, option=orjson.OPT_SERIALIZE_NUMPY | orjson.OPT_APPEND_NEWLINE))
    return os.path.getsize(file)


def questions(name, vectors):
    s = load(name)
    rows = np.load(f"{VECTORS}/{name}.questions.npy") if vectors else [None] * len(s["query"])
    return [Asked(text, row.tolist() if vectors else None) for text, row in zip(s["query"], rows)]


def put(engine, http, way, q):
    """What's found, best first, and the milliseconds until the answer was there."""
    path, body = way(q)
    body = json.dumps(body)
    began = machine.now()
    status, data = http.raw("POST", path, body)
    took = (machine.now() - began) * 1000
    if status != 200:
        raise SystemExit(f"{path}: {status} {data[:800]!r}")
    return engine.result(json.loads(data)), took


def ask(kind, plan, name):
    folder = f"{WORK}/run/{kind}-{plan}-{name}"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    engine = ENGINES[kind](plan, folder)
    try:
        measure(engine, kind, plan, name)
    finally:
        engine.stop()
        shutil.rmtree(folder)


def measure(engine, kind, plan, name):
    file = engine.folder + "/feed"
    out = {"engine": kind, "plan": plan, "set": name, "sent": feed(engine, name, file)}
    if hasattr(engine, "convert"):
        with open(file) as given, open(file + ".own", "w") as own:
            own.writelines(json.dumps(engine.convert(json.loads(line))) + "\n" for line in given)
        os.replace(file + ".own", file)
    if hasattr(engine, "bulk"):
        used = engine.bulk([file])
        out |= {"seconds": used["searchable"], "cpu": used["cpu"], "memory": used["peak"]}
        engine.start()
    else:
        engine.start()
        if plan == "built-in":
            os.symlink(os.environ["MODELS"], engine.data + "/models")
        engine.setup()
        before, began = engine.group.cpu(), machine.now()
        engine.load(file)
        engine.refresh()
        out |= {"seconds": machine.now() - began}
        engine.settle()
        engine.rest()
        out |= {"cpu": engine.group.cpu() - before, "memory": engine.group.result()["peak"]}
    out |= {"disk": sum(machine.sizes(engine.files()).values()), "version": engine.version}
    if hasattr(engine, "about"):
        out["about"] = engine.about()
    if plan in ("words", "standard", "english") and kind in ("sic", "meilisearch", "elasticsearch"):
        total = (engine.http.ask("GET", "/docs/_count")["count"] if kind == "elasticsearch"
                 else engine.http.ask("GET", "/indexes/docs/stats")["numberOfDocuments"])
        assert total == len(load(name)["ids"]), (name, total)
    os.remove(file)
    # Questions of another set first, so that programs are warmed up but know nothing of these.
    vectors = plan == "vectors"
    asked = questions(name, vectors)
    only, clients = os.environ.get("WAYS"), int(os.environ.get("CLIENTS", 1))
    found, own = {}, threading.local()
    for way, send in engine.ways().items():
        if only and way not in only.split(","):
            continue
        ids, times = np.full((len(asked), FOUND), -1, "i4"), np.zeros(len(asked))

        def one(i):
            if not hasattr(own, "http"):
                own.http = engines.Http(engine.port, engine.headers)
            got, times[i] = put(engine, own.http, send, asked[i])
            got = [d for d in got if d != load(name)["skip"][i]][:FOUND]
            ids[i, :len(got)] = got
        if clients == 1:
            first = questions("litsearch" if name == "scidocs" else "scidocs", vectors)[:300]
            [put(engine, engine.http, send, q) for q in first]
        order = list(range(len(asked)))
        random.Random(1).shuffle(order)
        with ThreadPoolExecutor(clients) as pool:
            list(pool.map(one, order))
        found[way + " ids"] = ids
        if clients == 1:
            found[way + " ms"] = times
        print(kind, plan, name, way, "nDCG@10 %.1f, Recall@100 %.1f" % score.measure(ids, load(name)["judged"]), "%.2f / %.2f ms" % tuple(np.percentile(times, [50, 95])), flush=True)
    results = os.environ.get("RESULTS", WORK + "/retrieval")
    os.makedirs(results, exist_ok=True)
    np.savez_compressed(f"{results}/{kind}-{plan}-{name}.npz", **found)
    json.dump(out, open(f"{results}/{kind}-{plan}-{name}.json", "w"), indent=1)
    print(json.dumps(out), flush=True)
    if kind == "sic" and plan == "words":
        from work_per_question import count
        count(engine, asked, order, f"{results}/work-{name}.npz")


def write(found, times, names=SCIENCE + OTHER):
    """Numbers of every engine and way, over the sets that all of them have. Each set counts the same."""
    def read(folder, kind, plan, name):
        path = f"{folder}/{kind}-{plan}-{name}"
        return (np.load(path + ".npz"), json.load(open(path + ".json"))) if os.path.exists(path + ".npz") else None

    def points(ids, judged):
        """nDCG@10, Recall@100 and MRR@10 of every question."""
        return np.column_stack([score.each(ids, judged), score.first(ids, judged)])

    rows, base, versions = [], {}, {}
    for kind, ways in PLANS.items():
        for way, plan in ways.items():
            kept = {n: read(found, kind, plan, n) for n in names}
            if None in kept.values():
                continue
            versions.setdefault(kind, set()).update(out.get("version") for _, out in kept.values())
            end = way.removeprefix("built-in ")
            options = [k[:-4] for k in kept[names[0]][0] if k.endswith(" ids") and (k[:-4] == end or k[:-4].startswith(end + " "))]
            every = {o: {n: points(kept[n][0][o + " ids"], load(n)["judged"]) for n in names} for o in options}
            # A set is asked with the weight that's best for the others.
            best = {n: max(options, key=lambda o: np.mean([every[o][m][:, 0].mean() for m in names if m != n])) for n in names}
            got = {n: every[best[n]][n] for n in names}
            row = {"engine": kind, "way": way, "sets": {n: got[n].mean(0).tolist() for n in names}}
            row |= {title: np.mean([row["sets"][n] for n in some], 0).tolist() for title, some in (("mean", names), ("science", SCIENCE), ("other", OTHER)) if set(some) <= set(names)}
            if len(options) > 1:
                row["weights"] = [float(best[n].split()[-1]) for n in names]
                row["all weights"] = {o.split()[-1]: float(np.mean([every[o][n][:, 0].mean() for n in names])) for o in options}
            if kind == "sic":
                base[way] = got
            elif way in base:
                gaps = [score.gap(got[n][:, 0], base[way][n][:, 0]) for n in names]
                row["against sic"] = [float(np.mean([d for d, _ in gaps])), float(np.sqrt(sum(e * e for _, e in gaps)) / len(names))]
            timed = {n: read(times, kind, plan, n) for n in names}
            usual = max(options, key=list(best.values()).count)
            if None not in timed.values() and all(usual + " ms" in t[0] for t in timed.values()):
                versions[kind].update(out.get("version") for _, out in timed.values())
                ms = [np.percentile(timed[n][0][usual + " ms"], [50, 95]) for n in names]
                row |= {"ms": np.mean(ms, 0).tolist(), **{k: sum(timed[n][1][k] for n in names) for k in ("seconds", "cpu", "disk")}, "memory": max(timed[n][1]["memory"] for n in names)}
            rows.append(row)
    for way, theirs in ("words", "words"), ("same questions", "questions"):
        both = [(read(found, "sic", "words", n)[0][way + " ids"], read(found, "meilisearch", "words", n)[0][theirs + " ids"]) for n in names]
        print(way, "answered the same by sic and Meilisearch:", [f"{(a == b).all(1).sum()} of {len(a)}" for a, b in both])
    if mixed := {kind: v for kind, v in versions.items() if len(v) > 1 or None in v}:
        raise SystemExit(f"not all of one known version: {mixed}")
    json.dump({"versions": {kind: v for kind, (v,) in versions.items()}, "sets": {n: [len(load(n)["title"]), len(load(n)["query"])] for n in names}, "rows": rows}, open(os.path.join(HERE, "retrieval.json"), "w"), indent=1)
    for r in rows:
        print(r["engine"].ljust(14), r["way"].ljust(17), " ".join("%5.1f" % x[0] for x in r["sets"].values()), "| %5.1f %5.1f %5.1f" % tuple(r["mean"]),
              "| %+.1f ±%.1f" % tuple(r["against sic"]) if "against sic" in r else "", r.get("weights", ""), "| %.2f / %.2f ms, %.0f s, %.0f s, %.0f MB" % (*r["ms"], r["seconds"], r["cpu"], r["disk"] / 1e6) if "ms" in r else "")


if __name__ == "__main__":
    step, *rest = sys.argv[1:] or [""]
    if step == "vectors":
        vectors(rest)
    elif step == "ask":
        ask(*rest)
    elif step == "write":
        write(*rest[:2], rest[2:] or SCIENCE + OTHER)
    else:
        raise SystemExit(__doc__)
