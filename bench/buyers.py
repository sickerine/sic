"""Record the first 5,000 US shopping queries and all their judged products.

Run buyers.py DIRECTORY 100000 to recover the ordinary replay as well.
"""
import json, os, random, re, sys, tempfile
from pathlib import Path
import numpy as np
import orjson
import retrieval as r
from shop import prepare

FIELDS = ["title", "brand", "color", "points"]
OUT = Path(os.environ.get("RESULTS", "found"))
SIZE = 150000


def make(asked, wanted, order, about, questions):
    chosen = [q for q in order if asked[q][1] == "us"][:5000]
    assert len(chosen) == 5000
    originals = {q: [i, b["text"]] for i, (q, b) in enumerate(zip(about[:5000], questions)) if asked[q][1] == "us"}
    assert originals.keys() <= set(chosen)
    need = {k for q in chosen for k, _ in wanted[q]}
    products = prepare.fetch(sys.argv[1], "products")
    us = set()
    for part in products.iter_batches(columns=["product_id", "product_locale"]):
        us.update("us-" + k for k, place in zip(*(c.to_pylist() for c in part.columns)) if place == "us")
    assert need <= us, sorted(need - us)[:10]
    keep = need | set(random.Random(36).sample(sorted(us - need), max(0, SIZE - len(need))))
    print(len(originals), "ordinary US queries,", len(need), "judged products,", len(keep), "in shop", flush=True)
    ids = {}
    with open("shop.ndjson", "wb") as out:
        columns = ["product_id", "product_locale", "product_title", "product_brand", "product_color", "product_bullet_point"]
        for part in products.iter_batches(columns=columns):
            for k, place, title, brand, color, points in zip(*(c.to_pylist() for c in part.columns)):
                key = f"{place}-{k}"
                if key in keep and key not in ids:
                    ids[key] = len(ids)
                    d = {"id": str(ids[key]), "title": title or "", "brand": brand or "", "color": color or "",
                         "points": re.sub(r"\s+", " ", points or "")}
                    out.write(orjson.dumps(d, option=orjson.OPT_APPEND_NEWLINE))
    assert ids.keys() == keep
    rows = []
    for q in chosen:
        labels = {ids[k]: label for k, label in wanted[q]}
        assert all(labels[ids[k]] == label for k, label in wanted[q])
        rows.append([q, asked[q][0], labels, originals.get(q)])
    json.dump(rows, open(OUT / "us.json", "w"))
    json.dump(list(ids), open(OUT / "products.json", "w"))


def setup(engine, elastic):
    if elastic:
        part = {"type": "text", "index": False, "copy_to": "all"}
        props = {"id": {"type": "keyword", "index": False, "doc_values": False}, "all": {"type": "text"},
                 **dict.fromkeys(FIELDS, part)}
        engine.http.ask("PUT", "/docs", {"settings": {"number_of_shards": 1, "number_of_replicas": 0},
                                          "mappings": {"dynamic": "strict", "properties": props}})
    else:
        engine.wait(engine.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        engine.wait(engine.http.ask("PATCH", "/indexes/docs/settings",
                                    {"searchableAttributes": FIELDS, "searchCutoffMs": r.LIMIT}))
