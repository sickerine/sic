#!/usr/bin/env python3
"""Measures sic and Meilisearch in turns and writes the comparisons into README.md and the pages here.

    readme.py measure SIC MEILISEARCH DATA [--rounds N] [--runs DIR]   writes meilisearch.json
    readme.py write                                                    puts the tables from the .json files here into README.md and the .md files beside them

DATA is the folder that bench.py takes. A round loads and searches each set in a new database. A kind of search that an engine didn't
finish in every round, because it took too long or refused one, has no times for any of them. sic runs twice, in its own order and
with `--search-mode=meilisearch`, and the three take turns: the times are of its own order, the other one is told where it's over 5%
apart, and the answers are compared between Meilisearch and sic in Meilisearch's order. With DIR every run is kept there, and one
that's there already isn't done again. Each file has the `versions` that were measured, and they stand beside each table. Nothing
is written if one is missing, or if sic was a trial build. sic here is the program that people download, which is built with
`--lto thin` and a profile as its `--version` says, while tests and daily work use the usual build, and no comparison has both.
A sic from before they had names goes by its commit. The numbers in
engines.json are copied from engines.md, each a typical and a slow time. Those in elasticsearch.json come from the race that
elasticsearch.md describes.
facet_search.json is written by hand from a race of its own, large_load.json from one large load and the jobs after it.
boolean.json is written by boolean/race.py, retrieval.json by retrieval.py, load.json by load.py, fetch.json by fetch.py and
languages.json by languages.py.
"""
import argparse, datetime, json, os, re, statistics, subprocess, sys, tempfile
from bench import named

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


def versions(all, *engines):
    """Which versions gave the numbers, such as "sic nightly.12 and Meilisearch 1.60.1"."""
    known = all.get("versions", {})
    if missing := [ENGINES[e] for e in engines if not known.get(e)]:
        raise SystemExit(f"Nothing written: nobody knows which {' and '.join(missing)} was measured {all.get('date', '')}")
    if not re.fullmatch(r"\d+\.\d+\.\d+(-nightly\.\d+)?|[0-9a-f]{8}", known["sic"]):
        raise SystemExit(f"Nothing written: sic {known['sic']} is a trial build")
    *most, last = [f"{ENGINES[e]} {re.sub('^.*-(?=nightly)', '', known[e])}" for e in engines]
    return f"{', '.join(most)} and {last}" if most else last


def measure(a):
    said = subprocess.run([a.meilisearch, "--version"], capture_output=True, text=True, check=True).stdout
    asked = {"sic": named(a.sic), "meilisearch": re.search(r"\d+\.\d+\.\d+", said)[0]}
    asked["ordered"] = asked["sic"]
    arms = [("meilisearch", a.meilisearch, {}), ("sic", a.sic, {}), ("ordered", a.sic, {"MEILI_SEARCH_MODE": "meilisearch"})]
    runs, temporary = {}, tempfile.TemporaryDirectory()
    folder = a.runs or temporary.name
    os.makedirs(folder, exist_ok=True)
    for i in range(a.rounds):
        for name, (more, _) in SETS.items():
            for engine, server, mode in arms[i % 3:] + arms[:i % 3]:
                out = f"{folder}/{name}-{engine}-{i}.json"
                if not os.path.exists(out):
                    subprocess.run([sys.executable, os.path.join(HERE, "bench.py"), server, name, a.data, *more, "--out", out],
                                   check=True, stdout=subprocess.DEVNULL, env={**os.environ, **mode})
                    run = {**json.load(open(out)), "version": asked[engine]}
                    json.dump(run, open(out, "w"), indent=1)
                run = json.load(open(out))
                if run.get("version") != asked[engine]:
                    raise SystemExit(f"{out} is of {run.get('version', 'an unknown version')}, this is {asked[engine]}")
                runs.setdefault(name, {}).setdefault(engine, []).append(run)

    def middle(of):
        return round(statistics.median(of), 3)

    def finished(name, kind):
        """Whether all engines were asked all searches of a kind in all rounds. Says so if not, or if Meilisearch and sic in its order found something else."""
        all = {engine: [r["searches"].get(kind, {"asked": 0, "of": None, "found": None}) for r in rs] for engine, rs in runs[name].items()}
        whole = len({(s["asked"], s["of"]) for rs in all.values() for s in rs}) == 1 and all["sic"][0]["asked"] == all["sic"][0]["of"]
        if not whole:
            print(f"{name}, {kind}: no times, asked", {engine: [s["asked"] for s in rs] for engine, rs in all.items()})
        elif len({s["found"] for e in ("meilisearch", "ordered") for s in all[e]}) > 1:
            print(f"{name}, {kind}: found other documents", {engine: sorted({s["found"] for s in rs}) for engine, rs in all.items()})
            unlike.setdefault(name, []).append(kind)
        return whole
    unlike = {}
    found = {"versions": asked, "date": datetime.date.today().isoformat(), "rounds": a.rounds, "sets": {}}
    for name, engines in runs.items():
        whole = {kind for kind in KINDS if finished(name, kind)}
        found["sets"][name] = {"documents": engines["sic"][0]["documents"], "input_bytes": engines["sic"][0]["input_bytes"], **{
            engine: {**{k: middle([r[k] for r in rs]) for k in (*LOADS, "settled_seconds")},
                     **{kind: [middle([r["searches"][kind][p] for r in rs]) if kind in whole else None for p in ("p50", "p95")] for kind in KINDS}}
            for engine, rs in engines.items()}, "unlike": unlike.get(name, [])}
    json.dump(found, open(kept("meilisearch"), "w"), indent=1)


def number(x):
    return "–" if x is None else f"{x:,.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 or round(x, 1) == x else f"{x:.2f}"


def times(mine, other, more=False):
    """How many times better `mine` is than `other`. Lower is better unless `more`."""
    return mine / other if more else other / mine


def than(mine, other, words=("faster", "slower"), more=False, level=True):
    """How `mine` compares with `other`, as "2.7× faster", in bold if it's better, or the same and `level`."""
    if mine is None or other is None:
        return "–"
    if mine == 0 < other:
        return bold("nothing")
    better = times(mine, other, more)
    by = max(better, 1 / better)
    text = "the same" if by < 1.05 else f"{by:,.0f}× {words[better < 1]}" if by >= 9.95 else f"{by:.{2 if by < 1.095 else 1}f}× {words[better < 1]}"
    return bold(text, better >= 1.05 or level and better > 1 / 1.05)


def bold(text, really=True):
    return f"**{text}**" if really else text


def ours(mine, others, more=False, unit=""):
    """A number of sic's, in bold if none of the others is better."""
    return "–" if mine is None else bold(number(mine) + unit, mine == 0 or all(o is None or times(mine, o, more) > 1 / 1.05 for o in others))


def table(heads, rows):
    """One value in a cell, so that nothing has to be broken into lines."""
    return "\n".join(["| " + " | ".join(heads) + " |", "|---|" + "---:|" * (len(heads) - 1), *("| " + " | ".join(r) + " |" for r in rows)])


def folded(title, *tables):
    return f"<details>\n<summary>{title}</summary>\n\n" + "\n\n".join(tables) + "\n\n</details>"


def pairs(first, other, rows, more=False, typical="typical"):
    """Typical and slow times of `other` and sic. A row has a name and for both a typical and a slow time."""
    return table([first, f"{other}, {typical}", f"sic, {typical}", f"{other}, slow", "sic, slow"],
                 [[name, number(o[0]), ours(m[0], [o[0]]), number(o[1]), ours(m[1], [o[1]])] for name, o, m in rows])


def meilisearch():
    all = json.load(open(kept("meilisearch")))
    sets = {SETS[name][1]: all["sets"][name] for name in SETS}
    timed = [(s["sic"][k], s["meilisearch"][k]) for s in sets.values() for k in KINDS if s["sic"][k][0] is not None]

    def after(engine):
        """How long an engine goes on once everything can be searched."""
        more = {name: s[engine]["settled_seconds"] - s[engine]["load_seconds"] for name, s in sets.items()}
        return " and ".join(f"{t:.1f} s with {name}" for name, t in more.items() if t >= .05) or "no time"
    won = [sum(m[i] < o[i] for m, o in timed) for i in (0, 1)]
    out = [f"{versions(all, 'sic', 'meilisearch')}, {all['date']}, on 4 cores with 8 GB of memory. Medians of {all['rounds']} rounds in turns.",
           table(["sic answers a typical search", *sets], [[text, *(than(s["sic"][k][0], s["meilisearch"][k][0]) for s in sets.values())] for k, text in KINDS.items()]),
           table(["sic loads", *sets], [[text, *(than(s["sic"][k], s["meilisearch"][k], WORDS[text]) for s in sets.values())] for k, (text, _, _) in LOADS.items()]),
           f"Processor time, memory and disk are taken when a server has nothing left to do. sic then still merged for {after('sic')}, which "
           f"isn't counted in its time to be ready. Meilisearch was busy for {after('meilisearch')}.",
           f"Typical is the middle one of 200 searches. sic is faster there in {won[0]} of {len(timed)} cases, and in {won[1]} for the slow ones (95 of 100 searches take less).",
           ordered(all, sets)]
    for name, s in sets.items():
        o, m = s["meilisearch"], s["sic"]
        out.append(folded(f"All numbers for {name}: {s['documents']:,} records, {number(s['input_bytes'] / 1e6)} MB of JSON",
                          pairs("milliseconds", "Meilisearch", [(text, o[k], m[k]) for k, text in KINDS.items()]),
                          table(["loading", "Meilisearch", "sic"], [[text, f"{number(o[k] / by)} {unit}", ours(m[k] / by, [o[k] / by], unit=f" {unit}")] for k, (text, unit, by) in LOADS.items()])))
    return "\n\n".join(out)


def ordered(all, sets):
    """What sic's own order costs or saves against Meilisearch's, and whether sic found what Meilisearch found in that order."""
    # Searches with all words needed, sorted or without words are the same in both orders.
    kinds = {k: text for k, text in KINDS.items() if k not in ("words_all", "sort", "browse")}
    cases = [(name, s, k, text) for name, s in sets.items() for k, text in kinds.items() if s["sic"][k][0] is not None]
    apart = [(s["sic"][k][0], s["ordered"][k][0], text, name) for name, s, k, text in cases if abs(s["ordered"][k][0] / s["sic"][k][0] - 1) > .05]
    told = "; ".join(f"{text} among {name}, {number(o)} ms in Meilisearch's order and {number(m)} in sic's" for m, o, text, name in apart)
    unlike = [f"{KINDS[k]} with {name}" for name, s in sets.items() for k in all["sets"][next(n for n in SETS if SETS[n][1] == name)]["unlike"]]
    return (f"These times are of sic's own order, which it has by default. It also ran each round with `--search-mode=meilisearch`, which keeps Meilisearch's order" +
            (f". Of the {len(cases)} kinds of search and sets where the order can matter, a typical search took more than 5% more or less there in {len(apart)}: {told}." if apart else
             ", and no typical search there differed by more than 5%.") +
            (" In that order it found the same documents in the same order as Meilisearch in every search." if not unlike else
             f" In that order it found other documents than Meilisearch in: {', '.join(unlike)}."))


def facet_search():
    """Looking for the values of a field: one table with all numbers."""
    all = json.load(open(kept("facet_search")))
    return "\n\n".join([
        f"Looking for values of a field with `/facet-search`, here for authors by what's typed of a name. {versions(all, 'sic', 'meilisearch')}, {all['date']}, files in memory, "
        "on 16 threads, one search at a time in turns. Median in milliseconds. Both give the same replies.",
        table(["typed", *(f"{of}, {engine}" for of in all["sets"] for engine in ("Meilisearch", "sic"))],
              [[f"`{typed}`" if typed else "nothing", *(cell for o, m in zip(row["meilisearch"], row["sic"]) for cell in (number(o), ours(m, [o])))] for typed, row in all["ms"].items()])])


def fetch():
    """Returning stored documents."""
    all = json.load(open(kept("fetch")))
    kinds, records = all["kinds"], all["documents"]
    rows = {"one": "one paper by its ID", "many": "1,000 whole papers", "fields": "1,000 papers, three fields of each"}
    other, rounded = (sum(k[x] for k in kinds.values()) for x in ("other_replies", "other_digits"))
    return "\n\n".join([
        f"Returning stored documents over HTTP, on one local connection and one request at a time: {records:,} papers with {all['input_bytes'] / records:,.0f} bytes of JSON each on average. sic {all['sic']} and "
        f"Meilisearch {all.get('meilisearch', '1.60.1')}, {all['date']}, on 4 cores with 8 GB of memory, files in memory. Medians of {all['rounds']} rounds in turns. " +
        (f"{other} of {sum(k['asked'] for k in kinds.values())} replies differ." if other else "Both give the same documents" +
         (", but Meilisearch changes the last digit of some long numbers." if rounded else ".")),
        pairs("milliseconds", "Meilisearch", [(text, kinds[k]["meilisearch"], kinds[k]["sic"]) for k, text in rows.items()])])


# The shop of the README's short table, on x86-64.
SHOP = 10_000


def short():
    """The few numbers at the top of the README: many clients and rest from load.json, shops from meilisearch_shops.json, papers from meilisearch.json
    and elasticsearch.json.
    Each part names the sic it measured in its first row, as the parts come from different versions."""
    many, shops, papers, large = (json.load(open(kept(name))) for name in ("load", "meilisearch_shops", "meilisearch", "elasticsearch"))
    small, engines = papers["sets"]["openalex"], ("meilisearch", "elasticsearch")
    asked, rest = many["typos"], many["rest"]
    crawled = json.load(open(kept("pages")))
    shop = shops["small"]["machines"]["x86-64"][str(SHOP)]["rows"]

    def named(all):
        return f"<sub>{re.sub('^.*-(?=nightly)', '', all['versions']['sic'])}</sub>"
    rows = [("a typical search", ("faster", "slower"), False, lambda e: asked["1"][e]["typical"]),
            ("answers a second, 4,000 clients", ("more", "less"), True, lambda e: asked["4000"][e]["a second"]),
            ("start to first answer", ("faster", "slower"), False, lambda e: rest[e]["files in memory"]),
            ("memory at rest", ("less", "more"), False, lambda e: rest[e]["own"]),
            ("size of the program", ("smaller", "bigger"), False, lambda e: rest[e]["installed"])]
    out = [[f"*short titles, typos allowed* {named(many)}", *["*1 million*"] * 2], *([name, *(than(get("sic"), get(e), words, more) for e in engines)] for name, words, more, get in rows),
           [f"*shop products* {named(shops)}", f"*{SHOP:,}*", "–"],
           *([name, than(shop[k]["sic"], shop[k]["meilisearch"], ("faster", "slower")), "–"] for k, name in (("a price, typical", "a new price, until searches show it"), ("shop page, typical", "a whole shop page"))),
           ["*papers with abstracts*", f"*{small['documents']:,}* {named(papers)}", f"*10.3 million* {named({'versions': large['versions']['loads']})}"]]
    for k, name in (("load_seconds", "ready to search"), ("load_memory_bytes", "most memory"), ("disk_bytes", "on disk")):
        _, o, m = large["loads"][name]
        text = {"ready to search": "loading, until all can be searched", "most memory": "most memory while loading"}.get(name, name)
        out.append([text, than(small["sic"][k], small["meilisearch"][k], WORDS[name]), than(m, o, WORDS[name])])
    crawled_papers = next(c for c in crawled["collections"] if c["plan"]["count"] == 1_000_000)
    papers_asked = crawled_papers["rows"]

    def asked_for(kind, engine, cold=False):
        """The median of the rounds with 64 clients, tuned to find 95% where an engine has such a setting."""
        rows = [r for r in papers_asked if (r["kind"], r["engine"], r["cold"], r["clients"]) == (kind, engine, cold, 64)]
        return statistics.median(r["rate"] for r in ([r for r in rows if r["tuned"]] or rows))
    again, whole = crawled["again"], next(c for c in crawled["collections"] if not c["plan"]["vectors"])
    if again["versions"]["sic"] != whole["versions"]["sic"]:
        raise SystemExit("Nothing written: the paper by its ID and the whole records come from different versions of sic")

    def again_for(engine):
        """The median of the rounds with 64 clients in the race of short records again, which had no Elasticsearch."""
        return statistics.median(r["rate"] for r in again["rows"] if (r["engine"], r["clients"]) == (engine, 64))

    def whole_for(kind, engine, cold=False):
        """The median of the rounds with 64 clients among the whole records, which had no Meilisearch."""
        return statistics.median(r["rate"] for r in whole["rows"] if (r["kind"], r["engine"], r["cold"], r["clients"]) == (kind, engine, cold, 64))
    pages = lambda mine, other: than(mine, other, ("more", "fewer"), True)
    out.append([f"*paper pages a second, 64 clients* {named(crawled_papers)}", *["*1 million*"] * 2])
    for name, kind, cold in (("a paper, 20 others by ID and 20 similar", "page", False), ("the same with nothing in memory", "page", True), ("20 similar papers", "similar", False)):
        out.append([name, *(pages(asked_for(kind, "sic", cold), asked_for(kind, e, cold)) for e in engines)])
    out += [[f"*papers by ID, 64 clients* {named(whole)}", "*1 million short*", f"*{whole['plan']['count'] / 1e6:.1f} million whole*"],
            ["a paper by its ID", pages(again_for("sic"), again_for("meilisearch")), pages(whole_for("paper", "sic"), whole_for("paper", "elasticsearch"))],
            *([name, "–", pages(whole_for(kind, "sic", cold), whole_for(kind, "elasticsearch", cold))]
              for name, kind, cold in (("the same with nothing in memory", "paper", True), ("20 papers by ID", "references", False), ("the same with nothing in memory", "references", True)))]
    size = lambda rows: statistics.median(r["bytes"] for r in rows if r["kind"] == "paper" and not r["cold"])
    others = lambda all, *e: re.sub(r"^sic \S+(, | and )", "", versions(all, "sic", *e))
    return "\n\n".join([
        table(["sic against", *(ENGINES[e] for e in engines)], out),
        f"<sub>The sic of each part stands in its first row. [Titles](bench/load.md): {others(many, *engines)}. [Shops](bench/meilisearch.md#small-shops): {others(shops, 'meilisearch')}, "
        f"typical times. Papers: {others(papers, 'meilisearch')} ([numbers](bench/meilisearch.md#three-sets-of-records)), "
        f"{others({'versions': large['versions']['loads']}, 'elasticsearch')} ([numbers](bench/elasticsearch.md#five-runs-in-turns)). "
        f"Paper pages: {others(crawled_papers, *engines)}, the others tuned to find 95% of the similar papers, where sic finds 99.8% ([numbers](bench/pages.md)). "
        f"Papers by ID: {others(whole, 'elasticsearch')} with its default store on another collection, {whole['plan']['count']:,} whole records of {size(whole['rows']) / 1e3:.0f} KB "
        f"([numbers](bench/pages.md#{whole['plan']['count']}-papers)). Meilisearch only on the million short records of {size(again['rows']):.0f} bytes, "
        f"as its store of whole ones needs more disk than we had ([numbers](bench/pages.md#a-paper-by-its-id-again)).</sub>"])


def chosen(searches, rows):
    """Some kinds of search with files in memory, for the README: the typical times of Elasticsearch and sic, and how they compare."""
    times = [(text, searches[name]["elasticsearch"]["warm"][0], searches[name]["sic"]["warm"][0]) for name, text in rows.items()]
    return table(["10.3 million papers", "Elasticsearch", "sic", "sic is"], [[text, f"{number(o)} ms", f"{number(m)} ms", than(m, o, level=False)] for text, o, m in times])


def large():
    """Searches of 10.3 million papers against Elasticsearch, for the README. elasticsearch.md has the rest."""
    all = json.load(open(kept("elasticsearch")))
    many = all["searches"]["BM25, a question of 40 words"]
    return "\n\n".join([
        chosen(all["searches"], {"BM25, a question of 40 words": "a question of 40 words ¹", "all records by author": "count all papers by author",
                                 "how many match a new filter": "count what a new filter finds", "BM25, any word, with a filter": "any of the words, with a filter ¹",
                                 "BM25, all words": "all words, ranked by BM25 ¹", "all words, typos allowed": "all words, typos allowed", "by default": "each engine's default search"}),
        f"<sub>Typical times with files in memory, one search at a time. {versions({'versions': all['versions']['searches']}, 'sic', 'elasticsearch')} as it comes. ¹ With `/ask`, which is experimental and off by default. "
        f"sic spreads a long question over all cores. With 16 at once it's {times(many['sic']['clients'][0], many['elasticsearch']['clients'][0], True):.1f} times ahead. "
        "[Every kind, the slow searches too, and with nothing in memory](bench/elasticsearch.md#five-runs-in-turns)</sub>"])


def few_boolean():
    """Four kinds of Boolean search against Elasticsearch, for the README. boolean.md has the rest."""
    all = json.load(open(kept("boolean")))
    return "\n\n".join([
        chosen(best_of(all), {"phrases of common words": "a phrase of common words, *of the*", "search for a review, 20 to 183 terms": "a reviewer's search, 20 to 183 terms",
                              "two words with NEAR/3": "two words with `NEAR/3`", "2 to 4 words joined by AND": "2 to 4 words with `AND`"}),
        f"<sub>Typical times with files in memory. {versions(all, 'sic', 'elasticsearch')}.</sub>"])


def meaning():
    """How much of the nearest papers engines find by meaning, and how fast, for the README. vectors.md has the rest."""
    all = json.load(open(kept("vectors")))
    engines = ("sic", "meilisearch", "elasticsearch")
    steady = [all["sustained"]["papers"]["summary"][e] for e in engines]

    def reached(goal, clients="1", value="p50_ms"):
        """What was measured in the setting with the least work that finds so many, the time of a search with one client by default."""
        return [next(s[clients][value] for s in all["searches"] if s["store"].startswith(e + "-") and s["mode"] == "vector" and goal in s["goals"]) for e in engines]

    def row(name, values, more, unit=""):
        mine, *others = values
        return [name, ours(mine, others, more, unit), *(number(x) + unit for x in others)]
    public = [all["sustained"]["nyt"]["summary"][e] for e in engines]
    return "\n\n".join([
        table(["by meaning, 1 million papers", *(ENGINES[e] for e in engines)],
              [row("right results, with the defaults", [s["equal_question_percent"] for s in steady], True, "%"), row("a search, with the defaults", reached("default"), False, " ms"),
               row("searches a second, 16 clients", [s["qps"] for s in steady], True), row("a search that finds at least 90%", reached("90"), False, " ms"),
               row("searches a second at 90%, 16 clients", reached("90", "16", "qps"), True)]),
        f"<sub>Right results: how many of the 20 nearest papers are among the first 20 hits. {versions(all, *engines)}, all with the same vectors and files in memory, without the time to make a question's vector. The searches a second at 90% come from short batches, those with the defaults from runs of ten seconds. On the public NYTimes set they find "
        + ", ".join(f"{number(s['equal_question_percent'])}%" for s in public) + " with " + ", ".join(number(s["qps"]) for s in public) + " searches a second. [Everything measured](bench/vectors.md)</sub>"])


LANGUAGES = {"en": "English", "de": "German", "th": "Thai", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "ja, said": "Japanese, set", "de, said": "German, set"}


def languages():
    """Loading and searching texts in six languages, in instructions."""
    all = json.load(open(kept("languages")))
    every = {text: all["languages"][k] for k, text in LANGUAGES.items()}
    six = {text: l for text, l in every.items() if "set" not in text}
    less, english = ("less", "more"), every["English"]
    kinds = {"title": "a title", "typing": "while typing", "words": "three words", "often": "a common word"}
    more = {**kinds, "misspelled": "a misspelled title", "phrase": "a phrase of three words", "marks": "a title, with marks in the hits"}
    asked, others = (sum(l[k] for l in six.values()) for k in ("asked", "other"))
    said = every["German, set"]
    return "\n\n".join([
        f"{versions(all, 'sic', 'meilisearch')}, {all['date']}, {english['articles']:,} articles in each language. The cheaper of {all['rounds']} rounds in turns.",
        table(["to load 1 MB of text", "Meilisearch", "sic", "sic takes", "sic, English = 1"],
              [[text, number(o["load"]), ours(m["load"], [o["load"]]), than(m["load"], o["load"], less), f"{m['load'] / english['sic']['load']:.1f}"] for text, l in six.items() for o, m in [(l["meilisearch"], l["sic"])]]),
        table(["to answer, sic takes", *kinds.values()], [[text, *(than(l["sic"][k][1], l["meilisearch"][k][1], less) for k in kinds)] for text, l in six.items()]),
        "Millions of instructions, and the mean of all searches of a kind. The common word that sic needs most for:",
        table(["", "word", "Meilisearch", "sic"], [[text, word, f"{o:,}", f"{m:,}"] for text, l in six.items() for word, m, o in [l["dearest"]]]),
        f"{others or 'None'} of these {asked:,} searches had another answer. With the language set to German it was {said['other']} of {said['asked']}, and loading 1 MB took sic {number(said['sic']['load'])}.",
        folded("All searches in millions of instructions, disk and memory",
               *(pairs(kind, "Meilisearch", [(text, l["meilisearch"][k][1:], l["sic"][k][1:]) for text, l in every.items()], typical="mean") for k, kind in more.items()),
               table(["megabytes", "Meilisearch, on disk", "sic, on disk", "Meilisearch, most memory", "sic, most memory"],
                     [[f"{text}, {number(l['megabytes'])} MB of text", *(cell for k, by in (("disk", l["megabytes"]), ("memory", 1)) for o, m in [(l["meilisearch"][k] * by, l["sic"][k] * by)] for cell in (number(o), ours(m, [o])))]
                      for text, l in every.items()]))])


# What a table has in its columns: where the files were, and which number of those.
WAYS = {("warm", 0): "files in memory", ("cold", 0): "nothing in memory", ("clients", 0): "16 at once"}
ALL_WAYS = {("warm", 0): "files in memory", ("warm", 1): "the same, slow", ("clients", 0): "16 at once", ("cold", 0): "nothing in memory", ("cold", 1): "the same, slow"}


def against(searches, title, ways, other="elasticsearch"):
    """How sic compares with Elasticsearch in each kind of search. A way that no kind has is left out. A `mark` stands beside a number that a note explains."""
    ways = {w: text for w, text in ways.items() if any(w[0] in r["sic"] for r in searches.values())}

    def cell(r, w, i):
        if w not in r["sic"]:
            return "–"
        if not r[other][w]:
            return bold("Elasticsearch failed")
        return than(r["sic"][w][i], r[other][w][i], more=w == "clients") + (f" {r['mark'][w]}" if w in r.get("mark", {}) else "")
    return table([title, *ways.values()], [[name, *(cell(r, *w) for w in ways)] for name, r in searches.items()])


def elasticsearch():
    """Searches against Elasticsearch as it comes and with sic's words and its records packed tighter, and the loads."""
    all = json.load(open(kept("elasticsearch")))
    searches = all["searches"]
    of = {k: {"versions": all["versions"][k]} for k in ("searches", "loads")}

    def numbers(title, way, i, more=False):
        rows = [(name, [r[e][way] and r[e][way][i] for e in ("elasticsearch", "same words", "sic")]) for name, r in searches.items() if way in r["sic"] and r["sic"][way][i] is not None]
        return table([title, "Elasticsearch", "with sic's words", "sic"], [[name, *("failed" if x is None else number(x) for x in others), ours(mine, others, more)] for name, (*others, mine) in rows])
    return "\n\n".join([
        f"{versions(of['searches'], 'sic', 'elasticsearch')}. Beside **Elasticsearch as it comes**, which splits the text itself:",
        against(searches, "sic answers", ALL_WAYS),
        "Beside **Elasticsearch with sic's words** and `best_compression`, so that both look for the same words:",
        against(searches, "sic answers", ALL_WAYS, "same words"),
        folded("All numbers", numbers("files in memory, typical, ms", "warm", 0), numbers("files in memory, slow, ms", "warm", 1), numbers("files in memory, mean, ms", "warm", 2),
               numbers("16 at once, answers a second", "clients", 0, True), numbers("nothing in memory, typical, ms", "cold", 0), numbers("nothing in memory, slow, ms", "cold", 1)),
        table(["sic loads", "", "Elasticsearch", "sic"],
              [[name, than(m, o, WORDS[name]), f"{number(o)} {unit}", f"{number(m)} {unit}"] for name, (unit, o, m) in all["loads"].items()]),
        f"{versions(of['loads'], 'sic', 'elasticsearch')}. {all['loads note']}",
        table(["read from the disk for a search, MB", "Elasticsearch", "with sic's words", "sic"], [[name, *(number(r[e]["read"]) for e in ("elasticsearch", "same words", "sic"))] for name, r in searches.items() if "read" in r["sic"]])])


def best_of(all):
    """The Boolean searches with Elasticsearch's better number: with some it's quicker in one segment, with others as its load leaves it, in 14."""
    def best(row, way):
        typical, slow = zip(*(row[s][way] for s in ("elasticsearch", "elasticsearch, 14 segments") if way in row.get(s, {})))
        return [max(typical), None] if way == "clients" else [min(typical), min(slow)]
    return {name: {**row, "elasticsearch": {way: best(row, way) for way in row["sic"]}} for name, row in all["searches"].items()}


def boolean():
    """How sic and Elasticsearch compare in each kind of Boolean search. The times of each kind stand in boolean.md below the table."""
    all = json.load(open(kept("boolean")))
    days = [d for some in all["dates"].values() for d in some]
    compared = against(best_of(all), "sic answers a typical search", WAYS)
    space = [("on disk", "GB", "on disk", all["disk_gb"]), *((f"most memory besides cached files, {who}, Elasticsearch with {heap} GB of heap", "MB", "most memory", all["memory_mb"][who]) for who, heap in (("one client", 2), ("16 clients", 4)) if who in all["memory_mb"])]
    cold = all.get("nothing in memory")
    return "\n\n".join([
        f"{versions(all, 'sic', 'elasticsearch')}, {' to '.join(sorted({min(days), max(days)}))}." + (f" With nothing in memory: {versions(cold, 'sic', 'elasticsearch')}." if cold else ""),
        compared,
        *([cold["note"]] if cold and "note" in cold else []),
        table(["sic takes", "", "Elasticsearch", "sic"],
              [[name, than(x["sic"], x["elasticsearch"], WORDS[words]), f"{number(x['elasticsearch'])} {unit}", f"{number(x['sic'])} {unit}"] for name, unit, words, x in space])])


def engines():
    all = json.load(open(kept("engines")))
    said, note = versions({"versions": all.pop("versions", {})}, "sic"), all.pop("note")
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
        f"{said}, and the others in the versions beside their names.",
        table(["to load, sic is", *loads], [[n, *(than(mine[k], e[k], WORDS[k]) for k in loads)] for n, e in others.items()]),
        table(["to answer, sic is", *kinds, cold], [[n, *(than(mine[k][0], first(e[k])) for k in kinds), than(mine[cold], e[cold])] for n, e in others.items()]),
        note,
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


def vectors():
    """Use the long runs for defaults at 16 clients, and equal batches for the higher targets."""
    data = json.load(open(kept("vectors")))
    engines = ("sic", "meilisearch", "elasticsearch")
    heads = [ENGINES[e] for e in engines]

    def row(label, values, digits=2, unit="", lower=False):
        measured = [v for v in values if v is not None]
        best = (min if lower else max)(measured)
        return [label, *("missed" if v is None else bold(f"{v:,.{digits}f}" + unit, i == 0 and v == best) for i, v in enumerate(values))]

    def defaults(dataset):
        return [data["sustained"][dataset]["summary"][e] for e in engines]

    def comparison(mode, goals):
        rows = []
        for goal in goals:
            found, latency, rates = [], [], []
            for e, steady in zip(engines, defaults("papers")):
                choices = [s for s in data["searches"] if s["store"].startswith(e + "-") and s["mode"] == mode and goal in s["goals"]]
                if not choices:
                    found.append(None)
                    latency.append(None)
                    rates.append(None)
                    continue
                case, = choices
                found.append(steady["equal_question_percent"] if goal == "default" else case["1"]["percent"])
                latency.append(case["1"]["p50_ms"])
                rates.append(steady["qps"] if goal == "default" else case["16"]["qps"])
            label = "Default" if goal == "default" else goal + "%"
            rows.extend([[label, *row("Found" if mode == "vector" else "Nearest neighbours kept", found, unit="%")],
                         [label, *row("1 client", latency, unit=" ms", lower=True)],
                         [label, *row("16 clients, searches/s", rates, 0)]])
        return table(["Goal", "By meaning" if mode == "vector" else "Words and meaning", *heads], rows)

    reference = data["nytimes"]["plain_hnsw_check"]
    stores = data["stores"]
    es = data["checks"]["elasticsearch-default"]
    meili = stores["meilisearch-default"]
    stored = [data["stored_papers"]["engines"][e]["21"]["recall"] for e in engines]
    return "\n\n".join([
        versions(data, *engines) + ". " + data["date"] + ".",
        comparison("vector", ["default", "90", "95"]),
        "## When a paper is the question",
        "The questions account for part of the gap. We used 200 of the indexed papers as queries, requested 21 hits and left the paper itself out of the answers and the exact search.",
        table(["Default settings", *heads], [row("Found", stored, unit="%")]),
        f"On a separate check with {es['searches']['default']['n']} questions, Elasticsearch found {es['searches']['default']['recall']:.2f}% at its defaults. "
        f"Asking for 200 candidates raised that to {es['searches']['200']['recall']:.2f}%. Merging the {len(es['segments'])} segments into one and asking for 200 gave {es['searches']['merged 200']['recall']:.2f}%.",
        "## With words as well",
        "A good match on words can displace a nearer paper. This counts how many of the nearest 20 remain. For how useful the answers are, see [the questions with human judgments](retrieval.md).",
        comparison("hybrid", ["90", "95"]),
        "## A public set",
        "On [NYTimes](https://ann-benchmarks.com/nytimes-256-angular_10_angular.html) we used the supplied questions and checked their nearest neighbours by cosine. "
        f"We omitted 239 zero vectors and 9 zero queries because their angle is undefined. That leaves {data['nytimes']['rows']:,} documents with {data['nytimes']['dimensions']} numbers each. Elasticsearch chose `int8_hnsw` here.",
        table(["NYTimes, defaults", *heads], [row("Found", [s["equal_question_percent"] for s in defaults("nyt")], unit="%"),
                                             row("16 clients, searches/s", [s["qps"] for s in defaults("nyt")], 0)]),
        "As a separate check we ran plain HNSW on Elasticsearch with 16 links, 500 candidates at construction and 200 at search. "
        f"It found {reference['percent_ann']:.2f}% of the nearest ten across all 9,991 nonzero queries using the ANN-Benchmarks tolerance. "
        f"The closest comparison we found is hnswlib at {reference['baseline']['published_percent']:.2f}%. We inferred its search setting from the [published list]({reference['baseline']['settings']}).",
        "## Space on disk, including the text",
        table(["OpenAlex, defaults", *heads], [row("After loading", [stores[e + "-default"]["load"]["disk"] / 1e9 for e in engines], unit=" GB", lower=True)]),
        f"Meilisearch’s own compaction command took {meili['compaction_seconds']:.0f} seconds and brought its store down to {meili['compacted_disk_bytes'] / 1e9:.2f} GB. We timed it on that smaller store.",
        "## What the clients used",
        "The 16 HTTP clients shared the server’s 16 logical CPUs. These are the CPU seconds they used per second of the sustained run, including sending and receiving. They parsed the answers afterwards.",
        table(["Client CPU, defaults", *heads], [[label, *(f"{s['client_cores']:.2f}" for s in defaults(dataset))] for label, dataset in [("OpenAlex", "papers"), ("NYTimes", "nyt")]])])


def retrieval():
    """How good the answers of three engines are in four ways of asking, over all sets and in each."""
    all = json.load(open(kept("retrieval")))
    names = {e: ENGINES[e] for e in ("sic", "meilisearch", "elasticsearch")}
    ways = {"words, with the defaults": ("words", "words", "plain"), "words, set up for questions": ("questions",) * 3, "by meaning": ("meaning",) * 3, "words and meaning": ("mixed",) * 3}
    return "\n\n".join([
        versions(all, *names) + ".",
        table([f"nDCG@10, mean of {len(all['sets'])} sets", *names.values()], [[text, *judged(all, way, lambda r: r["mean"][0], names)] for text, way in ways.items()]),
        folded("Every set", *(table([text, *names.values()], [[name, *judged(all, way, lambda r: r["sets"][name][0], names)] for name in all["sets"]]) for text, way in ways.items()))])


def every():
    """All numbers of retrieval.json, for retrieval.md."""
    all = json.load(open(kept("retrieval")))
    rows = [(text, ENGINES[r["engine"]], r) for way, text in ASKED.items() for r in all["rows"] if r["way"] == way]
    return "\n\n".join([
        versions(all, *dict.fromkeys(r["engine"] for r in sorted(all["rows"], key=lambda r: r["engine"] != "sic"))) + ".",
        table(["set", "documents", "questions"], [[n, f"{d:,}", f"{q:,}"] for n, (d, q) in all["sets"].items()]),
        table(["mean over the sets", "engine", "nDCG@10", "against sic", "Recall@100", "MRR@10"],
              [[text, e, *(f"{x:.1f}" for x in r["mean"][:1]), "{:+.1f} ±{:.1f}".format(*r["against sic"]) if "against sic" in r else "", *(f"{x:.1f}" for x in r["mean"][1:])] for text, e, r in rows]),
        table(["nDCG@10", "engine", *all["sets"]], [[text, e, *(f"{x[0]:.1f}" for x in r["sets"].values())] for text, e, r in rows]),
        table(["weight of meaning", "engine", *all["sets"]], [[text, e, *(f"{x:g}" for x in r["weights"])] for text, e, r in rows if "weights" in r])])


def load():
    """Servers at rest, starting and with many clients: how sic compares, and all numbers."""
    all = json.load(open(kept("load")))
    names = ("meilisearch", "elasticsearch", "sic")
    clients = [int(c) for c in all["typos"]]
    # What a row is called, its numbers for each engine, their unit, how to say which is better, and whether more is.
    faster = ("faster", "slower")
    started = lambda e, how: None if all["rest"][e][how] is None else all["rest"][e][how] * 1000
    shown = lambda x, unit: "–" if x is None else number(x) + unit
    rows = [("memory at rest", lambda e: all["rest"][e]["own"] / 1e6, " MB", ("less", "more"), False),
            ("memory at rest right after loading 1M records", lambda e: all["loaded"][e]["own"] / 1e6, " MB", ("less", "more"), False),
            ("processor time at rest, a minute", lambda e: all["rest"][e]["ms a minute"], " ms", ("less", "more"), False),
            ("size of the program", lambda e: all["rest"][e]["installed"] / 1e6, " MB", ("smaller", "bigger"), False),
            ("start to first answer", lambda e: started(e, "files in memory"), " ms", faster, False),
            ("the same, nothing in memory", lambda e: started(e, "nothing in memory"), " ms", faster, False),
            ("4,000 silent connections", lambda e: (all["open"][e]["own"] + all["open"][e]["kernel"]) * 4000 / 1e6, " MB", ("less", "more"), False)]
    asked = [(f"{c:,} client{'s' * (c > 1)}", lambda e, c=c: all["typos"][str(c)][e]["a second"], "", ("more", "less"), True) for c in clients]
    asked += [(f"{c} clients, words as spelled", lambda e, c=c: all["exact"][c][e]["a second"], "", ("more", "less"), True) for c in all["exact"]]
    waits = [(f"{c:,} client{'s' * (c > 1)}", lambda e, c=c: all["typos"][str(c)][e]["slow"], "", faster, False) for c in clients]

    def compared(first, rows):
        return table([first, *(f"than {ENGINES[e]}" for e in names[:-1])], [[name, *(than(get("sic"), get(e), words, more) for e in names[:-1])] for name, get, _, words, more in rows])

    def numbers(first, rows):
        return table([first, *(ENGINES[e] for e in names)],
                     [[name, *(shown(get(e), unit) for e in names[:-1]), ours(get("sic"), [get(e) for e in names[:-1]], more, unit)] for name, get, unit, _, more in rows])
    return "\n\n".join([versions(all, "sic", "meilisearch", "elasticsearch") + f", {all['date']}.", compared("sic takes", rows), compared("sic answers a second", asked),
                        folded("All numbers", numbers("", rows), numbers("answers a second", asked), numbers("a slow answer, ms", waits))])


def large_load():
    """Loading 93 million papers, joining their segments with more or less memory, and what each of these costs a search."""
    all = json.load(open(kept("large_load")))
    load, seconds, gigabytes = all["load"], lambda x: f"{x:,.0f} s", lambda x: f"{x / 1e9:.1f} GB"
    return "\n\n".join([
        f"{versions(all, 'sic')}, {all['date']}.",
        table([f"{all['documents']:,} papers", "sic"],
              [["ready to search", seconds(load["load_seconds"])], ["of these it had nothing to do", seconds(load["idle_seconds"])], ["processor time", seconds(load["load_cpu_seconds"])],
               ["most memory", number(load["load_memory_bytes"] / 1e6) + " MB"], ["most on disk while loading", gigabytes(load["most_disk_bytes"])],
               ["on disk", gigabytes(load["disk_bytes"])], ["on disk per paper", f"{load['disk_bytes'] / all['documents']:.0f} bytes"], ["segments", str(load["segments"])]]),
        table(["joined with", "segments", "it took", "most memory", "most on disk"],
              [[j["with"], str(j["segments"]), seconds(j["seconds"]), number(j["memory_bytes"] / 1e6) + " MB", gigabytes(j["most_disk_bytes"])] for j in all["joined"]]),
        table(["a typical search in", "nothing in memory", "read from the disk", "files in memory", "over 1.5 s"],
              [[f"{n} segments", number(s["nothing in memory"]) + " ms", number(s["read_bytes"] / 1e6) + " MB", number(s["files in memory"]) + " ms", f"{s['over 1.5 s']} of {s['asked']}"]
               for n, s in all["searches"].items()])])


def pages():
    data = json.load(open(kept("pages")))
    if not data["collections"]:
        return "No timed rounds yet."
    engines = ["sic", "elasticsearch", "elasticsearch-compressed", "meilisearch"]
    called = {**ENGINES, "elasticsearch-compressed": "Elasticsearch, best_compression"}

    def tables(label, names, groups, meaning=False, folded_as="Time, memory and reply size"):
        """Pages a second, and folded the rest, from `groups`: the number of clients and for each engine its rounds."""
        main, detail = [], []
        for clients, samples in groups:
            def values(key, fmt=number):
                return [fmt(statistics.median(x[key] for x in runs)) for runs in samples]
            main.append([str(clients), "pages/s"] + values("rate"))
            if meaning:
                found = [sum(r["found"] * r["completed"] for r in runs) / sum(r["completed"] for r in runs) for runs in samples]
                main.append([str(clients), "found"] + [f"{100 * f:.2f}%" for f in found])
            for key, unit in (("median_ms", "typical ms"), ("p95_ms", "p95 ms"), ("cpu_ms", "CPU ms"), ("memory", "MiB"), ("bytes", "bytes")):
                if key in samples[0][0]:
                    detail.append([str(clients), unit] + values(key, lambda v: number(v / 2**20) if key == "memory" else f"{v:.3f}" if v < 1 else number(v)))
        headings = ["Clients", label] + [called[n] for n in names]
        return [table(headings, main), folded(folded_as, table(["Clients", "Measure", *headings[2:]], detail))]
    text = []
    for collection in data["collections"]:
        plan, rows = collection["plan"], collection["rows"]
        names = [n for n in engines if any(row["engine"] == n for row in rows)]
        text.append(f"## {plan['count']:,} papers")
        measured = [e for e in ("sic", "elasticsearch", "meilisearch") if e in names]
        text.append(f"{versions(collection, *measured)}, {collection['start']} to {collection['end']} UTC. Five rounds in turns.")
        if "meilisearch" not in names:
            one = next(c for c in data["collections"] if c["plan"]["count"] == 1_000_000)
            disk = statistics.median(r["disk"] for r in one["rows"] if r["engine"] == "meilisearch")
            text.append(f"Meilisearch not run: it needs more disk than we had. Its million-paper store used {disk / 1e9:.2f} GB.")
        first = rows[0]
        text.append(f"Each engine had {first['server_threads']} logical CPUs and {first['budget'] / 2**30:g} GiB including files. "
                    f"Clients used {first['client_threads']} other logical CPUs.")
        if collection["loads"]:
            loads = [next(({**x, "asked_disk": statistics.median(r["disk"] for r in rows if r["engine"] == n)} for x in collection["loads"] if x["engine"] == n), None) for n in names]
            shown = [(called[n], x) for n, x in zip(names, loads) if x]
            text += ["### Loading", table(["Whole records", *(n for n, _ in shown)], [[what, *(form(x[k]) for _, x in shown)] for what, k, form in (
                ("all can be searched", "searchable", lambda v: f"{v:,.0f} s"), ("merging is done", "settled", lambda v: f"{v:,.0f} s"),
                ("processor time", "cpu", lambda v: f"{v:,.0f} s"), ("most memory besides files", "memory", lambda v: f"{v / 1e9:.1f} GB"),
                ("most on disk", "most_disk", lambda v: f"{v / 1e9:.1f} GB"), ("on disk", "disk", lambda v: f"{v / 1e9:.1f} GB"),
                ("on disk when asked, merged", "asked_disk", lambda v: f"{v / 1e9:.1f} GB"), ("the server waited for us, at most", "starved", lambda v: f"{v:,.0f} s"))])]
        kept_part = {n: statistics.median(r["cached"] for r in rows if r["engine"] == n and not r["cold"]) for n in names}
        if min(kept_part.values()) < .99:
            text.append("Not every store fits. When warm this much of it was in memory: " + ", ".join(f"{called[n]} {100 * share:.0f}%" for n, share in kept_part.items()) + ".")
        for kind, title in (("paper", "The whole record"), ("references", "20 papers by ID"), ("similar", "Similar papers"), ("page", "The whole page")):
            meaning = kind in ("similar", "page")
            if meaning and not plan["vectors"]:
                continue
            text.append("### " + title)
            for cold in (False, True):
                state = "Cold" if cold else "Warm"
                for tuned in ([False, True] if meaning else [False]):
                    label = state + (", tuned to 95% found" if tuned else ", defaults" if meaning else "")
                    groups = []
                    for clients in (1, 16, 64, 256):
                        group = [r for r in rows if r["kind"] == kind and r["clients"] == clients and r["cold"] == cold]
                        samples = []
                        for name in names:
                            runs = [r for r in group if r["engine"] == name and r["tuned"] == tuned]
                            if tuned and not runs:
                                runs = [r for r in group if r["engine"] == name and not r["tuned"]]
                            if sorted(x["round"] for x in runs) != [1, 2, 3, 4, 5]:
                                raise ValueError(f"incomplete {kind} {clients} {label} {name}")
                            samples.append(runs)
                        groups.append((clients, samples))
                    text.extend(tables(label, names, groups, meaning))
        if plan["count"] == 1_000_000 and (again := data.get("again")):
            text.extend(again_text(again, data, tables))
    return "\n\n".join(text)


def again_text(again, data, tables):
    """Whole records asked again of a later sic and Meilisearch, with the pages and limits of the first race's first rounds; checked here so that the text stays true."""
    first = next(c["rows"] for c in data["collections"] if c["plan"]["count"] == 1_000_000)
    draws = {(r["clients"], r["round"]): r["draw"] for r in first if (r["kind"], r["cold"]) == ("paper", False)}
    limits = {(r["budget"], r["server_threads"], r["client_threads"]) for r in first}
    names, rounds = ["sic", "meilisearch"], sorted({r["round"] for r in again["rows"]})
    for r in again["rows"] + again["drawn"]:
        if r["busiest"] >= .8 or r["faults"] > .001 * r["completed"]:
            raise ValueError(f"check the clients and faults of {r['engine']} {r['clients']} {r['round']}")
    for r in again["rows"]:
        if (r["kind"], r["cold"], r["tuned"], r["count"], r["distinct"]) != ("paper", False, False, 1_000_000, 2000) or draws[r["clients"], r["round"]] != r["draw"] \
                or {(r["budget"], r["server_threads"], r["client_threads"])} != limits or r["cached"] < .99:
            raise ValueError(f"not the first race's pages or limits: {r['engine']} {r['clients']} {r['round']}")
    def groups(rows):
        out = []
        for clients in (1, 16, 64, 256):
            samples = [[r for r in rows if (r["engine"], r["clients"]) == (n, clients)] for n in names]
            if any(sorted(r["round"] for r in runs) != rounds for runs in samples):
                raise ValueError(f"incomplete rounds with {clients} clients")
            out.append((clients, samples))
        return out
    drawn = again["drawn"][0]
    return [f"## A paper by its ID again",
            f"{versions(again, *names)}, {again['start']} to {again['end']} UTC. {["One round", "Two rounds", "Three rounds", "Four rounds", "Five rounds"][len(rounds) - 1]} in turns, whole records only. The same million papers, "
            f"the same 2,000 pages as in rounds 1 to {rounds[-1]} above, the same client program, and the same CPUs and memory. {re.sub('^.*-(?=nightly)', '', again['versions']['sic'])} loaded its own store; "
            "Meilisearch's is the one above. Elasticsearch wasn't asked.",
            *tables("Warm", names, groups(again["rows"])),
            f"Then {drawn['drawn']:,} papers drawn at random from all of them, {drawn['different']:,} different ones, with the first reply to each of the first 2,000 compared as above.",
            *tables("Warm, a million drawn", names, groups(again["drawn"]), folded_as="Time and memory")]


def write():
    blocks = {"../README.md": {"short": short, "large": large, "meaning": meaning, "few_boolean": few_boolean},
              "meilisearch.md": {"meilisearch": meilisearch, "facet_search": facet_search, "fetch": fetch},
              "elasticsearch.md": {"elasticsearch": elasticsearch},
              "boolean.md": {"boolean": boolean},
              "engines.md": {"engines": engines},
              "languages.md": {"languages": languages},
              "load.md": {"load": load, "large_load": large_load},
              "pages.md": {"pages": pages},
              "vectors.md": {"vectors": vectors},
              "retrieval.md": {"retrieval": retrieval, "every": every}}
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
for x in ("sic", "meilisearch", "data"):
    m.add_argument(x)
m.add_argument("--rounds", type=int, default=5)
m.add_argument("--runs")
sub.add_parser("write")
a = p.parse_args()
measure(a) if a.do == "measure" else write()
