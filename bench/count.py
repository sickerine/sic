#!/usr/bin/env python3
"""Counts what two builds of sic have the processor do: for loads, and for each kind of search.

    count.py BEFORE AFTER DATA

DATA is a folder with two of bench.py's sets: papers of `openalex` and the made-up `changes`. The common searches also use
samples of five languages from languages.py. To fetch those before counting, run
    python3 -c 'import count; count.articles("DATA")'
from bench/ with pyarrow installed. Both builds load and answer in turns, with one processor and one client.
The lower of two rounds counts, as work in the background only adds.
With four processors both sets go at once. Instructions hardly depend on the machine or on what else it does: 1% is a real difference. Cycles contain
waiting for memory and wrong guesses at branches, and are good to a few percent. Neither says anything about the disk,
several threads or stores much larger than the caches. The last line names what got worse. It needs a Linux that lets
the processor's counters be read: GitHub's ARM machines do, the others don't.
"""
import argparse, concurrent.futures, ctypes, glob, itertools, json, os, random, struct, sys, tempfile, time
from bench import SETS, create, disk, peak, questions, start, stop

SEARCHES = 50
# Of the kinds with settings of their own, whose searches take up to a hundred times as long as others.
LATE = 20
ROUNDS = 2
MARK = 2
# Every document pays for it, and rounds of the same build are at most 0.3% apart.
MARKS = {"load": 1}
# Once there was no task for so many seconds the server writes its log anew, which would count for the searches of that moment.
QUIET = 5
# Loaded one file after the other, each joined before the next. How many files go into one batch depends on time, and as this set has
# many small ones, loads of the same build were up to a third apart.
IN_TURN = {"changes"}
YEARS = {"openalex": "publication_year", "changes": "year"}
# How many documents go into the index `whole`. Papers have about 50 fields.
WHOLE = {"openalex": 4000, "changes": 10_000}
EVENTS = (1, 0)  # instructions, cycles


# Each language has its own index. In the first 58,000 Japanese articles, した first needs
# more than 16 records for the prefix. A shorter sample missed a change in how those were chosen.
COMMON = {
    "ja": (58_000, ["した", "年に", "れる"]),
    "zh": (1000, ["參考"]),
    "ko": (1000, ["살아있는"]),
    "de": (1000, ["wurde"]),
    "th": (1000, ["ได้แ"]),
}


def articles(data):
    """Get just the beginning of each sample while the programs are built."""
    import languages
    with concurrent.futures.ProcessPoolExecutor(len(COMMON)) as workers:
        sizes = [n for n, _ in COMMON.values()]
        for line in workers.map(languages.fetch, COMMON, itertools.repeat(data), itertools.repeat(80_000), sizes):
            print(line, flush=True)


def opened(event, children):
    """A counter of what this thread does outside of the kernel, and with `children` also of all it starts from now on."""
    attributes = struct.pack("IIQQQQQ", 0, 112, event, 0, 0, 0, children << 1 | 1 << 5 | 1 << 6) + bytes(64)
    call = {"x86_64": 298, "aarch64": 241}[os.uname().machine]
    libc = ctypes.CDLL(None, use_errno=True)
    counter = libc.syscall(call, ctypes.create_string_buffer(attributes), 0, -1, -1, 0)
    if counter < 0:
        raise SystemExit(f"no counters here: {os.strerror(ctypes.get_errno())}")
    return counter


def more(plan, year, asked, chance):
    """Kinds that bench.py doesn't have."""
    typed, words = ([q["q"] for q in asked[kind]] for kind in ("typing", "words"))
    since = [f"{year} >= {chance.randint(1990, 2024)}" for _ in typed]
    last = [f"{plan['sort'].split(':')[0]} <= {chance.randint(0, 50)}" for _ in typed]
    text = plan["settings"]["searchableAttributes"][0]
    often = [q["q"].split()[-1] for q in asked["common"]]
    return {
        "filter_sort": [{"q": "", "filter": f, "sort": [plan["sort"]]} for f in since],
        "filter_sort_last": [{"q": "", "filter": f, "sort": [plan["sort"]]} for f in last],
        "count": [{"q": "", "filter": f, "limit": 0} for f in since],
        "distinct": [{"q": q, "distinct": year} for q in typed],
        "marks": [{"q": q, "attributesToHighlight": ["*"], "attributesToCrop": [text]} for q in typed],
        "page": [{"q": q, "offset": 200} for q in typed],
        **{f"threshold_{n}": [{"q": " ".join(q.split()[:n]), "attributesToSearchOn": [text], "rankingScoreThreshold": (.3, .6, .8)[i % 3]} for i, q in enumerate(words)] for n in (1, 3)},
        "some_fields": [{"q": q, "attributesToSearchOn": [text]} for q in words],
        # Two words that very many documents have, so that many come out equal.
        "some_fields_ties": [{"q": f"{a} {b}", "attributesToSearchOn": [text]} for a, b in zip(often, often[1:] + often[:1])],
        "boolean": [{"boolean": f"({' OR '.join(q.split()[:-1])}) NOT {q.split()[-1]}"} for q in words],
        "ask": [{"q": q} for q in words],
        "ask_filter": [{"q": q, "filter": f} for q, f in zip(words, since)],
    }


def others(name, files, asked, chance):
    """Kinds that need settings of their own: which index, what's set before them, and their searches. The index `whole` has the
    first documents again, with all their fields searched and a place on earth for each."""
    with open(files[0]) as lines:
        some = [json.loads(line) for line in itertools.islice(lines, WHOLE[name])]
    for one in some:
        one["_geo"] = {"lat": round(chance.uniform(-80, 80), 5), "lng": round(chance.uniform(-180, 180), 5)}
    # An address is many words, and some of them are in nearly every field of a paper.
    pasted = [{"q": place["landing_page_url"]} for one in some if (place := one.get("primary_location")) and place["landing_page_url"]]
    # Only one word: with more the slow way of these doesn't show.
    near = [{"q": q["q"].split()[-1], "sort": ["_geoPoint(48.85, 2.35):asc"], "rankingScoreThreshold": (.3, .6, .8)[i % 3]} for i, q in enumerate(asked["common"][:LATE])]
    return some, {
        "by_field": ("docs", {"proximityPrecision": "byAttribute"}, asked["words"][:LATE]),
        "typo_late": ("docs", {"proximityPrecision": None, "rankingRules": ["words", "attribute", "sort", "typo", "exactness", "proximity"]}, asked["typing"][:LATE]),
        **({"whole_pasted": ("whole", {}, pasted[:LATE])} if name == "openalex" else {}),
        "near_threshold": ("whole", {"rankingRules": ["sort", "words", "typo", "proximity", "attributeRank", "wordPosition", "exactness"]}, near),
    }


def run(server, plan, files, asked, whole, late, in_turn, texts):
    """Instructions and cycles of each part, and the bytes on disk and in memory."""
    counters = [(opened(e, True), opened(e, False)) for e in EVENTS]
    found = {}

    def count():
        return [struct.unpack("Q", os.read(whole, 8))[0] - struct.unpack("Q", os.read(own, 8))[0] for whole, own in counters]

    def note(kind, before, after, times=1):
        found[kind] = [(b - a) / times for a, b in zip(before, after)]

    def logged():
        """The count once the log tells of all searches. Another thread writes that a little later and for many at once,
        so that without waiting some kinds would pay for others."""
        time.sleep(0.15)
        return count()

    def settled(tenths=5):
        """The count once joining is done, which goes on after the last task."""
        last, quiet = count(), 0
        while quiet < tenths:
            time.sleep(0.1)
            now = count()
            quiet = quiet + 1 if now[0] - last[0] < 1_000_000 else 0
            last = now
        return last

    ours = os.sched_getaffinity(0)
    with tempfile.TemporaryDirectory() as folder:
        os.sched_setaffinity(0, {max(ours)})
        process, client, _ = start(server, folder)
        os.sched_setaffinity(0, ours - {max(ours)} or ours)
        create(client, plan["settings"])
        before = settled()
        for file in files:
            with open(file, "rb") as body:
                task = client.ask("POST", "/indexes/docs/documents" + ("/delete-batch" if file.endswith(".delete.json") else ""), body,
                                  "application/json" if file.endswith(".json") else "application/x-ndjson")
            if in_turn:
                client.wait(task["taskUid"])
                settled()
        client.wait(task["taskUid"])
        time.sleep(QUIET)
        note("load", before, settled())
        client.send("POST", "/indexes/docs/search", '{"q": "a"}')
        before = logged()
        for kind, bodies in asked.items():
            route = "/indexes/docs/ask" if kind.startswith("ask") else "/indexes/docs/search"
            for body in bodies:
                client.send("POST", route, json.dumps(body))
            after = logged()
            note(kind, before, after, len(bodies))
            before = after
        found["bytes on disk"] = [disk(folder)]
        # One after the other, since what goes into one batch or is joined with the last one depends on time.
        before = count()
        with open(files[0], "rb") as lines:
            for _ in range(10):
                part = b"".join(itertools.islice(lines, 50))
                client.wait(client.ask("POST", "/indexes/docs/documents", part, "application/x-ndjson")["taskUid"])
                after = settled(2)
        note("small loads", before, after, 10)
        # Last, as the settings change what the other kinds cost. Neither these changes nor the load of `whole` count.
        create(client, {"filterableAttributes": ["_geo"], "sortableAttributes": ["_geo"]}, "whole")
        client.wait(client.ask("POST", "/indexes/whole/documents", json.dumps(whole))["taskUid"])
        for kind, (index, settings, bodies) in late.items():
            client.wait(client.ask("PATCH", f"/indexes/{index}/settings", json.dumps(settings))["taskUid"])
            client.send("POST", f"/indexes/{index}/search", '{"q": "a"}')
            before = settled(3)
            for body in bodies:
                client.send("POST", f"/indexes/{index}/search", json.dumps(body))
            note(kind, before, logged(), len(bodies))
        # Keep memory comparable with the papers alone. The articles use the same server after that.
        found["bytes in memory"] = [peak(process)]
        if texts:
            t0 = time.monotonic()
            searches = []
            for language, (_, words) in COMMON.items():
                create(client, {"searchableAttributes": ["title", "text"]}, language)
                with open(os.path.join(texts, language + ".ndjson"), "rb") as body:
                    client.wait(client.ask("POST", f"/indexes/{language}/documents", body, "application/x-ndjson")["taskUid"])
                for q in words:
                    searches.append(("POST", f"/indexes/{language}/search", json.dumps({"q": q, "attributesToRetrieve": ["id", "title"]})))
            for request in searches:
                if not client.ask(*request)["hits"]:
                    raise RuntimeError(f"no hits for {request[2]}")
            before = settled()
            for _ in range(5):
                for request in searches:
                    client.send(*request)
            note("other_languages", before, logged(), 5 * len(searches))
            print("articles took", time.monotonic()-t0, flush=True)
        stop(process)
    os.sched_setaffinity(0, ours)
    for counter in itertools.chain(*counters):
        os.close(counter)
    return found


def prepared(name, data):
    """How a set is loaded, its files, and the searches of each kind."""
    plan = SETS[name]
    # So that it can be filtered by what it's sorted by.
    settings = plan["settings"]
    plan = {**plan, "settings": {**settings, "filterableAttributes": list(dict.fromkeys(settings["filterableAttributes"] + settings["sortableAttributes"]))}}
    files = sorted(glob.glob(os.path.join(data, plan["files"])), key=lambda f: int(os.path.basename(f).split(".")[0]))
    asked = questions(plan, files, SEARCHES)
    asked.update(more(plan, YEARS[name], asked, random.Random(1)))
    return plan, files, asked


def compared(servers, name, data, processors):
    """Both builds with one set: a row's text for each part, what got worse, and how far apart rounds of the same build were."""
    os.sched_setaffinity(0, processors)
    started = time.monotonic()
    plan, files, asked = prepared(name, data)
    whole, late = others(name, files, asked, random.Random(2))
    if missing := [kind for kind, bodies in [*asked.items(), *((k, bodies) for k, (*_, bodies) in late.items())] if not bodies]:
        sys.exit(f"{name}: no searches for {', '.join(missing)}")
    sides = ([], [])
    for i in range(ROUNDS):
        for side in (0, 1) if i % 2 == 0 else (1, 0):
            sides[side].append(run(servers[side], plan, files, asked, whole, late, name in IN_TURN, data if name == "openalex" else None))
    rows, worse, spread = {}, [], (0, "")
    for kind, values in sides[0][0].items():
        was, now = ([min(r[kind][i] for r in side) for i in range(len(values))] for side in sides)
        change, *cycles = ((b / a - 1) * 100 for a, b in zip(was, now))
        # Memory depends on when joins happen to run.
        mark = abs(change) > MARKS.get(kind, MARK) and kind != "bytes in memory"
        rows[kind] = f"{was[0] / 1000:11,.0f}{now[0] / 1000:11,.0f}{change:+7.1f}%{'!' if mark else ' '}" + (f"{cycles[0]:+6.1f}%" if cycles else " " * 7)
        if mark and change > 0:
            worse.append(f"{kind} {change:+.1f}%")
        if not kind.startswith("bytes"):
            spread = max(spread, *((max(r[kind][0] for r in side) / least * 100 - 100, kind) for side, least in zip(sides, (was[0], now[0]))))
    print("total seconds",name,time.monotonic()-started,flush=True)
    return rows, worse, spread


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("before"), p.add_argument("after"), p.add_argument("data")
    a = p.parse_args()
    os.environ["MEILI_EXPERIMENTAL_ASK"] = "true"
    # The tests' check of locks costs steps for every lock taken, which nobody who runs sic pays.
    os.environ.pop("BLOOD_RT_LOCKDEP", None)
    servers, processors = [os.path.abspath(a.before), os.path.abspath(a.after)], sorted(os.sched_getaffinity(0))
    places = [processors[:2], processors[2:4]] if len(processors) > 3 else [processors] * 2
    with concurrent.futures.ProcessPoolExecutor(len(set(map(tuple, places)))) as both:
        papers, made = both.map(compared, [servers] * 2, YEARS, [a.data] * 2, places)
    print(f"{'thousands of instructions':26}{'papers':>11}{'now':>11}{'change':>8} {'cycles':>7}  {'made up':>11}{'now':>11}{'change':>8} {'cycles':>7}")
    for kind, row in papers[0].items():
        print(f"{kind:26}{row}  {made[0].get(kind, '')}".rstrip())
    print(f"! is more than {MARK}%, for load more than {MARKS['load']}%. Rounds of the same build were at most {papers[2][0]:.1f}% ({papers[2][1]}) and {made[2][0]:.1f}% ({made[2][1]}) apart.")
    worse = [f"{what} ({name})" for name, side in (("papers", papers), ("made up", made)) for what in side[1]]
    print(f"More than {MARK}% worse: {', '.join(worse) or 'nothing'}")


if __name__ == "__main__":
    main()
