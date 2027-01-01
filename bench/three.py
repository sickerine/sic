"""Reader scores on three public collections that have no saved vectors: BRIGHT Economics, WANDS and MultiHop-RAG.

decides: whether words + meaning + the small reader reach five points over Elasticsearch on these three sets.

For every question it saves the first 100 by meaning (mdbr-leaf-ir, exact inner product over the whole collection), and the
reader's score for every document among the first 50 of two inputs: the saved word ranking (bench/prefixes/three) and the
join of ranks 0.9 meaning, 60, with it. Grades are applied elsewhere from the saved ids.
Inputs: Wayfair WANDS (MIT), xlangai/BRIGHT Economics (CC BY 4.0), yixuantt/MultiHopRAG (ODC-BY).
"""
import csv, hashlib, json, os, subprocess, sys, time
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
import torch
import torch.nn.functional as F
from safetensors.torch import load_file
from transformers import AutoModel, AutoTokenizer

SOURCES = {
    "wands": "https://raw.githubusercontent.com/wayfair/WANDS/3b74dcf4ba29ab8ff3e6a50b5b09fc627cb882b5/dataset/",
    "bright": "https://huggingface.co/datasets/xlangai/BRIGHT/resolve/8c3fa985016abc6b0e914d82dd01950e0669c0b7/",
    "multihop": "https://huggingface.co/datasets/yixuantt/MultiHopRAG/resolve/71ac0d0bd1f951d2d6b70311f7d2ae404e1ffa82/",
}
torch.set_num_threads(4)
torch.set_num_interop_threads(1)


def source(name, file):
    path = Path(file + ".parquet" if name == "bright" else file)
    if not path.exists():
        suffix = "/economics-00000-of-00001.parquet" if name == "bright" else ""
        subprocess.run(["curl", "-fsSL", "--retry", "4", "--retry-all-errors", "--connect-timeout", "20",
                        SOURCES[name] + file + suffix, "-o", str(path) + ".part"], check=True)
        os.replace(str(path) + ".part", path)
    hashes = {f: h for h, f in (line.split() for line in Path("bench/three.sha256").read_text().splitlines())}
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == hashes[file], file
    return path


def inputs(name):
    """Documents and question texts in the order of bench/unseen.py, so saved ids are positions."""
    docs, queries = {}, {}

    def rows(file):
        with source(name, file + ".csv").open(newline="") as f:
            yield from csv.DictReader(f, delimiter="\t")

    if name == "wands":
        for d in rows("product"):
            docs[d["product_id"]] = (d["product_name"], d["product_description"])
        for q in rows("query"):
            queries[q["query_id"]] = (q["query"], [])
        assert (len(docs), len(queries)) == (42994, 480)
    elif name == "bright":
        for d in pq.read_table(source(name, "documents")).to_pylist():
            docs[d["id"]] = ("", d["content"])
        examples = pq.read_table(source(name, "examples")).to_pylist()
        ids = {k: i for i, k in enumerate(docs)}
        for q in examples:
            queries[q["id"]] = (q["query"], [ids[k] for k in q["excluded_ids"] if k != "N/A"])
        assert (len(docs), len(queries)) == (50220, 103)
    elif name == "multihop":
        for d in json.loads(source(name, "corpus.json").read_bytes()):
            docs[d["url"]] = (d["title"], d["body"])
        for i, q in enumerate(json.loads(source(name, "MultiHopRAG.json").read_bytes())):
            if q["question_type"] != "null_query":
                queries[str(i)] = (q["query"], [])
        assert (len(docs), len(queries)) == (609, 2255)
    texts = [(t + " " + b).strip() for t, b in docs.values()]
    return texts, queries


def meaning(texts, questions):
    """mdbr-leaf-ir as bench/retrieval.py: first 512 tokens, unit vectors, questions with the query prompt. Full 768 numbers."""
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("MongoDB/mdbr-leaf-ir", revision="4262131b32c3182bd06e67e92ae69d7bd66e0c5c", device="cpu",
                                model_kwargs={"dtype": torch.float32})
    model.max_seq_length = 512

    def encode(items, **how):
        items = [t[:10000] for t in items]
        sizes = [len(x) for x in model.tokenizer(items, truncation=True, max_length=512)["input_ids"]]
        order, out, at = sorted(range(len(items)), key=lambda i: -sizes[i]), np.zeros((len(items), 768), "f4"), 0
        while at < len(order):
            some = order[at:at + 65536 // max(sizes[order[at]], 32)]
            out[some] = model.encode([items[i] for i in some], batch_size=len(some), normalize_embeddings=True,
                                     show_progress_bar=False, **how)
            at += len(some)
            print("encoded", at, len(items), flush=True)
        return out
    started = time.process_time()
    d = encode(texts)
    q = encode(questions, prompt_name="query")
    print("meaning cpu s", time.process_time() - started, flush=True)
    return d, q


def reader():
    repo, revision, files = json.load(open("bench/readers.json"))["ettin"]
    root = Path("ettin")
    for name, expected in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            url = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
            subprocess.run(["curl", "-fsSL", "--retry", "4", "--retry-all-errors", "--max-time", "150", url, "-o", str(target)], check=True)
        raw = target.read_bytes()
        digest = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() if len(expected) == 40 else hashlib.sha256(raw).hexdigest()
        assert digest == expected, (name, digest, expected)
    tok = AutoTokenizer.from_pretrained(root, local_files_only=True)
    encoder = AutoModel.from_pretrained(root, local_files_only=True).float().eval()
    a, b, c = [load_file(root / part / "model.safetensors") for part in ("2_Dense", "3_LayerNorm", "4_Dense")]

    @torch.inference_mode()
    def read(questions, documents):
        """As bench/readers.py: 256 pieces, batches of 16 of about the same length."""
        tokens = tok(questions, documents, padding=False, truncation="longest_first", max_length=256,
                     return_token_type_ids=False, return_attention_mask=True)
        lens = np.array(list(map(len, tokens["input_ids"])))
        order, pred = np.argsort(lens, kind="stable"), np.zeros(len(lens))
        for off in range(0, len(order), 16):
            idx = order[off:off + 16]
            width = int(lens[idx].max())
            batch = {k: torch.tensor([tokens[k][i] + [tok.pad_token_id if k == "input_ids" else 0] * (width - lens[i]) for i in idx])
                     for k in ("input_ids", "attention_mask")}
            vec = encoder(**batch).last_hidden_state[:, 0]
            x = F.layer_norm(F.gelu(F.linear(vec, a["linear.weight"])), (256,), b["norm.weight"], b["norm.bias"])
            values = F.linear(x, c["linear.weight"], c["linear.bias"]).flatten().numpy()
            assert np.isfinite(values).all()
            pred[idx] = values
        return pred, lens
    return read


def run(name, part, total):
    texts, queries = inputs(name)
    saved = np.load(f"bench/prefixes/three/{name}.npz")
    keys = list(queries)
    assert sorted(saved["key"].tolist()) == sorted(keys)
    words = dict(zip(saved["key"].tolist(), saved["words"]))
    mine = np.array_split(np.arange(len(keys)), total)[part]
    if os.environ.get("LIMIT"):  # a dry run on the first few questions
        mine = mine[:int(os.environ["LIMIT"])]
    dv, qv = meaning(texts, [queries[keys[i]][0] for i in mine])
    near, both, pairs = np.full((len(mine), 100), -1, "i4"), np.full((len(mine), 100), -1, "i4"), {}
    for j, i in enumerate(mine):
        skip = queries[keys[i]][1]
        s = dv @ qv[j]
        s[skip] = -np.inf
        top = np.argpartition(-s, 100)[:100]
        near[j] = top[np.argsort(-s[top], kind="stable")]
        w = [int(d) for d in words[keys[i]] if d >= 0]
        m = near[j].tolist()
        score = {}
        for k, d in enumerate(m):
            score[d] = score.get(d, 0) + .9 / (61 + k)
        for k, d in enumerate(w):
            score[d] = score.get(d, 0) + .1 / (61 + k)
        joined = sorted(score, key=lambda d: (-score[d], d))[:100]
        both[j, :len(joined)] = joined
        for d in w[:50] + joined[:50]:
            pairs.setdefault((int(i), int(d)), len(pairs))
    print(name, part, "questions", len(mine), "pairs", len(pairs), flush=True)
    read = reader()
    which = list(pairs)
    started = time.process_time()
    pred, lens = np.zeros(len(which), "f4"), np.zeros(len(which), "i2")
    for at in range(0, len(which), 2048):
        chunk = which[at:at + 2048]
        p, l = read([queries[keys[i]][0] for i, d in chunk], [texts[d] for i, d in chunk])
        pred[at:at + len(chunk)], lens[at:at + len(chunk)] = p, l
        print("read", at + len(chunk), len(which), time.process_time() - started, flush=True)
    per_pair = (time.process_time() - started) * 1000 / max(1, len(which))
    Path("points").mkdir(exist_ok=True)
    np.savez_compressed(f"points/three-{name}-{part}.npz", key=np.array([keys[i] for i in mine]), near=near, both=both,
                        question=np.array([keys[i] for i, d in which]), document=np.array([d for i, d in which], "i4"),
                        ettin=pred, tokens=lens, cpu_ms_per_pair=np.float64(per_pair))
    print("cpu ms per pair", per_pair, flush=True)


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
