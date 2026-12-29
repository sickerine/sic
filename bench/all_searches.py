#!/usr/bin/env python3
"""Searches the store that all_papers.py loaded, in as much memory as this process is given, and reads papers back.

    all_searches.py WORK SIC FOLDER [--within GB] [--searches N] [--cold N] [--back N] [--seconds N] [--people FILE]
    all_searches.py WORK SIC FOLDER --usual [--within GB]
    all_searches.py WORK SIC FOLDER --long N [--minutes N] [--within GB] [--people FILE]

The finished store is copied to FOLDER, on a disk of this computer, unless it's there already, and only the copy is used. That needs 10 GB more
than the store has; if they aren't free, it ends with 1 and copies nothing.

How much memory there is has to be said from outside, by a control group or a job's limit, and counts for sic, its files in memory and the clients
here together. For --within it ends with 1 if more is allowed, before anything is copied: a limit that doesn't hold would make the times look better.

1. Everything's total: how many papers each type has by a filter and by counting types, and that all types together are all papers.
2. Papers read back, 10,000 (--back) of WORK/sample, which all_papers.py kept as they were sent: they have to be the same.
3. Cold: 5 (--cold) searches of each kind, each asked of a server that has just started, with nothing of the store in memory.
4. One client: 20 (--searches) of each kind, then the same again with the instructions they take. Then 16 clients at once, each search eight times.
   For each kind the cold ones and each of these three turns begin no search after 30 seconds (--seconds).

The kinds are those of large.py, made from the sample, and `nowhere`, a word that no paper has and that may not be misspelled: what a segment costs even
with nothing in it. `ask` asks for the same words at /ask. --people is a file of real.py with questions that people asked.
Totals, which go up to 1,000, are kept for each search, so that runs with other memory can be compared: where they differ from an earlier run in WORK, it says so and ends with 1.

WORK/searches-NGB.txt has less than 6,000 characters, the .json beside it every search. It needs Linux and Python 3.8.

With --usual there's only another run: the 50 searches of questions/cold_openalex.json, each asked of a server that has just started with none of the store's
files in memory, which is checked. It shows one paper before, as any first search has to read what all need. sic's own settings hold, so a search stops after
1.5 s. One that took as long is asked again without that limit, just as cold, and was cut short if it then finds something else. WORK/usual-NGB.txt tells for
each the milliseconds, the bytes from the disk and the pages that the busiest thread had to wait for: at least so many waits came one after another. How long
the disk takes for one page that's not in memory is told too.

With --long there's only one run instead: so many searches of all kinds in turn by chance, one client, one server that starts with nothing in memory. It
begins none after 40 minutes (--minutes). After every hundred WORK/long-NGB.txt tells how much memory sic's processes hold, for the tables of pages, for
themselves and of files, how many pages came back that had just been dropped, and whether sic was ended. If it was, it goes on, up to ten times.
"""
import argparse, glob, http.client, json, multiprocessing, os, random, re, shutil, statistics, struct, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "engines")]
import machine
from bench import clock, processes, settle, start, stop, summary
from cold_words import copy, evict, faults, io
from count import opened
from grow import memory_limit, of_groups, processor, together
from large import OPENALEX, kinds, program, short, tied, write
from parts import parts

CLIENTS = 16
# What a word is looked up in.
DICTIONARY = ("spellings", "heads", "directory", "prefixes")


def nearer(store, folder):
    """Copies the store to the folder and returns where it is, and in how many seconds it came."""
    here, began = folder / "store", time.time()
    if (here / "at-rest.json").exists():
        return here, 0
    shutil.rmtree(here, ignore_errors=True)
    files = [f.relative_to(store) for f in (store / "data").rglob("*") if f.is_file()]
    # A disk that packs files itself says that they take less than they will here.
    size, free = sum((store / f).stat().st_size for f in files), shutil.disk_usage(folder).free
    if size + 10e9 > free:
        raise SystemExit(f"STORE TOO LARGE: it has {size / 1e9:.1f} GB, and {folder} has {free / 1e9:.1f} GB free. Nothing was copied or searched")
    for place in {f.parent for f in files}:
        (here / place).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda f: shutil.copyfile(store / f, here / f), files))
    if missing := [str(f) for f in files if (here / f).stat().st_size != (store / f).stat().st_size]:
        raise SystemExit(f"not copied whole: {', '.join(missing)}")
    shutil.copyfile(store / "at-rest.json", here / "at-rest.json")
    return here, time.time() - began


def asked_for(sample, count, people):
    """The searches of each kind, and whether they go to /search or /ask."""
    out = {}
    for kind, body in kinds(OPENALEX, sample, count):
        out.setdefault(kind, []).append(body)
    chance = random.Random(3)
    out["nowhere"] = [{"q": '"' + "".join(chance.choice("qxzjkvw") for _ in range(14)) + '"'} for _ in range(count)]
    out["ask"] = [{"q": body["q"]} for body in out["words"]]
    if people:
        texts = [{"q": " ".join(q["words"])} for q in chance.sample(json.loads(people.read_text()), count)]
        out |= {"people": texts, "ask_people": texts}
    return {kind: ("ask" if kind.startswith("ask") else "search", bodies) for kind, bodies in out.items()}


def dictionaries(files):
    """The bytes of what words are looked up in, for each segment."""
    out = []
    for path in files:
        if path.endswith(".seg"):
            found = parts(path)
            sizes = {name: end - start for (start, name), (end, _) in zip(found, found[1:])}
            out.append({"bytes": os.path.getsize(path), **{name: sizes[name] for name in DICTIONARY}})
    return out


def missed(process):
    """How often each thread of sic needed a page that wasn't in memory so far."""
    out = {}
    for path in (path for pid in processes(process) for path in glob.glob(f"/proc/{pid}/task/*/stat")):
        try:
            out[path] = int(Path(path).read_text().rsplit(")", 1)[1].split()[9])
        except OSError:
            pass  # The thread has ended.
    return out


def totals(client, papers):
    """What's wrong with the totals of all types. A search only counts to 1,000, but the values of a field are counted to the end."""
    def types(**more):
        answer = client.ask("POST", "/indexes/docs/search", json.dumps({"q": "", "facets": ["type"], "limit": 0, **more}))
        return answer["facetDistribution"]["type"], answer["estimatedTotalHits"]

    every, _ = types()
    wrong = [f"{name}: {n:,} counted, {got} by the filter" for name, n in every.items() if (got := types(filter=f"type = '{name}'")[0]) != {name: n}]
    if (all_of_them := sum(every.values()) + types(filter="type NOT EXISTS OR type IS NULL")[1]) != papers:
        wrong.append(f"all types have {all_of_them:,} papers, the store {papers:,}")
    return len(every), wrong


def read_back(client, sample, count):
    """How many papers were read, and which aren't what was sent."""
    chance, read, wrong = random.Random(5), 0, []
    # File by file: all of them would take the memory that's meant for sic.
    for file in sample:
        lines = Path(file).read_bytes().split(b"\n")[:-1]
        for line in chance.sample(lines, min(-(-count // len(sample)), len(lines))):
            paper, read = json.loads(line), read + 1
            try:
                same = client.ask("GET", f"/indexes/docs/documents/{paper['id']}") == paper
            except SystemExit:
                same = False
            if not same:
                wrong.append(paper["id"])
    return read, wrong


def one(client, place, body):
    """Milliseconds and total of one search."""
    text, began = json.dumps(body), clock()
    data = client.send("POST", f"/indexes/docs/{place}", text)
    return (clock() - began) * 1000, json.loads(data).get("estimatedTotalHits")


def cold(server, here, files, place, body):
    """A search in a server that has just started, how many bytes came from the disk for both, and how often the search missed a page."""
    machine.drop(files, sync=False)
    process, client, opening = start(server, str(here), "--experimental-ask")
    try:
        before = faults(processes(process))
        took, total = one(client, place, body)
        return took, total, opening * 1000, io(processes(process)), faults(processes(process)) - before
    finally:
        stop(process)


def usual(server, here, folder, out, head):
    """The 50 questions, each with nothing in memory."""
    texts = json.loads((Path(__file__).parent / "questions/cold_openalex.json").read_text())
    copies = {}
    for name, limit in (("usual", None), ("whole", 600_000)):
        # Only the small files are written anew, so the store itself stays as it is.
        place = folder / name
        shutil.rmtree(place, ignore_errors=True)
        shutil.copytree(here / "data", place / "data", copy_function=copy)
        process, client, _ = start(server, str(place))
        guard = tied(process.pid)
        try:
            task = client.ask("PATCH", "/indexes/docs/settings", json.dumps({"searchCutoffMs": limit, "rankingRules": None, "pagination": None, "faceting": None}))
            client.wait(task["taskUid"])
            settle(process, client)
        finally:
            guard.kill(), guard.communicate(), stop(process)
        copies[name] = place

    def ask(name, text):
        place = copies[name]
        clean = evict([str(f) for f in place.rglob("*") if f.is_file()])
        process, client, opening = start(server, str(place))
        guard = tied(process.pid)
        try:
            first, _ = one(client, "search", {"q": "", "limit": 1})
            time.sleep(0.05)  # What it reads ahead may still be on its way.
            begun, before, waited, began = io(processes(process)), faults(processes(process)), missed(process), clock()
            answer = client.ask("POST", "/indexes/docs/search", json.dumps({"q": text, "limit": 10, "attributesToRetrieve": ["id", "title"]}))
            took = (clock() - began) * 1000
            most = max(n - waited.get(thread, 0) for thread, n in missed(process).items())
            return {"ms": took, "bytes": io(processes(process)) - begun, "pages": faults(processes(process)) - before, "in_a_row": most, "until_first": opening * 1000 + first,
                    "bytes_until_first": begun, "clean": clean, "answer": [[hit["id"] for hit in answer["hits"]], answer["estimatedTotalHits"]]}
        finally:
            guard.kill(), guard.communicate(), stop(process)

    def page():
        """The milliseconds of one page from the disk, the middle of 200."""
        largest, times, chance = max(here.rglob("*.seg"), key=os.path.getsize), [], random.Random(2)
        evict([str(largest)])
        with open(largest, "rb", buffering=0) as f:
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_RANDOM)
            for _ in range(200):
                at, began = chance.randrange(max(1, os.path.getsize(largest) >> 12)) << 12, clock()
                os.pread(f.fileno(), 4096, at)
                times.append((clock() - began) * 1000)
        return statistics.median(times)

    ask("usual", texts[0])  # The program's own pages would count for the first.
    found = []
    for text in texts:
        found.append({"q": text, **ask("usual", text)})
        if found[-1]["ms"] >= 1400:
            whole = ask("whole", text)
            found[-1] |= {"whole": whole, "cut": whole["answer"] != found[-1]["answer"]}
        write(Path(f"{out}.json"), json.dumps({"head": head, "searches": found}, ensure_ascii=False))
    full = [f.get("whole", f) for f in found]
    ms, cut = sorted(f["ms"] for f in full), [f for f in found if f.get("cut")]
    lines = head + ["", f"{len(found)} usual questions, each with nothing in memory: typical {statistics.median(ms):.0f} ms, slow {ms[int(len(ms) * .95)]:.0f}, longest {ms[-1]:.0f}, all if they may take as long as they need",
        f"typical: {statistics.median(f['bytes'] for f in full) / 1e6:.0f} MB from the disk, {statistics.median(f['pages'] for f in full):.0f} pages missed, {statistics.median(f['in_a_row'] for f in full):.0f} of them by one thread, one after another",
        f"CUT SHORT after 1.5 s: {len(cut)} answers" + (f"; {len([f for f in found if 'whole' in f]) - len(cut)} others took about as long and were whole" if any("whole" in f for f in found) else ""),
        f"one page from the disk takes {page():.3f} ms; a server answers for the first time after {statistics.median(f['until_first'] for f in found):.0f} ms and {statistics.median(f['bytes_until_first'] for f in found) / 1e6:.0f} MB",
        *([f"NOT CLEAN: something of the files stayed in memory before {n} searches"] if (n := sum(not f["clean"] for f in found)) else []),
        "", "ms | MB | pages missed | by one thread | question"]
    lines += [f"{f['ms']:.0f} | {f['bytes'] / 1e6:.0f} | {f['pages']} | {f['in_a_row']} | {g['q']}{', cut short' if g.get('cut') else ''}" for f, g in zip(full, found)]
    write(Path(f"{out}.txt"), "\n".join(lines) + "\n")
    print("\n".join(lines[len(head):]), flush=True)
    for place in copies.values():
        shutil.rmtree(place)


def held(process):
    """The memory of sic's processes in bytes, and what their control group has counted so far."""
    out = dict.fromkeys(("VmPTE", "RssAnon", "RssFile", "VmSwap"), 0)
    for pid in processes(process):
        for name, size in re.findall(r"^(\w+):\s+(\d+) kB", Path(f"/proc/{pid}/status").read_text(), re.M):
            if name in out:
                out[name] += int(size) * 1024
    stat = dict(line.split() for line in next(of_groups("memory.stat", "memory.stat"), "").splitlines())
    back = [int(n) for name, n in stat.items() if name in ("workingset_refault", "workingset_refault_file", "workingset_refault_anon")]
    ended = re.search(r"^oom_kill (\d+)", next(of_groups("memory.events", "memory.oom_control"), ""), re.M)
    return {**out, "refaults": sum(back) if back else None, "oom_kills": int(ended[1]) if ended else None}


def long(server, here, files, asked, minutes, out, head):
    """One client asks it all in turn. What's known is written after every hundred, for this may be ended too."""
    MB = 1 << 20
    lines = head + ["", "searches | MB of page tables | own | of files | swapped out | thousand pages that came back | ended for memory, by the group | sic ended | ms, the middle and the longest"]
    machine.drop(files, sync=True)
    process, client, _ = start(server, str(here), "--experimental-ask")
    guard, pids, notes, ends, took, every = tied(process.pid), processes(process), [], [], [], []
    first, end = held(process), clock() + minutes * 60
    try:
        for i, (kind, place, body) in enumerate(asked, 1):
            if clock() > end or len(ends) == 10:
                break
            total = None
            try:
                ms, total = one(client, place, body)
                took.append(ms)
            except (OSError, http.client.HTTPException, SystemExit) as error:
                ms, total = None, str(error)[:200]
            every.append((kind, body, ms, total))
            if process.poll() is not None:
                guard.kill(), guard.communicate()
                process, client, _ = start(server, str(here), "--experimental-ask")
                guard = tied(process.pid)
            if (now := processes(process)) != pids:
                # The first process starts another for the one that ended, and that may take a moment.
                while len(now) < len(pids) and process.poll() is None:
                    time.sleep(0.05)
                    now = processes(process)
                pids = now
                ends.append((i, kind, body))
            if i % 100 == 0 or i == len(asked):
                now = held(process)
                notes.append({"searches": i, **now, "ends": len(ends), "ms": took})
                back, killed = (now[name] - first[name] if now[name] is not None else None for name in ("refaults", "oom_kills"))
                lines.append(f"{i} | {now['VmPTE'] / MB:.1f} | {now['RssAnon'] / MB:.0f} | {now['RssFile'] / MB:.0f} | {now['VmSwap'] / MB:.0f} | "
                             + ("not told" if back is None else f"{back / 1000:.1f}") + f" | {'not told' if killed is None else killed} | {len(ends)} | "
                             + (f"{summary(took)['p50']:.3g} {max(took):.3g}" if took else "none answered"))
                took = []
                write(Path(f"{out}.txt"), "\n".join(lines) + "\n")
                write(Path(f"{out}.json"), json.dumps({"head": head, "notes": notes, "ends": ends, "searches": every}, ensure_ascii=False))
                print(lines[-1], flush=True)
    finally:
        guard.kill(), guard.communicate(), stop(process)
    lines += ["", f"{len(every)} of {len(asked)} searches, {sum(ms is None for *_, ms, _ in every)} without an answer; "
              + (f"sic ended {len(ends)} times, first at search {ends[0][0]}, {ends[0][1]} {json.dumps(ends[0][2])}" if ends else "sic never ended")]
    write(Path(f"{out}.txt"), "\n".join(lines) + "\n")
    write(Path(f"{out}.json"), json.dumps({"head": head, "notes": notes, "ends": ends, "searches": every}, ensure_ascii=False))
    print(lines[-1], flush=True)
    sys.exit(bool(ends))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("work", type=Path), p.add_argument("sic"), p.add_argument("folder", type=Path), p.add_argument("--within", type=float)
    p.add_argument("--searches", type=int, default=20), p.add_argument("--cold", type=int, default=5), p.add_argument("--back", type=int, default=10_000)
    p.add_argument("--seconds", type=float, default=30), p.add_argument("--people", type=Path)
    p.add_argument("--usual", action="store_true"), p.add_argument("--long", type=int), p.add_argument("--minutes", type=float, default=40)
    a = p.parse_args()
    work, memory = a.work.resolve(), memory_limit()
    if a.within and memory > a.within * (1 << 30) * 1.01:
        raise SystemExit(f"THE LIMIT DOESN'T HOLD: {memory / (1 << 30):.2f} GB may be used, not {a.within:g}. Nothing was copied or searched")
    server, known = program(a.sic, work)
    rested, sample = json.loads((work / "store/at-rest.json").read_text()), sorted(glob.glob(f"{work}/sample/*.ndjson"))
    here, copying = nearer(work / "store", a.folder.resolve())
    files, segments = [str(f) for f in here.rglob("*") if f.is_file()], rested["segments"]
    name = f"searches-{memory / (1 << 30):.3g}GB"
    lines = [f"sic {short(known)}, {rested['documents']:,} papers, {segments} segments, {rested['bytes'] / 1e9:.1f} GB; {processor()}, "
             f"{len(os.sched_getaffinity(0))} cores, {memory / (1 << 30):.3g} GB of memory" + (f"; copied in {copying:.0f} s" if copying else "")]
    try:
        words = dictionaries(files)
        lines.append("what words are looked up in, MB: " + ", ".join(f"{name} {sum(s[name] for s in words) / 1e6:.0f}" for name in DICTIONARY)
                     + f"; the largest segment has {max(sum(s[name] for name in DICTIONARY) for s in words) / 1e6:.0f} of them")
    except SystemExit as unknown:
        words = lines.append(f"what words are looked up in: {unknown}")
    if a.usual:
        print("\n".join(lines), flush=True)
        return usual(server, here, a.folder.resolve(), work / f"usual-{memory / (1 << 30):.3g}GB", lines)
    # In a process of its own, for reading the sample leaves memory taken that's meant for sic.
    with multiprocessing.get_context("spawn").Pool(1) as pool:
        asked = pool.apply(asked_for, (sample, a.long // 25 + 1 if a.long else a.searches, a.people))
    if a.long:
        mixed = [(kind, place, body) for kind, (place, bodies) in asked.items() for body in bodies]
        random.Random(11).shuffle(mixed)
        print("\n".join(lines), flush=True)
        long(server, here, files, mixed[:a.long], a.minutes, work / f"long-{memory / (1 << 30):.3g}GB", lines)
    machine.drop(files, sync=True)
    counters = [opened(1, True), opened(1, False)]

    def counted():
        whole, own = (struct.unpack("Q", os.read(counter, 8))[0] for counter in counters)
        return whole - own

    process, client, _ = start(server, str(here), "--experimental-ask")
    guard, wrongs = tied(process.pid), []
    try:
        many, wrong = totals(client, rested["documents"])
        lines.append(f"totals of {many} types: " + ("all right" if not wrong else "WRONG: " + "; ".join(wrong[:3])))
        wrongs += wrong
        many, wrong = read_back(client, sample, a.back)
        lines.append(f"{many:,} papers read back: " + ("all as they were sent" if not wrong else f"{len(wrong)} DIFFER: {', '.join(wrong[:5])}"))
        wrongs += wrong
    finally:
        guard.kill(), guard.communicate(), stop(process)
    print("\n".join(lines), flush=True)
    found = {}
    for kind, (place, bodies) in asked.items():
        found[kind], end = {"cold": []}, clock() + a.seconds
        for body in bodies[:a.cold]:
            if clock() < end:
                found[kind]["cold"].append(cold(server, here, files, place, body))
    process, client, _ = start(server, str(here), "--experimental-ask")
    guard = tied(process.pid)
    try:
        settle(process, client)
        for kind, (place, bodies) in asked.items():
            for turn in ("first", "again"):
                got, end = [], clock() + a.seconds
                for body in bodies:
                    if clock() > end:
                        break
                    before = counted()
                    took, total = one(client, place, body)
                    got.append((took, total, counted() - before))
                found[kind][turn] = got
            found[kind]["clients"] = together(client.port, bodies * 8, CLIENTS, a.seconds, place)
            found[kind]["asked"] = bodies
    finally:
        guard.kill(), guard.communicate(), stop(process)
    earlier = [path for path in glob.glob(f"{work}/searches-*GB.json") if Path(path).stem != name]
    for path in earlier:
        for kind, other in json.loads(Path(path).read_text())["searches"].items():
            if kind in found and other["asked"] == found[kind]["asked"]:
                wrongs += [f"{kind} {json.dumps(body)}: {x[1]} and {y[1]} in {Path(path).stem}" for body, x, y in zip(found[kind]["asked"], found[kind]["first"], other["first"]) if x[1] != y[1]]
    lines += ["", "milliseconds, the middle and the longest: cold | first | again | 16 clients | MB from the disk when cold, pages missed, and for each segment | million instructions, and for each segment"]

    def pair(took):
        return f"{summary(took)['p50']:.3g} {max(took):.3g}"

    for kind, f in found.items():
        cost = statistics.median(n for *_, n in f["again"]) / 1e6
        pages = statistics.median(c[4] for c in f["cold"])
        # The totals of cold searches have to be those of the others.
        wrongs += [f"{kind} {json.dumps(body)}: {x[1]} cold and {y[1]}" for body, x, y in zip(f["asked"], f["cold"], f["first"]) if x[1] != y[1]]
        lines.append(f"{kind:15} {pair([c[0] for c in f['cold']])} | {pair([t[0] for t in f['first']])} | {pair([t[0] for t in f['again']])} | "
                     f"{f['clients'].get('p50', 0):.3g} {f['clients'].get('max', 0):.3g} | {statistics.median(c[3] for c in f['cold']) / 1e6:.1f} {pages:.0f} {pages / segments:.1f} | {cost:.2f} {cost / segments:.2f}"
                     + (f" | {f['clients']['refused'][:80]}" if "refused" in f["clients"] else "") + (f" | only {len(f['first'])} asked" if len(f["first"]) < len(f["asked"]) else ""))
    openings = [c[2] for f in found.values() for c in f["cold"]]
    lines += ["", f"a server with nothing in memory answers after {pair(openings)} ms",
              f"NOT RIGHT: {len(wrongs)}, for instance {wrongs[0]}" if wrongs else "all totals the same in every turn" + (f", and as in {', '.join(Path(p).stem for p in earlier)}" if earlier else "")]
    write(work / f"{name}.json", json.dumps({"head": lines[0], "dictionaries": words, "searches": found, "faults": wrongs}, ensure_ascii=False))
    write(work / f"{name}.txt", "\n".join(lines) + "\n")
    print("\n".join(lines[4:]), flush=True)
    sys.exit(bool(wrongs))


if __name__ == "__main__":
    main()
