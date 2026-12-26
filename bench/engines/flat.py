#!/usr/bin/env python3
"""Turns the data sets into one plain shape that every engine can load, so that they all index the same words.

    flat.py DATA OUT [SET...]

Each line has `id`, `text` (the searchable fields, lowercased, with one space between words), the fields to filter and
sort by, and `source`, the original document as a string. Words are runs of letters and digits; those over 40 bytes are
left out, because some engines drop them and others don't. Needs orjson.
"""
import glob, multiprocessing, os, re, sys, unicodedata
import orjson

WORD = re.compile(r"[^\W_]+")
FILES = {"movies": "movies.json", "hackernews": "hackernews/*.ndjson", "openalex": "openalex/*.ndjson"}


def words(text):
    return " ".join(w for w in WORD.findall(unicodedata.normalize("NFKC", text or "").lower()) if len(w.encode()) <= 40)


def movies(d):
    return {"id": str(d["id"]), "text": [words(d["title"]), words(d["overview"])], "genres": d["genres"], "date": d["release_date"] or 0}


def hackernews(d):
    return {"id": str(d["id"]), "text": [words(d.get("title"))], "by": d.get("by") or "", "score": d.get("score") or 0, "time": d.get("time") or 0}


def openalex(d):
    return {"id": d["id"], "text": [words(d["title"]), words(d.get("abstract")),
                                    " ".join(words(a["author"]["display_name"]) for a in d["authorships"])],
            "year": d["publication_year"] or 0, "type": d["type"] or "", "language": d["language"] or "",
            "oa": bool(d["open_access"]["is_oa"]), "cited": d["cited_by_count"] or 0,
            "field": ((d["primary_topic"] or {}).get("field") or {}).get("display_name") or ""}


def convert(job):
    name, source, out = job
    make, count = globals()[name], 0
    with open(source, "rb") as f, open(out, "wb") as o:
        for line in orjson.loads(f.read()) if source.endswith(".json") else f:
            d = line if isinstance(line, dict) else orjson.loads(line)
            flat = make(d)
            flat["source"] = orjson.dumps(d).decode()
            o.write(orjson.dumps(flat) + b"\n")
            count += 1
    return out, count


if __name__ == "__main__":
    data, out, jobs = sys.argv[1], sys.argv[2], []
    for name in sys.argv[3:] or FILES:
        os.makedirs(f"{out}/{name}", exist_ok=True)
        found = sorted(glob.glob(f"{data}/{FILES[name]}"), key=lambda f: int(re.sub(r"\D", "", os.path.basename(f)) or 0))
        jobs += [(name, f, f"{out}/{name}/{i:02}.ndjson") for i, f in enumerate(found)]
    with multiprocessing.Pool(6) as pool:
        for done in pool.imap(convert, jobs):
            print(*done, flush=True)
