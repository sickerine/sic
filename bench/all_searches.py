#!/usr/bin/env python3
"""Searches the store that all_papers.py loaded, in as much memory as this process is given, and reads papers back.

    all_searches.py WORK SIC FOLDER [--within GB] [--searches N] [--cold N] [--back N] [--seconds N] [--people FILE]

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
Totals are kept for each search, so that runs with other memory can be compared: where they differ from an earlier run in WORK, it says so and ends with 1.

WORK/searches-NGB.txt has less than 6,000 characters, the .json beside it every search. It needs Linux and Python 3.8.
"""
import argparse, glob, json, os, random, shutil, statistics, struct, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "engines")]
import machine
from bench import clock, processes, settle, start, stop, summary
from count import opened
from grow import memory_limit, processor, together
from large import OPENALEX, kinds, program, short, tied, write

CLIENTS = 16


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


def totals(client, papers):
    """What's wrong with the totals of all types."""
    def count(filter):
        return client.ask("POST", "/indexes/docs/search", json.dumps({"q": "", "filter": filter, "limit": 0}))["estimatedTotalHits"]

    types = client.ask("POST", "/indexes/docs/search", json.dumps({"q": "", "facets": ["type"], "limit": 0}))["facetDistribution"]["type"]
    wrong = [f"{name}: {n:,} counted, {got:,} by the filter" for name, n in types.items() if (got := count(f"type = '{name}'")) != n]
    if (all_of_them := sum(types.values()) + count("type NOT EXISTS OR type IS NULL")) != papers:
        wrong.append(f"all types have {all_of_them:,} papers, the store {papers:,}")
    return len(types), wrong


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
    """A search in a server that has just started, and how many bytes came from the disk for both."""
    machine.drop(files, sync=False)
    process, client, opening = start(server, str(here), "--experimental-ask")
    try:
        took, total = one(client, place, body)
        read = sum(int(dict(line.split(": ") for line in Path(f"/proc/{pid}/io").read_text().splitlines())["read_bytes"]) for pid in processes(process))
        return took, total, opening * 1000, read
    finally:
        stop(process)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("work", type=Path), p.add_argument("sic"), p.add_argument("folder", type=Path), p.add_argument("--within", type=float)
    p.add_argument("--searches", type=int, default=20), p.add_argument("--cold", type=int, default=5), p.add_argument("--back", type=int, default=10_000)
    p.add_argument("--seconds", type=float, default=30), p.add_argument("--people", type=Path)
    a = p.parse_args()
    work, memory = a.work.resolve(), memory_limit()
    if a.within and memory > a.within * (1 << 30) * 1.01:
        raise SystemExit(f"THE LIMIT DOESN'T HOLD: {memory / (1 << 30):.2f} GB may be used, not {a.within:g}. Nothing was copied or searched")
    server, known = program(a.sic, work)
    rested, sample = json.loads((work / "store/at-rest.json").read_text()), sorted(glob.glob(f"{work}/sample/*.ndjson"))
    here, copying = nearer(work / "store", a.folder.resolve())
    files, segments, asked = [str(f) for f in here.rglob("*") if f.is_file()], rested["segments"], asked_for(sample, a.searches, a.people)
    name = f"searches-{memory / (1 << 30):.3g}GB"
    lines = [f"sic {short(known)}, {rested['documents']:,} papers, {segments} segments, {rested['bytes'] / 1e9:.1f} GB; {processor()}, "
             f"{len(os.sched_getaffinity(0))} cores, {memory / (1 << 30):.3g} GB of memory" + (f"; copied in {copying:.0f} s" if copying else "")]
    machine.drop(files, sync=True)
    counters = [opened(1, True), opened(1, False)]

    def counted():
        whole, own = (struct.unpack("Q", os.read(counter, 8))[0] for counter in counters)
        return whole - own

    process, client, _ = start(server, str(here), "--experimental-ask")
    guard, faults = tied(process.pid), []
    try:
        many, wrong = totals(client, rested["documents"])
        lines.append(f"totals of {many} types: " + ("all right" if not wrong else "WRONG: " + "; ".join(wrong[:3])))
        faults += wrong
        many, wrong = read_back(client, sample, a.back)
        lines.append(f"{many:,} papers read back: " + ("all as they were sent" if not wrong else f"{len(wrong)} DIFFER: {', '.join(wrong[:5])}"))
        faults += wrong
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
                faults += [f"{kind} {json.dumps(body)}: {x[1]} and {y[1]} in {Path(path).stem}" for body, x, y in zip(found[kind]["asked"], found[kind]["first"], other["first"]) if x[1] != y[1]]
    lines += ["", "milliseconds, the middle and the longest: cold | first | again | 16 clients | MB from the disk when cold | million instructions, and for each segment"]

    def pair(took):
        return f"{summary(took)['p50']:.3g} {max(took):.3g}"

    for kind, f in found.items():
        cost = statistics.median(n for *_, n in f["again"]) / 1e6
        # The totals of cold searches have to be those of the others.
        faults += [f"{kind} {json.dumps(body)}: {x[1]} cold and {y[1]}" for body, x, y in zip(f["asked"], f["cold"], f["first"]) if x[1] != y[1]]
        lines.append(f"{kind:15} {pair([c[0] for c in f['cold']])} | {pair([t[0] for t in f['first']])} | {pair([t[0] for t in f['again']])} | "
                     f"{f['clients'].get('p50', 0):.3g} {f['clients'].get('max', 0):.3g} | {statistics.median(c[3] for c in f['cold']) / 1e6:.1f} | {cost:.2f} {cost / segments:.2f}"
                     + (f" | {f['clients']['refused'][:80]}" if "refused" in f["clients"] else "") + (f" | only {len(f['first'])} asked" if len(f["first"]) < len(f["asked"]) else ""))
    openings = [c[2] for f in found.values() for c in f["cold"]]
    lines += ["", f"a server with nothing in memory answers after {pair(openings)} ms",
              f"NOT RIGHT: {len(faults)}, for instance {faults[0]}" if faults else "all totals the same in every turn" + (f", and as in {', '.join(Path(p).stem for p in earlier)}" if earlier else "")]
    write(work / f"{name}.json", json.dumps({"head": lines[0], "searches": found, "faults": faults}, ensure_ascii=False))
    write(work / f"{name}.txt", "\n".join(lines) + "\n")
    print("\n".join(lines[3:]), flush=True)
    sys.exit(bool(faults))


if __name__ == "__main__":
    main()
