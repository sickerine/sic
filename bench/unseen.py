"""Save word rankings on three new collections and for incomplete searches on the earlier ones.

Inputs: Wayfair WANDS (MIT), xlangai/BRIGHT Economics (CC BY 4.0) and
yixuantt/MultiHopRAG (ODC-BY). The three new sets save IDs and grades without source texts.
"""
from collections import defaultdict
import csv, hashlib, json, os, re, subprocess, sys, tempfile
from pathlib import Path
import orjson
import pyarrow.parquet as pq
import retrieval as r
import buyers, judged

OUT = Path(os.environ.get("RESULTS", "found"))
SOURCES = {
    "wands": "https://raw.githubusercontent.com/wayfair/WANDS/3b74dcf4ba29ab8ff3e6a50b5b09fc627cb882b5/dataset/",
    "bright": "https://huggingface.co/datasets/xlangai/BRIGHT/resolve/8c3fa985016abc6b0e914d82dd01950e0669c0b7/",
    "multihop": "https://huggingface.co/datasets/yixuantt/MultiHopRAG/resolve/71ac0d0bd1f951d2d6b70311f7d2ae404e1ffa82/",
}
CUES = set("what who which when where why how is are do does did can could has have was were would should find give list show name describe".split())


def source(name, file):
    path = Path(file + ".parquet" if name == "bright" else file)
    if not path.exists():
        suffix = "/economics-00000-of-00001.parquet" if name == "bright" else ""
        subprocess.run(["curl", "-fsSL", "--retry", "4", "--retry-all-errors", "--connect-timeout", "20",
                        SOURCES[name] + file + suffix, "-o", str(path) + ".part"], check=True)
        os.replace(str(path) + ".part", path)
    hashes = {f: h for h, f in (line.split() for line in Path(__file__).with_suffix(".sha256").read_text().splitlines())}
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == hashes[file], file
    return path


def inputs(name):
    docs, queries = {}, {}

    def rows(file):
        with source(name, file + ".csv").open(newline="") as f:
            yield from csv.DictReader(f, delimiter="\t")

    if name == "wands":
        for d in rows("product"):
            docs[d["product_id"]] = (d["product_name"], d["product_description"])
        for q in rows("query"):
            queries[q["query_id"]] = (q["query"], {}, [])
        votes = defaultdict(list)
        for g in rows("label"):
            votes[g["query_id"], g["product_id"]].append({"Exact": 2, "Partial": 1, "Irrelevant": 0}[g["label"]])
        for (q, d), gains in votes.items():
            queries[q][1][d] = sum(gains) / len(gains)
        assert len(votes) == 231873
        assert (len(docs), len(queries)) == (42994, 480)
        assert [q for q, (_, grades, _) in queries.items() if not any(grades.values())] == ["366"]
    elif name == "bright":
        for d in pq.read_table(source(name, "documents")).to_pylist():
            docs[d["id"]] = ("", d["content"])
        for q in pq.read_table(source(name, "examples")).to_pylist():
            queries[q["id"]] = (q["query"], dict.fromkeys(q["gold_ids"], 1), [k for k in q["excluded_ids"] if k != "N/A"])
        assert (len(docs), len(queries)) == (50220, 103)
    elif name == "multihop":
        for d in json.loads(source(name, "corpus.json").read_bytes()):
            docs[d["url"]] = (d["title"], d["body"])
        for i, q in enumerate(json.loads(source(name, "MultiHopRAG.json").read_bytes())):
            if q["question_type"] != "null_query":
                queries[str(i)] = (q["query"], {g["url"]: 1 for g in q["evidence_list"]}, [])
        assert (len(docs), len(queries)) == (609, 2255)
    else:
        raise ValueError(name)
    ids = {k: i for i, k in enumerate(docs)}
    with open("feed.ndjson", "wb") as out:
        for i, (title, body) in enumerate(docs.values()):
            out.write(orjson.dumps({"id": str(i), "title": title, "text": body}, option=orjson.OPT_APPEND_NEWLINE))
    records = []
    for key, (q, grades, excluded) in queries.items():
        assert grades and not set(grades).intersection(excluded)
        records.append((key, q, {ids[k]: v for k, v in grades.items()}, [ids[k] for k in excluded]))
    return "feed.ndjson", len(docs), records
