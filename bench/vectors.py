#!/usr/bin/env python3
"""Measures how many of the truly nearest vectors sic and Meilisearch find for vectors that come with the documents, and how fast.

    vectors.py load SIC MEILISEARCH ROWS QUERIES DIMENSIONS FOLDER                loads both, in uploads of 10,000 documents
    vectors.py ask SIC MEILISEARCH ROWS QUERIES DIMENSIONS FOLDER [ROUNDS]        asks both in turns and writes vectors.json

ROWS has the vectors as little-endian half floats, QUERIES as floats (f32). FOLDER keeps the databases and the true answers.
Both have their default settings. One client asks one question after the other for 20 documents. To
compare on one core, start `ask` on one, as with `taskset -c 3`. Needs numpy and orjson.

Meilisearch 1.60 has no setting for search effort: it looks at ten candidates for every hit that's asked for, at least 100. So
asking for more hits is the only way to make it find more of the nearest 20. It's also asked for 200 and for 1,000, the most
that it gives by default, and its first 20 are judged. The last is the one to compare with sic, as it comes nearest in quality.
"""
import datetime, json, os, statistics, sys
import numpy as np, orjson
from bench import clock, disk, named, settle, start, stop, summary

HERE = os.path.dirname(os.path.abspath(__file__))
WANTED, AT_ONCE, INDEX = 20, 10000, "/indexes/docs"
# What may be found: the documents whose `field` is 3, one in so many.
KINDS = {"all": 1, "tenth": 10, "hundredth": 100}
# Why Meilisearch is asked for more: see above.
WAYS = {"sic": [(kind, WANTED) for kind in KINDS], "meilisearch": [*((kind, WANTED) for kind in KINDS), ("all", 200), ("all", 1000)]}


def load(name, server, rows, folder):
    os.makedirs(folder, exist_ok=True)
    process, client, _ = start(server, folder)
    client.wait(client.ask("POST", "/indexes", orjson.dumps({"uid": "docs", "primaryKey": "id"}))["taskUid"])
    client.wait(client.ask("PATCH", INDEX + "/settings", orjson.dumps({"embedders": {"mine": {"source": "userProvided", "dimensions": rows.shape[1]}}, "filterableAttributes": ["tenth", "hundredth"]}))["taskUid"])
    began = clock()
    for at in range(0, len(rows), AT_ONCE):
        x = np.asarray(rows[at:at + AT_ONCE], np.float32)
        body = b"\n".join(orjson.dumps({"id": at + i, "tenth": (at + i) % 10, "hundredth": (at + i) % 100, "_vectors": {"mine": v}}, option=orjson.OPT_SERIALIZE_NUMPY) for i, v in enumerate(x))
        client.wait(client.ask("POST", INDEX + "/documents", body, "application/x-ndjson")["taskUid"])
    took = clock() - began
    settle(process, client)
    size = disk(folder)
    cpu, memory = stop(process)
    found = {"load_seconds": round(took, 1), "load_cpu_seconds": round(cpu, 1), "load_memory_bytes": memory, "disk_bytes": size}
    json.dump(found, open(folder + "/loaded.json", "w"))
    print(name, found, flush=True)


def truth(rows, asked, every, file):
    """The nearest documents of each question, by comparing all."""
    if not os.path.exists(file):
        ids = np.arange(3 if every > 1 else 0, len(rows), every)
        scores, names = np.zeros((len(asked), 0), np.float32), np.zeros((len(asked), 0), np.int64)
        q = asked / np.linalg.norm(asked, axis=1, keepdims=True)
        for at in range(0, len(ids), 50000):
            some = ids[at:at + 50000]
            x = np.asarray(rows[some], np.float32)
            scores = np.hstack([scores, q @ (x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-20)).T])
            names = np.hstack([names, np.tile(some, (len(asked), 1))])
            best = np.argpartition(-scores, WANTED, axis=1)[:, :WANTED]
            scores, names = np.take_along_axis(scores, best, 1), np.take_along_axis(names, best, 1)
        np.save(file, names)
    return np.load(file)


def ask(server, folder, ways, asked, true):
    """For each way the share of the nearest that were found, and the typical and the slow time in ms."""
    process, client, _ = start(server, folder)
    found = {}
    for kind, limit in ways:
        only = {"filter": f"{kind} = 3"} if KINDS[kind] > 1 else {}
        bodies = [orjson.dumps({"vector": q, "hybrid": {"embedder": "mine", "semanticRatio": 1.0}, "limit": limit, "attributesToRetrieve": ["id"], **only}, option=orjson.OPT_SERIALIZE_NUMPY) for q in asked]
        for body in bodies[:60]:
            client.send("POST", INDEX + "/search", body)
        took, same = [], 0
        for body, best in zip(bodies, true[kind]):
            began = clock()
            answer = client.send("POST", INDEX + "/search", body)
            took.append((clock() - began) * 1000)
            same += len({h["id"] for h in orjson.loads(answer)["hits"][:WANTED]} & set(best.tolist()))
        times = summary(took)
        found[kind if limit == WANTED else f"{kind}, {limit} asked for"] = [100 * same / WANTED / len(asked), times["p50"], times["p95"]]
    stop(process)
    return found


what, sic, meilisearch, rows, asked, dimensions, folder, *rest = sys.argv[1:]
servers, dimensions = {"sic": sic, "meilisearch": meilisearch}, int(dimensions)
rows = np.memmap(rows, "<f2", "r").reshape(-1, dimensions)
asked = np.fromfile(asked, "<f4").reshape(-1, dimensions)
if what == "load":
    for name, server in servers.items():
        load(name, server, rows, f"{folder}/{name}")
else:
    rounds = int(rest[0]) if rest else 3
    name_of_sic = named(sic)
    true = {kind: truth(rows, asked, every, f"{folder}/nearest-{every}.npy") for kind, every in KINDS.items()}
    runs = {name: [] for name in servers}
    for _ in range(rounds):
        for name, server in servers.items():
            runs[name].append(ask(server, f"{folder}/{name}", WAYS[name], asked, true))
            print(name, runs[name][-1], flush=True)
    out = {"sic": name_of_sic, "date": datetime.date.today().isoformat(), "rounds": rounds, "documents": len(rows), "questions": len(asked), "dimensions": dimensions}
    for name, all in runs.items():
        out[name + " finds"] = {way: [round(statistics.median(r[way][i] for r in all), 3) for i in range(3)] for way in all[0]}
        out[name + " loads"] = json.load(open(f"{folder}/{name}/loaded.json"))
    json.dump(out, open(os.path.join(HERE, "vectors.json"), "w"), indent=1)
