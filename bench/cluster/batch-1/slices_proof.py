#!/usr/bin/env python3
"""Does an index put together from slices answer as one load of the same papers? python3 slices_proof.py BENCH WORK SIC PAPERS [--files N] [--slices N] [--cores N] [--all] [--model] [--sample N]

PAPERS has packed files of OpenAlex's papers, no paper twice. One in --sample (100) of them, from all files, and each that has a field no paper before it in its file had,
give the snapshot that every slice begins with: sic refuses slices that have each found new fields in another order. Each slice
is a server of its own with some of the files, one after the other on this computer. Then the same files go to one server, in the same order, which
begins with nothing. Both get the same searches, and whole replies are compared: IDs, order, scores, totals and facets.
With --all every field can be searched, as without settings, each paper also has a vector, a place and a shape made from its number, and the one server
begins with the snapshot too, as the order of the fields counts then.
Among more than 65,536 papers sic doesn't compare the vectors of all, and finds a little fewer of the nearest the more segments there are, however they came
about. So before the joins those searches needn't find the same papers. Instead, what both find has to be told alike, each score has to be the true one, and of
the 50 nearest at most BEHIND fewer may be found than by the one load. With a filter that leaves few papers, all are compared and the replies have to be the same.
A slice learns to pack papers anew once it has nine times as many as the sample, and packs all it has again. With --model the first and the last slice are loaded
once more when the proof is done, from a sample too large for that. WORK/model.txt says what they took both times.
WORK/proof.txt says RIGHT, or WRONG and where. WORK/differ.json has the replies that differ, with the nearest papers beside them."""
import argparse, collections, concurrent.futures, glob, gzip, heapq, json, math, multiprocessing, operator, os, random, shutil, struct, subprocess, sys, threading, time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("bench"), p.add_argument("work", type=Path), p.add_argument("sic"), p.add_argument("papers")
p.add_argument("--files", type=int), p.add_argument("--slices", type=int, default=6), p.add_argument("--cores", type=int, default=8), p.add_argument("--all", action="store_true")
p.add_argument("--model", action="store_true"), p.add_argument("--sample", type=int, default=100)
a = p.parse_args()
sys.path[:0] = [a.bench]
import large
import bench
from bench import disk, settle, to_merge
from grow import numbered, write

WIDTH, NEAREST, BEHIND = 32, 50, .02
# A fifth more than a ninth of a slice.
LARGE = 1.2 / 9 / a.slices
work = a.work.resolve()
plan = {**large.OPENALEX}
settings = large.index_settings(plan)
if a.all:
    settings = {**settings, "searchableAttributes": ["*"], "filterableAttributes": settings["filterableAttributes"] + ["_geo", "_geojson"], "sortableAttributes": settings["sortableAttributes"] + ["_geo"],
                "embedders": {"e": {"source": "userProvided", "dimensions": WIDTH}}}


def start(*given):
    """A server that also ends when this script does, whatever ends it."""
    process, client, seconds = bench.start(*given)
    guards[process.pid] = large.tied(process.pid)
    return process, client, seconds


def stop(process):
    guard = guards.pop(process.pid)
    guard.kill(), guard.communicate()
    return bench.stop(process)


guards = {}


def keep_apart(store, *end):
    """Keeps a server that isn't running yet from joining segments, so that what it says is about the slices as they are."""
    subprocess.run([Path(__file__).with_name("apart.sh"), f"{store}/data", *end], check=True)


def ended(folders):
    """Waits until nothing works in the slices' folders any more. sic locks them, but some shared disks have no locks."""
    for _ in range(60):
        busy = set()
        for path in glob.glob("/proc/[0-9]*/cwd"):
            try:
                busy.add(os.readlink(path))
            except OSError:
                pass
        if not any(os.path.dirname(f) in busy for f in folders):
            return
        time.sleep(1)
    sys.exit("NOT PUT TOGETHER: a slice's server still runs")


def files_of(store):
    return {(s.st_dev, s.st_ino) for s in map(os.stat, glob.glob(f"{store}/indexes/*/*.seg"))}


def dressed(line):
    """A paper with a vector near those of its field, a place and sometimes a shape."""
    paper = json.loads(line)
    chance = random.Random(paper["id"])
    middle = random.Random(str((paper.get("primary_topic") or {}).get("field")))
    x, y = round(chance.uniform(-170, 170), 3), round(chance.uniform(-80, 80), 3)
    paper["_vectors"] = {"e": [round(middle.gauss(0, 1) + chance.gauss(0, .4), 3) for _ in range(WIDTH)]}
    if chance.random() < .5:
        paper["_geo"] = {"lat": y, "lng": x}
    elif chance.random() < .5:
        paper["_geojson"] = {"type": "Polygon", "coordinates": [[[x, y], [x + 2, y], [x + 1, y + 3], [x, y]]]}
    return json.dumps(paper, ensure_ascii=False).encode() + b"\n"


def fields(value, above=""):
    """The names of all fields in a paper, those inside of others too."""
    for name, inner in value.items() if isinstance(value, dict) else ():
        yield above + name
        yield from fields(inner, f"{above}{name}.")
    for inner in value if isinstance(value, list) else ():
        yield from fields(inner, above)


def prepared(given):
    """Counts a file's papers, takes some of them, and what has a new field. With --all it writes the file again, with --model it takes a larger sample too."""
    file, out = given
    chance, some, count, known = random.Random(os.path.basename(file)), [], 0, set()
    second, more = random.Random(file), []
    into = gzip.open(out, "wb", 1) if a.all else None
    with gzip.open(file, "rb") as source:
        for line in source:
            if line.isspace():
                continue
            count += 1
            if into:
                line = dressed(line)
                into.write(line)
            its = set(fields(json.loads(line)))
            if chance.randrange(a.sample) == 0 or not its <= known:
                some.append(line)
            if a.model and (second.random() < LARGE or not its <= known):
                more.append(line)
            known |= its
    if into:
        into.close()
    return count, b"".join(some), b"".join(more)


def alike(a, b):
    return sum(map(operator.mul, a, b))


def nearest(given):
    """The nearest papers of a file for each question, and how near those are that were found."""
    file, questions, found = given
    best, near = [[] for _ in questions], {}
    with gzip.open(file, "rb") as source:
        for line in source:
            paper = json.loads(line)
            vector, id = paper["_vectors"]["e"], paper["id"]
            length = math.sqrt(alike(vector, vector))
            for i, question in enumerate(questions):
                score = (1 + alike(question, vector) / length) / 2
                if id in found[i]:
                    near[i, id] = score
                if len(best[i]) < NEAREST:
                    heapq.heappush(best[i], (score, id))
                elif score > best[i][0][0]:
                    heapq.heapreplace(best[i], (score, id))
    return best, near


def begin(folder, *flags):
    """Starts a server on a folder once, so that it has what the flags say, and tells how long that took."""
    folder.mkdir(parents=True, exist_ok=True)
    process, client, seconds = start(a.sic, str(folder), *flags)
    return process, client, seconds


def records(store, papers):
    """What the papers themselves take, as they come back in replies."""
    total = 0
    for path in glob.glob(f"{store}/data/indexes/*/*.seg"):
        with open(path, "rb") as f:
            # The footer says where the columns start, and right before them is how long the records are.
            f.seek(-32, 2)
            f.seek(struct.unpack("<Q", f.read(8))[0] - 8)
            total += struct.unpack("<Q", f.read(8))[0]
    return f"records {total / papers:.2f} bytes a paper"


def learned(store):
    """From how many of how many papers an index last learned to pack them."""
    known = json.loads(next(Path(store).glob("data/indexes/*/manifest")).read_bytes()[:-8])
    return known["training_rows"], known["trained_for"]


def main():
    files = sorted(glob.glob(f"{a.papers}/*.ndjson.gz"), key=numbered)[:a.files]
    if len(files) < a.slices or a.files and len(files) != a.files:
        sys.exit(f"NOT STARTED: {len(files)} files of papers")
    if work.exists():
        sys.exit(f"NOT STARTED: {work} is there already")
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:a.cores])
    (work / "papers").mkdir(parents=True), (work / "one").mkdir(), (work / "joined").mkdir()
    out = [f"{work}/papers/{os.path.basename(f)}" for f in files]
    with concurrent.futures.ProcessPoolExecutor(a.cores, multiprocessing.get_context("fork")) as pool:
        ready = list(pool.map(prepared, zip(files, out)))
    if a.all:
        files = out
    counts, told = [c for c, _, _ in ready], []

    def tell(line):
        told.append(line)
        print(line, flush=True)

    def sampled(name, uploads):
        """The snapshot of a sample, which slices begin with."""
        process, client, _ = begin(work / name, "--snapshot-dir", str(work / f"{name}-kept"))
        large.create(client, settings)
        for one in uploads:
            client.wait(client.ask("POST", "/indexes/docs/documents", one, "application/x-ndjson")["taskUid"])
            if len(uploads) > 1:
                # It learns from more of them once it has nothing else to do.
                settle(process, client)
        client.wait(client.ask("POST", "/snapshots")["taskUid"])
        stop(process)
        return glob.glob(f"{work}/{name}-kept/*.snapshot")[0]

    snapshot = sampled("like", [b"".join(s for _, s, _ in ready)])
    tell(f"sic {os.path.basename(a.sic)[:9]}, {sum(counts):,} papers, {a.slices} slices, sample of {sum(s.count(10) for _, s, _ in ready):,} papers, snapshot {os.path.getsize(snapshot) / 1e6:.0f} MB")

    def fill(folder, some, flags):
        """All of some files in a server's store, at rest."""
        (folder / "store").mkdir(parents=True, exist_ok=True)
        if flags:
            process, client, _ = start(a.sic, str(folder / "store"), *flags)
            stop(process)
        large.loaded(a.sic, os.path.basename(a.sic)[:9], folder, {**plan, "settings": settings}, [files[i] for i in some], a.cores, sum(counts[i] for i in some))
        marks = json.loads((folder / "store/grow.json").read_text())["marks"]
        return next(m for m in marks if m.get("what") == "all can be searched")["seconds"]

    # configure() would add the plan's fields to these settings.
    large.index_settings = lambda plan: plan["settings"]
    folders, row = [], 0
    for k in range(a.slices):
        some = range(len(files) * k // a.slices, len(files) * (k + 1) // a.slices)
        folder = work / f"slice{k}"
        seconds = fill(folder, some, ["--import-snapshot", snapshot, "--slice-from", str(row)])
        row += sum(counts[i] for i in some)
        folders.append(f"{folder}/store/data")
        tell(f"slice {k}: {sum(counts[i] for i in some):,} papers, searchable after {seconds:.0f} s, {disk(str(folder / 'store')) / 1e9:.2f} GB")
    seconds = fill(work / "one", range(len(files)), ["--import-snapshot", snapshot, "--slice-from", "0"] if a.all else [])
    about = json.loads((work / "one/store/at-rest.json").read_text())
    tell(f"one load: searchable after {seconds:.0f} s, {about['bytes'] / 1e9:.3f} GB, {about['bytes'] / sum(counts):.1f} bytes a paper, {about['segments']} segments, {records(work / 'one/store', sum(counts))}")

    store = work / "joined/store"
    ended(folders)
    given = set().union(*map(files_of, folders))
    keep_apart(store)
    # sic takes a folder with something in it only if this file says that it's sic's own.
    shutil.copy(f"{folders[0]}/VERSION", f"{store}/data")
    process, client, seconds = begin(store, "--import-slices", ",".join(folders))
    shared = len(given & files_of(f"{store}/data"))
    segments = lambda: len(glob.glob(f"{store}/data/indexes/*/*.seg"))
    has = client.ask("GET", "/indexes/docs/stats")
    tell(f"put together in {seconds:.2f} s: {has['numberOfDocuments']:,} papers, {segments()} segments, {records(store, sum(counts))}; it answers from then on")
    tell(f"the slices' {len(given)} segments were " + ("linked, not copied" if shared == len(given) else "copied, not linked" if not shared else f"linked, but only {shared} of them are still there"))
    if has["numberOfDocuments"] != sum(counts):
        tell("WRONG: papers are missing or there twice")
    stop(process)
    write(store / "at-rest.json", json.dumps({"written by": os.path.basename(a.sic)[:9], "documents": has["numberOfDocuments"], "bytes": disk(str(store)), "uploads": [], "segments": segments()}))

    asked = large.kinds(plan, files[:12], 20)
    if a.all:
        chance = random.Random(3)
        for _ in range(40):
            vector, (x, y) = [round(chance.gauss(0, 1), 3) for _ in range(WIDTH)], (chance.randint(-150, 150), chance.randint(-70, 70))
            word = chance.choice(asked)[1].get("q", "")
            asked += [["vector", {"vector": vector, "hybrid": {"embedder": "e", "semanticRatio": 1}, "limit": NEAREST, "showRankingScore": True}],
                      ["hybrid", {"q": word, "vector": vector, "hybrid": {"embedder": "e", "semanticRatio": .5}, "showRankingScore": True}],
                      ["shape", {"q": word, "filter": f"_geoRadius({y}, {x}, 900000)", "facets": ["type"], "showRankingScore": True}],
                      ["shape", {"q": "", "filter": f"_geoBoundingBox([{y + 8}, {x + 9}], [{y - 8}, {x - 9}])", "showRankingScore": True}],
                      ["near", {"q": word, "sort": [f"_geoPoint({y}, {x}):asc"], "limit": 40, "showRankingScore": True}]]
            few = {"vector": vector, "filter": f"_geoBoundingBox([{y + 8}, {x + 9}], [{y - 8}, {x - 9}])", "showRankingScore": True}
            asked += [["few_vector", {**few, "hybrid": {"embedder": "e", "semanticRatio": 1}, "limit": NEAREST}], ["few_hybrid", {**few, "q": word, "hybrid": {"embedder": "e", "semanticRatio": .5}}]]
        # With only a few questions chance alone would move the share of the nearest by a point.
        asked += [["vector", {"vector": [round(chance.gauss(0, 1), 3) for _ in range(WIDTH)], "hybrid": {"embedder": "e", "semanticRatio": 1}, "limit": NEAREST, "showRankingScore": True}] for _ in range(120)]
    asked += [["details", {**body, "showRankingScoreDetails": True}] for kind, body in asked if "boolean" not in body and random.Random(json.dumps(body)).random() < .2]
    asked += [["all_facets", {"q": q, "facets": ["*"], "limit": 1}] for q in ("", "study of the", "water")]
    write(work / "searches.json", json.dumps(asked, ensure_ascii=False))
    wrong, differ = False, []

    def short(reply):
        return {**reply, "hits": [{k: h[k] for k in ("id", "_rankingScore", "_rankingScoreDetails") if k in h} for h in reply["hits"]]}

    def compare_nearest(name, some):
        """Judges the searches for which not all vectors are compared by the nearest papers there are."""
        nonlocal wrong
        questions = [[v / math.sqrt(alike(body["vector"], body["vector"])) for v in body["vector"]] for _, body, _ in some]
        found = [{h["id"] for reply in replies for h in reply["hits"]} for _, _, replies in some]
        with concurrent.futures.ProcessPoolExecutor(a.cores, multiprocessing.get_context("fork")) as pool:
            parts = list(pool.map(nearest, [(f, questions, found) for f in files]))
        near = {k: v for _, one in parts for k, v in one.items()}
        shares, faults = ([], []), collections.Counter()
        for i, (kind, body, (one, joined)) in enumerate(some):
            best = heapq.nlargest(NEAREST, (x for part, _ in parts for x in part[i]))
            if body["hybrid"]["semanticRatio"] == 1:
                for side, reply in enumerate((one, joined)):
                    shares[side].append(sum(near[i, h["id"]] >= best[-1][0] - 1e-9 for h in reply["hits"]) / NEAREST)
            for reply in (one, joined):
                for h in reply["hits"]:
                    by_vector = body["hybrid"]["semanticRatio"] == 1 or "vectorSort" in json.dumps(h.get("_rankingScoreDetails", {}))
                    faults["scores that aren't the true ones"] += by_vector and abs(h["_rankingScore"] - near[i, h["id"]]) > 1e-5
            theirs = {h["id"]: h for h in one["hits"]}
            faults["papers that both found but tell differently"] += sum(theirs.get(h["id"], h) != h for h in joined["hits"])
            faults["replies that differ in more than their papers"] += {**one, "hits": 0} != {**joined, "hits": 0}
            if one != joined:
                differ.append({"when": name, "kind": kind, "search": body, "one load": short(one), "joined": short(joined), "nearest": [[id, score] for score, id in best]})
        share = [sum(x) / len(x) for x in shares]
        tell(f"{name}, near vectors: {len(some)} searches, {sum(one != joined for _, _, (one, joined) in some)} answered otherwise; of the {NEAREST} nearest papers {share[1] * 100:.2f}% found against {share[0] * 100:.2f}% by one load")
        for what, n in faults.items():
            if n:
                tell(f"  WRONG near vectors, {what}: {n}")
        if share[1] < share[0] - BEHIND:
            tell(f"  WRONG near vectors: more than {BEHIND * 100:.0f} points fewer of the nearest than one load")
        wrong |= any(faults.values()) or share[1] < share[0] - BEHIND

    def compare(name):
        nonlocal wrong
        both, had = [start(a.sic, str(place)) for place in (work / "one/store", store)], segments()
        took, other, some = [0.0, 0.0], [], []
        for n, (kind, body) in enumerate(asked):
            replies = []
            # Taking turns at being first, as the second one finds the processor's memory warm.
            for side in ((0, 1) if n % 2 else (1, 0)):
                before = time.perf_counter()
                reply = both[side][1].ask("POST", "/indexes/docs/search", json.dumps(body))
                took[side] += time.perf_counter() - before
                replies.append({k: v for k, v in reply.items() if k not in ("processingTimeMs", "requestUid")})
            if name == "at-once" and "vector" in body and "filter" not in body:
                some.append((kind, body, replies))
            elif replies[0] != replies[1]:
                differ.append({"when": name, "kind": kind, "search": body, "one load": short(replies[0]), "joined": short(replies[1])})
                other.append((kind, next(k for k in {**replies[0], **replies[1]} if replies[0].get(k) != replies[1].get(k)), body))
        for process, _, _ in both:
            stop(process)
        if name == "at-once" and segments() != had:
            wrong = True
            tell(f"  WRONG: {had} segments became {segments()} meanwhile, so this wasn't about the slices as they are")
        tell(f"{name}, {had} segments: {len(asked) - len(some)} searches, {len(other)} answered otherwise; {took[1] / len(asked) * 1000:.2f} ms each against {took[0] / len(asked) * 1000:.2f} from one load")
        for (kind, what), n in collections.Counter((kind, what) for kind, what, _ in other).most_common(8):
            first = next(body for k, w, body in other if (k, w) == (kind, what))
            tell(f"  WRONG {kind}, {what}: {n}, first {json.dumps(first, ensure_ascii=False)[:150]}")
        wrong |= bool(other)
        if some:
            compare_nearest(name, some)

    # The one load has nothing left to join, but both should run alike.
    for place in (work / "one/store", store):
        keep_apart(place)
    compare("at-once")
    for place in (work / "one/store", store):
        keep_apart(place, "end")
    # Its own joins, in the background as they'd be, with searches meanwhile.
    process, client, _ = start(a.sic, str(store), "--max-indexing-memory", "4GiB", "--max-indexing-threads", str(a.cores))
    began, slow, n = time.time(), [], 0
    over = threading.Event()

    def ask():
        nonlocal n
        mine = type(client)(client.port)
        while not over.is_set():
            before = time.time()
            mine.ask("POST", "/indexes/docs/search", json.dumps(asked[n % 200][1]))
            slow.append(time.time() - before)
            n += 1
            time.sleep(.2)

    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    before = segments()
    # Being asked is work too, so the segments tell when it's done: none changed for ten seconds and none is due.
    last = time.time()
    while time.time() - last < 10 or to_merge(client):
        time.sleep(1)
        if (now := segments()) != before:
            before, last = now, time.time()
    over.set(), thread.join()
    settle(process, client)
    slow.sort()
    tell(f"joined in the background in {last - began:.0f} s with {a.cores} cores, now {segments()} segments; meanwhile {len(slow)} searches, half within {slow[len(slow) // 2] * 1000:.0f} ms, the slowest {slow[-1] * 1000:.0f} ms")
    stop(process)
    size = disk(str(store))
    tell(f"then {size / 1e9:.3f} GB, {size / sum(counts):.1f} bytes a paper, {(size / about['bytes'] - 1) * 100:+.2f}% against one load, {records(store, sum(counts))}")
    write(store / "at-rest.json", json.dumps({**json.loads((store / "at-rest.json").read_text()), "bytes": size, "segments": segments()}))
    compare("at-rest")
    tell("WRONG" if wrong or any(line.startswith("WRONG") for line in told) else "RIGHT: the same replies as one load" + (", but for near vectors before the joins, as they may be" if differ else ""))
    write(work / "differ.json", json.dumps(differ[:400], ensure_ascii=False))
    write(work / "proof.txt", "\n".join(told) + "\n")
    if a.model:
        # In two parts, as only a second look at the papers learns from many.
        lines = b"".join(s for _, _, s in ready).splitlines(True)
        larger, said = sampled("larger", [b"".join(lines[::10]), b"".join(line for i, line in enumerate(lines) if i % 10)]), []

        def note(name, folder, papers):
            marks, (rows, of) = json.loads((folder / "store/grow.json").read_text())["marks"], learned(folder / "store")
            seen, rest = (next(m for m in marks if m.get("what") == what) for what in ("all can be searched", "at rest"))
            size = json.loads((folder / "store/at-rest.json").read_text())["bytes"]
            said.append(f"{name}: {papers:,} papers, searchable after {seen['seconds']:.0f} s, at rest after {rest['seconds']:.0f} s and {rest['cpu_seconds'] / papers * 1e6:.1f} us of processors a paper, "
                        f"{size / papers:.1f} bytes a paper, {records(folder / 'store', papers)}, packed by what {rows:,} of {of:,} papers taught")
            print(said[-1], flush=True)

        said.append(f"samples: {sum(s.count(10) for _, s, _ in ready):,} papers and {len(lines):,}, snapshots {os.path.getsize(snapshot) / 1e6:.0f} and {os.path.getsize(larger) / 1e6:.0f} MB")
        for k in sorted({0, a.slices - 1}):
            some = range(len(files) * k // a.slices, len(files) * (k + 1) // a.slices)
            papers = sum(counts[i] for i in some)
            fill(work / f"larger{k}", some, ["--import-snapshot", larger, "--slice-from", str(sum(counts[:some[0]]))])
            note(f"slice {k}, usual sample", work / f"slice{k}", papers), note(f"slice {k}, larger sample", work / f"larger{k}", papers)
        write(work / "model.txt", "\n".join(said) + "\n")
    sys.exit(told[-1] == "WRONG")


if __name__ == "__main__":
    main()
