#!/usr/bin/env python3
"""Compare two releases on cold and warm one-word searches. Linux, no root.

    python3 bench/cold_words.py STORE WORK BEFORE AFTER [--questions FILE] [--turns N] [--random LIBRARY]

STORE is the stopped OpenAlex database with the docs index. Run only while nobody
else uses its files. WORK must be on the same disk. Both servers open private copies
with immutable segments linked, so evict the files before *each* start. Record
what opening the index brings in separately. Resume with the same arguments.

With --random the system reads only the pages that a search asks for, not those around them: then the major
faults are what it waited for, and the MB what it needed. LIBRARY is made of the lines in cold.py if it isn't there,
which takes a C compiler.
"""
import argparse, bisect, collections, hashlib, json, mmap, os, re, shutil, signal, statistics, struct, subprocess, tempfile, time
from contextlib import ExitStack
from pathlib import Path
from bench import processes, start, stop
from cold import SHIM, Store, Watch, machine, resident, rounds
from count import opened
from once import copy

PAGE = mmap.PAGESIZE
BLOCK = ("block:block_rq_issue", "block:block_rq_complete")


def save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(value)
    tmp.replace(path)


def io(pids):
    return sum(int(dict(line.split(": ") for line in Path(f"/proc/{p}/io").read_text().splitlines())["read_bytes"]) for p in pids)


def faults(pids):
    # The last ')' ends field 2, even for a process name that contains ')'.
    return sum(int(Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[9]) for p in pids)


def counters(stack):
    """Include the server and subtract the client, as in count.py."""
    fds = []
    for inherit in (True, False):
        fds.append(opened(1, inherit))
        stack.callback(os.close, fds[-1])

    def read():
        a, b = (struct.unpack("Q", os.read(fd, 8))[0] for fd in fds)
        return a - b
    return read


def evict(files):
    for i in range(5):
        machine.drop(files, sync=i == 0)
        if not any(1 in resident(p) for p in files):
            return True
        time.sleep(.05)
    return False


def extents(files):
    """Physical sectors of these files only. Some file systems hide their addresses."""
    found = []
    for path in files:
        st = os.stat(path)
        dev = f"{os.major(st.st_dev)},{os.minor(st.st_dev)}"
        lines = subprocess.check_output(["filefrag", "-v", "-b512", path], text=True, stderr=subprocess.DEVNULL)
        total = 0
        for line in lines.splitlines():
            m = re.match(r"^\s*\d+:\s*\d+\.\.\s*\d+:\s*(\d+)\.\.\s*(\d+):", line)
            if m:
                a, b = map(int, m.groups())
                if not a or b < a:
                    return []
                found.append((dev, a, b + 1))
                total += b + 1 - a
        if total * 512 < st.st_size:
            return []
    return sorted(found)


def device_rounds(events, areas, begin, end, size):
    """The system can queue reads on a worker. Match the sectors to the files, then check all bytes came back."""
    reads, balance = [], collections.Counter()
    for t, _, back, dev, sector, length in events:
        if not begin <= t <= end:
            continue
        i = bisect.bisect(areas, (dev, sector + 1)) - 1
        if i < 0 or areas[i][0] != dev or sector + length > areas[i][2]:
            continue
        reads.append((t, 0, back, dev, sector, length))
        balance[dev, sector] += -1 if back else 1
        balance[dev, sector + length] += 1 if back else -1
    if not reads or any(balance.values()) or sum(n * 512 for _, _, back, _, _, n in reads if back) != size:
        return None
    return rounds(reads, {0})


def probe(work, store):
    """Require an observable change on a disposable file. A successful advice call alone proves nothing."""
    found = {}

    def check(name, test):
        try:
            result = test()
        except (OSError, subprocess.SubprocessError, SystemExit, ValueError, KeyError):
            result = False
        found[name] = bool(result)
        print(name, "available" if found[name] else "unavailable", flush=True)
        return result

    def perf(*args):
        return subprocess.run(["perf", "stat", *args, "--", "true"], capture_output=True, timeout=10).returncode == 0

    with ExitStack() as stack:
        check("instructions", lambda: counters(stack))
    check("perf stat", lambda: perf("-e", "instructions:u"))
    check("read_bytes", lambda: io(["self"]) >= 0)
    check("major faults", lambda: faults(["self"]) >= 0)
    check("io.stat", lambda: "rbytes=" in Path("/sys/fs/cgroup/io.stat").read_text())
    check("block requests", lambda: perf("-a", "-e", ",".join(BLOCK)))
    check("process bios", lambda: perf("-e", "block:block_bio_queue"))
    check("filemap", lambda: perf("-e", "filemap:mm_filemap_add_to_page_cache"))
    with tempfile.NamedTemporaryFile(dir=work) as f:
        f.write(os.urandom(16 * PAGE))
        f.flush()
        os.fsync(f.fileno())
        check("filefrag", lambda: extents([f.name]))
        check("mincore", lambda: resident(f.name).count(1) == 16)
        check("cachestat", lambda: machine.cached(f.fileno()) == 16 * PAGE)
        check("eviction", lambda: found["mincore"] and evict([f.name]))
    areas = check("device rounds", lambda: found["block requests"] and found["filefrag"]
                  and found["read_bytes"] and extents(store.starts))
    return found, areas


def answer(reply, limit):
    # Nothing in a reply says that the search ran out of time, but then it took at least as long as the index allows.
    if "hits" not in reply or reply["processingTimeMs"] >= limit:
        raise SystemExit("The server may not have finished the search.")
    data = {k: v for k, v in reply.items() if k not in ("processingTimeMs", "requestUid")}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def trial(store, work, program, q, available, library):
    with ExitStack() as stack:
        folder = stack.enter_context(tempfile.TemporaryDirectory(dir=work))
        shutil.copytree(store.folder, folder + "/data", copy_function=copy)
        cold = available["eviction"] and evict(store.starts)
        counter = counters(stack) if available["instructions"] else lambda: 0
        if library:
            os.environ["LD_PRELOAD"] = str(library)
        try:
            process, client, _ = start(str(program), folder, "--log-level", "ERROR")
        finally:
            os.environ.pop("LD_PRELOAD", None)
        stack.callback(stop, process)
        docs = client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]
        limit = client.ask("GET", "/indexes/docs/settings/search-cutoff-ms")
        limit = 1500 if limit is None else limit
        pids = processes(process)
        if client.connection:
            stack.callback(client.connection.close)
        before = store.cached() if cold else None
        body = json.dumps({"limit": 20, "showRankingScore": True, **q})
        def measure():
            read = io(pids) if available["read_bytes"] else 0
            missed = faults(pids) if available["major faults"] else 0
            began = time.monotonic()
            n = counter()
            reply = client.ask("POST", "/indexes/docs/search", body)
            instructions = counter() - n
            return dict(answer=answer(reply, limit), hits=reply["estimatedTotalHits"], start=began, end=time.monotonic(),
                        instructions=instructions if available["instructions"] else None,
                        read=io(pids) - read if available["read_bytes"] else None,
                        faults=faults(pids) - missed if available["major faults"] else None)

        first = measure()
        time.sleep(.05)
        first["end"] = time.monotonic()
        pages = (store.cached() - before) if cold else None
        warm = [measure() for _ in range(3)]
        if any(row["answer"] != first["answer"] for row in warm):
            raise SystemExit(f"Warm answer differs for {q}")
        clean = [r["instructions"] for r in warm[1:] if r["instructions"] and not r["read"] and r["faults"] == 0]
        return dict(documents=docs, cold=cold, opened=before, pages=pages, first=first, warm=warm, best=min(clean, default=None))


def finish(work, questions, runs, available, turns, library):
    def median(rows):
        values = list(rows)
        return statistics.median(values) if all(v is not None for v in values) else None
    def show(pair, divisor=1):
        return "/".join("-" if v is None else f"{v / divisor:.3g}" for v in pair)

    complete = all(r["cold"] for r in runs.values())
    opening = [median(sum(r["opened"].values()) * PAGE if r["cold"] else None for (_, _, side), r in runs.items() if side == i) for i in range(2)]
    missing = ", ".join(k for k, ok in available.items() if not ok)
    lines = [f"{next(iter(runs.values()))['documents']:,} records. {turns} alternating pairs{', without reading around' if library else ''}, full replies matched.",
             f"Unavailable: {missing or 'none'}. Median MB on opening {show(opening, 1e6)}.",
             "Query, hits, then before/after MB, major faults, device rounds, first and warm M instructions."]
    lines.append(("Cold starts verified." if complete else "Not all starts were cold.") + " Missing or incomplete counts shown as -.")
    largest = (0, None)
    for j, q in enumerate(questions):
        sides = [[runs[t, j, i] for t in range(turns)] for i in range(2)]
        first = [[row["first"] if row["cold"] else {} for row in side] for side in sides]
        fields = [show([median(r.get(k) for r in side) for side in first], divisor) for k, divisor in
                  (("read", 1e6), ("faults", 1), ("rounds", 1), ("instructions", 1e6))]
        warm = [median(r["best"] for r in side) for side in sides]
        if all(warm) and warm[1] / warm[0] - 1 > largest[0]:
            largest = warm[1] / warm[0] - 1, q["q"]
        lines.append(" ".join([repr(q["q"]), str(sides[0][0]["first"]["hits"]), *fields, show(warm, 1e6)]))
    if largest[1]:
        lines.append(f"Largest warm rise {largest[1]} {largest[0]:.2%}.")
    result = "\n".join(lines)
    if len(result) > 1899:
        raise SystemExit("The summary is too long.")
    save(work / "summary.txt", result + "\n")
    print(result, flush=True)


def main():
    deadline = time.monotonic() + 24 * 60
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("store", "work", "before", "after"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--questions", type=Path, default=Path(__file__).with_suffix(".json"))
    parser.add_argument("--turns", type=int, default=6), parser.add_argument("--random", type=Path)
    args = parser.parse_args()
    source, work = args.store.resolve(), args.work.resolve()
    if source == work or source in work.parents or not (source / "indexes/0").is_dir():
        parser.error("Use a stopped store and a separate work directory.")
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    work.mkdir(parents=True, exist_ok=True)
    programs = args.before.resolve(), args.after.resolve()
    library = args.random and args.random.resolve()
    if library and not library.exists():
        subprocess.run(["cc", "-shared", "-fPIC", "-O1", "-x", "c", "-o", library, "-"], input=SHIM, text=True, check=True)
    questions = json.loads(args.questions.read_text())
    store = Store(str(source))
    store.starts = {p: v for p, v in store.starts.items() if p.endswith((".seg", ".part"))}
    if not store.starts or (source / "indexes/0/joining").exists():
        raise SystemExit("Expected a settled store.")
    config = dict(programs=[hashlib.sha256(p.read_bytes()).hexdigest() for p in programs], questions=questions, random=bool(library),
                  files=[[os.path.relpath(p, source), os.path.getsize(p), os.stat(p).st_mtime_ns] for p in sorted(store.starts)])
    manifest = work / "inputs.json"
    if manifest.exists() and json.loads(manifest.read_text()) != config:
        raise SystemExit("Inputs changed. Choose a new work directory.")
    save(manifest, json.dumps(config))
    available, areas = probe(work, store)
    save(work / "probe.json", json.dumps(available))
    runs, answers, documents = {}, {}, set()
    for t in range(args.turns):
        watch = None
        pending = []
        try:
            for offset in range(len(questions)):
                j = (offset + t) % len(questions)
                for side in (t % 2, 1 - t % 2):
                    path = work / f"{t}-{j}-{side}.json"
                    if path.exists():
                        r = json.loads(path.read_text())
                    else:
                        if time.monotonic() >= deadline:
                            raise SystemExit("Stopped at the time limit. Run again to resume.")
                        if available["device rounds"] and watch is None:
                            watch = Watch("-e", BLOCK[0], "-e", BLOCK[1])
                        r = trial(store, work, programs[side], questions[j], available, library)
                        save(path, json.dumps(r))
                        if watch:
                            pending.append((path, r["first"], r))
                    runs[t, j, side] = r
                    documents.add(r["documents"])
                    if len(documents) != 1 or answers.setdefault(j, r["first"]["answer"]) != r["first"]["answer"]:
                        raise SystemExit(f"Different answers on turn {t + 1} for {questions[j]}")
            if watch:
                try:
                    events = watch.reads()
                    for path, row, r in pending:
                        row["rounds"] = device_rounds(events, areas, row["start"], row["end"], row["read"])
                        save(path, json.dumps(r))
                except (OSError, subprocess.SubprocessError, ValueError, IndexError):
                    available["device rounds"] = False
        finally:
            if watch:
                watch.close()
    save(work / "probe.json", json.dumps(available))
    finish(work, questions, runs, available, args.turns, library)


if __name__ == "__main__":
    def end(*_):
        raise SystemExit("Stopped. Run again to resume.")
    for sig in (signal.SIGALRM, signal.SIGTERM):
        signal.signal(sig, end)
    signal.alarm(25 * 60 - 10)
    main()
