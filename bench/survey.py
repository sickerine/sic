#!/usr/bin/env python3
"""Asks a large store some thousand searches with two builds of sic: which cost most, and which got dearer only at this size.

    survey.py WORK BASE NEW STORE QUESTIONS [--small STORE] [--cores N] [--minutes N] [--first N] [--rounds N] [--quiet]

STORE is the folder of a finished load, with data/ and at-rest.json, on a disk of this computer, and both builds have to read it. Or it's a folder with
several loads, each with its store/, on any disk: of those in BASE's format, the one that BASE wrote is brought to WORK, else NEW's, else the one that was finished last. The result says which. The papers of
--small are fewer, of the same kind: the same searches go there too. QUESTIONS is a file as large.py --questions takes it, with settings only if they don't change the index, or has a search a line; kinds that begin with "ask" go to /ask.
WORK has to be on the disk of a STORE that's given itself, as its segments are linked.

Each core gets its share of the searches, and two servers that take turns. There are two (--rounds) rounds with new servers, and in the second the other build goes first.
A search that finds pages missing from memory does more work, so of each round only the build that was asked second counts: the first one has just
fetched the pages for both. So the store may be larger than the memory. Searches that seem dearer by over 5% get two more rounds, and the
lowest count without missing pages counts. All replies are compared whole. sic's own limit of 1.5 s for a search is lifted. What a server refuses is told apart from replies that differ, and isn't counted.

--quiet is for a build that prepares something when it opens the store. Each server gets a few searches, and counting starts once it has used next to no processor and read nothing
for two seconds, after three minutes at the latest. The result says how long that took and how many never got there. Each core then keeps its two servers for a whole round.

WORK/result.txt has at most 50 lines, WORK/dearest.tsv the 100 dearest searches, WORK/dearer.tsv all that got dearer by over 5%, and WORK/counts.json
everything. It begins no search after --minutes (60) and says what's missing. The same command goes on after a stop. It ends with 1 if a reply differs, with 2 if searches are missing.
"""
import argparse, collections, json, multiprocessing, os, shutil, signal, statistics, sys, time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench import start, stop
from bring import bring
from candidate import chosen, format_of, opens, same
from count import opened
from grow import processor, write
from large import NEW, Pair, program, short, small

DEARER, DEAREST, LINES, WIDE = 5, 100, 50, 170
# Below so many instructions a change of some percent is only chance.
LEAST = 200_000
# At most so many searches at a time: what's finished is kept when time is up.
PIECE = 40
# So many seconds a server may take until it has nothing left to do, with --quiet.
PATIENCE = 180
# sic stops after 1.5 s, and what a dear search had taken until then would be its count.
CUTOFF = {"searchCutoffMs": 600_000}
# What a file of searches may set besides. Anything else would have each server index the papers again.
LIGHT = {"pagination", "faceting", "searchCutoffMs"}


def worker(core, servers, store, folder, asked, settings, jobs, done, until, patience):
    """Takes pieces of the searches until there are none or time is up."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    os.sched_setaffinity(0, {core})
    folder.mkdir(parents=True, exist_ok=True)
    pair, its = None, None
    try:
        while (job := jobs.get()) is not None:
            turn, some = job
            if time.time() > until:
                done.put((turn, some, None))
                continue
            try:
                # New servers for each round, since one could remember what it was asked before.
                if pair and not (patience and its == turn):
                    pair = pair.end()
                fresh = not pair
                pair, its = pair or Pair(servers, [store, store], folder, settings, patience), turn
                done.put((turn, some, {**pair.ask([asked[n] for n in some], turn), "waited": pair.waited if patience and fresh else None}))
            except (RuntimeError, OSError) as error:
                pair = pair and pair.end()
                done.put((turn, some, str(error)[-600:]))
    finally:
        if pair:
            pair.end()
        shutil.rmtree(folder, ignore_errors=True)


def rounds(known, name, turns, which, servers, store, a, asked, until, save):
    """Asks these searches in so many rounds, and adds what isn't known yet: known[name][search][turn] = counts, faults, milliseconds, difference."""
    found = known.setdefault(name, {})
    jobs, done, waiting = NEW.Queue(), NEW.Queue(), 0
    for turn in turns:
        left = [n for n in which if str(turn) not in found.get(str(n), {})]
        # Neighbours are of one kind, and a kind that costs much would be one core's. Each core gets something of few searches too.
        pieces = max(1, -(-len(left) // PIECE), min(len(left), a.cores * 2))
        for i in range(pieces):
            if left[i::pieces]:
                jobs.put((turn, left[i::pieces]))
                waiting += 1
    cores = sorted(os.sched_getaffinity(0))[:a.cores]
    [jobs.put(None) for _ in cores]
    workers = [NEW.Process(target=worker, args=(core, servers, store, a.work / f"core-{core}", asked, a.settings, jobs, done, until, PATIENCE if a.quiet else None)) for core in cores]
    [w.start() for w in workers]
    try:
        while waiting:
            try:
                turn, some, one = done.get(timeout=60)
            except Exception:
                if not any(w.is_alive() for w in workers):
                    raise SystemExit("all that ask have ended")
                continue
            waiting -= 1
            if isinstance(one, str):
                known.setdefault("broken", []).append([name, turn, some, one])
                print(f"broke off: {one}", flush=True)
            elif one:
                different = {d["question"]: d for d in one["different"]}
                if one["waited"]:
                    known.setdefault("waited", []).append(one["waited"])
                for i, n in enumerate(some):
                    found.setdefault(str(n), {})[str(turn)] = [one["counts"][i], one["faults"][i], one["ms"][i], different.get(i, {}).get("what"), *([one["refused"][i]] if any(one["refused"][i]) else [])]
                    if i in different:
                        known.setdefault("replies", {}).setdefault(f"{name} {n}", different[i]["replies"])
                save()
    finally:
        [w.join(30) for w in workers]
        [w.terminate() for w in workers if w.is_alive()]


def counts(rows):
    """What a search takes in both builds: of rounds without missing pages the lowest, else of all. And whether both are clean."""
    out = []
    for side in (0, 1):
        out.append(min((r[1][side] > 0, r[0][side]) for r in rows.values()))
    return [n for _, n in out], not any(late for late, _ in out)


def changes(found):
    best = {int(n): counts(rows) for n, rows in found.items() if len(rows) > 1}
    return {n: both for n, (both, _) in best.items()}, sum(not clean for _, clean in best.values())


def percent(both):
    return (both[1] / both[0] - 1) * 100 if both[0] else 0


def grew(both):
    return both[1] - both[0] > LEAST and percent(both) > DEARER


def read(file, settings=None):
    """The searches of a file, each with its kind. What it sets for them is added to `settings`, and refused if there are none."""
    text = file.read_text()
    try:
        some = json.loads(text)
    except ValueError:
        some = [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(some, dict):
        if "searches" in some:
            wished = some.get("settings") or {}
            if set(some) - {"searches", "settings"} or wished and settings is None or set(wished) - LIGHT:
                raise SystemExit(f"{file.name} wants more than searches and {', '.join(sorted(LIGHT))}, which only large.py does")
            if wished:
                settings.update(wished)
        some = some.get("searches", [some])
    if len(some) == 2 and isinstance(some[0], str):
        some = [some]
    return [one if isinstance(one, list) else [file.stem, one] for one in some]


def kept(stores, server, place, minutes, commits):
    """Brings a store of this server's format to `place`, best one of these commits, out of a folder with several loads. Or it's the folder itself, if that's a store."""
    if (stores / "at-rest.json").exists():
        return stores
    kind = format_of(server, place.parent)
    one, found = chosen(stores, kind, commits)
    if not one:
        print(f"no store of the format {kind} in {stores.name}", flush=True)
        return None
    if not place.exists():
        # It may move on while this runs, if it's a link.
        one = one.resolve()
        rested = json.loads((one / "at-rest.json").read_text())
        print(f"taken: {one}, {kind}, {rested['documents']:,} papers, written by {rested.get('written by', '?')}, 1 of {found}", flush=True)
        try:
            try:
                bring(one, place, link=True)
            except OSError:
                # Another disk, or one that can't link.
                bring(one, place, minutes=minutes)
        except OSError as error:
            print(f"NOT COPIED: {error}", flush=True)
            return None
        write(place / "at-rest.json", json.dumps({**rested, "store": one.parent.name}))
    return place


def refusals(found):
    """The searches that a build refused in some round, with what each side said."""
    return {int(n): [next((r[4][side] for r in rows.values() if len(r) > 4 and r[4][side]), "") for side in (0, 1)] for n, rows in found.items() if any(len(r) > 4 for r in rows.values())}


def told(known, asked, abouts, names, missing):
    no, no_small = refusals(known["large"]), refusals(known.get("small", {}))
    big, late = changes({n: rows for n, rows in known["large"].items() if int(n) not in no})
    few, _ = changes({n: rows for n, rows in known.get("small", {}).items() if int(n) not in no_small})
    kinds = collections.defaultdict(lambda: [0, 0])
    for n, both in big.items():
        kinds[asked[n][0]][0] += both[0]
        kinds[asked[n][0]][1] += both[1]
    dearest = sorted(big, key=lambda n: -big[n][1])[:DEAREST]
    dearer = sorted((n for n in big if grew(big[n])), key=lambda n: big[n][0] - big[n][1])
    only = [n for n in dearer if n in few and not grew(few[n])]
    failed = [n for n in big if big[n] and any(r[3] for r in known["large"][str(n)].values())]
    also = [n for n in few if any(r[3] for r in known["small"][str(n)].values())]
    total = [sum(both[i] for both in big.values()) for i in (0, 1)] or [1, 1]
    row = lambda n: f"{big[n][0] / 1e6:10,.1f} -> {big[n][1] / 1e6:,.1f}"
    beside = lambda n: f"{percent(big[n]):+.0f}%" + (f", {percent(few[n]):+.0f}% in the small one" if n in few else "")
    out = [f"sic {names[1]} against {names[0]}; {processor()}",
           *(f"{one['documents']:,} papers, {one['segments']} segments, {one['bytes']:,} bytes, written by {one['written by']}" + (f", store {one['store']}" if "store" in one else "") for one in abouts),
           *([] if any(same(str(abouts[0]["written by"]), name) for name in names) else [f"  THAT STORE IS NEITHER SIDE'S OWN: what {names[0]} and {names[1]} write themselves doesn't show here"]),
           f"{len(big):,} searches: {percent(total):+.2f}% instructions together, {len(dearer)} dearer by over {DEARER}%, " + (f"{len(only)} of them only at this size, " if few else "") +
           f"{sum(percent(both) < -DEARER for both in big.values())} cheaper",
           "replies: " + (f"{len(failed)} DIFFER" + (f", {len(also)} in the small store" if few else "") if failed or also else "all the same in IDs, order, scores and totals")]
    out += [f"  {asked[n][0]} {small(asked[n][1])}" for n in (failed or also)[:4]]
    alone = [[n for n, said in {**no_small, **no}.items() if bool(said[side]) > bool(said[1 - side])] for side in (0, 1)]
    if no or no_small:
        out.append(f"refused over HTTP, so not counted: {len({**no_small, **no}) - len(alone[0]) - len(alone[1])} by both, {len(alone[0])} ONLY BY {names[0]}, {len(alone[1])} ONLY BY {names[1]}")
        said = collections.Counter(text for both in {**no_small, **no}.values() for text in set(both) if text)
        out += [f"  {asked[n][0]}: {next(filter(None, {**no_small, **no}[n]))}" for n in (alone[1] + alone[0])[:3]] or [f"  {n} times {text}" for text, n in said.most_common(2)]
    if waits := known.get("waited"):
        took = lambda side: f"{statistics.median(w[side]['took'] for w in waits):.0f} s (at most {max(w[side]['took'] for w in waits):.0f})"
        never = sum(not one["quiet"] for w in waits for one in w)
        out.append(f"QUIET: until it had nothing left to do, a server of {names[0]} took {took(0)}, of {names[1]} {took(1)}; "
                   + (f"{never} OF {2 * len(waits)} NEVER GOT THERE in {PATIENCE} s, counted all the same" if never else f"all {2 * len(waits)} got there"))
    if late:
        out.append(f"{late} searches had pages missing in every round: their counts are too high")
    if missing or known.get("broken"):
        out.append(f"MISSING: {missing} searches, time was up" + (f"; {len(known['broken'])} parts broke off: {known['broken'][0][3][:90]}" if known.get("broken") else ""))
    order = sorted(kinds, key=lambda k: -percent(kinds[k]))
    out += ["kinds dearer by over 1%: " + (", ".join(f"{k} {percent(kinds[k]):+.1f}%" for k in order if percent(kinds[k]) > 1 and kinds[k][1] - kinds[k][0] > LEAST) or "none"),
            "", "dearer only at this size, millions of instructions:" if few else f"dearer by over {DEARER}%, millions of instructions:"]
    out += [f"{row(n)} ({beside(n)}) {asked[n][0]} {small(asked[n][1])}" for n in (only[:12] if few else dearer[:20])] or ["  none"]
    out += ["", "the dearest searches with the new build, millions of instructions:"]
    out += [f"{row(n)} ({beside(n)}) {asked[n][0]} {small(asked[n][1])}" for n in dearest[:LINES - len(out)]]
    table = lambda some: "kind\tbillions before\tnow\tchange %\tchange % in the small store\tsearch\n" + "".join(
        f"{asked[n][0]}\t{big[n][0] / 1e9:.3f}\t{big[n][1] / 1e9:.3f}\t{percent(big[n]):.1f}\t{f'{percent(few[n]):.1f}' if n in few else ''}\t{json.dumps(asked[n][1], ensure_ascii=False)}\n" for n in some)
    return [line[:WIDE] for line in out][:LINES], table(dearest), table(dearer), bool(failed or also or alone[0] or alone[1])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("work", type=Path), p.add_argument("base"), p.add_argument("new"), p.add_argument("store", type=Path), p.add_argument("questions", type=Path)
    p.add_argument("--small", type=Path), p.add_argument("--cores", type=int, default=8), p.add_argument("--minutes", type=float, default=60), p.add_argument("--first", type=int), p.add_argument("--rounds", type=int, default=2)
    p.add_argument("--quiet", action="store_true")
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("ended from outside; the same command goes on"))
    until = time.time() + a.minutes * 60
    os.close(opened(1, True))  # It ends here if there are no counters.
    os.environ["MEILI_EXPERIMENTAL_ASK"] = "true"
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=True)
    known = [program(name, a.work) for name in (a.base, a.new)]
    servers, names = [path for path, _ in known], [short(about) for _, about in known]
    a.store = kept(a.store, servers[0], a.work / "large", a.minutes / 2, names)
    if not a.store:
        print("NO ANSWER: nothing to search")
        sys.exit(2)
    a.small = a.small and kept(a.small, servers[0], a.work / "small", a.minutes / 4, names)
    stores = {"large": a.store.resolve(), **({"small": a.small.resolve()} if a.small else {})}
    for server, name in zip(servers, names):
        for store in stores.values():
            if not opens(server, store / "data", a.work):
                print(f"NO ANSWER: {name} doesn't read the store with {json.loads((store / 'at-rest.json').read_text())['documents']:,} papers. It needs a store of its own format")
                sys.exit(2)
    a.settings = dict(CUTOFF)
    asked = read(a.questions, a.settings)[:a.first]
    saved = a.work / "counts.json"
    state = json.loads(saved.read_text()) if saved.exists() else {}
    abouts = {name: json.loads((store / "at-rest.json").read_text()) for name, store in stores.items()}
    if state.get("stores", abouts) != abouts or state.get("settings", CUTOFF) != a.settings or state and state.get("quiet", False) != a.quiet:
        print("the counts kept from before are of another store or other settings: all is counted anew", flush=True)
        state = {}
    state["stores"], state["settings"], state["quiet"] = abouts, a.settings, a.quiet
    state.pop("broken", None)
    save = lambda: write(saved, json.dumps(state, ensure_ascii=False))
    every = range(len(asked))
    for name in ("small", "large"):
        if name in stores:
            rounds(state, name, range(a.rounds), every, servers, str(stores[name] / "data"), a, asked, until, save)
            best, _ = changes(state[name])
            rounds(state, name, range(a.rounds, a.rounds + 2), sorted(n for n in best if grew(best[n])), servers, str(stores[name] / "data"), a, asked, until, save)
    save()
    missing = sum(len(state[name].get(str(n), {})) < a.rounds for name in stores for n in every)
    lines, dearest, dearer, wrong = told(state, asked, list(abouts.values()), names, missing)
    for file, text in (("result.txt", "\n".join(lines) + "\n"), ("dearest.tsv", dearest), ("dearer.tsv", dearer)):
        write(a.work / file, text)
    print("\n".join(lines), flush=True)
    sys.exit(1 if wrong else 2 if missing or state.get("broken") else 0)


if __name__ == "__main__":
    main()
