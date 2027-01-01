#!/usr/bin/env python3
"""Whether luck decides what a search costs: the same documents in one index that's cut into segments in several ways.

    splits.py SERVER CUT WORK [--papers N] [--vectors N] [--searches N] [--source FOLDER]

SERVER is a sic binary, CUT what splits/build.sh makes from the same source, which is also FOLDER (here, unless --source says otherwise). WORK is a new
folder. It loads papers of OpenAlex once, and a smaller index with vectors. Copies of both are cut at chosen rows with sic's own join, and marked so that
no server joins them again. Then every copy gets the same searches, 20 (--searches) of each kind, on a fresh server with one processor. The lowest
of three rounds counts, in instructions, so what else the machine does hardly matters.

For each limit in the code that goes by a segment's rows there are two ways to cut with as many segments each: nearly all rows in segments just over the
limit, or just under it. What a kind of search costs may differ by 10% between them. And with more segments a kind may cost more, as each word is looked up in
every one: up to what it costs with 34 segments, along a square root, which is more than any kind of search needs that has no such limit. It fails if
a kind costs 10% more than that, or a single search half as much again and 5 million instructions, or if two ways don't give the same answers.
The lists of near vectors may miss a few, so there 9 in 10 hits have to be those of the way without lists.

splits/owed.json has what's known to differ and by how much, a search or a kind. That only fails if it gets worse by 10%. The list may only get shorter:
what no longer differs is named at the end and has to go.

It ends with 1 if something is wrong, and names the search and the limit. WORK/splits.json has every number. It needs a Linux that lets the processor's
counters be read, as GitHub's ARM machines do, 16 GB of memory and 14 GB of disk. All of it takes about 15 minutes with four processors.
"""
import argparse, collections, concurrent.futures, functools, glob, itertools, json, math, multiprocessing, os, random, re, shutil, struct, subprocess, sys, time, urllib.request
from pathlib import Path
from bench import create, processes, settle, start, stop, titles
from count import more, opened
from large import OPENALEX, index_settings, kinds
from openalex import PLACE, document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance/versions"))
from common import copy

FORK = multiprocessing.get_context("fork")
# About one count in 130 has something in it that the server does on its own, and some of that at the same time after each start.
# A search also costs less after others that the server remembers something of. So each round begins at another search.
ROUNDS = 3
MOST, MOST_ONE = 1.10, 1.5
# Millions of instructions a search. Less isn't told, as something in the background may take it.
LEAST, LEAST_ONE = 0.3, 5
MANY = 34
DIMENSIONS = 64
# Where a limit is in the source, and its last value if it's gone from there: what replaced it may jump at the same place.
LIMITS = {
    "sets for two letters": ("index/snapshot.blood", r"pub group_after: u64 = (\d+)", 1_048_576),
    "counts of neighbours": ("index/pairs.blood", r"PAIR_MINIMUM: u64 = (\d+)", 200_000),
    "lists of near words": ("index/close.blood", r"CLOSE_MINIMUM: u64 = (1 << \d+)", 32_768),
    "lists of near vectors": ("vector/own.blood", r"const LEAST: u64 = (\d+)", 4_096),
    "NEAR that waits": ("bm25/tree.blood", r"part\.docs >= (\d+)", 65_536),
    "segments whose places are told together": ("index/snapshot.blood", r"SEGMENTS_AT_ONCE: u64 = (\d+)", 16),
    "columns whose values are put together": ("filter/numbering.blood", r"JOINED: u64 = (\d+)", 16),
    "a segment with one of so many documents is large": ("filter/numbering.blood", r"LARGE: u64 = (\d+)", 32),
    "a count with one segment only": ("filter/distinct.blood", r"!members && s\.segments\(\) == (1)", 1),
}
WINDOW = 65_536
# Files of OpenAlex's free snapshot. What's asked by name in `searches` and owed.json was dear among their papers.
PAPERS = ["updated_date=2026-08-21/part_0044.gz", "updated_date=2026-07-01/part_0058.gz", "updated_date=2026-10-04/part_0000.gz"]


def limits(source):
    """Each limit's value and place in the source."""
    out = {}
    for name, (file, line, last) in LIMITS.items():
        text = (Path(source) / file).read_text() if (Path(source) / file).exists() else ""
        found = re.search(line, text)
        base, _, shift = found[1].partition(" << ") if found else (last, "", "")
        value = int(base) << int(shift or 0)
        out[name] = value, f"{file}:{text[:found.start()].count(chr(10)) + 1}, {value:,}" if found else f"{value:,}, where the limit used to be"
    return out


def even(rows, parts):
    return [rows * i // parts for i in range(parts)]


def ways(papers, vectors, limit):
    """How each index is cut, by the first rows of the segments, and the pairs that differ in one limit only."""
    group, pair, close, near = (limit[name][0] for name in list(LIMITS)[:4])
    edge = lambda least: max(least // 200, 60)
    cut = {
        "1": [0], "1 and a tiny one": [0, papers - 1000],
        "2 at a window's edge": [0, WINDOW * 8], "2 inside a window": [0, WINDOW * 8 + WINDOW // 2],
        "3 uneven": [0, papers * 6 // 10, papers * 9 // 10],
        "2, one over": [0, group + edge(group)], "2, one under": [0, group - edge(group)],
        "6, five over": [(pair + 6000) * i for i in range(6)], "6, five under": [(pair - 6000) * i for i in range(6)],
        "10": even(papers, 10), "15": even(papers, 15), "16": even(papers, 16), "17": even(papers, 17), "32": even(papers, 32),
        "34, all but one over": [(close + edge(close)) * i for i in range(MANY - 1)] + [(close + edge(close)) * (MANY - 1)], "34, all under": even(papers, MANY),
    }
    assert papers > (close + edge(close)) * (MANY - 1) and papers < close * MANY and papers > group + edge(group) and papers > (pair + 6000) * 5, "papers don't fit the limits"
    count = vectors // near + 1
    small = {"1": [0], "2": even(vectors, 2), "10": even(vectors, 10), f"{count}, all but one over": [(near + 8) * i for i in range(count)], f"{count}, all under": even(vectors, count)}
    assert (near + 8) * (count - 1) < vectors < near * count, "vectors don't fit the limit"
    pairs = [
        ("papers", ["sets for two letters"], "2, one over", "2, one under"), ("papers", ["counts of neighbours"], "6, five over", "6, five under"),
        ("papers", ["lists of near words"], "34, all but one over", "34, all under"), ("papers", [], "2 at a window's edge", "2 inside a window"),
        ("papers", ["columns whose values are put together"], "15", "16"),
        ("papers", ["segments whose places are told together", "NEAR that waits"], "16", "17"),
        ("papers", ["a segment with one of so many documents is large"], "32", "34, all but one over"),
        ("papers", ["a count with one segment only"], "1", "1 and a tiny one"),
        ("vectors", ["lists of near vectors"], f"{count}, all but one over", f"{count}, all under")]
    pairs = [(where, " or ".join(f"{name} ({limit[name][1]})" for name in names) or "a window with rows of two segments", over, under) for where, names, over, under in pairs]
    return {"papers": cut, "vectors": small}, pairs


def searches(files, count):
    """What's asked of the papers: the kinds of large.py and count.py, and what only shows with words that aren't finished."""
    asked = collections.defaultdict(list)
    for kind, body in kinds(OPENALEX, files, count):
        asked[kind].append(body)
    chance, some = random.Random(11), [re.findall(r"\w+", t) for t in titles(files, "title")]
    some = [t for t in some if len(t) > 3]

    def ended(words, letters):
        t = chance.choice([t for t in chance.sample(some, 40) if any(len(w) > letters for w in t[words - 1:])] or some)
        at = next((i for i in range(words - 1, len(t)) if len(t[i]) > letters), words - 1)
        return " ".join(t[at - words + 1:at] + [t[at][:letters]]).lower()

    for letters, name in ((1, "one_letter"), (2, "two_letters"), (3, "three_letters")):
        asked[f"{name}_last"] = [{"q": ended(2 + i % 2, letters)} for i in range(count)]
        asked[f"{name}_title"] = [{"q": ended(2 + i % 2, letters), "attributesToSearchOn": ["title"]} for i in range(count)]
        asked[f"{name}_sort"] = [{"q": ended(1 + i % 2, letters), "sort": [OPENALEX["sort"]]} for i in range(count)]
    # These have been dear by luck before.
    asked["known"] = [{"q": "sea water te", "attributesToSearchOn": ["title"]}, {"q": "catalysis of su", "attributesToSearchOn": ["title"]}, {"q": "Enteritiiis Infection in"},
                      {"q": "cat an", "sort": ["cited_by_count:desc"]}, {"q": "LHD DNPA 19"}, {"q": "australia in"}, {"q": '"in a"'}, {"q": "of the ma", "sort": ["cited_by_count:desc"]}, {"q": "o", "distinct": "publication_year"}]
    extra = more(OPENALEX, OPENALEX["year"], {kind: [{"q": q["q"]} for q in asked[kind]] for kind in ("typing", "words", "common")}, random.Random(1))
    for kind in ("count", "filter_sort_last", "threshold_1", "threshold_3", "ask", "ask_filter"):
        asked[kind] = extra[kind]
    asked["facet_search"] = [{"facetName": name, "facetQuery": chance.choice("abcdefghilmnoprst")} for name in itertools.islice(itertools.cycle(("primary_topic.field.display_name", "type", "language")), count)]
    asked["typos_all"] = [{**q, "matchingStrategy": "all"} for q in asked["misspelled"]]
    return [[kind, body] for kind, bodies in asked.items() for body in bodies]


def meant(rows, count):
    """Documents whose vectors lie around some centers, and what's asked of them."""
    chance = random.Random(5)
    centers = [[chance.gauss(0, 1) for _ in range(DIMENSIONS)] for _ in range(400)]
    words = [f"{a}{b}" for a in ("river", "stone", "light", "field", "glass") for b in ("house", "man", "work", "land", "water", "board")]
    near = lambda c, wide: [round(x + chance.gauss(0, wide), 3) for x in centers[c]]

    def documents():
        for n in range(rows):
            c = chance.randrange(400)
            yield {"id": n, "text": " ".join([words[c % len(words)], *chance.sample(words, 3)]), "part": c % 7, "_vectors": {"m": near(c, .6)}}

    ask = lambda wide: near(chance.randrange(400), wide)
    asked = {"near": [{"vector": ask(.5), "hybrid": {"embedder": "m", "semanticRatio": 1}} for _ in range(count)],
             "near_filter": [{"vector": ask(.5), "hybrid": {"embedder": "m", "semanticRatio": 1}, "filter": f"part = {i % 7}"} for i in range(count)],
             "hybrid": [{"q": f"{chance.choice(words)} {chance.choice(words)}", "vector": ask(.5), "hybrid": {"embedder": "m", "semanticRatio": .5}} for _ in range(count)],
             "similar": [{"id": chance.randrange(rows), "embedder": "m"} for _ in range(count)]}
    return documents(), [[kind, {**body, "showRankingScore": True}] for kind, bodies in asked.items() for body in bodies]


def say(*text):
    print(f"{time.monotonic() - BEGAN:5.0f} s ", *text, flush=True)


def index_of(store):
    return next(folder for folder, _, files in os.walk(store) if "manifest" in files)


def converted(lines):
    return "".join(map(document, lines)).encode("utf-8", "surrogatepass")


def papers(count, work, cpus):
    """The papers of three files in turn, 50,000 at a time. The first 20,000 are kept to ask about."""
    with urllib.request.urlopen(PLACE + "data/jsonl/works/manifest.json") as f:
        listed = sorted((f for f in json.load(f)["files"] if f["meta"]["record_count"] > count // 5), key=lambda f: f["url"])
    # If one is gone some day, the next does as well.
    files = [next((f for f in listed if f["url"] >= "s3://openalex/data/jsonl/works/" + name), listed[-1]) for name in PAPERS]

    def fetch(n):
        subprocess.run(["curl", "-fsS", "--retry", "3", "-o", f"{work}/{n}.gz", files[n]["url"].replace("s3://openalex/", PLACE).replace("=", "%3D")], check=True)
        return subprocess.Popen(["gzip", "-dc", f"{work}/{n}.gz"], stdout=subprocess.PIPE)

    with concurrent.futures.ThreadPoolExecutor(3) as some:
        opened_files = list(some.map(fetch, range(3)))
    say(f"fetched {sum(f['meta']['content_length'] for f in files) / 1e6:,.0f} MB")
    lines = itertools.islice((line for group in itertools.zip_longest(*(f.stdout for f in opened_files)) for line in group if line), count)
    with FORK.Pool(max(1, cpus - 1)) as pool:
        done = pool.imap(converted, iter(lambda: list(itertools.islice(lines, 1000)), []))
        for n in itertools.count():
            if not (part := list(itertools.islice(done, 50))):
                break
            if n == 0:
                Path(work + "/some.ndjson").write_bytes(b"".join(part[:20]))
            yield b"".join(part)
    for n, f in enumerate(opened_files):
        f.kill(), f.wait(), os.remove(f"{work}/{n}.gz")


def load(server, folder, settings, bodies):
    os.makedirs(folder)
    process, client, _ = start(server, folder, "--max-indexing-memory", "4GiB")
    create(client, settings)
    task = None
    for body in bodies:
        task = client.ask("POST", "/indexes/docs/documents", body, "application/x-ndjson")["taskUid"]
        client.wait(task)
    settle(process, client)
    rows = client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]
    stop(process)
    return rows


def cut(job):
    program, base, store, starts = job
    copy(base, store)
    done = subprocess.run([program, index_of(store), *map(str, starts)], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"{store}: {done.stderr}")
    parts = [tuple(map(int, line.split())) for line in done.stderr.splitlines()]
    say(f"{store.split('/')[-1]}: {len(parts)} segments of {max(p[0] for p in parts):,} to {min(p[0] for p in parts):,} rows, {sum(p[1] for p in parts) / 1e6:.0f} MB")
    if len(parts) != len(starts):
        raise SystemExit(f"{store} should have {len(starts)} segments")
    return parts


def left_alone(server, work):
    """A program that runs the server like the process that takes over from one that broke down, which leaves marked segments alone. That one
    ends with its input, so it gets a pipe that it holds open itself."""
    os.mkfifo(work + "/open")
    Path(work + "/again").write_text(f'#!/bin/sh\nexec "{server}" --kept-again "$@" 0<>"{work}/open"\n')
    os.chmod(work + "/again", 0o755)
    return work + "/again"


def each(pool, work, jobs):
    """Like pool.map, but it also fails if a worker gives up, which a pool would wait for without end."""
    return pool.map(functools.partial(one, work), jobs, 1)


def one(work, job):
    try:
        return work(job)
    except SystemExit as e:
        raise RuntimeError(f"{job[1]}: gave up: {e}") from None


ROUTES = {"ask": "ask", "ask_filter": "ask", "facet_search": "facet-search", "similar": "similar"}


def ask(job):
    """What every search takes on a fresh server, and what it answers."""
    server, store, asked, turn = job
    os.sched_setaffinity(0, {sorted(os.sched_getaffinity(0))[multiprocessing.current_process()._identity[-1] % os.cpu_count()]})
    folder = f"{store} {turn}"
    os.makedirs(folder)
    copy(store, folder + "/data")
    # A search that finds pages missing does other work as well.
    for file in glob.glob(folder + "/data/**", recursive=True):
        if os.path.isfile(file):
            with open(file, "rb", buffering=0) as f:
                while f.read(8 << 20):
                    pass
    whole, own = opened(1, True), opened(1, False)
    count = lambda: struct.unpack("Q", os.read(whole, 8))[0] - struct.unpack("Q", os.read(own, 8))[0]
    before = sorted(os.path.basename(p) for p in glob.glob(index_of(folder) + "/*.seg"))
    process, client, _ = start(server, folder, "--log-level", "ERROR", "--experimental-ask")
    client.send("POST", "/indexes/docs/search", '{"q": "zebra"}')
    last, quiet, began = count(), 0, time.monotonic()
    while quiet < 10:
        if time.monotonic() - began > 120:
            raise SystemExit(f"{store}: the server works on without being asked")
        time.sleep(.1)
        now = count()
        last, quiet = now, quiet + 1 if now - last < 1_000_000 else 0
    out, first = [], len(asked) * turn // ROUNDS
    for kind, body in asked[first:] + asked[:first]:
        body, began = json.dumps(body), count()
        reply = client.ask("POST", f"/indexes/docs/{ROUTES.get(kind, 'search')}", body)
        took = count() - began
        for name in ("processingTimeMs", "requestUid"):
            reply.pop(name, None)
        out.append((took, json.dumps(reply, sort_keys=True)))
    if sorted(os.path.basename(p) for p in glob.glob(index_of(folder) + "/*.seg")) != before:
        raise SystemExit(f"{store}: the server joined segments that were marked")
    stop(process)
    os.close(whole), os.close(own)
    shutil.rmtree(folder)
    return out[len(out) - first:] + out[:len(out) - first]


def same(kind, replies, exact):
    """Whether a search was answered alike. `replies` has those of each way."""
    if kind not in ("near", "near_filter", "hybrid", "similar"):
        return len({text for some in replies.values() for text in some}) == 1
    hits = {way: {h["id"]: h["_rankingScore"] for h in json.loads(some[0])["hits"]} for way, some in replies.items()}
    right = hits[exact]
    return all(len(some) == len(right) and len(some.keys() & right.keys()) * 10 >= len(right) * 9 and
               all(abs(score - right[i]) < 1e-5 for i, score in some.items() if i in right) for some in hits.values())


def shown(body):
    body = {k: v for k, v in body.items() if k not in ("showRankingScore", "limit", "matchingStrategy")}
    if "vector" in body:
        body["vector"] = "..."
    return json.dumps(body, ensure_ascii=False)[:110]


def judged(name, cut, pairs, asked, cost):
    """Each fault with whose it is, how much it is and a line about it. `cost` has the millions of instructions of each search for each way."""
    out, several = [], {way: len(starts) for way, starts in cut.items()}
    rows = collections.defaultdict(list)
    for i, (kind, _) in enumerate(asked):
        rows[kind].append(i)
    top = max(several.values())
    most = [way for way in cut if several[way] == top]

    def honest(costs):
        """What each way may cost if only the number of its segments mattered."""
        least = min(costs.values())
        more = max(0, min(costs[way] for way in most) - least)
        return {way: least + more * math.sqrt((several[way] - 1) / (top - 1)) for way in cut}

    def told(what, costs, ratio, least):
        found = []
        for where, limit, over, under in pairs:
            if where == name:
                low, high = sorted((over, under), key=costs.get)
                if costs[high] > ratio * costs[low] and costs[high] - costs[low] > least:
                    found.append((costs[high] / costs[low], f"{what}: {costs[low]:.1f} million with {low!r}, {costs[high]:.1f} with {high!r}. Limit between them: {limit}"))
        right = honest(costs)
        way = max(cut, key=lambda w: costs[w] / right[w])
        if not found and costs[way] > ratio * right[way] and costs[way] - right[way] > least:
            found.append((costs[way] / right[way], f"{what}: {costs[way]:.1f} million with {way!r}, where {right[way]:.1f} would do for so many segments. No known limit jumps there"))
        return found

    for kind, some in rows.items():
        # These have nothing in common but that they were dear.
        if kind == "known":
            continue
        mean = {way: sum(cost[way][i] for i in some) / len(some) for way in cut}
        for much, line in told(f"kind {kind}", mean, MOST, LEAST):
            _, way = max((max(cost[w][i] for w in cut) / min(cost[w][i] for w in cut), i) for i in some if max(cost[w][i] for w in cut) > LEAST_ONE) if any(max(cost[w][i] for w in cut) > LEAST_ONE for i in some) else (0, some[0])
            out.append((kind, much, f"{line}. Widest: {shown(asked[way][1])}"))
    for i, (kind, body) in enumerate(asked):
        out += [(json.dumps(body, sort_keys=True), much, line) for much, line in told(f"{kind} {shown(body)}", {way: cost[way][i] for way in cut}, MOST_ONE, LEAST_ONE)]
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("server"), p.add_argument("cut"), p.add_argument("work")
    p.add_argument("--papers", type=int, default=1_100_000), p.add_argument("--vectors", type=int, default=300_000), p.add_argument("--searches", type=int, default=20)
    p.add_argument("--source", default=Path(__file__).resolve().parents[1])
    a = p.parse_args()
    os.environ["MEILI_EXPERIMENTAL_ASK"] = "true"
    server, program, work = os.path.abspath(a.server), os.path.abspath(a.cut), os.path.abspath(a.work)
    os.makedirs(work)
    cpus = os.cpu_count()
    again = left_alone(server, work)
    limit = limits(a.source)
    all_ways, pairs = ways(a.papers, a.vectors, limit)

    rows = {"papers": load(server, work + "/papers base", index_settings(OPENALEX), papers(a.papers, work, cpus))}
    asked = {"papers": searches([work + "/some.ndjson"], a.searches)}
    say(f"{rows['papers']:,} papers loaded")
    documents, asked["vectors"] = meant(a.vectors, a.searches)
    packed = ("".join(json.dumps(d) + "\n" for d in part).encode() for part in iter(lambda: list(itertools.islice(documents, 25_000)), []))
    rows["vectors"] = load(server, work + "/vectors base", {"embedders": {"m": {"source": "userProvided", "dimensions": DIMENSIONS}}, "filterableAttributes": ["part"], "searchCutoffMs": 600_000}, packed)
    say(f"{rows['vectors']:,} vectors loaded")
    assert rows == {"papers": a.papers, "vectors": a.vectors}, rows

    stores = {(name, way): f"{work}/{name} {way}" for name, cut_ways in all_ways.items() for way in cut_ways}
    with FORK.Pool(max(1, cpus - 1)) as pool:
        # A new segment is made from all that have some of its rows. From few large ones each would read nearly everything.
        for before, after, many in ((" base/data", " in tens", 10), (" in tens", " in small", 40)):
            each(pool, cut, [(program, f"{work}/{name}{before}", f"{work}/{name}{after}", even(rows[name], many)) for name in all_ways])
            for name in all_ways:
                shutil.rmtree(f"{work}/{name}{before}")
        parts = dict(zip(stores, each(pool, cut, [(program, f"{work}/{name} in small", store, all_ways[name][way]) for (name, way), store in stores.items()])))
    say("cut")
    jobs = [(name, way, turn) for turn in range(ROUNDS) for name, way in stores]
    with FORK.Pool(cpus, maxtasksperchild=1) as pool:
        got = dict(zip(jobs, each(pool, ask, [(again, stores[name, way], asked[name], turn) for name, way, turn in jobs])))
    say("asked")

    report, wrong, worst = {}, [], {}
    owed = {o["kind"] if "kind" in o else json.dumps(o["search"], sort_keys=True): o["times"] for o in json.loads((Path(__file__).parent / "splits/owed.json").read_text())}
    for name, cut_ways in all_ways.items():
        cost = {way: [min(got[name, way, turn][i][0] for turn in range(ROUNDS)) / 1e6 for i in range(len(asked[name]))] for way in cut_ways}
        exact = next(reversed(cut_ways))
        differ = [i for i, (kind, _) in enumerate(asked[name]) if not same(kind, {way: [got[name, way, turn][i][1] for turn in range(ROUNDS)] for way in cut_ways}, exact)]
        report[name] = {"ways": cut_ways, "parts": {way: parts[name, way] for way in cut_ways}, "searches": asked[name], "millions": cost,
                        "differ": [{"search": asked[name][i], "replies": {way: got[name, way, 0][i][1][:4000] for way in cut_ways}} for i in differ[:20]]}
        print(f"\nMillions of instructions a search, {name}. " + ", ".join(f"{n}: {way}" for n, way in enumerate(cut_ways, 1)))
        print(f"{'':20}" + "".join(f"{n:8}" for n in range(1, len(cut_ways) + 1)))
        for kind in dict.fromkeys(kind for kind, _ in asked[name]):
            some = [i for i, (k, _) in enumerate(asked[name]) if k == kind]
            print(f"{kind:20}" + "".join(f"{sum(cost[way][i] for i in some) / len(some):8.1f}" for way in cut_ways))
        apart = [max(c) / min(c) - 1 for way in cut_ways for i in range(len(asked[name])) if min(c := [got[name, way, turn][i][0] for turn in range(ROUNDS)]) > 1_000_000]
        print(f"Of the same way the rounds were over 5% apart in {sum(x > .05 for x in apart)} of {len(apart)} searches.")
        wrong += [f"other answers: {asked[name][i][0]} {shown(asked[name][i][1])}" for i in differ]
        found = sorted(judged(name, cut_ways, pairs, asked[name], cost), key=lambda x: (x[0].startswith("{"), -x[1]))
        report[name]["found"] = found
        whole = {what for what, *_ in found if not what.startswith("{")}
        told = collections.Counter()
        for what, much, line in found:
            worst[what] = max(much, worst.get(what, 0))
            # A kind that's dearer as a whole needn't be told search by search.
            if what.startswith("{") and what not in owed and (kind := line.split(" ", 1)[0]) in whole:
                told[kind] += 1
            elif much > MOST * owed.get(what, 0):
                wrong.append(f"{much:.2f}x {line}" + (f". Owed: {owed[what]}x" if what in owed else ""))
        print("".join(f"\n{n} searches of the kind {kind} are also over {MOST_ONE}x each" for kind, n in told.items()))
    Path(work + "/splits.json").write_text(json.dumps(report))
    print("\n" + "\n".join(wrong[:80]) + (f"\nand {len(wrong) - 80} more" if len(wrong) > 80 else ""))
    for what, times in owed.items():
        print(f"owed: {what} {times}x, now {worst[what]:.2f}x" if what in worst else f"no longer owed, take it off the list: {what}")
    print(f"\nLuck decides: {len(wrong)} faults" if wrong else f"\nThe same answers, and apart from the {len(owed)} owed no search depends on how the index is cut")
    sys.exit(1 if wrong else 0)


BEGAN = time.monotonic()
if __name__ == "__main__":
    main()
