#!/usr/bin/env python3
"""A few searches in the store that all_papers.py loaded, each with nothing of the store in memory and then again: time, bytes, instructions and rounds.

    few_searches.py WORK SIC FOLDER QUESTIONS [--rounds N] [--within GB] [--apart]

QUESTIONS is a JSON list of bodies for /search. The store is copied to FOLDER, on a disk of this computer, as all_searches.py does, unless it's there
already. In each of 5 rounds (--rounds) every search gets a server that has just started with none of the store's files in memory, which is checked. It shows
one page of papers first, as any first search has to read what all need. Then the search is asked, and twice again. The last time counts as the
warm one, as what was read ahead may only have come during the second.
With --apart the store may still have segments to join. A folder data/room in it keeps them as they are, since sic then takes the disk for full.
Searches may take as long as they need: sic's own limit of 1.5 s is lifted, and the result says which would have reached it.

A round of the disk begins with the first read that's sent after something of the round before came back. No rights are needed for that: a process of its own
looks at the counters of the disk all the time. It sees requests that begin and end between two looks as one step, and takes them to end in the order in which
they began, so before anything else it counts reads whose rounds are known. Others on the same disk would count too, so a search during which the
disk wrote, or read over a tenth more than sic, has no rounds. WORK/few-NGB.txt has the middle of the rounds, the .json beside it everything.
"""
import argparse, json, mmap, multiprocessing, os, random, shutil, statistics, struct, sys, time
from pathlib import Path

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "engines")]
from all_searches import missed, nearer
from bench import clock, processes, settle, start, stop
from cold_words import copy, evict, io
from count import opened
from grow import memory_limit, processor
from large import program, short, tied, write

PAGE = 4096


def look(path, asked):
    """Notes each change of the disk's counters until it's asked for them, with the time and how often it looked."""
    counters, rows, looks, last = os.open(path, os.O_RDONLY), [], 0, b""
    while True:
        # Asking the pipe takes longer than a look.
        for _ in range(50):
            now, looks = os.pread(counters, 300, 0), looks + 1
            if now != last:
                rows.append((clock(), now))
                last = now
        if asked.poll():
            if asked.recv() is None:
                return
            asked.send((looks, [(at, *map(int, row.split())) for at, row in rows]))
            rows, looks = [(clock(), last)], 0


class Disk:
    def __init__(self, folder):
        device = os.stat(folder).st_dev
        path = f"/sys/dev/block/{os.major(device)}:{os.minor(device)}/stat"
        self.pipe = None
        if os.path.exists(path):
            context = multiprocessing.get_context("spawn")
            self.pipe, theirs = context.Pipe()
            self.process = context.Process(target=look, args=(path, theirs), daemon=True)
            self.process.start()
            self.since()

    def since(self):
        """What happened since the last time it was asked."""
        if not self.pipe:
            return 0, []
        self.pipe.send(True)
        return self.pipe.recv()

    def rounds(self, began, ended):
        """The rounds in this time, the bytes that the disk read and how many writes ended."""
        time.sleep(0.02)
        _, rows = self.since()
        before = [row for row in rows if row[0] < began][-1:]
        rows = before + [row for row in rows if began <= row[0] <= ended]
        if len(rows) < 2:
            return 0, 0, 0
        count, back, earlier, bytes_read = 0, True, 0, (rows[-1][3] - rows[0][3]) * 512
        # A request that ends is for a moment both among those that ended and those on their way, so only a new highest number of requests is a new one.
        requests = lambda row: row[1] + row[5] + row[9]
        most = requests(rows[0])
        for a, b in zip(rows, rows[1:]):
            done, sent = b[1] + b[5] - a[1] - a[5], requests(b) - most
            most = max(most, requests(b))
            if done > earlier:
                back = True
            earlier = max(0, earlier - done)
            if sent > 0 and back:
                # What's still on its way belongs to the rounds before.
                count, back, earlier = count + 1, False, max(0, b[9] - sent)
        return count, bytes_read, rows[-1][5] - rows[0][5]

    def close(self):
        if self.pipe:
            self.pipe.send(None)


def known(disk, path):
    """How many rounds are counted for 200 pages one after another and for 50 groups of 16 pages, and the milliseconds of one page."""
    pages, chance, times = os.path.getsize(path) // PAGE, random.Random(4), []
    into = mmap.mmap(-1, PAGE)
    f = os.open(path, os.O_RDONLY | os.O_DIRECT)
    disk.since()
    began = clock()
    for _ in range(200):
        at = clock()
        os.preadv(f, [into], chance.randrange(pages) * PAGE)
        times.append((clock() - at) * 1000)
    single = disk.rounds(began, clock())[0]
    os.close(f)
    evict([path])
    f = os.open(path, os.O_RDONLY)
    os.posix_fadvise(f, 0, 0, os.POSIX_FADV_RANDOM)
    began = clock()
    for _ in range(50):
        some = [chance.randrange(pages) * PAGE for _ in range(16)]
        for at in some:
            os.posix_fadvise(f, at, PAGE, os.POSIX_FADV_WILLNEED)
        for at in some:
            os.pread(f, PAGE, at)
    groups = disk.rounds(began, clock())[0]
    os.close(f)
    return single, groups, statistics.median(times)


def counter():
    """The instructions of the servers that are started from now on, without this process. None if this computer doesn't let them be read."""
    try:
        fds = opened(1, True), opened(1, False)
    except SystemExit:
        return None
    whole, own = fds
    return lambda: struct.unpack("Q", os.read(whole, 8))[0] - struct.unpack("Q", os.read(own, 8))[0]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("work", type=Path), p.add_argument("sic"), p.add_argument("folder", type=Path), p.add_argument("questions", type=Path)
    p.add_argument("--rounds", type=int, default=5), p.add_argument("--within", type=float), p.add_argument("--apart", action="store_true")
    a = p.parse_args()
    work, folder, memory, bodies = a.work.resolve(), a.folder.resolve(), memory_limit(), json.loads(a.questions.read_text())
    if a.within and memory > a.within * (1 << 30) * 1.01:
        raise SystemExit(f"THE LIMIT DOESN'T HOLD: {memory / (1 << 30):.2f} GB may be used, not {a.within:g}. Nothing was copied or searched")
    server, version = program(a.sic, work)
    rested = json.loads((work / "store/at-rest.json").read_text())
    here, copying = nearer(work / "store", folder)
    place, out = folder / "few", work / f"few-{memory / (1 << 30):.3g}GB"
    # Only the small files are written anew, so the store itself stays as it is.
    shutil.rmtree(place, ignore_errors=True)
    shutil.copytree(here / "data", place / "data", copy_function=copy)
    # Before the counters are opened, as they count what's started later.
    disk = Disk(place)
    process, client, _ = start(server, str(place))
    guard = tied(process.pid)
    try:
        client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps({"searchCutoffMs": 600_000}))["taskUid"])
        settle(process, None if a.apart else client)
        answers = [client.ask("POST", "/indexes/docs/search", json.dumps({**body, "attributesToRetrieve": ["id"], "showRankingScore": True})) for body in bodies]
    finally:
        guard.kill(), guard.communicate(), stop(process)
    files = [str(f) for f in place.rglob("*") if f.is_file()]
    # What was just copied has to be on the disk, or it's written while something is measured.
    evict(files)
    single, groups, page = known(disk, max(files, key=os.path.getsize))
    seen, began = disk.since()[0], clock()
    time.sleep(1)
    seen = (clock() - began) / max(1, disk.since()[0]) * 1e6
    count = counter()
    head = [f"sic {short(version)}, {rested['documents']:,} papers, {rested['segments']} segments, {rested['bytes'] / 1e9:.1f} GB; {processor()}, "
            f"{len(os.sched_getaffinity(0))} cores, {memory / (1 << 30):.3g} GB of memory" + (f"; copied in {copying:.0f} s" if copying else ""),
            f"one page from the disk takes {page:.3f} ms. Rounds counted: {single} for 200 pages one after another, {groups} for 50 groups of 16; one look at the disk every {seen:.0f} µs"]
    print("\n".join(head), flush=True)

    def ask(client, process, text, body):
        instructions, began = count() if count else 0, clock()
        data = client.send("POST", "/indexes/docs/search", text)
        ended = clock()
        instructions, reply = count() - instructions if count else None, json.loads(data)
        return {"ms": (ended - began) * 1000, "instructions": instructions, "hits": reply["hits"], "total": reply.get("estimatedTotalHits")}, began, ended

    found = [[] for _ in bodies]
    for turn in range(a.rounds):
        for i in ((n + turn) % len(bodies) for n in range(len(bodies))):
            text, clean = json.dumps(bodies[i]), evict(files)
            process, client, _ = start(server, str(place))
            guard = tied(process.pid)
            try:
                client.send("POST", "/indexes/docs/search", json.dumps({"q": "", "limit": 1}))
                time.sleep(0.1)  # What it reads ahead may still be on its way.
                disk.since()
                bytes_before, waited = io(processes(process)), missed(process)
                first, began, ended = ask(client, process, text, bodies[i])
                first["in_a_row"] = max(n - waited.get(thread, 0) for thread, n in missed(process).items())
                rounds, bytes_read, writes = disk.rounds(began, ended)
                first["bytes"] = io(processes(process)) - bytes_before
                alone = disk.pipe and not writes and bytes_read <= first["bytes"] * 1.1 + 100_000
                first |= {"rounds": rounds if alone else None, "disk_bytes": bytes_read, "writes": writes, "clean": clean}
                ask(client, process, text, bodies[i])
                before = io(processes(process))
                again, *_ = ask(client, process, text, bodies[i])
                again["bytes"] = io(processes(process)) - before
            finally:
                guard.kill(), guard.communicate(), stop(process)
            found[i].append({"cold": first, "warm": again, "same": all(x["total"] == answers[i]["estimatedTotalHits"] and len(x["hits"]) == len(answers[i]["hits"]) for x in (first, again))
                             and first["hits"] == again["hits"] == (found[i][0]["cold"]["hits"] if found[i] else first["hits"])})
            write(Path(f"{out}.json"), json.dumps({"head": head, "questions": bodies, "answers": answers, "searches": found}, ensure_ascii=False))
    disk.close()

    def middle(some):
        some = [x for x in some if x is not None]
        return statistics.median(some) if some else None

    columns = [("warm", "ms", 1), ("cold", "ms", 1), ("cold", "bytes", 1e6), ("cold", "rounds", 1), ("cold", "in_a_row", 1), ("warm", "instructions", 1e6), ("cold", "instructions", 1e6)]
    rows = [[middle(s[side][name] and s[side][name] / unit if s[side][name] is not None else None for s in searches) for side, name, unit in columns] for searches in found]
    shown = lambda row: " | ".join("-" if x is None else f"{x:.1f}" if x < 100 else f"{x:.0f}" for x in row)
    every = [s for searches in found for s in searches]
    lines = head + ["", f"The middle of {a.rounds} rounds for each search:", "warm ms | cold ms | cold MB | rounds | pages by one thread | warm million instructions | cold | hits | question"]
    lines += [f"{shown(row)} | {answer['estimatedTotalHits']} | {body.get('q') or body.get('boolean')}" for row, answer, body in zip(rows, answers, bodies)]
    lines += [f"{shown([middle(column) for column in zip(*rows)])} | | typical", ""]
    problems = [(sum(not s["cold"]["clean"] for s in every), "searches with something of the files still in memory"), (sum(not s["same"] for s in every), "searches with ANOTHER ANSWER"),
                (sum(s["warm"]["bytes"] > 0 for s in every), f"repeats that still read from the disk, {max(s['warm']['bytes'] for s in every) / 1e3:.0f} kB at most"), (sum(s["cold"]["rounds"] is None for s in every), "searches without rounds, as others used the disk"),
                (sum(s["cold"]["ms"] >= 1500 for s in every), "searches that sic would have cut short after 1.5 s")]
    lines += [f"{n} of {len(every)} {what}" for n, what in problems if n] or ["all clean, all the same, none over 1.5 s"]
    write(Path(f"{out}.txt"), "\n".join(lines) + "\n")
    print("\n".join(lines[len(head):]), flush=True)
    shutil.rmtree(place)
    sys.exit(bool(problems[1][0]))


if __name__ == "__main__":
    main()
