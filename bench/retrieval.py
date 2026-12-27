#!/usr/bin/env python3
"""Measures how good the answers of search engines are, on public sets of questions with judged documents.

    retrieval.py vectors SET...                 makes the vectors of documents and questions, once for all engines
    retrieval.py ask ENGINE PLAN SET...         loads the sets, asks every question and keeps what was found
    retrieval.py write FOUND TIMES              writes retrieval.json and the tables of retrieval.md

SET is one that conformance/embed/sets.py can load. PLAN is one of the engine's in PLANS: an index of its own with what some
ways of asking need. `ask` writes to the folder RESULTS and asks only for the ways in WAYS, if that's set, names with commas.
FOUND and TIMES are two such folders, so that times can come from a quiet computer. The rest is as in engines/run.py.
Needs numpy and orjson, for `vectors` also sentence-transformers, and `datasets` for sets not fetched yet.
"""
import functools, json, os, random, shutil, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "engines"), os.path.join(HERE, "..", "conformance", "embed")]
import engines, machine, score, sets

WORK = os.environ.get("WORK", os.path.expanduser("~/.cache/sic/work/engines"))
VECTORS = os.environ.get("VECTORS", WORK + "/vectors")
SCIENCE, OTHER = ["scifact", "nfcorpus", "scidocs", "litsearch", "trec-covid"], ["fiqa", "arguana", "cqadupstack-gaming"]
FOUND = 100
load = functools.cache(sets.load)
RATIOS = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
# Scores by words have no upper end and those by meaning lie between 0 and 1, so the second kind needs a large factor.
BOOSTS = [3, 10, 20, 30, 50, 100, 200, 500, 1000]


def vectors(names):
    """mdbr-leaf-ir, its first 512 tokens of every text, in the 384 directions that its 768 numbers nearly all lie in. They're
    found in the first documents. A run that was ended goes on after the last 8,192 texts it finished."""
    import torch
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("MongoDB/mdbr-leaf-ir", revision="4262131b32c3182bd06e67e92ae69d7bd66e0c5c", device="cuda", model_kwargs={"dtype": torch.float16})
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
        torch.cuda.empty_cache()  # It keeps memory for every length.
        return out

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
                        np.save(kept, np.linalg.eigh((full.T @ full).astype("f8"))[1][:, :-385:-1].astype("f4"))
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
        if a.get("degraded"):
            raise SystemExit("cut off by its time limit")
        return [int(h["id"]) for h in a["hits"]]

    def ways(self):
        """Name to what's sent. A name ends with its weight, if it has one."""
        search, often = self.request, {"matchingStrategy": "frequency"}
        if self.kind == "words":
            return {"words": search, "questions": lambda q: search(q, **often)}
        return {"meaning": lambda q: search(q, ratio=1), **{f"mixed {r}": lambda q, r=r: search(q, ratio=r, **often) for r in RATIOS}}


class Sic(Meilisearch):
    port, program = engines.Sic.port, engines.Sic.program

    def __init__(self, *a):
        super().__init__(*a)
        self.command.append("--experimental-ask")

    def ways(self):
        """`same` marks what Meilisearch is asked too, and what has to give the same documents if no vectors are involved."""
        ask = lambda q, **more: self.request(q, "ask", **more)
        theirs = super().ways()
        if self.kind == "words":
            return {"words": theirs["words"], "plain": lambda q: ask(q, wordForms=False), "questions": ask, "same questions": theirs["questions"]}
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
        return {"words" if self.kind == "standard" else "questions": send}

    def result(self, a):
        return [int(h["_id"]) for h in a.get("hits", {}).get("hits", [])]


ENGINES = {"sic": Sic, "meilisearch": Meilisearch, "elasticsearch": Elasticsearch}
PLANS = {"sic": ["words", "vectors", "built-in"], "meilisearch": ["words", "vectors"], "elasticsearch": ["standard", "english", "vectors"]}
# Which index answers which way.
HOME = {"sic": {"words": "words", "plain": "words", "questions": "words", "meaning": "vectors", "mixed": "vectors"},
        "meilisearch": {"words": "words", "questions": "words", "meaning": "vectors", "mixed": "vectors"},
        "elasticsearch": {"words": "standard", "questions": "english", "meaning": "vectors", "mixed": "vectors"}}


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


def put(engine, way, q):
    """What's found, best first, and the milliseconds until the answer was there."""
    path, body = way(q)
    body = json.dumps(body)
    began = machine.now()
    status, data = engine.http.raw("POST", path, body)
    took = (machine.now() - began) * 1000
    if status != 200:
        raise SystemExit(f"{path}: {status} {data[:800]!r}")
    return engine.result(json.loads(data)), took


def ask(kind, plan, name):
    folder = f"{WORK}/run/{kind}-{plan}-{name}"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    engine = ENGINES[kind](plan, folder)
    file = folder + "/feed"
    out = {"engine": kind, "plan": plan, "set": name, "sent": feed(engine, name, file)}
    if plan == "built-in":
        os.makedirs(engine.data, exist_ok=True)
        os.symlink(os.environ["MODELS"], engine.data + "/models")
    engine.start()
    engine.setup()
    before, began = engine.group.cpu(), machine.now()
    engine.load(file)
    engine.refresh()
    out |= {"seconds": machine.now() - began}
    engine.settle()
    engine.rest()
    out |= {"cpu": engine.group.cpu() - before, "memory": engine.group.result()["peak"],
            "disk": sum(machine.sizes(engine.files()).values())}
    if hasattr(engine, "about"):
        out["about"] = engine.about()
    os.remove(file)
    # Questions of another set first, so that programs are warmed up but know nothing of these.
    vectors = plan == "vectors"
    first, asked = questions("litsearch" if name == "scidocs" else "scidocs", vectors)[:300], questions(name, vectors)
    only = os.environ.get("WAYS")
    found = {}
    for way, send in engine.ways().items():
        if only and way not in only.split(","):
            continue
        for q in first:
            put(engine, send, q)
        order = list(range(len(asked)))
        random.Random(1).shuffle(order)
        ids, times = np.full((len(asked), FOUND), -1, "i4"), np.zeros(len(asked))
        for i in order:
            got, times[i] = put(engine, send, asked[i])
            got = [d for d in got if d != load(name)["skip"][i]][:FOUND]
            ids[i, :len(got)] = got
        found[way + " ids"], found[way + " ms"] = ids, times
        print(kind, plan, name, way, "nDCG@10 %.1f, Recall@100 %.1f" % score.measure(ids, load(name)["judged"]), "%.2f / %.2f ms" % tuple(np.percentile(times, [50, 95])), flush=True)
    engine.stop()
    shutil.rmtree(folder)
    results = os.environ.get("RESULTS", WORK + "/retrieval")
    os.makedirs(results, exist_ok=True)
    np.savez_compressed(f"{results}/{kind}-{plan}-{name}.npz", **found)
    json.dump(out, open(f"{results}/{kind}-{plan}-{name}.json", "w"), indent=1)
    print(json.dumps(out), flush=True)


if __name__ == "__main__":
    step, *rest = sys.argv[1:] or [""]
    if step == "vectors":
        vectors(rest)
    elif step == "ask":
        for name in rest[2:]:
            ask(*rest[:2], name)
    else:
        raise SystemExit(__doc__)
