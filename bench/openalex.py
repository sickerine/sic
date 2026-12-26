#!/usr/bin/env python3
"""Turns OpenAlex works (https://docs.openalex.org) into documents Meilisearch accepts.

    openalex.py OUT WORKS.gz...

Everything is kept. The id loses its address, since keys can't hold a slash, and the abstract becomes text:
as OpenAlex sends it, every word is a field name. Records are taken from the files in turn, 100,000 to a file.
"""
import gzip, itertools, json, os, sys


def document(line):
    work = json.loads(line)
    work["id"] = work["id"].rsplit("/", 1)[1]
    places = work.pop("abstract_inverted_index", None)
    if places:
        work["abstract"] = " ".join(w for _, w in sorted((at, w) for w, ats in places.items() for at in ats))
    return json.dumps(work, ensure_ascii=False, separators=(",", ":")) + "\n"


out, sources = sys.argv[1], [gzip.open(f) for f in sys.argv[2:]]
os.makedirs(out, exist_ok=True)
lines = (line for group in itertools.zip_longest(*sources) for line in group if line)
for n in itertools.count():
    part = list(itertools.islice(lines, 100_000))
    if not part:
        break
    with open(f"{out}/{n:04}.ndjson", "w") as f:
        f.writelines(map(document, part))
    print(n, flush=True)
