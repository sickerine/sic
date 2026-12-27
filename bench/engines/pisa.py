#!/usr/bin/env python3
"""Measures PISA: the fastest plain ranked search there is, on one text field, without positions, documents or a server.

    pisa.py WORDS FLAT SET BIN OUT

WORDS is a folder made by `layouts.py read` from all files, FLAT the first file of flat.py, BIN the folder of PISA's programs
and OUT an empty folder for its index. Asks the questions `word`, `all` and `any` of questions.py for 10 results. Needs numpy.
"""
import json, os, subprocess, sys, time
import numpy as np
from layouts import changes, runs
from questions import questions

words, flat, name, programs, out = sys.argv[1:]
term, doc = (np.load(f"{words}/{n}.npy") for n in ("term", "doc"))
ids = {w: i for i, w in enumerate(open(words + "/names").read().split("\n"))}
at, count = runs(changes(term, doc))
term, doc = term[at], doc[at]
first, many = runs(changes(term))
size = np.bincount(doc, count, int(doc.max()) + 1).astype(np.uint32)
os.makedirs(out, exist_ok=True)


def write(file, values):
    """Each list of values after its length."""
    whole = np.empty(len(values) + len(first), np.uint32)
    heads = first + np.arange(len(first))
    keep = np.ones(len(whole), bool)
    keep[heads] = False
    whole[heads], whole[keep] = many, values
    whole.tofile(file)


write(out + "/c.freqs", count)
write(out + "/part", doc)
with open(out + "/c.docs", "wb") as f:
    np.array([1, len(size)], np.uint32).tofile(f)
    f.write(open(out + "/part", "rb").read())
with open(out + "/c.sizes", "wb") as f:
    np.array([len(size)], np.uint32).tofile(f)
    size.tofile(f)
os.remove(out + "/part")


def run(program, *a):
    began = time.perf_counter()
    said = subprocess.run([f"{programs}/{program}", *a], check=True, capture_output=True, text=True).stdout
    return said, time.perf_counter() - began


scorer = ["-s", "bm25", "--bm25-k1", "1.2", "--bm25-b", "0.75"]
result = {"documents": len(size), "postings": len(doc)}
result["wand_seconds"] = run("create_wand_data", "-c", out + "/c", "-o", out + "/wand", "-b", "128", *scorer)[1]
result["wand_bytes"] = os.path.getsize(out + "/wand")
asked = questions(name, flat, 100)
kinds = [k for k in ("word", "all", "any") if k in asked]
for kind in kinds:
    with open(f"{out}/{kind}", "w") as f:
        for q in asked[kind]:
            known = [str(ids[w]) for w in dict.fromkeys(q["words"]) if w in ids]
            if len(known) == len(set(q["words"])) or known and q.get("any"):
                f.write("\t".join(known) + "\n")
for encoding in ("block_simdbp", "block_optpfor", "pefopt"):
    index = f"{out}/{encoding}"
    here = result[encoding] = {"seconds": run("compress_inverted_index", "-c", out + "/c", "-o", index, "-e", encoding)[1], "bytes": os.path.getsize(index)}
    for kind, ways in {"word": ["ranked_or", "block_max_wand"], "all": ["ranked_and", "block_max_ranked_and"], "any": ["ranked_or", "maxscore", "wand", "block_max_wand", "block_max_maxscore"]}.items():
        for way in ways if kind in kinds else []:
            said = json.loads(run("queries", "-e", encoding, "-i", index, "-w", out + "/wand", "-q", f"{out}/{kind}", "-k", "10", "--runs", "9", "-a", way, *scorer)[0])
            here[f"{kind} {way}"] = {k: v for t in said["times"] if t["query_aggregation"] == "median" for k, v in t.items() if k != "query_aggregation"}
json.dump(result, sys.stdout, indent=1)
