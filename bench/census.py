#!/usr/bin/env python3
"""Counts what all works of OpenAlex have, and how many bytes sic needs for an even share of them, with and without an abstract.

    census.py FILES OUT [--server SIC] [--every N] [--cores N] [--files N] [--seed N] [--commit HASH] [-- OPTIONS]

FILES is the folder of a snapshot's works, with files such as updated_date=2026-10-14/part_0000.gz. Each is read whole, since the works in a
file lie in groups that are alike: the start of a file isn't like the rest of it. Every 46th work (--every) goes into a sample
in OUT/sample, from a place in each file that depends on its name, so that the same snapshot always gives the same sample.
--files takes only so many files, picked by chance.

With --server, a sic binary, that sample is loaded three times: all of it, the works with an abstract, and those without. The settings are those of the 10.3 million
papers in elasticsearch.md. A load is over once nothing is left to merge. What follows `--` goes to the server. A sic that
was built in a clone doesn't know its commit, so --commit has to say it.

OUT/census.json has the counts of each file and the bytes of each part of the three indexes. Files that are counted and loads that are over aren't
done again, so the same command goes on after a stop. Every core (--cores) reads a file of its own. It needs Linux and Python 3.8.
"""
import argparse, collections, glob, gzip, itertools, json, math, multiprocessing, os, platform, random, re, shutil, sys, time, zlib
sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "engines")]
from bench import create, settle, start, stop, used
from openalex import document
from parts import parts
from race import CITED, FILTERABLE, SEARCHABLE, YEAR

ABSTRACT, REFERENCES, AUTHORS = b'"abstract_inverted_index":{"', b'"referenced_works":["', b'"authorships":[{'
# The works of a file by what they have. For all: how many, and how many have no authors. For the sample: how many, and these sums.
KINDS = ("abstract, references", "abstract", "references", "neither")
SUMS = ("json_bytes", "title_words", "abstract_words", "authors", "references", "related", "concepts", "keywords", "topics", "locations")
LISTS = ("authorships", "referenced_works", "related_works", "concepts", "keywords", "topics", "locations")
UPLOAD = 100_000


def kind(abstract, references):
    return KINDS[(0 if abstract else 2) + (0 if references else 1)]


def count(job):
    """Reads one file, and writes its counts and its part of the sample."""
    path, name, every, out = job
    done = f"{out}/counts/{name}.json"
    if os.path.exists(done):
        with open(done) as f:
            return json.load(f)
    found = {k: [0, 0] for k in KINDS}
    sampled = {k: [0] * (1 + len(SUMS)) for k in KINDS}
    first = zlib.crc32(name.encode()) % every
    with gzip.open(path) as lines, gzip.open(f"{out}/sample/{name}.gz", "wb", 1) as sample:
        for n, line in enumerate(lines):
            which = kind(ABSTRACT in line, REFERENCES in line)
            found[which][0] += 1
            found[which][1] += AUTHORS not in line
            if n % every == first:
                text = document(line)
                work = json.loads(text)
                # The quick look at the bytes has to agree with the work itself.
                assert which == kind(work.get("abstract"), work.get("referenced_works")), f"{name}, line {n}"
                row = (1, len(text.encode()), len((work.get("title") or "").split()), len((work.get("abstract") or "").split()),
                       *(len(work.get(k) or ()) for k in LISTS))
                sampled[which] = [a + b for a, b in zip(sampled[which], row)]
                sample.write(text.encode())
    result = {"name": name, "works": found, "sample": sampled}
    with open(done + ".new", "w") as f:
        json.dump(result, f)
    os.rename(done + ".new", done)
    return result


def body(job):
    """The works of some files as one upload, packed: only those with an abstract, only those without, or all."""
    files, wanted = job
    packer, out, n = zlib.compressobj(1, zlib.DEFLATED, 31), [], 0
    for path in files:
        with gzip.open(path) as lines:
            for line in lines:
                if wanted is None or bool(json.loads(line).get("abstract")) == wanted:
                    out.append(packer.compress(line))
                    n += 1
    return n, b"".join(out) + packer.flush()


def load(server, folder, options, pool, groups, wanted):
    """Loads a sample and says how long it took, and what it takes on disk by part."""
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    process, client, _ = start(server, folder, *options)
    try:
        create(client, {"searchableAttributes": SEARCHABLE, "filterableAttributes": FILTERABLE, "sortableAttributes": [YEAR, CITED]})
        began, sent, tasks = time.time(), 0, []
        # Four uploads are packed ahead and two wait in the server: more would only take room.
        left, packing = iter(groups), collections.deque()
        while True:
            packing.extend(pool.apply_async(body, ((files, wanted),)) for files in itertools.islice(left, 4 - len(packing)))
            if not packing:
                break
            n, packed = packing.popleft().get()
            if n:
                tasks.append(client.ask("POST", "/indexes/docs/documents?primaryKey=id", packed, "application/x-ndjson", "gzip")["taskUid"])
                sent += n
            if len(tasks) > 2:
                client.wait(tasks[-3])
        for task in tasks[-3:]:
            client.wait(task)
        searchable = time.time() - began
        settle(process, client)
        state = client.ask("GET", "/indexes/docs/stats?showInternalDatabaseSizes=true")
        if state["numberOfDocuments"] != sent or state["internalDatabaseSizes"]["segmentsToMerge"]:
            raise SystemExit(f"{sent} works sent, but the index says {state}")
        result = {"works": sent, "searchable_seconds": round(searchable, 1), "rest_seconds": round(time.time() - began, 1), "cpu_seconds": round(used(process), 1)}
    finally:
        stop(process)
    sizes, segments = {}, 0
    for path in glob.glob(folder + "/data/indexes/*/*"):
        size = os.path.getsize(path)
        segments += path.endswith(".seg")
        starts = parts(path) if path.endswith(".seg") else [(0, "document model" if path.endswith(".part") else "other files")]
        for (at, name), end in zip(starts, [at for at, _ in starts[1:]] + [size]):
            sizes[name] = sizes.get(name, 0) + end - at
    return {**result, "segments": segments, "bytes": sum(sizes.values()), "parts": dict(sorted(sizes.items(), key=lambda x: -x[1]))}


def share(counts, part):
    """A share of all works, and how far a guess from files instead of works may be off: 1.96 standard errors between files."""
    rows = [(part(c), sum(n for n, _ in c["works"].values())) for c in counts]
    a, b = sum(x for x, _ in rows), sum(x for _, x in rows)
    return a / b, 1.96 * math.sqrt(len(rows) * sum((x - a / b * n) ** 2 for x, n in rows) / max(1, len(rows) - 1)) / b


def show(result):
    counts = result["files"]
    total = {k: sum(c["works"][k][0] for c in counts) for k in KINDS}
    print(f"\n{sum(total.values()):,} works in {len(counts):,} files")
    for title, part in [(k, lambda c, k=k: c["works"][k][0]) for k in KINDS] + [("with an abstract", lambda c: c["works"][KINDS[0]][0] + c["works"][KINDS[1]][0]),
                        ("no authors", lambda c: sum(x for _, x in c["works"].values())), ("no abstract, references or authors", lambda c: c["works"]["neither"][1])]:
        a, off = share(counts, part)
        print(f"{title:36} {a:7.2%}   between files ±{off:.2%}")
    picked = {k: [sum(c["sample"][k][i] for c in counts) for i in range(1 + len(SUMS))] for k in KINDS}
    print(f"\n{'means of the sample':24}{'all':>12}{'abstract':>12}{'none':>12}")
    for i, name in enumerate(("works", *SUMS)):
        cells = [sum(picked[k][i] for k in ks) / (1 if i == 0 else max(1, sum(picked[k][0] for k in ks))) for ks in (KINDS, KINDS[:2], KINDS[2:])]
        print(f"{name:24}" + "".join(f"{x:12,.{0 if i < 2 else 2}f}" for x in cells))
    if loads := result.get("loads"):
        print(f"\n{'bytes a work':24}" + "".join(f"{name:>18}" for name in loads))
        for name in next(iter(loads.values()))["parts"]:
            print(f"{name:24}" + "".join(f"{x['parts'].get(name, 0) / x['works']:18.2f}" for x in loads.values()))
        for name in ("bytes", "works", "segments", "searchable_seconds", "rest_seconds", "cpu_seconds"):
            print(f"{name:24}" + "".join(f"{x[name] / (x['works'] if name == 'bytes' else 1):18,.{2 if name == 'bytes' else 0}f}" for x in loads.values()))


def main():
    own, options = (sys.argv[1:sys.argv.index("--")], sys.argv[sys.argv.index("--") + 1:]) if "--" in sys.argv else (sys.argv[1:], [])
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("works"), a.add_argument("out"), a.add_argument("--server"), a.add_argument("--commit")
    a.add_argument("--every", type=int, default=46), a.add_argument("--files", type=int), a.add_argument("--seed", type=int, default=7)
    a.add_argument("--cores", type=int, default=len(os.sched_getaffinity(0)))
    a = a.parse_args(own)
    if a.server and not a.commit:
        raise SystemExit("--commit has to say which sic this is")
    paths = sorted(glob.glob(a.works + "/**/*.gz", recursive=True))
    if not paths:
        raise SystemExit(f"no .gz files in {a.works}")
    if a.files:
        paths = sorted(random.Random(a.seed).sample(paths, min(a.files, len(paths))))
    # The same name wherever the snapshot lies, and whether its folders were kept or became a part of the name.
    names = [re.sub(r"[/ ]", "_", re.search(r"updated_date=.*", p)[0] if "updated_date=" in p else os.path.basename(p))[:-3] for p in paths]
    if len(set(names)) < len(names):
        raise SystemExit("two files have the same name")
    for folder in ("counts", "sample"):
        os.makedirs(f"{a.out}/{folder}", exist_ok=True)
    kept = a.out + "/census.json"
    result = {}
    if os.path.exists(kept):
        with open(kept) as f:
            result = json.load(f)
    asked, loading = {"every": a.every, "files": a.files, "seed": a.seed}, {"commit": a.commit, "options": options}
    if result.get("asked", asked) != asked or (a.server and result.get("loads") and result["loading"] != loading):
        raise SystemExit(f"{a.out} is from {result['asked']}, {result['loading']}")
    result = {"asked": asked, "loading": loading if a.server else result.get("loading"), "cores": a.cores, "loads": result.get("loads", {}), "files": []}

    def save():
        with open(kept + ".new", "w") as f:
            json.dump(result, f)
        os.rename(kept + ".new", kept)

    # Before the counting, so that a stop during it doesn't lose what was asked for.
    save()
    began = time.time()
    # The largest first, so that no core has a long file left at the end.
    jobs = sorted(zip(paths, names), key=lambda x: -os.path.getsize(x[0]))
    with multiprocessing.Pool(a.cores) as pool:
        counts = {}
        for c in pool.imap_unordered(count, [(p, n, a.every, a.out) for p, n in jobs]):
            counts[c["name"]] = c
            if len(counts) % 50 == 0 or len(counts) == len(names):
                print(f"{len(counts)} of {len(names)} files after {time.time() - began:.0f} s", flush=True)
        result["files"] = [counts[n] for n in names]
        save()
        if a.server:
            # Files by chance, as many together as make an upload.
            groups, n = [[]], 0
            for name in random.Random(a.seed).sample(names, len(names)):
                if n >= UPLOAD:
                    groups, n = groups + [[]], 0
                groups[-1].append(f"{a.out}/sample/{name}.gz")
                n += sum(x[0] for x in counts[name]["sample"].values())
            for title, wanted in (("all", None), ("with an abstract", True), ("without", False)):
                if title not in result["loads"]:
                    folder = f"{a.out}/index"
                    result["loads"][title] = load(os.path.abspath(a.server), os.path.abspath(folder), options, pool, groups, wanted)
                    shutil.rmtree(folder)
                    save()
                    print(f"{title}: loaded after {time.time() - began:.0f} s", flush=True)
    show(result)


if __name__ == "__main__":
    main()
