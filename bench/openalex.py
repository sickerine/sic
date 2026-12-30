#!/usr/bin/env python3
"""Turns OpenAlex works (https://docs.openalex.org) into documents Meilisearch accepts.

    openalex.py OUT WORKS.gz...
    openalex.py --sample RECORDS OUT
    openalex.py --keep FOLDER MANIFEST [N]

Everything is kept. The id loses its address, since keys can't hold a slash, and the abstract becomes text:
as OpenAlex sends it, every word is a field name. Records are taken from the files in turn, 100,000 to a file.

With --sample it first downloads files of OpenAlex's free snapshot, picked by chance until they have so many records,
and deals their records out to packed files of about 100,000. 10,000,000 gives the 10,300,310 papers of elasticsearch.md
and boolean.md: 29 files, 12 GB to download. That's with the snapshot of 14 October 2026; a later one has other files.

With --keep it only downloads the files of a snapshot's list, or every Nth from the second on, eight at a time. They stay as they are, and
all_papers.py takes them from there with --files. The same command goes on after a stop, and ends with 1 as long as files are missing.
"""
import concurrent.futures, gzip, itertools, json, os, random, socket, sys, time, urllib.request

PLACE = "https://openalex.s3.amazonaws.com/"
# Of papers sorted by subject so many come first, whatever theirs is.
MIXED = 3_000_000
# So many are in a file to load, of these and of those that follow by subject. The more papers an upload has, the more sic joins at once after it, and from
# 1.5 million on it learns from what it joins. By subject that would be a few subjects, and what comes next would be packed like them. After 30,000 papers it
# joins about a million. After as few it would learn from too few in the beginning, and once more from all in the end.
FIRST, SORTED = 125_000, 30_000


def rules(listed):
    """What decides how the papers of a snapshot are cut into files to load, besides which of its files are taken."""
    return {"snapshot": listed["date"], "mixed": MIXED, "first": FIRST, "sorted": SORTED}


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


def chosen(listed, every=None):
    """The files of a snapshot's list that have records, or every so many of them from the second on."""
    files = [f for f in listed["files"] if f["meta"]["record_count"]]
    return files[1::every] if every else files


def kept_as(folder, file):
    return os.path.join(folder, file["url"].split("/works/")[1].replace("/", "_"))


def download(file, to):
    socket.setdefaulttimeout(30)  # Otherwise a connection that says nothing any more is waited for without end.
    for left in (2, 1, 0):
        try:
            urllib.request.urlretrieve(file["url"].replace("s3://openalex/", PLACE).replace("=", "%3D"), to)
            break
        except OSError:
            if not left:
                raise


def keep_all(folder, listed, every):
    """Downloads what isn't in the folder yet, and returns how many files are still missing."""
    os.makedirs(folder, exist_ok=True)
    files = chosen(listed, every)
    missing, began, came = [f for f in files if not os.path.exists(kept_as(folder, f))], time.time(), 0
    size = lambda some: sum(f["meta"]["content_length"] for f in some) / 1e9
    print(f"snapshot of {listed['date']}: {len(files):,} files, {size(files):.1f} GB; {len(missing):,} to download, {size(missing):.1f} GB", flush=True)

    def get(file):
        new = kept_as(folder, file) + ".new"
        download(file, new)
        if os.path.getsize(new) != file["meta"]["content_length"]:
            raise OSError(f"{os.path.getsize(new):,} bytes instead of {file['meta']['content_length']:,}")
        os.replace(new, kept_as(folder, file))

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        jobs = {pool.submit(get, f): f for f in missing}
        for n, job in enumerate(concurrent.futures.as_completed(jobs), 1):
            if error := job.exception():
                print(f"{jobs[job]['url']} didn't come: {error}", flush=True)
            else:
                came += jobs[job]["meta"]["content_length"]
            if n % 20 == 0 or n == len(jobs):
                print(f"{n} of {len(jobs)}, {came / 1e9:.1f} GB in {time.time() - began:.0f} s", flush=True)
    left = sum(not os.path.exists(kept_as(folder, f)) for f in files)
    print(f"{left} FILES MISSING: the same command goes on" if left else f"all {len(files):,} files are there", flush=True)
    return left


def deal(out, i, file, shards, level=6, kept=None, keep=False):
    """Downloads a file and packs its records, some for each packed file. Tells which piece is for which file, and its length.
    A file that's in the folder `kept` isn't downloaded, and with `keep` those that are come there."""
    raw = f"{out}/{i}.part"
    known = kept and kept_as(kept, file)
    here = known if known and os.path.exists(known) else raw
    if here == raw:
        download(file, raw)
    chance, parts, pieces = random.Random(i), [[] for _ in range(shards)], []
    with gzip.open(here) as lines, open(f"{out}/{i}.pieces", "wb") as f:

        def write():
            for n, part in enumerate(parts):
                if part:
                    pieces.append((n, f.write(gzip.compress("".join(part).encode("utf-8", "surrogatepass"), level, mtime=0))))
                    part.clear()

        for n, line in enumerate(lines, 1):
            parts[chance.randrange(shards)].append(document(line))
            if n % 40_000 == 0:
                write()
        write()
    if n != file["meta"]["record_count"]:
        raise OSError(f"{file['url']} has {n:,} records instead of {file['meta']['record_count']:,}")
    if here == raw:
        os.replace(raw, known) if keep else os.remove(raw)
    return pieces


def sample(records, out, processes):
    dealt(*pick(records), out, processes)


def dealt(files, n, out, processes, level=6, kept=None, keep=False):
    """Downloads files with n records together and deals these out to packed files of about 100,000. See `deal` for kept files."""
    os.makedirs(out)
    with concurrent.futures.ProcessPoolExecutor(processes) as pool:
        jobs = [pool.submit(deal, out, i, f, max(1, n // 100_000), level, kept, keep) for i, f in enumerate(files)]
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


if __name__ == "__main__":
    if sys.argv[1] == "--sample":
        sample(int(sys.argv[2]), sys.argv[3], min(12, os.cpu_count()))
    elif sys.argv[1] == "--keep":
        with open(sys.argv[3]) as f:
            sys.exit(keep_all(sys.argv[2], json.load(f), int(sys.argv[4]) if len(sys.argv) > 4 else None) > 0)
    else:
        os.makedirs(sys.argv[1], exist_ok=True)
        convert(sys.argv[1], sys.argv[2:])
