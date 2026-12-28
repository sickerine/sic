#!/usr/bin/env python3
"""Measures sic and Meilisearch in turns and writes the comparisons into the README.

    readme.py measure SIC MEILISEARCH DATA NAME [--rounds N]   writes meilisearch.json; NAME is sic's commit
    readme.py write                                            puts the tables from the .json files here into README.md and retrieval.md

DATA is the folder that bench.py takes. A round loads and searches each set in a new database. The numbers in
elasticsearch.json and engines.json are copied from elasticsearch.md and engines.md, each a typical and a slow time.
boolean.json is written by boolean/race.py, retrieval.json by retrieval.py and load.json by load.py.
"""
import argparse, datetime, json, os, re, statistics, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = {"openalex": (["--files", "1"], "papers"), "hackernews": ([], "Hacker News"), "movies": ([], "movies")}
KINDS = {"word": "one word", "words": "2 to 4 words", "words_all": "2 to 4 words, all needed", "typing": "while typing", "misspelled": "a misspelled word",
         "title": "a whole title", "phrase": "a phrase", "common": "with a very common word", "filter": "with a filter",
         "sort": "sorted", "facets": "with facet counts", "browse": "no words: filter, sort, facets"}
LOADS = {"load_seconds": ("ready to search", "s", 1), "load_cpu_seconds": ("processor time", "s", 1),
         "load_memory_bytes": ("most memory", "MB", 1e6), "disk_bytes": ("on disk", "MB", 1e6)}
WORDS = {"ready to search": ("faster", "slower"), "merging is done": ("faster", "slower"), "on disk": ("smaller", "bigger"),
         "most on disk while loading": ("less", "more"), "most memory": ("less", "more"), "processor time": ("less", "more")}
ENGINES = {"sic": "sic", "meilisearch": "Meilisearch", "elasticsearch": "Elasticsearch", "typesense": "Typesense", "manticore": "Manticore", "quickwit": "Quickwit", "vespa": "Vespa"}
ASKED = {"words": "words, the engine's own rules", "plain": "words as spelled, BM25", "questions": "words, set up for questions", "meaning": "meaning", "mixed": "words and meaning",
         "same mixed": "the same with `/search`", "built-in meaning": "meaning, built-in model", "built-in mixed": "words and meaning, built-in model"}


def kept(name):
    return os.path.join(HERE, name + ".json")


def measure(a):
    runs = {}
    for _ in range(a.rounds):
        for name, (more, _) in SETS.items():
            for engine, server in (("meilisearch", a.meilisearch), ("sic", a.sic)):
                with tempfile.NamedTemporaryFile(suffix=".json") as out:
                    subprocess.run([sys.executable, os.path.join(HERE, "bench.py"), server, name, a.data, *more, "--out", out.name],
                                   check=True, stdout=subprocess.DEVNULL)
                    runs.setdefault(name, {}).setdefault(engine, []).append(json.load(open(out.name)))

    def middle(of):
        return round(statistics.median(of), 3)
    found = {"sic": a.name, "date": datetime.date.today().isoformat(), "rounds": a.rounds, "sets": {}}
    for name, engines in runs.items():
        found["sets"][name] = {"documents": engines["sic"][0]["documents"], "input_bytes": engines["sic"][0]["input_bytes"], **{
            engine: {**{k: middle([r[k] for r in rs]) for k in LOADS},
                     **{kind: [middle([r["searches"][kind][p] for r in rs]) for p in ("p50", "p95")] for kind in KINDS}}
            for engine, rs in engines.items()}}
    json.dump(found, open(kept("meilisearch"), "w"), indent=1)


def number(x):
    return "–" if x is None else f"{x:,.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 or round(x, 1) == x else f"{x:.2f}"


def times(mine, other, more=False):
    """How many times better `mine` is than `other`. Lower is better unless `more`."""
    return mine / other if more else other / mine


def than(mine, other, words=("faster", "slower"), more=False):
    """How `mine` compares with `other`, as "2.7× faster", in bold if it's better or the same."""
    if mine is None or other is None:
        return "–"
    better = times(mine, other, more)
    by = max(better, 1 / better)
    text = "the same" if by < 1.05 else f"{by:,.0f}× {words[better < 1]}" if by >= 9.95 else f"{by:.1f}× {words[better < 1]}"
    return bold(text, better > 1 / 1.05)


def bold(text, really=True):
    return f"**{text}**" if really else text


def ours(mine, others, more=False, unit=""):
    """A number of sic's, in bold if none of the others is better."""
    return bold(number(mine) + unit, all(o is None or times(mine, o, more) > 1 / 1.05 for o in others))


def table(heads, rows):
    """One value in a cell, so that nothing has to be broken into lines."""
    return "\n".join(["| " + " | ".join(heads) + " |", "|---|" + "---:|" * (len(heads) - 1), *("| " + " | ".join(r) + " |" for r in rows)])


def folded(title, *tables):
    return f"<details>\n<summary>{title}</summary>\n\n" + "\n\n".join(tables) + "\n\n</details>"


def pairs(first, other, rows, more=False):
    """Typical and slow times of `other` and sic. A row has a name and for both a typical and a slow time."""
    return table([first, f"{other}, typical", "sic, typical", f"{other}, slow", "sic, slow"],
                 [[name, number(o[0]), ours(m[0], [o[0]]), number(o[1]), ours(m[1], [o[1]])] for name, o, m in rows])


def meilisearch():
    all = json.load(open(kept("meilisearch")))
    sets = {SETS[name][1]: all["sets"][name] for name in SETS}
    won = [sum(s["sic"][k][i] < s["meilisearch"][k][i] for s in sets.values() for k in KINDS) for i in (0, 1)]
    out = [f"sic {all['sic']} and Meilisearch 1.60.1, {all['date']}, on 4 cores with 8 GB of memory. Medians of {all['rounds']} rounds in turns.",
           table(["sic answers a typical search", *sets], [[text, *(than(s["sic"][k][0], s["meilisearch"][k][0]) for s in sets.values())] for k, text in KINDS.items()]),
           table(["sic loads", *sets], [[text, *(than(s["sic"][k], s["meilisearch"][k], WORDS[text]) for s in sets.values())] for k, (text, _, _) in LOADS.items()]),
           "Processor time, memory and disk are taken when a server has nothing left to do. In Hacker News, checked with 8 threads, sic is busy for 0.8 s more "
           "once everything can be searched, which isn't counted in its time. Meilisearch isn't.",
           f"Typical is the middle one of 200 searches. sic is faster there in {won[0]} of {len(sets) * len(KINDS)} cases, and in {won[1]} for the slow ones (95 of 100 searches take less)."]
    for name, s in sets.items():
        o, m = s["meilisearch"], s["sic"]
        out.append(folded(f"All numbers for {name}: {s['documents']:,} records, {number(s['input_bytes'] / 1e6)} MB of JSON",
                          pairs("milliseconds", "Meilisearch", [(text, o[k], m[k]) for k, text in KINDS.items()]),
                          table(["loading", "Meilisearch", "sic"], [[text, f"{number(o[k] / by)} {unit}", ours(m[k] / by, [o[k] / by], unit=f" {unit}")] for k, (text, unit, by) in LOADS.items()])))
    return "\n\n".join(out)


def short():
    """The few numbers at the top of the README."""
    papers = json.load(open(kept("meilisearch")))["sets"]["openalex"]
    o, m = papers["meilisearch"], papers["sic"]
    rows = [("a typical search for 2 to 4 words", "ms", o["words"][0], m["words"][0]),
            *((text, unit, o[k] / by, m[k] / by) for k, (text, unit, by) in LOADS.items() if k in ("load_seconds", "disk_bytes"))]
    return table([f"{papers['documents']:,} papers", "Meilisearch 1.60.1", "sic", "sic is"],
                 [[name, f"{number(o)} {unit}", f"{number(m)} {unit}", than(m, o, WORDS.get(name, ("faster", "slower")))] for name, unit, o, m in rows])


WAYS = {"warm": "files in memory", "cold": "nothing in memory", "clients": "16 at once"}


def against(searches):
    """sic and Elasticsearch: how they compare in each kind of search, and all numbers. A way that a kind doesn't have is left out."""
    rows = searches.items()

    def cell(r, w):
        if w not in r["sic"]:
            return "–"
        return than(r["sic"][w][0], r["elasticsearch"][w][0], more=w == "clients") if r["elasticsearch"][w] else bold("Elasticsearch failed")
    return (table(["sic answers a typical search", *WAYS.values()],
                  [[name, *(cell(r, w) for w in WAYS)] for name, r in rows]),
            folded("All numbers", *(pairs(f"{text}, ms", "Elasticsearch", [(n, r["elasticsearch"][w], r["sic"][w]) for n, r in rows if w in r["sic"]]) for w, text in WAYS.items() if w != "clients"),
                   table(["16 at once, answers a second", "Elasticsearch", "sic"], [[n, number(o[0]) if o else "failed", ours(m[0], [o and o[0]], more=True)] for n, o, m in ((n, r["elasticsearch"]["clients"], r["sic"]["clients"]) for n, r in rows)])))


def elasticsearch():
    all = json.load(open(kept("elasticsearch")))
    compared, numbers = against(all["searches"])
    return "\n\n".join([
        compared,
        table(["sic loads", "", "Elasticsearch", "sic"],
              [[name, than(m, o, WORDS[name]), f"{number(o)} {unit}", f"{number(m)} {unit}"] for name, (unit, o, m) in all["loads"].items()]),
        numbers])


def boolean():
    all = json.load(open(kept("boolean")))
    compared, numbers = against(all["searches"])
    space = [("on disk", "GB", "on disk", all["disk_gb"]), *((f"most memory, {who}", "MB", "most memory", all["memory_mb"][who]) for who in ("one client", "16 clients"))]
    return "\n\n".join([
        compared,
        table(["sic takes", "", "Elasticsearch", "sic"],
              [[name, than(x["sic"], x["elasticsearch"], WORDS[words]), f"{number(x['elasticsearch'])} {unit}", f"{number(x['sic'])} {unit}"] for name, unit, words, x in space]),
        numbers])


def engines():
    all = json.load(open(kept("engines")))
    mine, others = all["sic"], {n: e for n, e in all.items() if n != "sic"}
    loads = {"ready to search": "s", "processor time": "s", "on disk": "MB"}
    kinds = ["one word", "all words", "misspelled"]
    cold = "one word, nothing in memory"

    def first(x):
        return x and x[0]

    def cell(name, e, get, unit=""):
        """The number `get` finds for an engine. sic's is in bold if no other engine does better."""
        x = get(e)
        return ours(x, [get(o) for o in others.values()], unit=unit) if name == "sic" else number(x) + (unit if x is not None else "")
    return "\n\n".join([
        table(["to load, sic is", *loads], [[n, *(than(mine[k], e[k], WORDS[k]) for k in loads)] for n, e in others.items()]),
        table(["to answer, sic is", *kinds, cold], [[n, *(than(mine[k][0], first(e[k])) for k in kinds), than(mine[cold], e[cold])] for n, e in others.items()]),
        folded("All numbers",
               table(["loading", *loads], [[n, *(cell(n, e, lambda e: e[k], f" {unit}") for k, unit in loads.items())] for n, e in all.items()]),
               *(table([f"{which} time, ms", *kinds, *([cold] if i == 0 else [])],
                       [[n, *(cell(n, e, lambda e: e[k] and e[k][i]) for k in kinds), *([cell(n, e, lambda e: e[cold])] if i == 0 else [])] for n, e in all.items()])
                 for i, which in enumerate(("typical", "slow"))))])


def judged(all, ways, get, engines):
    """What `get` finds for each engine in its way of asking. sic's is in bold if no other is better by more than one point, which
    is about what chance can do."""
    rows = {(r["engine"], r["way"]): r for r in all["rows"]}
    mine, *others = [get(rows[e, w]) for e, w in zip(engines, ways)]
    return [bold(f"{mine:.1f}", mine >= max(others) - 1), *(f"{x:.1f}" for x in others)]


def retrieval():
    """How good the answers of three engines are in four ways of asking, over all sets and in each."""
    all = json.load(open(kept("retrieval")))
    names = {e: ENGINES[e] for e in ("sic", "meilisearch", "elasticsearch")}
    ways = {"words, with the defaults": ("words", "words", "plain"), "words, set up for questions": ("questions",) * 3, "by meaning": ("meaning",) * 3, "words and meaning": ("mixed",) * 3}
    return "\n\n".join([
        table([f"nDCG@10, mean of {len(all['sets'])} sets", *names.values()], [[text, *judged(all, way, lambda r: r["mean"][0], names)] for text, way in ways.items()]),
        folded("Every set", *(table([text, *names.values()], [[name, *judged(all, way, lambda r: r["sets"][name][0], names)] for name in all["sets"]]) for text, way in ways.items()))])


def every():
    """All numbers of retrieval.json, for retrieval.md."""
    all = json.load(open(kept("retrieval")))
    rows = [(text, ENGINES[r["engine"]], r) for way, text in ASKED.items() for r in all["rows"] if r["way"] == way]
    return "\n\n".join([
        table(["set", "documents", "questions"], [[n, f"{d:,}", f"{q:,}"] for n, (d, q) in all["sets"].items()]),
        table(["mean over the sets", "engine", "nDCG@10", "against sic", "Recall@100", "MRR@10"],
              [[text, e, *(f"{x:.1f}" for x in r["mean"][:1]), "{:+.1f} ±{:.1f}".format(*r["against sic"]) if "against sic" in r else "", *(f"{x:.1f}" for x in r["mean"][1:])] for text, e, r in rows]),
        table(["nDCG@10", "engine", *all["sets"]], [[text, e, *(f"{x[0]:.1f}" for x in r["sets"].values())] for text, e, r in rows]),
        table(["weight of meaning", "engine", *all["sets"]], [[text, e, *(f"{x:g}" for x in r["weights"])] for text, e, r in rows if "weights" in r])])


LARGER = {"movies": "31,944 movies", "hackernews": "1 million Hacker News stories", "papers": "10.3 million papers"}


def cells(by, get, unit="", more=False):
    """A row of what `get` finds for each engine. sic's is in bold if none does better."""
    values = {e: get(x) for e, x in by.items()}
    return {e: ours(v, [o for n, o in values.items() if n != "sic"], more, unit) if e == "sic" else number(v) + (unit if v is not None else "") for e, v in values.items()}


def named(engine):
    """What an engine is called, also with a heap of its own size."""
    name, _, heap = engine.partition(" ")
    return ENGINES[name] + (f", {heap.rstrip('g')} GB heap" if heap else "")


def order(by):
    return sorted(by, key=lambda e: (list(ENGINES).index(e.split(" ")[0]), e))


def idle():
    all = json.load(open(kept("load")))
    rest, start = all["idle"], all["start"].get("movies", {})
    start |= {e: {**start[e.split(" ")[0]], "in memory": None, "nothing in memory": None} for e in rest["movies"] if e not in start and e.split(" ")[0] in start}
    memory, processor = lambda x: x["private"] / 1e6, lambda x: x["cpu_ms_a_minute"]
    takes = {"memory": (rest["movies"], memory, " MB", "most memory"), "processor time": (rest["movies"], processor, " ms", "processor time")}
    parts = [["memory", "without records", "processor time"]]
    more = {"without records": (rest["empty"], memory, " MB")}
    if start:
        takes = {"to install": (start, lambda x: x["installed"] / 1e6, " MB", "on disk"), "first answer": (start, lambda x: x["in memory"], " s", "ready to search"), **takes}
        more["nothing in memory"] = start, lambda x: x["nothing in memory"], " s"
        parts.append(["to install", "first answer", "nothing in memory"])
    names = [e for e in order(rest["movies"]) if not start or e in start]
    shown = {k: cells(*x[:3]) for k, x in (takes | more).items()}
    larger = [s for s in LARGER if s in rest and s != "movies"]
    return "\n\n".join([
        table(["sic, compared with", *takes], [[named(e), *(than(get(by["sic"]), get(by[e]), WORDS[words]) for by, get, _, words in takes.values())] for e in names if e != "sic"]),
        folded("All numbers", *(table([LARGER["movies"], *part], [[bold(named(e), e == "sic"), *(shown[k][e] for k in part)] for e in names]) for part in parts),
               *(table([LARGER[s], "memory", "cached files", "processor time"], [[bold(named(e), e == "sic"), *(cells(rest[s], get, unit)[e] for get, unit in (
                   (memory, " MB"), (lambda x: x["files"] / 1e6, " MB"), (processor, " ms")))] for e in order(rest[s])]) for s in larger))])


WORK = {"typos": "typos and an unfinished last word allowed", "exact": "all words as spelled"}


def load():
    """What load.json has beyond the README, for load.md."""
    all, out = json.load(open(kept("load"))), []
    mb = lambda x: number(x / 1e6)
    for name in (n for n in ("empty", *LARGER) if n in all["idle"]):
        by = all["idle"][name]
        out.append(table([LARGER.get(name, "no records"), "own memory, MB", "kernel, MB", "cached files, MB", "processor, ms a minute", "wakeups a second"],
                         [[named(e), mb(x["private"]), mb(x["kernel"]), mb(x["files"]), number(x["cpu_ms_a_minute"]), number(x["wakeups_a_second"])] for e, x in ((e, by[e]) for e in order(by))]))
    for name, by in all["rested"].items():
        out.append(table([f"{LARGER[name]}, ms", "first, before", "median, before", "first, after the rest", "median, after", "first, once more"],
                         [[ENGINES[e], *map(number, (*x["before"], *x["after"], x["again"][0]))] for e, x in by.items()]))
    for name, by in all["open"].items():
        out.append(table([f"{LARGER[name]}, 10,000 connections", "open", "own memory, MB", "kernel, MB", "answered a minute later"],
                         [[ENGINES[e], f"{x['open']:,}", mb(x["private"]), mb(x["kernel"]), f"{x['answered later']:,}"] for e, x in by.items()]))
    for name, ways in all["many"].items():
        for way, by in ways.items():
            out.append(table([f"{LARGER[name]}, {WORK[way]}", "clients", "answers a second", "cores used", "longest wait, ms", "refused", "asking program"],
                             [[ENGINES[e], f"{int(c):,}", number(r["a_second"]), number(r["cores"]), number(r["max"]), f"{r['refused']:,.0f}", f"{r['askers_busy']:.0%} busy"] for e, x in by.items() for c, r in x.items()]))
    for name, by in all["mixed"].items():
        out.append(table([f"{LARGER[name]}, 16 clients", "answers a second", "typical, ms", "slow, ms", "99 of 100 within, ms"],
                         [[f"{ENGINES[e]}, {text}", *(number(x[how][k]) for k in ("a_second", "p50", "p95", "p99"))] for e, x in by.items() for how, text in (("alone", "only searches"), ("adding", "while records are added"))]))
    return "\n\n".join(out)


def write():
    blocks = {"../README.md": {"short": short, "elasticsearch": elasticsearch, "boolean": boolean, "meilisearch": meilisearch, "engines": engines, "retrieval": retrieval, "idle": idle},
              "retrieval.md": {"every": every}, "load.md": {"load": load}}
    for file, parts in blocks.items():
        text = open(os.path.join(HERE, file)).read()
        for name, part in parts.items():
            text, n = re.subn(rf"(<!-- {name} -->\n).*?(<!-- end -->)", lambda m: m[1] + part() + "\n" + m[2], text, flags=re.S)
            if n != 1:
                raise SystemExit(f"{file} has no place for {name}")
        open(os.path.join(HERE, file), "w").write(text)


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = p.add_subparsers(dest="do", required=True)
m = sub.add_parser("measure")
for x in ("sic", "meilisearch", "data", "name"):
    m.add_argument(x)
m.add_argument("--rounds", type=int, default=5)
sub.add_parser("write")
a = p.parse_args()
measure(a) if a.do == "measure" else write()
