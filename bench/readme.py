#!/usr/bin/env python3
"""Measures sic and Meilisearch in turns and writes the comparison into the README.

    readme.py measure SIC MEILISEARCH DATA NAME [--rounds N]   writes meilisearch.json; NAME is sic's commit
    readme.py write                                            puts the tables from meilisearch.json into README.md
                                                               and works out every "times" in its tables again

DATA is the folder that bench.py takes. A round loads and searches each set in a new database.
"""
import argparse, datetime, json, os, re, statistics, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
KEPT, README = os.path.join(HERE, "meilisearch.json"), os.path.join(HERE, "..", "README.md")
SETS = {"openalex": (["--files", "1"], "papers"), "hackernews": ([], "Hacker News"), "movies": ([], "movies")}
KINDS = {"word": "one word", "words": "2 to 4 words", "words_all": "2 to 4 words, all needed", "typing": "while typing", "misspelled": "a misspelled word",
         "title": "a whole title", "phrase": "a phrase", "common": "with a very common word", "filter": "with a filter",
         "sort": "sorted", "facets": "with facet counts", "browse": "no words: filter, sort, facets"}
LOADS = {"load_seconds": ("everything can be searched, s", 1), "load_cpu_seconds": ("processor time, s", 1),
         "load_memory_bytes": ("most memory, MB", 1e6), "disk_bytes": ("on disk, MB", 1e6)}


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
    kept = {"sic": a.name, "date": datetime.date.today().isoformat(), "rounds": a.rounds, "sets": {}}
    for name, engines in runs.items():
        kept["sets"][name] = {"documents": engines["sic"][0]["documents"], "input_bytes": engines["sic"][0]["input_bytes"], **{
            engine: {**{k: middle([r[k] for r in rs]) for k in LOADS},
                     **{kind: [middle([r["searches"][kind][p] for r in rs]) for p in ("p50", "p95")] for kind in KINDS}}
            for engine, rs in engines.items()}}
    json.dump(kept, open(KEPT, "w"), indent=1)


def times(readme):
    """Works out how many times better sic is, wherever a table asks for it.

    A column headed × compares the two before it, the other's and then sic's. In a table after <!-- first row -->
    every number gets it in brackets, against the same column of the first row. Lower is better unless MORE matches.
    """
    MORE = r"a second|most papers"
    one = r"([\d.,]+)(?: (?:ms|s|MB|GB|million))?"

    def numbers(cell):
        plain = re.sub(r"\*\*|[¹²³]|\(.*?\)", "", cell).strip()
        return [float(x.replace(",", "")) for x in re.findall(one, plain)] if re.fullmatch(f"{one}(?: / {one})?", plain) else []

    def compared(other, mine, more):
        both = list(zip(numbers(other), numbers(mine)))
        return " / ".join(f"{x:,.0f}×" if x >= 9.95 else f"{x:.1f}×" if x >= 0.995 else f"{x:.2f}×" for x in ((b / a) if more else (a / b) for a, b in both))

    out, head, first, by_row = [], None, None, False
    for line in readme.split("\n"):
        if not line.startswith("|"):
            by_row = line == "<!-- first row -->" or by_row and not line
            head = first = None
        elif head is None:
            head = [c.strip() for c in line.strip("|").split("|")]
        elif not line.startswith("|---") and (by_row or "×" in head):
            cells = [c.strip() for c in line[1:-1].split("|")]
            for i in range(1, len(cells)):
                if by_row and first:
                    ratio = compared(cells[i], first[i], re.search(MORE, head[i]))
                    if ratio:
                        cells[i] = re.sub(r" \(.*?\)", "", cells[i]) + f" ({ratio})"
                elif not by_row and head[i] == "×":
                    more = re.search(MORE, " ".join([cells[0], *head[i - 2:i]]))
                    cells[i] = compared(cells[i - 2], cells[i - 1], more) or cells[i]
            first = first or cells
            line = "| " + " | ".join(cells) + " |"
        out.append(line)
    return "\n".join(out)


def write():
    kept = json.load(open(KEPT))
    sets = {name: kept["sets"][name] for name in SETS}

    def number(x):
        return f"{x:,.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 else f"{x:.2f}"

    def table(first, rows):
        heads = [engine if engine == "×" else f"{SETS[name][1]}: {engine}" for name in sets for engine in ("Meilisearch", "sic", "×")]
        return "\n".join(["| " + " | ".join([first, *heads]) + " |", "|---|" + "---:|" * len(heads), *("| " + " | ".join(r) + " |" for r in rows)])

    def cells(of):
        """What each engine has in each set, a list of numbers, with the lower of every two in bold, and a place for the comparison."""
        for s in sets.values():
            both = of(s["meilisearch"]), of(s["sic"])
            for mine, other in (both, both[::-1]):
                yield " / ".join(f"**{number(x)}**" if x < y else number(x) for x, y in zip(mine, other)).replace("** / **", " / ")
            yield ""

    searches = table("ms, middle / 95th of 100", [[text, *cells(lambda e: e[kind])] for kind, text in KINDS.items()])
    loads = table("load", [[text, *cells(lambda e: [e[k] / by])] for k, (text, by) in LOADS.items()])
    pairs = [(s["sic"][k][i], s["meilisearch"][k][i]) for s in sets.values() for k in KINDS for i in (0, 1)]
    won = [sum(x < y for x, y in pairs[i::2]) for i in (0, 1)]
    size = "; ".join(f"{SETS[n][1]} {s['documents']:,} records, {number(s['input_bytes'] / 1e6)} MB of JSON" for n, s in sets.items())
    text = f"""sic {kept['sic']} and Meilisearch 1.60.1, {kept['date']}: {size}. Four cores and 8 GB of memory, one client over HTTP, 200 questions of each kind, medians of {kept['rounds']} rounds in turns. sic has the faster middle in {won[0]} of {len(pairs) // 2} and the faster 95th in {won[1]}.

{searches}

{loads}"""
    readme = open(README).read()
    new, n = re.subn(r"(<!-- meilisearch -->\n).*?(<!-- end -->)", lambda m: m[1] + text + "\n" + m[2], readme, flags=re.S)
    if n != 1:
        raise SystemExit("README.md has no place for the tables")
    open(README, "w").write(times(new))


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = p.add_subparsers(dest="do", required=True)
m = sub.add_parser("measure")
for x in ("sic", "meilisearch", "data", "name"):
    m.add_argument(x)
m.add_argument("--rounds", type=int, default=5)
sub.add_parser("write")
a = p.parse_args()
measure(a) if a.do == "measure" else write()
