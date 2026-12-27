#!/usr/bin/env python3
"""Measures sic and Meilisearch in turns and writes the comparisons into the README.

    readme.py measure SIC MEILISEARCH DATA NAME [--rounds N]   writes meilisearch.json; NAME is sic's commit
    readme.py write                                            puts the tables from the .json files here into README.md

DATA is the folder that bench.py takes. A round loads and searches each set in a new database. The numbers in
elasticsearch.json and engines.json are copied from elasticsearch.md and engines.md, each a typical and a slow time.
"""
import argparse, datetime, json, os, re, statistics, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
README = os.path.join(HERE, "..", "README.md")
SETS = {"openalex": (["--files", "1"], "papers"), "hackernews": ([], "Hacker News"), "movies": ([], "movies")}
KINDS = {"word": "one word", "words": "2 to 4 words", "words_all": "2 to 4 words, all needed", "typing": "while typing", "misspelled": "a misspelled word",
         "title": "a whole title", "phrase": "a phrase", "common": "with a very common word", "filter": "with a filter",
         "sort": "sorted", "facets": "with facet counts", "browse": "no words: filter, sort, facets"}
LOADS = {"load_seconds": ("ready to search", "s", 1), "load_cpu_seconds": ("processor time", "s", 1),
         "load_memory_bytes": ("most memory", "MB", 1e6), "disk_bytes": ("on disk", "MB", 1e6)}
WORDS = {"ready to search": ("faster", "slower"), "merging is done": ("faster", "slower"), "on disk": ("smaller", "bigger"),
         "most on disk while loading": ("less", "more"), "most memory": ("less", "more"), "processor time": ("less", "more")}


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


def than(mine, other, words=("faster", "slower"), more=False):
    """How `mine` compares with `other`, as "2.7× faster". Lower is better unless `more`."""
    if mine is None or other is None:
        return "–"
    times = mine / other if more else other / mine
    better, times = times >= 1, max(times, 1 / times)
    if times < 1.05:
        return "the same"
    return f"{times:,.0f}× {words[not better]}" if times >= 9.95 else f"{times:.1f}× {words[not better]}"


def table(heads, rows):
    """One value in a cell, so that nothing has to be broken into lines."""
    return "\n".join(["| " + " | ".join(heads) + " |", "|---|" + "---:|" * (len(heads) - 1), *("| " + " | ".join(r) + " |" for r in rows)])


def folded(title, *tables):
    return f"<details>\n<summary>{title}</summary>\n\n" + "\n\n".join(tables) + "\n\n</details>"


def pairs(first, other, rows, more=False):
    """Typical and slow times of `other` and sic. A row has a name and for both a typical and a slow time."""
    return table([first, f"{other}, typical", "sic, typical", f"{other}, slow", "sic, slow"],
                 [[name, number(o[0]), number(m[0]), number(o[1]), number(m[1])] for name, o, m in rows])


def meilisearch():
    all = json.load(open(kept("meilisearch")))
    sets = {SETS[name][1]: all["sets"][name] for name in SETS}
    won = [sum(s["sic"][k][i] < s["meilisearch"][k][i] for s in sets.values() for k in KINDS) for i in (0, 1)]
    out = [f"sic {all['sic']} and Meilisearch 1.60.1, {all['date']}, on 4 cores with 8 GB of memory. Medians of {all['rounds']} rounds in turns.",
           table(["sic answers a typical search", *sets], [[text, *(than(s["sic"][k][0], s["meilisearch"][k][0]) for s in sets.values())] for k, text in KINDS.items()]),
           table(["sic loads", *sets], [[text, *(than(s["sic"][k], s["meilisearch"][k], WORDS[text]) for s in sets.values())] for k, (text, _, _) in LOADS.items()]),
           f"Typical is the middle one of 200 searches. sic is faster there in {won[0]} of {len(sets) * len(KINDS)} cases, and in {won[1]} for the slow ones (95 of 100 searches take less)."]
    for name, s in sets.items():
        o, m = s["meilisearch"], s["sic"]
        out.append(folded(f"All numbers for {name}: {s['documents']:,} records, {number(s['input_bytes'] / 1e6)} MB of JSON",
                          pairs("milliseconds", "Meilisearch", [(text, o[k], m[k]) for k, text in KINDS.items()]),
                          table(["loading", "Meilisearch", "sic"], [[text, *(f"{number(e[k] / by)} {unit}" for e in (o, m))] for k, (text, unit, by) in LOADS.items()])))
    return "\n\n".join(out)


def short():
    """The few numbers at the top of the README."""
    papers = json.load(open(kept("meilisearch")))["sets"]["openalex"]
    o, m = papers["meilisearch"], papers["sic"]
    rows = [("a typical search for 2 to 4 words", "ms", o["words"][0], m["words"][0]),
            *((text, unit, o[k] / by, m[k] / by) for k, (text, unit, by) in LOADS.items() if k in ("load_seconds", "disk_bytes"))]
    return table([f"{papers['documents']:,} papers", "Meilisearch 1.60.1", "sic", "sic is"],
                 [[name, f"{number(o)} {unit}", f"{number(m)} {unit}", than(m, o, WORDS.get(name, ("faster", "slower")))] for name, unit, o, m in rows])


def elasticsearch():
    all = json.load(open(kept("elasticsearch")))
    ways = {"warm": "files in memory", "cold": "nothing in memory", "clients": "16 at once"}
    rows = all["searches"].items()
    return "\n\n".join([
        table(["sic answers a typical search", *ways.values()],
              [[name, *(than(r["sic"][w][0], r["elasticsearch"][w][0], more=w == "clients") if r["elasticsearch"][w] else "Elasticsearch failed" for w in ways)] for name, r in rows]),
        table(["sic loads", "", "Elasticsearch", "sic"],
              [[name, than(m, o, WORDS[name]), f"{number(o)} {unit}", f"{number(m)} {unit}"] for name, (unit, o, m) in all["loads"].items()]),
        folded("All numbers", *(pairs(f"{text}, ms", "Elasticsearch", [(n, r["elasticsearch"][w], r["sic"][w]) for n, r in rows]) for w, text in ways.items() if w != "clients"),
               table(["16 at once, answers a second", "Elasticsearch", "sic"], [[n, *(number(r[e]["clients"][0]) if r[e]["clients"] else "failed" for e in ("elasticsearch", "sic"))] for n, r in rows]))])


def engines():
    all = json.load(open(kept("engines")))
    mine, others = all["sic"], {n: e for n, e in all.items() if n != "sic"}
    loads = {"ready to search": "s", "processor time": "s", "on disk": "MB"}
    kinds = ["one word", "all words", "misspelled"]
    cold = "one word, nothing in memory"

    def first(x):
        return x and x[0]
    return "\n\n".join([
        table(["to load, sic is", *loads], [[n, *(than(mine[k], e[k], WORDS[k]) for k in loads)] for n, e in others.items()]),
        table(["to answer, sic is", *kinds, cold], [[n, *(than(mine[k][0], first(e[k])) for k in kinds), than(mine[cold], e[cold])] for n, e in others.items()]),
        folded("All numbers",
               table(["loading", *loads], [[n, *(f"{number(e[k])} {unit}" for k, unit in loads.items())] for n, e in all.items()]),
               *(table([f"{which} time, ms", *kinds, *([cold] if i == 0 else [])],
                       [[n, *(number(e[k] and e[k][i]) for k in kinds), *([number(e[cold])] if i == 0 else [])] for n, e in all.items()])
                 for i, which in enumerate(("typical", "slow"))))])


def write():
    readme = open(README).read()
    for name, text in (("short", short), ("elasticsearch", elasticsearch), ("meilisearch", meilisearch), ("engines", engines)):
        readme, n = re.subn(rf"(<!-- {name} -->\n).*?(<!-- end -->)", lambda m: m[1] + text() + "\n" + m[2], readme, flags=re.S)
        if n != 1:
            raise SystemExit(f"README.md has no place for {name}")
    open(README, "w").write(readme)


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = p.add_subparsers(dest="do", required=True)
m = sub.add_parser("measure")
for x in ("sic", "meilisearch", "data", "name"):
    m.add_argument(x)
m.add_argument("--rounds", type=int, default=5)
sub.add_parser("write")
a = p.parse_args()
measure(a) if a.do == "measure" else write()
