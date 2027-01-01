"""Meaning by passages on long texts: MultiHop-RAG and LongEmbed QMSum, with WANDS to show that short texts don't move.

decides: whether sic splits long texts by itself in .38.

Fixed before scoring. Passages of at most 512 of the model's pieces with the title in front of each, cut at a sentence end
where that keeps at least half the window, no overlap. A text that fits in 510 pieces with its title is one passage, the
same text as before. A document scores with its best passage. Join unchanged: ranks, .9 meaning, .1 words, 60.
Saved per question: meaning top 100 and the join, with full vectors (768) and with the 384 numbers sic would store (the
main directions of the set's first 8,192 passages, turned); the reader's score (ettin) on the title + best passage for
every document among the first 50 of the words and of the 768 join; and where every passage starts and ends, so that
another reader can read the same passages.
Inputs: yixuantt/MultiHopRAG (ODC-BY), dwzhu/LongEmbed QMSum (MIT, from QMSum), Wayfair WANDS (MIT).
"""
import hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
import numpy as np
import torch
import three

LONGEMBED = "https://huggingface.co/datasets/dwzhu/LongEmbed/resolve/10039a580487dacecf79db69166e17ace3ede392/qmsum/"
ENDS = re.compile(r"[.!?][\"')\]]*(?=\s)|(?=\n)")


def qmsum():
    hashes = {f: h for h, f in (line.split() for line in Path("bench/passages.sha256").read_text().splitlines())}
    rows = {}
    for f in ("corpus.jsonl", "queries.jsonl"):
        path = Path("qmsum-" + f)
        if not path.exists():
            subprocess.run(["curl", "-fsSL", "--retry", "4", "--retry-all-errors", "--connect-timeout", "20", LONGEMBED + f,
                            "-o", str(path)], check=True)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == hashes[f], f
        rows[f] = [json.loads(line) for line in path.open()]
    docs = [("", d["text"]) for d in rows["corpus.jsonl"]]
    queries = {q["qid"]: (q["text"], []) for q in rows["queries.jsonl"]}
    assert (len(docs), len(queries)) == (197, 1527)
    return docs, queries


def inputs(name):
    """(title, body) pairs and questions, documents in the order the word lists use."""
    if name == "qmsum":
        return qmsum()
    if name == "multihop":
        docs = [(d["title"], d["body"]) for d in json.loads(three.source(name, "corpus.json").read_bytes())]
        texts, queries = three.inputs(name)
        assert len(docs) == len(texts)
        return docs, queries
    rows = list(__import__("csv").DictReader(three.source(name, "product.csv").open(newline=""), delimiter="\t"))
    _, queries = three.inputs(name)
    return [(d["product_name"], d["product_description"]) for d in rows], queries


def split(tok, title, body):
    """Passages as (start, end) character spans of the body; the whole body if it fits with its title."""
    whole = (title + " " + body).strip()
    if len(tok(whole[:100000], add_special_tokens=False)["input_ids"]) <= 510:
        return [(0, len(body))]
    budget = 510 - len(tok(title, add_special_tokens=False)["input_ids"]) - (1 if title else 0)
    spans = tok(body, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]
    ends = {m.end() for m in ENDS.finditer(body)}
    out, s = [], 0
    while s < len(spans):
        e = min(s + budget, len(spans))
        if e < len(spans):
            cut = next((k for k in range(e, s + budget // 2, -1) if spans[k - 1][1] in ends), None)
            e = cut or e
        out.append((spans[s][0], spans[e - 1][1]))
        s = e
    return out


def turn():
    return np.linalg.qr(np.random.default_rng(1).normal(size=(384, 384)))[0].astype("f4")


def run(name, part, total):
    from sentence_transformers import SentenceTransformer
    docs, queries = inputs(name)
    keys = list(queries)
    mine = np.array_split(np.arange(len(keys)), total)[part]
    if os.environ.get("LIMIT"):
        mine = mine[:int(os.environ["LIMIT"])]
    model = SentenceTransformer("MongoDB/mdbr-leaf-ir", revision="4262131b32c3182bd06e67e92ae69d7bd66e0c5c", device="cpu",
                                model_kwargs={"dtype": torch.float32})
    model.max_seq_length = 512
    tok = model.tokenizer
    pdoc, pspan = [], []
    for d, (title, body) in enumerate(docs):
        for a, b in split(tok, title, body):
            pdoc.append(d)
            pspan.append((a, b))
    pdoc = np.array(pdoc, "i4")
    ptext = [(docs[d][0] + " " + docs[d][1][a:b].strip()).strip() if (a, b) != (0, len(docs[d][1])) else
             (docs[d][0] + " " + docs[d][1]).strip() for d, (a, b) in zip(pdoc, pspan)]
    words = sum(len(t[1].split()) for t in docs)
    print(name, "documents", len(docs), "passages", len(ptext), "words", words, flush=True)
    started = time.process_time()
    P = three_encode(model, ptext)
    spent = time.process_time() - started
    Q = three_encode(model, [queries[keys[i]][0] for i in mine], prompt_name="query")
    kept = np.linalg.eigh((P[:8192].T @ P[:8192]).astype("f8"))[1][:, :-385:-1].astype("f4") @ turn()
    P3, Q3 = P @ kept, Q @ kept
    P3 /= np.linalg.norm(P3, axis=1, keepdims=True)
    Q3 /= np.linalg.norm(Q3, axis=1, keepdims=True)
    saved = np.load(f"bench/prefixes/{'passages' if name == 'qmsum' else 'three'}/{name}.npz")
    wordlists = dict(zip(saved["key"].tolist(), saved["words"]))
    assert sorted(wordlists) == sorted(keys)
    n = len(docs)
    out = {k: np.full((len(mine), 100), -1, "i4") for k in ("near", "both", "near384", "both384")}
    pairs, best_of = {}, {}
    for j, i in enumerate(mine):
        skip = queries[keys[i]][1]
        w = [int(d) for d in wordlists[keys[i]] if d >= 0]
        for tag, pv, qv in (("", P, Q[j]), ("384", P3, Q3[j])):
            ps = pv @ qv
            s = np.full(n, -np.inf, "f4")
            np.maximum.at(s, pdoc, ps)
            s[skip] = -np.inf
            k = min(100, n - 1)
            top = np.argpartition(-s, k)[:k]
            near = top[np.argsort(-s[top], kind="stable")]
            score = {}
            for r, d in enumerate(near.tolist()):
                score[d] = score.get(d, 0) + .9 / (61 + r)
            for r, d in enumerate(w):
                score[d] = score.get(d, 0) + .1 / (61 + r)
            joined = sorted(score, key=lambda d: (-score[d], d))[:100]
            out["near" + tag][j, :len(near)] = near
            out["both" + tag][j, :len(joined)] = joined
            if tag == "":
                best = np.full(n, -1, "i8")
                order = np.lexsort((-ps, pdoc))
                first = np.r_[True, pdoc[order][1:] != pdoc[order][:-1]]
                best[pdoc[order][first]] = order[first]
                for d in w[:50] + joined[:50]:
                    pairs.setdefault((int(i), int(d)), len(pairs))
                    best_of[int(i), int(d)] = int(best[d])
    print(name, part, "questions", len(mine), "pairs", len(pairs), flush=True)
    which = list(pairs)
    pred, lens = np.zeros(len(which), "f4"), np.zeros(len(which), "i2")
    per_pair = 0.0
    if name != "wands":
        read = three.reader()
        t0 = time.process_time()
        for at in range(0, len(which), 2048):
            chunk = which[at:at + 2048]
            p, l = read([queries[keys[i]][0] for i, d in chunk], [ptext[best_of[i, d]] for i, d in chunk])
            pred[at:at + len(chunk)], lens[at:at + len(chunk)] = p, l
            print("read", at + len(chunk), len(which), time.process_time() - t0, flush=True)
        per_pair = (time.process_time() - t0) * 1000 / max(1, len(which))
    Path("points").mkdir(exist_ok=True)
    np.savez_compressed(f"points/passages-{name}-{part}.npz", key=np.array([keys[i] for i in mine]), **out,
                        question=np.array([keys[i] for i, d in which]), document=np.array([d for i, d in which], "i4"),
                        passage=np.array([best_of[k] for k in which], "i4"), ettin=pred, tokens=lens,
                        pdoc=pdoc, pstart=np.array([a for a, b in pspan], "i4"), pend=np.array([b for a, b in pspan], "i4"),
                        cpu_ms_per_pair=np.float64(per_pair), encode_cpu_s=np.float64(spent), words=np.int64(words))
    print("cpu ms per pair", per_pair, "passage encoding cpu s", spent, flush=True)


def three_encode(model, items, **how):
    """As bench/three.py: first 512 pieces, unit vectors, texts of about the same length together."""
    items = [t[:10000] for t in items]
    sizes = [len(x) for x in model.tokenizer(items, truncation=True, max_length=512)["input_ids"]]
    order, out, at = sorted(range(len(items)), key=lambda i: -sizes[i]), np.zeros((len(items), 768), "f4"), 0
    while at < len(order):
        some = order[at:at + 65536 // max(sizes[order[at]], 32)]
        out[some] = model.encode([items[i] for i in some], batch_size=len(some), normalize_embeddings=True,
                                 show_progress_bar=False, **how)
        at += len(some)
    return out


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
