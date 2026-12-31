#!/usr/bin/env python3
"""Compares versions of sic in one large store of papers: the instructions and milliseconds each search takes, and what it answers.

    large.py WORK BASE[,NEW] [BASE,NEW ...] [--papers FOLDER] [--files N] [--records N] [--searches N] [--rounds N] [--kinds KIND,KIND...]
                                    [--cores N] [--questions FILE] [--new-work WORK2] [--searchable FIELD,FIELD...] [--new-without NAME] [--documents N]

A version is a finished server, a folder with a commit checked out, which needs no git, or a commit of this repository. A server at
WORK/programs/COMMIT, with all 40 digits, is called by its commit. count.py does the same with small sets, but some slowdowns only show in large stores.

BASE of the first pair loads the papers; alone, it does nothing else. Those are the first --files of the packed files in FOLDER, papers-*.jsonl.gz as papers.json describes them, which are
only read. Without --papers it gets a sample of OpenAlex's free snapshot, 10,000,000 records or a few more unless --records says otherwise.
--documents gives the exact number in the chosen files, to skip counting lines before timing.
Once all joining is done the store isn't written to any more; WORK/load.txt and WORK/store/grow.json tell how the load went. It serves every pair, also those of later
runs with the same WORK, which don't need the papers. For another machine it's enough to copy WORK/store and WORK/questions.json.

For each pair both servers start on copies of the store, whose segments are links, and get the same questions in turns, 20 (--searches) of each kind.
Each server has a processor of its own. There are 3 rounds (--rounds) with new servers, as a repeated Boolean search remembers its count,
and the lowest number counts. Before each, the whole store is read into memory, which has to have room for it: searches that wait for the disk do
other work as well. A count during which a page still had to come from the disk is only taken if no round has a better one.

WORK/pairs/BASE-NEW.txt has each pair's result in less than 6,000 characters, and the .json beside it every question with its counts, and all
replies that differ. It ends with 1 if one does. After a stop the same command goes on: with the next file while loading, else with the next round.

With --questions the pairs get those of a JSON file instead, as they stand there: {"settings": {...}, "fresh": true, "searches": [...]}, or only the
list. A search is a body, or [kind, body]. The settings are only set on the copies. With `fresh` each search has new servers, so that nothing is remembered.
Searches without kinds are told one by one, and those of kinds that begin with "ask" go to /ask. The results lie in WORK/pairs/BASE-NEW-FILE.txt and .json.

Versions that can't read each other's stores each load their own, BASE into WORK and NEW into WORK2: with --new-work, NEW searches the store in WORK2.
There has to be memory for both.

With --searchable a store is loaded in which only these fields can be searched. With --new-without, NEW gets each search without what has this name,
such as attributesToSearchOn: so one store of some fields can be compared with one of all of them. The replies may differ then, and that's no failure.

It needs Linux on x86-64 or ARM that lets the processor's counters be read, and Python 3.8. 10 million of OpenAlex's papers take 16 GB of memory and
60 GB of disk.
"""
import argparse, collections, glob, itertools, json, multiprocessing, os, random, re, shutil, signal, statistics, struct, subprocess, sys, time
from pathlib import Path
from bench import SETS, clock, create, disk, documents, processes, questions, start, stop, titles
from count import more, opened
from grow import Run, load, numbered, processor, write
from openalex import sample

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance/versions"))
from common import copy, program, short

SOURCE, AUTHOR = "primary_location.source.display_name", "authorships.author.display_name"
# What the kinds need besides a set of bench.py: the field with the year, fields for `distinct`, and filters that few papers pass.
OPENALEX = {**SETS["openalex"], "year": "publication_year", "distinct": ("type", SOURCE, "doi", AUTHOR, "publication_year"),
            "narrow": ("language = pt AND type = dissertation", "language = pt", "publication_year < 1900", "cited_by_count >= 20000")}
PAPERS = {**json.loads(Path(__file__).with_name("papers.json").read_text()), "year": "year", "distinct": ("fields", "venue", "doi", "authors", "year"),
          "narrow": ("fields = Philosophy AND citations > 100", "fields = Philosophy", "year < 1900", "citations >= 20000")}
# Forked processes would hold each other's pipes open, and not notice when this script ends.
NEW = multiprocessing.get_context("spawn")
MARK = 3
LENGTH = 5900


def configure(client, plan):
    """A previous run may have stopped between creating the index and setting it up."""
    if not client.ask("GET", "/indexes")["total"]:
        create(client, index_settings(plan))
    else:
        client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(index_settings(plan)))["taskUid"])


def index_settings(plan):
    """A plan's settings, with all that the kinds need. A reply that's cut off by time would depend on what else the machine does."""
    filterable = plan["settings"]["filterableAttributes"]
    return {**plan["settings"], "filterableAttributes": filterable + [f for f in (SOURCE, AUTHOR) if f in plan["distinct"]], "searchCutoffMs": 600_000}


def kinds(plan, files, count):
    """The questions of each kind, made from the titles of the papers."""
    chance = random.Random(7)
    asked = questions(plan, files, count, 5)
    year, cited = plan["year"], plan["sort"].split(":")[0]
    asked.update(more(plan, year, asked, random.Random(1)))
    words = collections.Counter(w.lower() for t in titles(files, plan["text"]) for w in re.findall(r"\w+", t))
    most = [w for w, _ in words.most_common(20)]
    known = [w for w, _ in words.most_common(400)[40:] if len(w) > 3]
    typed = [q["q"] for q in asked["typing"]]
    names = ("word", "typing", "words", "misspelled", "title", "phrase", "filter", "sort", "facets", "browse", "common", "common_sort",
             "common_facets", "filter_sort", "page", "distinct", "marks", "boolean", "some_fields", "some_fields_ties")
    out = {name: asked[name] for name in names}
    out["letter"] = [{"q": chance.choice("abcdefghijklmnopqrstuvwxyz")} for _ in range(count)]
    out["two_common"] = [{"q": " ".join(chance.sample(most, 2))} for _ in range(count)]
    out["filter_few"] = [{"q": q, "filter": f"{cited} > {chance.choice((2000, 5000, 10000))}"} for q in typed]
    out["filter_many"] = [{"q": q, "filter": f"{year} > {chance.randint(1950, 1990)}"} for q in typed]
    out["near"] = [{"boolean": f"{chance.choice(known if i % 2 else most)} NEAR/{chance.choice((1, 3, 10))} {chance.choice(known)}"} for i in range(count)]
    out["known_sort"] = [{"q": q, "sort": [plan["sort"]]} for q in ("number", "study", "australia", *chance.sample(known, count))][:count]
    out["distinct_narrow"] = [{"q": "", "distinct": d, "filter": f, "sort": [s]} for d, f, s in itertools.product(
        plan["distinct"], plan["narrow"], (plan["sort"], f"{year}:asc"))]
    return [[kind, {**q, "showRankingScore": True}] for kind, qs in out.items() for q in qs]


def tied(pid):
    """Something that ends this process, or the group -pid, when the pipe to it closes. That's also when this script is killed."""
    return subprocess.Popen(["/bin/sh", "-c", 'read x; kill -9 "$0"', str(pid)], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)


def fetched(records, out, processes):
    os.setsid()
    sample(records, out, processes)


def download(records, work, cores):
    shutil.rmtree(work / "papers.new", ignore_errors=True)
    began, before = time.time(), os.times()
    fetching = NEW.Process(target=fetched, args=(records, work / "papers.new", cores))
    fetching.start()
    guard = tied(-fetching.pid)
    try:
        fetching.join()
    finally:
        guard.communicate()
    if fetching.exitcode:
        sys.exit("the papers didn't come: the same command tries again")
    used = sum(os.times()[2:4]) - sum(before[2:4])
    print(f"papers: {time.time() - began:.0f} s, {used:.0f} s of processors", flush=True)
    os.replace(work / "papers.new", work / "papers")


def written(process):
    """The bytes a server had written to the disk, and to files whether or not they stayed long enough for that."""
    found = collections.Counter()
    for pid in processes(process) if process.poll() is None else ():
        for line in Path(f"/proc/{pid}/io").read_text().splitlines():
            name, n = line.split(": ")
            found[name] += int(n)
    return {name: found[name] for name in ("write_bytes", "wchar")}


def told_load(found, state, files, packed, cores):
    marks, count = state["marks"], found["documents"]
    ready, rest = (next(m for m in reversed(marks) if m.get("what") == what) for what in ("all can be searched", "at rest"))
    lines = [f"sic {found['written by']} loads {count:,} papers from {files:,} files ({packed / 1e9:.1f} GB packed) with {cores} cores; {processor()}", "",
             f"until all can be searched  {ready['seconds']:,.0f} s, {ready['cpu_seconds']:,.0f} s of processors",
             f"until it's at rest         {rest['seconds']:,.0f} s, {rest['cpu_seconds']:,.0f} s of processors",
             f"most memory (heap, stacks) {state['most']['memory_bytes'] / 1e9:.2f} GB",
             f"most on disk               {state['most']['disk_bytes'] / 1e9:.1f} GB",
             f"written to the disk        {state['write_bytes'] / 1e9:.1f} GB, and {state['wchar'] / 1e9:.1f} GB to files",
             f"the store at rest          {found['bytes'] / 1e9:.2f} GB, {found['bytes'] / count:.0f} bytes a paper, {found['segments']} segments",
             f"servers started            {state['starts']}, crashes {state['crashes']}" + (" (what was written before a stop may be missing)" if state["starts"] > 1 else ""),
             "", "million papers, seconds, seconds of processors, GB of memory since the line before, GB on disk, segments"
              + (", GB on disk for the whole snapshot" if any("of_all" in m for m in marks) else "")]
    step = max(1, len(marks) // 12)
    lines += [f"{m['documents'] / 1e6:6.1f} {m['seconds']:8,.0f} {m['cpu_seconds']:8,.0f} {m['most'].get('memory_bytes', 0) / 1e9:6.2f} {m['disk_bytes'] / 1e9:7.1f} {m['segments']:5}"
              + (f" {m['disk_bytes'] * m['of_all'] / 1e9:7.0f}" if "of_all" in m else "") for m in marks[step - 1::step]]
    return "\n".join(lines)


def loaded(server, about, work, plan, files, cores, expected):
    """The store with all papers, at rest."""
    folder, known = str(work / "store"), work / "store/at-rest.json"
    if known.exists():
        return
    if expected is None:
        expected = documents(files)
    os.makedirs(folder, exist_ok=True)
    run = Run(folder)
    run.state["starts"] = run.state.get("starts", 0) + 1
    process, client, _ = start(server, folder, "--max-indexing-memory", "4GiB", "--max-indexing-threads", str(cores))
    guard = tied(process.pid)
    try:
        configure(client, plan)
        run.watch(process, client.port, 1_000_000)
        load(process, client, files)
        run.note("all can be searched")
        count = run.rest(process, client, expected)
        found = {"written by": about, "documents": count, "bytes": disk(folder), "uploads": list(map(os.path.basename, files)),
                 "segments": len(glob.glob(folder + "/data/indexes/*/*.seg"))}
    finally:
        run.end()
        # Only known while the server runs. What a server that was killed had written is missing.
        for name, n in written(process).items():
            run.state[name] = run.state.get(name, 0) + n
        run.save()
        guard.kill(), guard.communicate()
        stop(process)
    write(work / "load.txt", told_load(found, run.state, len(files), sum(map(os.path.getsize, files)), cores) + "\n")
    write(known, json.dumps(found))
    print((work / "load.txt").read_text(), flush=True)


def rested(used, needed, limit):
    """Waits until this has hardly grown for so many tenths of a second, at most `limit` seconds. Whether it came to that."""
    until, last, quiet = clock() + limit, used(), 0
    while quiet < needed:
        if clock() > until:
            return False
        time.sleep(0.1)
        now = used()
        last, quiet = now, quiet + 1 if now[0] - last[0] < 1_000_000 and now[1] == last[1] else 0
    return True


def side(server, store, folder, core, settings, questions, patience=None):
    """One server on a copy of the store. First it tells how long it took until it had nothing left to do. For each question it gets, it sends the instructions
    and cycles, the pages from the disk, the milliseconds and the reply. With `patience`, so many seconds, the server also has to stop reading from the disk, and for longer."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    process = None
    try:
        os.sched_setaffinity(0, {core})
        copy(store, folder + "/data")
        counters = [(opened(event, True), opened(event, False)) for event in (1, 0)]
        started = clock()
        process, client, _ = start(server, folder, "--log-level", "ERROR", "--experimental-ask")

        def counted():
            return [struct.unpack("Q", os.read(whole, 8))[0] - struct.unpack("Q", os.read(own, 8))[0] for whole, own in counters]

        def faults():
            return sum(int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[9]) for pid in processes(process))

        def used():
            read = [Path(f"/proc/{pid}/io").read_text() for pid in processes(process)] if patience else []
            return counted()[0], sum(int(re.search(r"^read_bytes: (\d+)", one, re.M)[1]) for one in read)

        def answer(body, kind=""):
            try:
                reply = client.ask("POST", f"/indexes/docs/{'ask' if kind.startswith('ask') else 'search'}", json.dumps(body))
            except SystemExit as refused:
                return {"refused": str(refused)}
            return {k: v for k, v in reply.items() if k not in ("processingTimeMs", "requestUid")}

        if settings:
            client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(settings))["taskUid"])
        # The first scored Boolean search makes what a store in an older format doesn't have yet.
        for body in ({"q": "a"}, {"boolean": "zebra OR violin", "showRankingScore": True}, *(({"q": "the"}, {"q": "of the"}, {"q": "study"}) if patience else ())):
            answer(body)
        quiet = rested(used, 20 if patience else 10, patience or float("inf"))
        questions.send({"took": round(clock() - started, 1), "quiet": quiet})
        while asked := questions.recv():
            kind, body = asked
            before, began = (counted(), faults()), clock()
            reply = answer(body, kind)
            took = (clock() - began) * 1000
            questions.send(([now - was for now, was in zip(counted(), before[0])], faults() - before[1], took, reply))
    except (EOFError, BrokenPipeError):
        pass
    except (Exception, SystemExit) as error:
        questions.send(f"{server}: {error!r}")
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if process:
            stop(process)
        shutil.rmtree(folder, ignore_errors=True)


def difference(a, b):
    """What's different between two replies, the worst of it."""
    if a == b:
        return None
    if "refused" in a or "refused" in b:
        return "refused"
    ids = [[h["id"] for h in x["hits"]] for x in (a, b)]
    if sorted(ids[0]) != sorted(ids[1]):
        return "IDs"
    if ids[0] != ids[1]:
        return "order"
    if [h.get("_rankingScore") for h in a["hits"]] != [h.get("_rankingScore") for h in b["hits"]]:
        return "scores"
    if any(a.get(total) != b.get(total) for total in ("estimatedTotalHits", "totalHits", "totalPages")):
        return "total"
    plain = [{**x, "hits": [{k: v for k, v in h.items() if k != "_formatted"} for h in x["hits"]]} for x in (a, b)]
    return "only _formatted" if plain[0] == plain[1] else "other fields"


class Pair:
    """A server of each build, on stores that are the same or not. `waited` tells of each how long it took until it had nothing left to do, and whether it came to that."""

    def __init__(self, servers, stores, work, settings, patience=None):
        self.sides, places = [], sorted(os.sched_getaffinity(0))
        try:
            for i, server in enumerate(servers):
                here, there = NEW.Pipe()
                p = NEW.Process(target=side, args=(server, stores[i], str(work / f"side-{i}"), places[i % len(places)], settings, there, patience))
                p.start()
                there.close()
                self.sides.append((p, here))
            self.waited = [self.get(i) for i in range(len(self.sides))]
        except BaseException:
            self.end()
            raise

    def get(self, i):
        try:
            got = self.sides[i][1].recv()
        except EOFError:
            got = "a side ended without a word"
        if isinstance(got, str):
            raise RuntimeError(got)
        return got

    def ask(self, asked, turn, without=None):
        """One round: what both take for each question, and where they answer differently.
        Every other round goes backwards: what a server reads once, when a search first needs it, is then paid by another question, and the lowest count is without it."""
        found = {**{name: [None] * len(asked) for name in ("counts", "cycles", "faults", "ms", "refused")}, "different": []}
        for n in range(len(asked))[::-1 if turn % 2 else 1]:
            (kind, body), got = asked[n], [None, None]
            for i in (0, 1) if (n + turn) % 2 == 0 else (1, 0):
                self.sides[i][1].send((kind, {k: v for k, v in body.items() if i == 0 or k != without}))
                got[i] = self.get(i)
            found["counts"][n] = [g[0][0] for g in got]
            found["cycles"][n] = [g[0][1] for g in got]
            found["faults"][n] = [g[1] for g in got]
            found["ms"][n] = [round(g[2], 3) for g in got]
            found["refused"][n] = [g[3].get("refused", "")[:300] for g in got]
            if what := difference(got[0][3], got[1][3]):
                found["different"].append({"question": n, "what": what, "replies": [g[3] for g in got]})
        return found

    def end(self):
        for p, pipe in self.sides:
            pipe.close()
        for p, _ in self.sides:
            p.join(30)
            p.terminate()
            p.join()


def compared(servers, stores, work, asked, settings, turn, without=None, fill=True):
    """One round with new servers. `fill` reads the stores into memory first, which has to have room."""
    for store in dict.fromkeys(stores if fill else ()):
        for path in glob.glob(store + "/**", recursive=True):
            if os.path.isfile(path):
                with open(path, "rb", buffering=0) as f:
                    while f.read(8 << 20):
                        pass
    pair = Pair(servers, stores, work, settings)
    try:
        return pair.ask(asked, turn, without)
    finally:
        pair.end()


def joined(parts):
    """Several rounds with different questions as one."""
    whole = {name: [] for name in parts[0]}
    for part in parts:
        whole["different"] += [{**d, "question": d["question"] + len(whole["counts"])} for d in part["different"]]
        for name in part:
            if name != "different":
                whole[name] += part[name]
    return whole


def told(pair, stores, asked):
    """The result of a pair in less than LENGTH characters."""
    rounds, best, waited = pair["rounds"], [], 0
    for n in range(len(asked)):
        # Those with pages from the disk come last.
        both = [min((r["faults"][n][i] > 0, r["counts"][n][i]) for r in rounds) for i in (0, 1)]
        waited += any(late for late, _ in both)
        best.append([count for _, count in both])
    cycles, ms = ([[min(r[what][n][i] for r in rounds) for i in (0, 1)] for n in range(len(asked))] for what in ("cycles", "ms"))

    def change(some, counts=best):
        return (sum(counts[n][1] for n in some) / sum(counts[n][0] for n in some) - 1) * 100

    def single(n):
        kind, body = asked[n]
        return (f"{change([n]):+5.0f}%, {best[n][0] / 1e6:.1f} -> {best[n][1] / 1e6:.1f} million, {ms[n][0]:.1f} -> {ms[n][1]:.1f} ms, "
                + (f"{kind} {small(body)}" if kind else small(body, 250)))

    different = {d["question"]: d["what"] for r in rounds for d in r["different"]}
    lines = [f"sic {pair['new']} against {pair['base']}: the lowest of {len(rounds)} rounds",
             *(f"{s['documents']:,} papers, {s['segments']} segments, {s['bytes'] / 1e9:.2f} GB, written by {s['written by']}" for s in stores), pair["processor"], ""]
    end = [f"REPLIES: {len(different)} of {len(asked)} differ" if different else f"replies: all {len(asked)} the same in IDs, order, scores and totals"]
    end += [f"  {what}: {n}" for what, n in collections.Counter(different.values()).most_common()]
    end += [f"  for instance {asked[n][0]} {small(asked[n][1])}" for n in list(different)[:2]]
    if waited:
        end.append(f"{waited} searches had pages from the disk in every round: their counts are too high")

    def add(title, some):
        lines.append(title)
        for n in some:
            if len("\n".join([*lines, single(n), *end])) < LENGTH - 200:
                lines.append(single(n))

    if all(kind for kind, _ in asked):
        where = collections.defaultdict(list)
        for n, (kind, _) in enumerate(asked):
            where[kind].append(n)
        lines.append("change of instructions and cycles in percent, then the typical and the longest milliseconds, before -> after")
        for kind, some in sorted(where.items(), key=lambda one: -change(one[1])):
            typical, longest = ([f([ms[n][i] for n in some]) for i in (0, 1)] for f in (statistics.median, max))
            lines.append(f"{change(some):+6.1f}{'!' if change(some) > MARK else ' '} {change(some, cycles):+4.0f}  {typical[0]:.1f} -> {typical[1]:.1f}, {longest[0]:.0f} -> {longest[1]:.0f}  {kind}")
        every = range(len(asked))
        lines += [f"{change(every):+6.1f}  {change(every, cycles):+4.0f}  together; ! is more than {MARK}% worse", ""]
        add("most dearer single searches:", sorted(every, key=lambda n: -best[n][1] / best[n][0])[:10])
        add("longest single searches:", sorted(every, key=lambda n: -ms[n][1])[:10])
    else:
        add("each search:", range(len(asked)))
    return "\n".join([*lines, *end])[:LENGTH - 1]


def small(body, room=100):
    text = json.dumps({k: v for k, v in body.items() if k != "showRankingScore"}, ensure_ascii=False, separators=(",", ":"))
    return text if len(text) <= room else text[:room] + "…"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("work", type=Path), p.add_argument("pairs", nargs="+", metavar="BASE[,NEW]")
    p.add_argument("--papers", type=Path), p.add_argument("--records", type=int, default=10_000_000), p.add_argument("--files", type=int)
    p.add_argument("--documents", type=int)
    p.add_argument("--searches", type=int, default=20), p.add_argument("--rounds", type=int, default=3), p.add_argument("--cores", type=int, default=8)
    p.add_argument("--kinds", type=lambda text: text.split(","), default=[]), p.add_argument("--questions", type=Path), p.add_argument("--new-work", type=Path)
    p.add_argument("--searchable", type=lambda text: text.split(",")), p.add_argument("--new-without")
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("ended from outside; the same command goes on"))
    pairs = [pair.split(",") for pair in a.pairs]
    if any(len(pair) != 2 for pair in pairs[1:]) or len(pairs[0]) > 2:
        p.error("a pair is BASE,NEW")
    os.close(opened(1, True))  # It ends here if there are no counters.
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:a.cores])
    cores = len(os.sched_getaffinity(0))
    work = a.work.resolve()
    (work / "pairs").mkdir(parents=True, exist_ok=True)
    first, by = program(pairs[0][0], work)
    plan = PAPERS if a.papers else OPENALEX
    if a.searchable:
        plan = {**plan, "settings": {**plan["settings"], "searchableAttributes": a.searchable}}
    saved = (work / "store/at-rest.json").exists() and (work / "questions.json").exists()
    if not saved or (a.papers and a.papers.is_dir()):
        if not a.papers and not (work / "papers").exists():
            download(a.records, work, cores)
        files = sorted(glob.glob(f"{a.papers}/papers-*.jsonl.gz" if a.papers else f"{work}/papers/*.ndjson.gz"), key=numbered)[:a.files]
        if not files or (a.files is not None and len(files) != a.files):
            p.error(f"found {len(files)} input files in {a.papers or work / 'papers'}, expected {a.files or 'at least one'}")
        if not (work / "questions.json").exists():
            write(work / "questions.json", json.dumps(kinds(plan, files[:12], a.searches), ensure_ascii=False))
        loaded(first, short(by), work, plan, files, cores, a.documents)
    places = [work, *([a.new_work.resolve()] if a.new_work else [])]
    abouts = [json.loads((place / "store/at-rest.json").read_text()) for place in places]
    stores = [str(place / "store/data") for place in (places[0], places[-1])]
    if a.documents is not None and abouts[0]["documents"] != a.documents:
        p.error("the store has a different number of documents")
    if a.files is not None and len(abouts[0].get("uploads", [])) != a.files:
        p.error("the store was loaded from a different number of files")
    if a.papers and a.papers.is_dir() and list(map(os.path.basename, files)) != abouts[0].get("uploads"):
        p.error("the store was loaded from different files")
    asked = json.loads((work / "questions.json").read_text())
    if missing := set(a.kinds) - {kind for kind, _ in asked}:
        p.error(f"no kinds {', '.join(missing)}")
    asked, changed, fresh, name = [q for q in asked if not a.kinds or q[0] in a.kinds], None, False, a.kinds
    if a.questions:
        given = json.loads(a.questions.read_text())
        if isinstance(given, list):
            given = {"searches": given}
        asked = [q if isinstance(q, list) else ["", q] for q in given["searches"]]
        changed, fresh, name = given.get("settings"), given.get("fresh"), [a.questions.stem]
    failed = False
    for pair in pairs if len(pairs[0]) == 2 else pairs[1:]:
        try:
            servers, names = zip(*((path, short(known)) for path, known in (program(name, work) for name in pair)))
            out = work / "pairs" / "-".join([*names, *name])
            result = {"base": names[0], "new": names[1], "processor": processor(), "stores": abouts, "questions": asked, "rounds": []}
            if Path(f"{out}.json").exists():
                result = json.loads(Path(f"{out}.json").read_text())
            while len(result["rounds"]) < a.rounds:
                began = time.time()
                turn, some = len(result["rounds"]), [[q] for q in asked] if fresh else [asked]
                result["rounds"].append(joined([compared(servers, stores, work, few, changed, turn + n, a.new_without) for n, few in enumerate(some)]))
                write(f"{out}.json", json.dumps(result, ensure_ascii=False))
                write(f"{out}.txt", told(result, abouts, asked) + "\n")
                print(f"\nround {len(result['rounds'])} of {a.rounds} in {time.time() - began:.0f} s\n{Path(f'{out}.txt').read_text()}", flush=True)
            failed |= not a.new_without and any(r["different"] for r in result["rounds"])
        except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
            # The others can still be compared, and the same command tries this one again.
            print(f"\n{' against '.join(reversed(pair))} broke off: {str(error)[-1500:]}", flush=True)
            failed = True
    sys.exit(failed)


if __name__ == "__main__":
    main()
