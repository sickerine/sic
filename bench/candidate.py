#!/usr/bin/env python3
"""Is one build of sic as good as the one it's based on, among 10.3 million papers? Counts, replies and cold searches, in one table.

    candidate.py WORK BASE NEW PAPERS [--stores FOLDER] [--load] [--also FILE] [--cores N] [--minutes N] [--each N] [--records N]

BASE and NEW are server programs, best with their commit as file name. PAPERS has the packed files that openalex.py --sample makes. Everything is
written to WORK, which has to be on a disk of this computer. FOLDER keeps the stores that were loaded, each by its format and the commit that wrote it,
like sic-9-f52e0da2, since two commits can write one format differently. The five that were used last stay.

1. FOLDER's store of BASE is searched by both. Without one it's the store of its format that was finished last, and the result says that it isn't BASE's own.
   Without that either, BASE loads the papers. NEW loads its own if it writes another format or can't open that one, and with --load, for a change to loading.
   Then BASE's own load is needed too, and the instructions of both are compared.
2. 560 searches of 27 kinds, as large.py asks them, with everything in memory: the lowest count of 3 rounds, and of 6 if something seems dearer.
   All replies are compared whole. Those of FILE, as large.py --questions takes it, are asked too, without sic's limit of 1.5 s. They have a line of their own and count the same.
3. 3 (--each) searches of each kind, each asked of a server that has just started with nothing of the store in memory: bytes, rounds of the disk and the
   most pages that one thread waited for. Twice, and six times for kinds that seem worse. The replies have to be those of step 2's kind of search again.

It says GOOD if the replies are the same, the load and each kind take at most 1% more instructions, each search at most 5%, and no kind reads more when
cold. A few more rounds with the same bytes and waits are told but don't count. Else NOT GOOD and why, and it ends with 1. With 2 there's no answer. WORK/result.txt has at most 50 lines, WORK/result.json everything.
After --minutes (80) it asks nothing new and says what's missing. The same command goes on after a stop.
"""
import argparse, collections, glob, hashlib, json, os, shutil, statistics, struct, subprocess, sys, tempfile, time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, HERE + "/engines"]
from all_searches import missed
from bench import processes, start, stop
from cold_words import copy, evict, io
from count import opened
from few_searches import Disk
from grow import processor, write
from large import OPENALEX, difference, kinds as questions_of, numbered, program, short, small, tied

KIND, SINGLE, LOAD = 1, 5, 1
# Below so many instructions a change of some percent is only chance.
LEAST = 200_000
ROUNDS, MORE = 3, 6
TURNS, SURE, AGREE = 2, 6, .9
# Name, title, unit, and from what on it's worse: this much, and this many percent.
COLD = (("bytes", "MB", 1e6, .05, 3), ("rounds", "rounds", 1, 1, 8), ("in_a_row", "waits", 1, 1, 8))
# Rounds also depend on when the disk answers and on where the small files happen to lie, which stays the same for a whole run: one run had 23% more in all of its
# turns, with the same bytes and waits, and another run of the same programs none. So more rounds alone count only from this on.
ALONE = 1.5
LINES, WIDE = 50, 170
# The name of the file with the searches of --also.
ALSO = "asked-too"


def format_of(server, folder):
    """What a server calls the format of its files."""
    with tempfile.TemporaryDirectory(dir=folder) as empty:
        stop(start(server, empty)[0])
        return (Path(empty) / "data/VERSION").read_text().strip()


def opens(server, store, folder):
    """Whether a server takes this store."""
    with tempfile.TemporaryDirectory(dir=folder) as place:
        shutil.copytree(store, place + "/data", copy_function=copy)
        try:
            process, client, _ = start(server, place)
        except SystemExit:
            return False
        try:
            return bool(client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"])
        except (SystemExit, OSError):
            return False
        finally:
            stop(process)


def build(server):
    """Which build a program is: a commit can be built in more than one way."""
    return hashlib.sha256(Path(server).read_bytes()).hexdigest()


def load(server, place, papers, a):
    """Loads the papers into place/store and notes what that took."""
    if (place / "load.json").exists():
        return
    place.mkdir(parents=True, exist_ok=True)
    if not (place / "papers").exists():
        (place / "papers").symlink_to(papers.resolve())
    if not (place / "questions.json").exists():
        # large.py would make them while the load is counted.
        write(place / "questions.json", json.dumps(questions_of(OPENALEX, sorted(map(str, papers.glob("*.ndjson.gz")), key=numbered)[:12], 20), ensure_ascii=False))
    whole = opened(1, True)
    try:
        code = subprocess.run([sys.executable, "-B", HERE + "/large.py", str(place), server, "--cores", str(a.cores), "--files", str(len(list(papers.glob("*.ndjson.gz")))),
                               *(["--documents", str(a.records)] if a.records else [])], stdout=sys.stderr).returncode
        # What a load cut short had taken would be missing.
        count, starts = struct.unpack("Q", os.read(whole, 8))[0], json.loads((place / "store/grow.json").read_text()).get("starts") if code == 0 else 0
    finally:
        os.close(whole)
    if code:
        raise SystemExit(f"{server} didn't load the papers")
    write(place / "load.json", json.dumps({"program": Path(server).name, "build": build(server), "instructions": count if starts == 1 else None, "processor": processor(), **json.loads((place / "store/at-rest.json").read_text())}))


def finished(store):
    return (store / "at-rest.json").stat().st_mtime


def same(one, other):
    """Whether two names of commits, cut short anywhere, are of the same one."""
    return one.startswith(other) or other.startswith(one)


def chosen(stores, kind, commits=(), checked=False):
    """Of the finished stores of this format under `stores`, the one that the first of these commits wrote, else the second and so on, else the one that was
    finished last, and how many there are. Only those that a check left, if `checked`."""
    found = [f.parent.parent for f in stores.glob("*/store/data/VERSION") if f.read_text().strip() == kind and (f.parent.parent / "at-rest.json").exists()
             and ".new" not in (name := f.parent.parent.parent.name) and not name.startswith("new-") and (not checked or (f.parent.parent.parent / "load.json").exists())]
    by = {store: str(json.loads((store / "at-rest.json").read_text()).get("written by") or "?") for store in found}
    for commit in commits:
        if own := [store for store in found if same(by[store], commit)]:
            return max(own, key=finished), len(found)
    return max(found, key=finished, default=None), len(found)


def fetched(kept, place):
    if not (kept / "load.json").exists() or (place / "load.json").exists():
        return
    shutil.rmtree(place, ignore_errors=True)
    shutil.copytree(kept, f"{place}.new")
    os.replace(f"{place}.new", place)


def keep(place, kept):
    """Puts a store where the next check finds it, unless this commit's is there, and lets go of the oldest."""
    folder = kept.parent
    if (kept / "load.json").exists():
        return os.utime(kept)
    folder.mkdir(parents=True, exist_ok=True)
    new = Path(tempfile.mkdtemp(prefix="new-", dir=folder))
    try:
        for part in ("store", "questions.json", "load.txt", "load.json"):
            (shutil.copytree if (place / part).is_dir() else shutil.copy2)(place / part, new / part)
        os.chmod(new, 0o755)
        os.rename(new, kept)
    except OSError:
        shutil.rmtree(new, ignore_errors=True)  # Another check was faster.
    stores = sorted((f for f in folder.iterdir() if (f / "load.json").exists() and not f.name.startswith("new-")), key=os.path.getmtime)
    for old in stores[:-5]:
        shutil.rmtree(old, ignore_errors=True)


def warm(work, places, servers, rounds, cores, also=None):
    """large.py's comparison, with so many rounds in all, of its usual searches or of those in the file `also`."""
    code = subprocess.run([sys.executable, "-B", HERE + "/large.py", str(places[0]), ",".join(servers), "--rounds", str(rounds), "--cores", str(cores),
                           *(["--new-work", str(places[1])] if places[1] != places[0] else []), *(["--questions", str(also)] if also else [])], stdout=sys.stderr).returncode
    found = [f for f in glob.glob(f"{places[0]}/pairs/*.json") if f.endswith(f"-{ALSO}.json") == bool(also)]
    if len(found) != 1:
        raise SystemExit(f"the searches broke off with {code}")
    pair = json.loads(Path(found[0]).read_text())
    if len(pair["rounds"]) < rounds:
        raise SystemExit("the searches broke off")
    return pair


def judged(pair):
    """The lowest counts of both for each search, and which kinds and searches got dearer."""
    asked, best = pair["questions"], []
    for n in range(len(asked)):
        best.append([min((r["faults"][n][i] > 0, r["counts"][n][i]) for r in pair["rounds"])[1] for i in (0, 1)])
    kinds = collections.defaultdict(lambda: [0, 0])
    for (kind, _), both in zip(asked, best):
        for i in (0, 1):
            kinds[kind][i] += both[i]
    change = lambda both: (both[1] / both[0] - 1) * 100
    single = {n: change(both) for n, both in enumerate(best) if abs(both[1] - both[0]) > LEAST}
    return best, {kind: change(both) for kind, both in kinds.items()}, single


def trial(server, place, files, disk, kind, body):
    """One search of a new server with nothing of the store in memory."""
    clean = evict(files)
    process, client, _ = start(server, str(place), "--log-level", "ERROR", "--experimental-ask")
    guard = tied(process.pid)
    try:
        client.send("POST", "/indexes/docs/search", '{"q": "", "limit": 1}')
        time.sleep(.05)  # What it reads ahead may still be on its way.
        disk.since()
        pids = processes(process)
        before, waited, began = io(pids), missed(process), time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
        path = f"/indexes/docs/{'ask' if kind.startswith('ask') else 'search'}"
        reply = json.loads(client.send("POST", path, json.dumps(body)))
        ended = time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
        in_a_row = max(n - waited.get(thread, 0) for thread, n in missed(process).items())
        rounds, disk_bytes, writes = disk.rounds(began, ended)
        read = io(pids) - before
    finally:
        guard.kill(), guard.communicate(), stop(process)
    alone = disk.pipe and not writes and disk_bytes <= read * 1.1 + 100_000
    return {"clean": clean, "bytes": read, "in_a_row": in_a_row, "rounds": rounds if alone else None, "ms": (ended - began) * 1000,
            "reply": {k: v for k, v in reply.items() if k not in ("processingTimeMs", "requestUid")}}


def cold(work, places, servers, asked, each, until, state):
    """Fills state["cold"] with runs named TURN SEARCH SIDE."""
    chosen, seen = [], collections.Counter()
    for n, (kind, _) in enumerate(asked):
        if seen[kind] < each:
            chosen.append(n)
            seen[kind] += 1
    runs, folders = state.setdefault("cold", {}), []
    state["cold_searches"] = chosen
    for i, place in enumerate(places):
        folder = work / f"cold-{i}"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
        shutil.copytree(place / "store/data", folder / "data", copy_function=copy)
        process, client, _ = start(servers[i], str(folder), "--experimental-ask")
        # The first of these make what a store may not have yet, so that nothing is written later.
        client.send("POST", "/indexes/docs/search", '{"boolean": "zebra OR violin", "showRankingScore": true}')
        client.send("POST", "/indexes/docs/ask", '{"q": "zebra"}')
        time.sleep(1)
        stop(process)
        folders.append(folder)
    files = [str(f) for folder in folders for f in folder.rglob("*") if f.is_file() and f.name != "log"]
    evict(files)
    disk = Disk(folders[0])
    try:
        def turns(which, some):
            for t in which:
                for n in some:
                    for i in (0, 1) if (t + n) % 2 == 0 else (1, 0):
                        if f"{t} {n} {i}" in runs:
                            continue
                        if time.time() > until:
                            return False
                        runs[f"{t} {n} {i}"] = trial(servers[i], folders[i], files, disk, *asked[n])
                write(work / "state.json", json.dumps(state, ensure_ascii=False))
            return True

        whole = turns(range(TURNS), chosen)
        if whole:
            again = [n for n in chosen if any(asked[n][0] in some for some in worse_cold(state, asked, 0))]
            whole = turns(range(TURNS, SURE), again)
        state["cold_whole"] = whole
    finally:
        disk.close()
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)


def cold_kinds(state, asked):
    """For each kind and column the sums of each turn, for both sides, over the searches that are known on both."""
    runs, kinds = state["cold"], collections.defaultdict(list)
    for n in state["cold_searches"]:
        kinds[asked[n][0]].append(n)
    for kind, some in kinds.items():
        for name, *_ in COLD:
            known = [n for n in some if all(runs.get(f"{t} {n} {i}", {}).get(name) is not None for t in range(TURNS) for i in (0, 1))]
            sides = [[sum(values) / len(known) for t in range(SURE) if None not in (values := [runs.get(f"{t} {n} {i}", {}).get(name) for n in known])] if known else [] for i in (0, 1)]
            yield kind, name, sides


def worse_cold(state, asked, agree=AGREE):
    """The kinds that read more, with the middle of both sides, and apart from them those with a few more rounds and nothing else."""
    found, few = collections.defaultdict(list), set()
    for kind, name, (was, now) in cold_kinds(state, asked):
        _, title, unit, least, percent = next(c for c in COLD if c[0] == name)
        if not was or not now:
            continue
        a, b = statistics.mean(was) / unit, statistics.mean(now) / unit
        above = statistics.mean((y > x) + (y == x) / 2 for x in was for y in now)
        if b - a > least and b > a * (1 + percent / 100) and above >= agree:
            found[kind].append(f"{title} {a:.3g} -> {b:.3g}")
            if name == "rounds" and b < a * ALONE:
                few.add(kind)
    return tuple({kind: what for kind, what in found.items() if (kind in few and len(what) == 1) == apart} for apart in (False, True))


def told_too(name, pair):
    """The lines about the searches of --also, and what's wrong with them."""
    asked, (best, kinds, single) = pair["questions"], judged(pair)
    together = [sum(both[i] for both in best) for i in (0, 1)]
    different = {d["question"]: d["what"] for r in pair["rounds"] for d in r["different"]}
    dearer = sorted(((k, c) for k, c in kinds.items() if c > KIND), key=lambda one: -one[1])
    apart = sorted((n for n, c in single.items() if c > SINGLE), key=lambda n: -single[n])
    out = [f"{name}, {len(asked)} searches: {(together[1] / together[0] - 1) * 100:+.2f}% instructions together, {len(apart)} dearer by over {SINGLE}%, {len(dearer)} of {len(kinds)} kinds by over {KIND}%, "
           + (f"{len(different)} REPLIES DIFFER" if different else "replies all the same")]
    out += [f"  {what}: {asked[n][0]} {small(asked[n][1])}" for n, what in list(different.items())[:2]] + [f"  {c:+.1f}% {kind}" for kind, c in dearer[:2]]
    out += [f"  {single[n]:+6.1f}%  {best[n][0] / 1e6:,.2f} -> {best[n][1] / 1e6:,.2f} million, {asked[n][0]} {small(asked[n][1])}" for n in apart[:3]]
    return out, [f"{n} {what} in {name}" for n, what in ((len(different), "replies differ"), (len(dearer), f"kinds over {KIND}%"), (len(apart), f"searches over {SINGLE}%")) if n]


def told(state, pair, names, too=None):
    """The result, at most LINES lines."""
    asked, (best, kinds, single) = pair["questions"], judged(pair)
    loads, why = state["loads"], []
    out = [f"sic {names[1]} against {names[0]}; {pair['processor']}, {state['cores']} cores"]
    for name, one in zip(names if len(loads) == 2 else [f"{loads[0]['program'][:9]}, for both"], loads):
        taken = f"{one['instructions'] / 1e9:,.0f} billion instructions to load" if one["instructions"] else "load not counted, as it was stopped once"
        out.append(f"store of {name}: {state['formats'].get(name, state['formats'][names[0]])}, {one['documents']:,} papers, {one['segments']} segments, {one['bytes']:,} bytes, {taken}")
    if len(loads) == 1 and state.get("lent"):
        out.append(f"  THAT ISN'T THE BASE'S OWN STORE: what {names[0]} and {names[1]} write themselves shows only with --load")
    if len(loads) == 2:
        size = (loads[1]["bytes"] / loads[0]["bytes"] - 1) * 100
        line = f"load: {size:+.2f}% bytes"
        if all(one["instructions"] for one in loads):
            more = (loads[1]["instructions"] / loads[0]["instructions"] - 1) * 100
            line += f", {more:+.2f}% instructions" + ("" if loads[0]["processor"] == loads[1]["processor"] else ", but on different processors")
            if more > LOAD:
                why.append(f"load {more:+.1f}%")
        out.append(line)
    else:
        out.append("loading not compared")
    different = {d["question"]: d["what"] for r in pair["rounds"] for d in r["different"]}
    runs = state.get("cold", {})
    for n in state.get("cold_searches", ()):
        replies = [r["reply"] for key, r in runs.items() if key.split()[1] == str(n)]
        if what := next((w for r in replies[1:] if (w := difference(replies[0], r))), None):
            different.setdefault(n, what + " when cold")
    if different:
        why.append(f"{len(different)} replies differ")
    if dearer := [k for k, c in kinds.items() if c > KIND]:
        why.append(f"{len(dearer)} kinds over {KIND}%")
    if apart := [n for n, c in single.items() if c > SINGLE]:
        why.append(f"{len(apart)} searches over {SINGLE}%")
    worse, few = worse_cold(state, asked) if runs else ({}, {})
    if worse:
        why.append(f"{len(worse)} kinds read more when cold")
    more, wrong = told_too(state["also"], too) if too else ([], [])
    why += wrong
    missing = [] if state.get("cold_whole") else ["cold searches not all asked, time was up"]
    if state.get("also") and not too:
        missing.append(f"{state['also']} NOT ASKED, time was up")
    if dirty := sum(not r["clean"] for r in runs.values()):
        missing.append(f"{dirty} cold searches had something in memory")
    verdict = "NOT GOOD: " + ", ".join(why) if why else "NO ANSWER: " + ", ".join(missing) if missing else "GOOD"
    out.insert(0, verdict)
    together = [sum(both[i] for both in best) for i in (0, 1)]
    out += ["", f"{len(asked)} searches, the lowest of {len(pair['rounds'])} rounds: {(together[1] / together[0] - 1) * 100:+.2f}% instructions together",
            f"replies: " + (f"{len(different)} DIFFER" if different else "all the same in IDs, order, scores and totals")]
    out += [f"  {what}: {asked[n][0]} {small(asked[n][1])}" for n, what in list(different.items())[:5]]
    order = sorted(kinds.items(), key=lambda one: -one[1])
    tell = lambda some: ", ".join(f"{k} {c:+.1f}%" for k, c in some) or "none"
    out += [f"kinds over 5%: {tell([x for x in order if x[1] > 5])}", f"kinds over 1%: {tell([x for x in order if 1 < x[1] <= 5])}",
            f"cheaper by over 1%: {tell([x for x in order[::-1] if x[1] < -1])}"]
    many = lambda low, high=1e9: [n for n in sorted(single, key=lambda n: -single[n]) if low < single[n] <= high]
    out.append(f"searches over 5%: {len(many(5))}, over 1%: {len(many(1))}, cheaper by over 5%: {sum(c < -5 for c in single.values())}")
    out += [f"  {single[n]:+6.1f}%  {best[n][0] / 1e6:,.2f} -> {best[n][1] / 1e6:,.2f} million, {asked[n][0]} {small(asked[n][1])}" for n in (many(5) or many(1, 5)[:5])[:14]]
    out += ["", *more] if more else []
    if runs:
        totals, unknown = {}, 0
        for kind, name, (was, now) in cold_kinds(state, asked):
            if was and now:
                totals.setdefault(name, []).append((statistics.mean(was[:TURNS]), statistics.mean(now[:TURNS])))
            else:
                unknown += name == "rounds"
        parts = [f"{title} {statistics.mean(x for x, _ in rows) / unit:.3g} -> {statistics.mean(y for _, y in rows) / unit:.3g}" for name, title, unit, *_ in COLD if (rows := totals.get(name))]
        out += ["", f"cold, {len(state['cold_searches'])} searches, a search on average: {', '.join(parts)}"
                + (f"; rounds unknown for {unknown} kinds, as others used the disk" if unknown else "")]
        out += [f"  {kind}: {', '.join(what)}" for kind, what in list(worse.items())[:10]] or ["  no kind reads more"]
        if few:
            out.append(f"  only more rounds, by less than {ALONE - 1:.0%}, which can be the disk's doing and doesn't count: " + "; ".join(f"{kind} {what[0][7:]}" for kind, what in few.items()))
    out += [f"MISSING: {what}" for what in missing if why]
    return [line[:WIDE] for line in out][:LINES], bool(why), bool(missing)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("work", type=Path), p.add_argument("base"), p.add_argument("new"), p.add_argument("papers", type=Path)
    p.add_argument("--stores", type=Path), p.add_argument("--load", action="store_true"), p.add_argument("--records", type=int), p.add_argument("--also", type=Path)
    p.add_argument("--cores", type=int, default=8), p.add_argument("--minutes", type=float, default=80), p.add_argument("--each", type=int, default=3)
    a = p.parse_args()
    until, work = time.time() + a.minutes * 60, a.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    if a.also:
        # Before anything is loaded: without these searches there would be no answer.
        try:
            given = json.loads(a.also.read_text())
        except (OSError, ValueError) as error:
            raise SystemExit(f"NOT ASKED: {a.also.name} can't be read: {error}")
        given = given if isinstance(given, dict) else {"searches": given}
        if not given.get("searches"):
            raise SystemExit(f"NOT ASKED: {a.also.name} has no searches")
        write(work / f"{ALSO}.json", json.dumps({**given, "settings": {"searchCutoffMs": 600_000, **given.get("settings", {})}}, ensure_ascii=False))
    os.environ["MEILI_EXPERIMENTAL_ASK"] = "true"
    known = [program(name, work) for name in (a.base, a.new)]
    servers, names = [path for path, _ in known], [short(about) for _, about in known]
    if names[0] == names[1]:
        names = [names[0] + " (base)", names[1] + " (new)"]
    state = json.loads((work / "state.json").read_text()) if (work / "state.json").exists() else {}
    state |= {"cores": a.cores, "formats": {n: format_of(s, work) for n, s in zip(names, servers)}}
    base, own = work / "base", work / "new"
    kept = [a.stores / f"{state['formats'][n].replace(' ', '-')}-{n.split()[0]}" if a.stores else None for n in names]
    apart = a.load or len(set(state["formats"].values())) > 1
    if a.stores:
        lent = None if apart or (kept[0] / "load.json").exists() else chosen(a.stores, state["formats"][names[0]], [names[0].split()[0]], checked=True)[0]
        fetched(lent.parent if lent else kept[0], base)
        if lent:
            os.utime(lent.parent)
        if not apart and (base / "load.json").exists():
            apart = not opens(servers[1], base / "store/data", work)
        # A load is compared only with that of BASE itself.
        if apart and (base / "load.json").exists() and json.loads((base / "load.json").read_text()).get("build") != build(servers[0]):
            shutil.rmtree(base)
    load(servers[0], base, a.papers, a)
    # Kept under its writer's name, and a store that was lent has that already.
    wrote = json.loads((base / "load.json").read_text())["program"]
    state["lent"] = wrote != Path(servers[0]).name
    if a.stores and not state["lent"]:
        keep(base, kept[0])
    apart = apart or not opens(servers[1], base / "store/data", work)
    if apart:
        own.mkdir(exist_ok=True)
        shutil.copy2(base / "questions.json", own / "questions.json")
        load(servers[1], own, a.papers, a)
        if a.stores:
            keep(own, kept[1])
    places = [base, own if apart else base]
    state["loads"] = [json.loads((place / "load.json").read_text()) for place in dict.fromkeys(places)]
    pair = warm(work, places, servers, ROUNDS, min(4, a.cores))
    _, kinds, single = judged(pair)
    if (any(c > KIND for c in kinds.values()) or any(c > SINGLE for c in single.values())) and time.time() < until - 900:
        pair = warm(work, places, servers, MORE, min(4, a.cores))
    too, state["also"] = None, a.also and a.also.stem
    if a.also and time.time() < until - 900:
        too = warm(work, places, servers, ROUNDS, min(4, a.cores), work / f"{ALSO}.json")
        if told_too("", too)[1] and time.time() < until - 900:
            too = warm(work, places, servers, MORE, min(4, a.cores), work / f"{ALSO}.json")
    cold(work, places, servers, pair["questions"], a.each, until, state)
    lines, bad, missing = told(state, pair, names, too)
    write(work / "result.txt", "\n".join(lines) + "\n")
    write(work / "result.json", json.dumps({"names": names, **state, "warm": pair, "too": too}, ensure_ascii=False))
    print("\n".join(lines), flush=True)
    sys.exit(1 if bad else 2 if missing else 0)


if __name__ == "__main__":
    main()
