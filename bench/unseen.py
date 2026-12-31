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


def syntax(text):
    parts, positive, at = [], [], 0
    for m in re.finditer(r'"[^"]*(?:"|$)|(?<!\S)-\w+', text):
        positive.append(text[at:m.start()])
        piece = m[0]
        if piece.startswith('"'):
            positive.append(piece.strip('"'))
        if re.search(r"\w", piece):
            parts.append(piece)
        at = m.end()
    positive.append(text[at:])
    return parts, " ".join(positive)


def route(text):
    words = list(re.finditer(r"[^\W_]+", text.casefold()))
    n = len(words)
    cue = "?" in text or (n and words[0][0] in CUES)
    special = '"' in text or re.search(r"(?:^|\s)-\w", text)
    way = "ask" if n >= 5 or (n == 4 and cue and not special) else "keep" if n < 2 or special else "fill"
    prior = None
    if way == "fill" and not text[-1].isspace():
        prior = text[:list(re.finditer(r"[^\W_]+", text))[-1].start()]
    return n, way, prior


def capture(e, kind, size, records, fresh):
    elastic = kind == "elasticsearch"
    sic = kind == "sic"
    rows = []
    for key, text, grades, excluded in records:
        skip = set(excluded)
        limit = 100 + len(skip)

        def fetch(q, mode="words", full=False):
            if elastic:
                path, body = e.ways()["plain"](r.Asked(q, None))
                body["size"] = limit
            else:
                path, body = e.request(r.Asked(q, None), "ask" if mode == "ask" else "search",
                                       limit=size if full else limit, **({"matchingStrategy": "all"} if mode == "all" else {}))
            answer = e.http.ask("POST", path, body)
            hits = e.result(answer)
            if not elastic:
                assert len(hits) == min(body["limit"], answer["estimatedTotalHits"])
            found = [i for i in hits if i not in skip]
            return found if full else found[:100]

        n, way, prior = route(text)
        row = {"id": key, "n": n, "way": way}
        if fresh:
            row["today"] = fetch(text)
        if sic:
            row["judged"] = grades
            if fresh or prior is not None:
                row["all"] = fetch(text, "all")
                row["ask"] = fetch(text, "ask")
            if prior is not None:
                row["before"] = fetch(prior, "ask")
            clauses, kept = syntax(text)
            if fresh and clauses and way == "ask":
                allowed, blocked = None, set()
                for part in clauses:
                    group = set(fetch(part, "all", True))
                    if part.startswith("-"):
                        blocked.update(set(range(size)) - group)
                    else:
                        allowed = group if allowed is None else allowed & group
                ranked = [d for d in fetch(kept, "ask", True) if d not in blocked]
                strict = [d for d in ranked if allowed is None or d in allowed]
                row.update(strict=strict[:100], relaxed=ranked[:100], matches=len(strict))
        rows.append(row)
    return rows


def main(name):
    OUT.mkdir(exist_ok=True)
    fresh = name in SOURCES
    if fresh:
        file, size, records = inputs(name)
    elif name == "us":
        sys.argv[1:] = ["shop", "100000"]
        buyers.prepare.main(buyers.make)
        us = json.loads((OUT / "us.json").read_text())
        records = [(k, q, {}, []) for k, q, _, _ in us]
        size = len(json.loads((OUT / "products.json").read_text()))
        file = "shop.ndjson"
    else:
        assert f"{name} {judged.fingerprint(name)}" in Path(judged.__file__).with_suffix(".sha256").read_text().splitlines()
        s = r.load(name)
        file, size = "feed.ndjson", len(s["ids"])
        records = [(k, q, {}, [] if skip is None else [skip]) for k, q, skip in zip(s["qid"], s["query"], s["skip"])]
    for kind in (["sic", "meilisearch", "elasticsearch"] if fresh else ["sic"]):
        with tempfile.TemporaryDirectory() as folder:
            e = r.ENGINES[kind]("standard" if kind == "elasticsearch" else "words", folder)
            try:
                if not fresh and name != "us":
                    r.feed(e, name, file)
                e.start()
                assert e.version == {"sic": "0.1.0-nightly.34", "meilisearch": "1.60.2", "elasticsearch": "9.5.5"}[kind]
                if name == "us":
                    buyers.setup(e, False)
                else:
                    e.setup()
                if fresh and kind != "elasticsearch":
                    e.wait(e.http.ask("PATCH", "/indexes/docs/settings", {"pagination": {"maxTotalHits": size}}))
                e.load(file)
                e.refresh()
                e.settle()
                count = (e.http.ask("GET", "/docs/_count")["count"] if kind == "elasticsearch"
                         else e.http.ask("GET", "/indexes/docs/stats")["numberOfDocuments"])
                assert count == size
                rows = capture(e, kind, size, records, fresh)
                data = dict(version=e.version, size=size, rows=rows)
                (OUT / f"{name}-{kind}.json").write_text(json.dumps(data))
                print(name, e.version, size, len(rows), "saved", flush=True)
            finally:
                e.stop()


if __name__ == "__main__":
    main(sys.argv[1])
