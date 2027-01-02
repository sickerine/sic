#!/usr/bin/env python3
"""Compares sic with Meilisearch on texts in other languages than English: what loading and searching them costs, and what's found.

    languages.py fetch DATA [--articles N]
    languages.py run SIC MEILISEARCH DATA OUT [--rounds N] [--minutes N]
    languages.py keep OUT SIC MEILISEARCH

`fetch` takes the beginnings of articles from all over each Wikipedia, as Wikimedia's `wikipedia` set of November 2023 has them.
It reads only parts of its files, about 11 MB for a thousand articles in all six languages, and needs `pyarrow`.
`run` loads each language into both servers in turns, with one processor each, and asks the same searches. They're made by one
rule for all languages. It counts instructions and cycles, which takes a Linux that lets the processor's counters be read.
`keep` writes languages.json beside this file from that, with the names of the two versions. readme.py makes the tables from it.
"""
import argparse, collections, concurrent.futures, datetime, io, itertools, json, os, random, re, statistics, struct, sys, tempfile, time, urllib.request
from bench import create, disk, start, stop

SOURCE = "https://huggingface.co/datasets/wikimedia/wikipedia/resolve/main/20231101.{0}/train-{1:05}-of-{2:05}.parquet"
# How many files each language has there.
FILES = {"en": 41, "de": 20, "zh": 6, "ja": 15, "ko": 3, "th": 3}
# An article's paragraphs are taken until there are so many bytes.
ENOUGH = 1000
SEARCHES = 60
TYPED, LONGEST = 25, 10
# How many characters are about three words where no spaces say so, and about one.
STRETCH, WORD = {"zh": 5, "ja": 7, "th": 13}, {"zh": 2, "ja": 2, "th": 4}
# Which texts are loaded with which languages said to be in them. Meilisearch guesses them otherwise.
SETS = {"en": None, "ko": None, "ja": None, "zh": None, "th": None, "de": None, "ja, said": "jpn", "de, said": "deu"}


class Remote(io.RawIOBase):
    """A file on the web of which only what's looked at is fetched."""

    def __init__(self, address):
        self.address, self.at, self.taken = address, 0, 0
        with urllib.request.urlopen(urllib.request.Request(address, method="HEAD"), timeout=60) as answer:
            self.size = int(answer.headers["Content-Length"])

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, to, whence=0):
        self.at = to + (0, self.at, self.size)[whence]
        return self.at

    def read(self, n=-1):
        end = self.size if n is None or n < 0 else min(self.size, self.at + n)
        if end <= self.at:
            return b""
        for attempt in itertools.count():
            try:
                with urllib.request.urlopen(urllib.request.Request(self.address, headers={"Range": f"bytes={self.at}-{end - 1}"}), timeout=60) as answer:
                    data = answer.read()
                break
            except OSError:
                if attempt == 4:
                    raise
                time.sleep(2 ** attempt)
        self.at += len(data)
        self.taken += len(data)
        return data


def fetch(language, data, articles, first=None):
    """When first is given, stop there without changing the choice of files and row groups."""
    import pyarrow.parquet
    count, found, taken = FILES[language], [], 0
    # A group of rows is a thousand articles, so few articles come from few files.
    parts = min(count, -(-articles // 1000))
    take = articles if first is None else first
    for i in range(parts):
        if len(found) >= take:
            break
        remote = Remote(SOURCE.format(language, i * count // parts, count))
        file = pyarrow.parquet.ParquetFile(remote)
        groups, wanted = file.num_row_groups, min(take, articles * (i + 1) // parts)
        # Groups from all over the file, until this file has given its part.
        for g in sorted(range(groups), key=lambda g: g * 0.618034 % 1):
            if len(found) >= wanted:
                break
            for row in file.read_row_group(g, columns=["title", "text"]).to_pylist():
                if len(found) >= wanted:
                    break
                text, size = [], 0
                for paragraph in filter(None, map(str.strip, row["text"].split("\n"))):
                    text.append(paragraph)
                    size += len(paragraph.encode())
                    if size >= ENOUGH:
                        break
                # One without any paragraphs may be very long.
                text = "\n".join(text).encode()[:4 * ENOUGH].decode(errors="ignore")
                if text:
                    found.append({"id": len(found), "title": row["title"], "text": text})
        taken += remote.taken
    if len(found) != take:
        raise ValueError(f"{language}: wanted {take} articles, found {len(found)}")
    with open(f"{data}/{language}.ndjson", "w") as out:
        for one in found:
            out.write(json.dumps(one, ensure_ascii=False) + "\n")
    return f"{language}: {len(found)} articles, {taken / 1e6:.0f} MB fetched"


def questions(language, documents):
    """The kinds of searches, all made by the same rule from the language's own titles and texts."""
    chance = random.Random(1)
    some = [documents[i] for i in sorted(chance.sample(range(len(documents)), min(4000, len(documents))))]
    titles = [t for d in some if len(t := re.sub(r"\s*[(（].*", "", d["title"])) > 1]
    spaced = language not in STRETCH
    letters = [c for t in titles for c in t if c.isalpha() and (spaced or not c.isascii())]

    def stretch(n):
        """So many words of a text, or as many characters as they'd have."""
        while True:
            line = chance.choice(chance.choice(some)["text"].split("\n"))
            if spaced:
                words = re.findall(r"\w+", line)
                if len(words) >= n:
                    at = chance.randrange(len(words) - n + 1)
                    return " ".join(words[at:at + n])
            else:
                size = STRETCH[language] if n > 1 else WORD[language]
                runs = [r for r in re.findall(r"[^\W\d_a-zA-Z]+" if language != "th" else r"[\u0e00-\u0e7f]+", line) if len(r) >= size]
                if runs:
                    run = chance.choice(runs)
                    at = chance.randrange(len(run) - size + 1)
                    return run[at:at + size]

    def misspelled():
        while len(title := chance.choice(titles)) < 5:
            pass
        at = chance.randrange(1, len(title))
        return title[:at] + chance.choice(letters) + title[at + 1:]

    often = [w for w, _ in collections.Counter(stretch(1) for _ in range(6000)).most_common(SEARCHES)]
    show = {"attributesToRetrieve": ["id", "title"]}
    asked = {
        "title": [chance.choice(titles) for _ in range(SEARCHES)],
        "typing": [t[:n] for t in chance.sample([t for t in titles if len(t) >= 4], TYPED) for n in range(1, min(len(t), LONGEST) + 1)],
        "words": [stretch(3) for _ in range(SEARCHES)],
        "often": often,
        "misspelled": [misspelled() for _ in range(SEARCHES)],
        "phrase": [f'"{stretch(3)}"' for _ in range(SEARCHES)],
    }
    asked = {kind: [{"q": q, **show} for q in qs] for kind, qs in asked.items()}
    asked["marks"] = [{**q, "attributesToHighlight": ["*"], "attributesToCrop": ["text"]} for q in asked["title"]]
    return [chance.choice(titles) for _ in range(20)], asked


def measured(server, name, file, warm, asked):
    """What one server needed for each part, and what it answered."""
    from count import EVENTS, opened
    counters = [(opened(e, True), opened(e, False)) for e in EVENTS]

    def count():
        return [struct.unpack("Q", os.read(whole, 8))[0] - struct.unpack("Q", os.read(own, 8))[0] for whole, own in counters]

    def settled(quiet=0):
        last = count()
        while quiet < 20:
            time.sleep(0.1)
            now = count()
            quiet = quiet + 1 if now[0] - last[0] < 2_000_000 else 0
            last = now
        return last

    ours, result = os.sched_getaffinity(0), {"kinds": {}, "answers": {}}
    with tempfile.TemporaryDirectory() as folder:
        # The server has one processor to itself, so both do everything one after the other.
        os.sched_setaffinity(0, {max(ours)})
        process, client, _ = start(server, folder)
        os.sched_setaffinity(0, ours - {max(ours)} or ours)
        said = {"localizedAttributes": [{"attributePatterns": ["*"], "locales": [SETS[name]]}]} if SETS[name] else {}
        create(client, {"searchableAttributes": ["title", "text"], **said})
        before = settled()
        with open(file, "rb") as body:
            client.wait(client.ask("POST", "/indexes/docs/documents", body, "application/x-ndjson")["taskUid"])
        result["load"] = [b - a for a, b in zip(before, settled())]
        result["disk"] = disk(folder)
        for q in warm:
            client.send("POST", "/indexes/docs/search", json.dumps({"q": q}))
        for kind, bodies in asked.items():
            settled(17)
            each = []
            before = count()
            for body in bodies:
                client.send("POST", "/indexes/docs/search", json.dumps(body))
                now = count()
                each.append([b - a for a, b in zip(before, now)])
                before = now
            result["kinds"][kind] = each
        # Asked again with scores, which cost something, only to compare them.
        for kind, bodies in asked.items():
            result["answers"][kind] = replies = []
            for body in bodies:
                a = client.ask("POST", "/indexes/docs/search", json.dumps({**body, "showRankingScore": True}))
                replies.append([[[h["id"], round(h["_rankingScore"], 6), h.get("_formatted")] for h in a["hits"]], a["estimatedTotalHits"]])
        result["memory"] = stop(process)[1]
    os.sched_setaffinity(0, ours)
    for counter in itertools.chain(*counters):
        os.close(counter)
    return result


def compared(name, servers, data, processors, rounds, until):
    os.sched_setaffinity(0, processors)
    language = name[:2]
    file = f"{data}/{language}.ndjson"
    with open(file) as lines:
        documents = [json.loads(line) for line in lines]
    text = "".join(d["title"] + d["text"] for d in documents)
    warm, asked = questions(language, documents)
    result = {"documents": len(documents), "bytes": len(text.encode()), "characters": len(text), "asked": asked, "sic": [], "meilisearch": []}
    del documents, text
    for i in range(rounds):
        began = time.time()
        for side in ("sic", "meilisearch") if i % 2 == 0 else ("meilisearch", "sic"):
            result[side].append(measured(servers[side], name, file, warm, asked))
        took = time.time() - began
        print(f"{name}: round {i + 1} took {took:.0f} s", flush=True)
        if time.time() + took > until:
            break
    return result


def least(result, side, part, at=0):
    return min(r[part][at] for r in result[side])


def cost(result, side, kind, at=0):
    """Of each search the cheaper round, as work in the background only adds."""
    return [min(r["kinds"][kind][i][at] for r in result[side]) for i in range(len(result["asked"][kind]))]


def other(ours, theirs):
    """Whether two answers have other documents or another order, other scores, other totals, and with the same documents other marks."""
    (a, m), (b, n) = ours, theirs
    same = [h[0] for h in a] == [h[0] for h in b]
    return [not same, [h[1] for h in a] != [h[1] for h in b], m != n, same and [h[2] for h in a] != [h[2] for h in b]]


def answers(r, kind):
    """Each search of a kind with what sic and Meilisearch answered in the first round."""
    return zip(r["asked"][kind], r["sic"][0]["answers"][kind], r["meilisearch"][0]["answers"][kind])


def slow(sorted_costs):
    return sorted_costs[len(sorted_costs) * 95 // 100]


def summary(found):
    """What the page shows of each language: in millions of instructions, what loading a megabyte of text takes, and of each kind of
    search the middle, the mean and what 95 of 100 stay under; and the common word that sic needs most for."""
    out = {}
    for name, r in found.items():
        both = {}
        for side in ("sic", "meilisearch"):
            costs = {kind: sorted(cost(r, side, kind)) for kind in r["asked"]}
            both[side] = {"load": round(least(r, side, "load") / r["bytes"]), "disk": round(min(x["disk"] for x in r[side]) / r["bytes"], 2),
                          "memory": round(min(x["memory"] for x in r[side]) / 1e6),
                          **{kind: [round(x / 1e6, 2) for x in (statistics.median(c), statistics.mean(c), slow(c))] for kind, c in costs.items()}}
        ours, theirs, word = max(zip(cost(r, "sic", "often"), cost(r, "meilisearch", "often"), (body["q"] for body in r["asked"]["often"])))
        out[name] = {"articles": r["documents"], "megabytes": round(r["bytes"] / 1e6, 1), **both, "dearest": [word, round(ours / 1e6), round(theirs / 1e6)],
                     "asked": sum(map(len, r["asked"].values())), "other": sum(any(other(a, b)) for kind in r["asked"] for _, a, b in answers(r, kind))}
    return out


def report(found):
    """Tables of all languages, each next to English."""
    english = found.get("en")
    print("\n| Language | Articles | MB | Million characters | sic: M instructions per MB | against English | Meilisearch: M per MB | against English | Meilisearch / sic | sic: disk / text | Meilisearch: disk / text | sic: MB of memory | Meilisearch |")
    print("|---|" + "---:|" * 12)
    for name, r in found.items():
        mb = r["bytes"] / 1e6
        load = {side: least(r, side, "load") / 1e6 / mb for side in ("sic", "meilisearch")}
        base = {side: least(english, side, "load") / 1e6 / (english["bytes"] / 1e6) if english else float("nan") for side in load}
        print(f"| {name} | {r['documents']:,} | {mb:.1f} | {r['characters'] / 1e6:.1f} | " + " | ".join(f"{load[s]:,.0f} | {load[s] / base[s]:.1f}×" for s in load)
              + f" | {load['meilisearch'] / load['sic']:.1f}× | " + " | ".join(f"{min(x['disk'] for x in r[s]) / r['bytes']:.2f}" for s in load)
              + " | " + " | ".join(f"{min(x['memory'] for x in r[s]) / 1e6:,.0f}" for s in load) + " |")
    for title, event in (("Millions of instructions a search", 0), ("Millions of cycles a search", 1)):
        for side in ("sic", "meilisearch"):
            print(f"\n{title}, {side}: middle / mean / slowest of twenty (mean against English)\n\n| Language | " + " | ".join(next(iter(found.values()))["asked"]) + " |\n|---|" + "---:|" * len(next(iter(found.values()))["asked"]))
            for name, r in found.items():
                row = []
                for kind in r["asked"]:
                    c = sorted(cost(r, side, kind, event))
                    e = statistics.mean(cost(english, side, kind, event)) if english else float("nan")
                    row.append(f"{statistics.median(c) / 1e6:.2f} / {statistics.mean(c) / 1e6:.2f} / {slow(c) / 1e6:.2f} ({statistics.mean(c) / e:.1f}×)")
                print(f"| {name} | " + " | ".join(row) + " |")
    print("\nTyping letter by letter, M instructions after so many letters, sic / Meilisearch (mean)\n\n| Language | " + " | ".join(map(str, range(1, LONGEST + 1))) + " |\n|---|" + "---:|" * LONGEST)
    for name, r in found.items():
        sizes = [len(body["q"]) for body in r["asked"]["typing"]]
        both = [cost(r, side, "typing") for side in ("sic", "meilisearch")]
        print(f"| {name} | " + " | ".join(" / ".join(f"{statistics.mean([c for c, n in zip(side, sizes) if n == size] or [float('nan')]) / 1e6:.2f}" for side in both) for size in range(1, LONGEST + 1)) + " |")
    print("\nSearches with another answer: all / other documents or order / other scores / other totals / other marks\n\n| Language | " + " | ".join(next(iter(found.values()))["asked"]) + " |\n|---|" + "---:|" * len(next(iter(found.values()))["asked"]))
    shown = []
    for name, r in found.items():
        row = []
        for kind, bodies in r["asked"].items():
            n = [0] * 5
            for body, (ours, our), (theirs, their) in answers(r, kind):
                differs = other((ours, our), (theirs, their))
                n = [n[0] + any(differs)] + [a + b for a, b in zip(n[1:], differs)]
                if any(differs) and sum(s.startswith(f"{name} {kind}:") for s in shown) < 3:
                    shown.append(f"{name} {kind}: {body['q']!r} total {our} / {their}, first {[h[:2] for h in ours[:4]]} / {[h[:2] for h in theirs[:4]]}")
            row.append(f"{n[0]} of {len(bodies)}" + (f" ({n[1]}/{n[2]}/{n[3]}/{n[4]})" if n[0] else ""))
        print(f"| {name} | " + " | ".join(row) + " |")
    print("\nSome of them, sic / Meilisearch:\n" + "\n".join(shown or ["none"]))
    print("\nThe dearest searches of sic, M instructions, sic / Meilisearch:")
    for name, r in found.items():
        rows = [(a, b, kind, body["q"]) for kind, bodies in r["asked"].items() for a, b, body in zip(cost(r, "sic", kind), cost(r, "meilisearch", kind), bodies)]
        print(f"  {name}: " + "; ".join(f"{kind} {q!r} {a / 1e6:.0f} / {b / 1e6:.0f}" for a, b, kind, q in sorted(rows, reverse=True)[:5]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parts = p.add_subparsers(dest="part", required=True)
    f, r, k = parts.add_parser("fetch"), parts.add_parser("run"), parts.add_parser("keep")
    f.add_argument("data"), f.add_argument("--articles", type=int, default=80_000)
    r.add_argument("sic"), r.add_argument("meilisearch"), r.add_argument("data"), r.add_argument("out")
    r.add_argument("--rounds", type=int, default=2), r.add_argument("--minutes", type=float, default=35)
    k.add_argument("out"), k.add_argument("sic"), k.add_argument("meilisearch")
    a = p.parse_args()
    if a.part == "fetch":
        os.makedirs(a.data, exist_ok=True)
        with concurrent.futures.ProcessPoolExecutor(len(FILES)) as all:
            for line in all.map(fetch, FILES, [a.data] * len(FILES), [a.articles] * len(FILES)):
                print(line, flush=True)
        return
    if a.part == "keep":
        with open(a.out) as of, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "languages.json"), "w") as out:
            found = json.load(of)
            json.dump({"versions": {"sic": a.sic, "meilisearch": a.meilisearch}, "date": datetime.date.today().isoformat(), "rounds": len(found["en"]["sic"]),
                       "languages": summary(found)}, out, indent=1, ensure_ascii=False)
        return
    servers, processors = {"sic": os.path.abspath(a.sic), "meilisearch": os.path.abspath(a.meilisearch)}, sorted(os.sched_getaffinity(0))
    # A language for each processor. The one who asks waits while its server works.
    until, free = time.time() + a.minutes * 60, [{c} for c in processors[:4]]
    with concurrent.futures.ThreadPoolExecutor(len(free)) as waiting, concurrent.futures.ProcessPoolExecutor(len(free), max_tasks_per_child=1) as all:

        def one(name):
            mine = free.pop()
            try:
                return all.submit(compared, name, servers, a.data, mine, a.rounds, until).result()
            finally:
                free.append(mine)

        found = dict(zip(SETS, waiting.map(one, SETS)))
    with open(a.out, "w") as out:
        json.dump(found, out, ensure_ascii=False)
    report(found)


if __name__ == "__main__":
    main()
