#!/usr/bin/env python3
"""Turns OpenAlex works (https://docs.openalex.org) into documents Meilisearch accepts.

    openalex.py OUT WORKS.gz...
    openalex.py --sample RECORDS OUT
    openalex.py --first RECORDS OUT

Everything is kept. The id loses its address, since keys can't hold a slash, and the abstract becomes text:
as OpenAlex sends it, every word is a field name. Records are taken from the files in turn, 100,000 to a file.

With --sample it first downloads files of OpenAlex's free snapshot, picked by chance until they have so many records,
and deals their records out to packed files of about 100,000. 10,000,000 gives the 10,300,310 papers of elasticsearch.md
and boolean.md: 29 files, 12 GB to download. That's with the snapshot of 14 October 2026; a later one has other files.

--first takes the beginning of one file, so 20,000 records are there in seconds.
"""
import concurrent.futures, gzip, itertools, json, os, random, sys, urllib.request

PLACE = "https://openalex.s3.amazonaws.com/"


def document(line):
    work = json.loads(line)
    work["id"] = work["id"].rsplit("/", 1)[1]
    places = work.pop("abstract_inverted_index", None)
    if places:
        work["abstract"] = " ".join(w for _, w in sorted((at, w) for w, ats in places.items() for at in ats))
    return json.dumps(work, ensure_ascii=False, separators=(",", ":")) + "\n"


def convert(out, files):
    sources = [gzip.open(f) for f in files]
    lines = (line for group in itertools.zip_longest(*sources) for line in group if line)
    for n in itertools.count():
        part = list(itertools.islice(lines, 100_000))
        if not part:
            break
        with open(f"{out}/{n:04}.ndjson", "w") as f:
            f.writelines(map(document, part))
        print(n, flush=True)


def pick(records):
    """Files with at least so many records together. A file's chance grows with its records."""
    with urllib.request.urlopen(PLACE + "data/jsonl/works/manifest.json") as f:
        listed = json.load(f)
    pool = [f for f in listed["files"] if f["meta"]["record_count"]]
    random.seed(7)
    picked, n = [], 0
    while n < records:
        file = random.choices(pool, [f["meta"]["record_count"] for f in pool])[0]
        pool.remove(file)
        picked.append(file)
        n += file["meta"]["record_count"]
    print(f"snapshot of {listed['date']}: {len(picked)} files, {n:,} records, {sum(f['meta']['content_length'] for f in picked) / 1e9:.1f} GB", flush=True)
    return picked, n


def deal(out, i, file, shards):
    """Downloads a file and packs its records, some for each packed file. Tells which piece is for which file, and its length."""
    raw = f"{out}/{i}.part"
    for left in (2, 1, 0):
        try:
            urllib.request.urlretrieve(file["url"].replace("s3://openalex/", PLACE).replace("=", "%3D"), raw)
            break
        except OSError:
            if not left:
                raise
    chance, parts, pieces = random.Random(i), [[] for _ in range(shards)], []
    with gzip.open(raw) as lines, open(f"{out}/{i}.pieces", "wb") as f:

        def write():
            for n, part in enumerate(parts):
                if part:
                    pieces.append((n, f.write(gzip.compress("".join(part).encode("utf-8", "surrogatepass"), 6, mtime=0))))
                    part.clear()

        for n, line in enumerate(lines, 1):
            parts[chance.randrange(shards)].append(document(line))
            if n % 40_000 == 0:
                write()
        write()
    os.remove(raw)
    return pieces


def sample(records, out, processes):
    os.makedirs(out)
    files, n = pick(records)
    with concurrent.futures.ProcessPoolExecutor(processes) as pool:
        jobs = [pool.submit(deal, out, i, f, max(1, n // 100_000)) for i, f in enumerate(files)]
        # Joined in the order the files were picked in, so that the same sample has its records in the same order each time.
        for i, job in enumerate(jobs):
            pieces = job.result()
            with open(f"{out}/{i}.pieces", "rb") as f:
                for shard, size in pieces:
                    # A gzip file may have several parts.
                    with open(f"{out}/{shard:04}.ndjson.gz", "ab") as packed:
                        packed.write(f.read(size))
            os.remove(f"{out}/{i}.pieces")
            print(f"{i + 1} of {len(files)}", flush=True)


def first(records, out):
    with urllib.request.urlopen(PLACE + "data/jsonl/works/manifest.json") as f:
        files = [f for f in json.load(f)["files"] if f["meta"]["record_count"] >= records]
    # If it's gone one day, the next one does as well.
    url = min(f["url"] for f in files if f["url"] >= "s3://openalex/data/jsonl/works/updated_date=2025-10-10/")
    with urllib.request.urlopen(url.replace("s3://openalex/", PLACE).replace("=", "%3D")) as packed, gzip.open(packed) as lines:
        some = [document(line) for line in itertools.islice(lines, records)]
    os.makedirs(out, exist_ok=True)
    with open(f"{out}/0000.ndjson", "w", encoding="utf-8") as f:
        f.writelines(some)
    print(f"{len(some)} records of {url}")


if __name__ == "__main__":
    if sys.argv[1] == "--sample":
        sample(int(sys.argv[2]), sys.argv[3], min(12, os.cpu_count()))
    elif sys.argv[1] == "--first":
        first(int(sys.argv[2]), sys.argv[3])
    else:
        os.makedirs(sys.argv[1], exist_ok=True)
        convert(sys.argv[1], sys.argv[2:])
