#!/usr/bin/env python3
"""Loads all of OpenAlex's papers into sic, or a fair part of them, on a disk that couldn't hold them besides the store.

    all_papers.py WORK SIC [--every N] [--files FOLDER [--keep] | --sorted FOLDER] [--cores N] [--fetchers N] [--ahead N] [--room GB] [--memory SIZE]

It downloads the files of OpenAlex's free snapshot in their own order, some 7.5 GB at a time, deals the records of each such group out to packed files
as openalex.py does, sends these to sic and deletes them. --ahead (2) groups wait while one is loaded. The list of the snapshot stays in
WORK/manifest.json, so that a later snapshot doesn't mix with this one.

--every takes only each Nth file, from the second on. The first papers are small, with few abstracts, and the last half has most of the bytes, so the first
files say little about all of them. With 5 it's 93 million papers with the same bytes each as all have, and they change five times as fast along the way.
Files of the snapshot that are in the FOLDER of --files aren't downloaded; with --keep those that are stay there. It has to be on the disk of WORK/papers.

--sorted loads the papers as subject_order/sort.py left them in a FOLDER, in the order it gave them, and downloads nothing. That has to be done with the same --every.
Each file is sent alone, for how many papers an upload has decides how much sic joins after it.

Each time sic starts, and after each group, it notes what the store's manifest says. `trained_for` is how many papers there were when sic last took a new
model: with sorted papers that should stay below how many come first, and `models` should be 1 from then on. Both are needed, for a model can have come and
gone since the last note, and an old one can stay for a while. `tried` of the papers `in_large` segments, of 1.5 million and more, sic at least learned from
before it joined them, and mostly it kept the model it had. The manifest may be some uploads behind: `as_of` is how many papers it knows. What was learned
since then isn't in it, nor is what sic learned and gave up when an upload came. `without_model` papers aren't packed at all yet. `starts` is how often sic was
started so far, and `gathered_seconds` how long the papers took before that. `idle_seconds` is how long sic had nothing to do since the last note, and
`longest_idle` the most of it at once: from the end of the last upload that was there, or from its start, until the next one was there whole. What it joined
in that time counts too, for that's when it learns. A stop ends a pause as well, but one by `kill -9` leaves no note, so what sic waited before that is
missing. It stops when sic broke down, since it doesn't learn again before it's started anew. For its very first model sic only estimates `trained_for`, by the
size of that upload.

sic is only started once the papers of a group and of the next one are there, and gets the first of a group while it works on the last of the one before.
In a pause it would join all it has and learn from that, whatever subjects it is.

If the disk has less than --room (60) GB left, it stops before taking another group. If it's stopped, the same command
goes on: what was downloaded stays, and what sic has taken isn't sent again. Each file of the snapshot has to have as many
records as its manifest says, or it's fetched again, and in the end the store has to have as many papers as all these files together.
`plan` in WORK/store/grow.json names the papers and how they're cut into uploads. A store that was begun with another plan is refused.

In the end it waits until nothing is left to join. WORK/load.txt and WORK/store/grow.json tell how the load went, after each group with what the store
would have for the whole snapshot, by the bytes of the files so far: papers differ too much to go by their number. WORK/sample has 1,000 papers of
each group as they were sent, for all_searches.py. large.py compares versions in the same WORK. WORK/papers may be a link to a folder on another disk.

It needs the internet, Linux and Python 3.8. All 465 million papers are 675 GB to download.
"""
import argparse, calendar, contextlib, glob, gzip, hashlib, http.client, json, multiprocessing, os, random, resource, shutil, signal, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# A process that's started from here also has the folder conformance in its path, with another large.py.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench import clock, disk, end_with, start, stop, to_merge
from grow import Run, load, numbered, taken, write
from large import NEW, OPENALEX, configure, program, short, tied, told_load, written
from openalex import PLACE, chosen, dealt, rules

GROUP = 7_500_000_000
# So much of a sorted batch is read at once.
CHUNK = 8 << 20
# From how many documents on a join learns how to pack them, see index/refit.blood.
LARGE = 1_500_000


def groups(files):
    """The files in groups that are loaded together, of about as many bytes each."""
    out = [[]]
    for file in files:
        if packed(out[-1]) >= GROUP:
            out.append([])
        out[-1].append(file)
    return out


def counted(files):
    return sum(f["meta"]["record_count"] for f in files)


def packed(files):
    return sum(f["meta"]["content_length"] for f in files)


def check_uploads(tasks, groups):
    for group in groups:
        for name in group:
            if tasks.get(name, {}).get("status") != "succeeded":
                raise SystemExit(f"no successful task for upload: {name}")


def gather(group, out, folder, readers):
    """Puts files that were sorted by subject together from their parts. zstd takes such parts one behind the other.

    Within a group the parts of a batch lie side by side, but each file needs some of every batch. On storage that's shared each new place takes
    long, so a batch is read once from front to back, `readers` of them at a time, and each part goes straight to its place in its file."""
    os.makedirs(out)
    files, batches = [], {}
    try:
        for n, given in enumerate(group):
            files.append(os.open(f"{out}/{n:04}.ndjson.zst", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666))
            place = 0
            for batch, at, size in given["pieces"]:
                batches.setdefault(batch, []).append((at, size, files[-1], place))
                place += size

        def carry(batch):
            with open(f"{folder}/{batch:04}.zst", "rb", buffering=CHUNK) as parts:
                for at, size, file, place in sorted(batches[batch]):
                    parts.seek(at)
                    while size:
                        some = parts.read(min(size, CHUNK))
                        if not some:
                            raise OSError(f"batch {batch} is cut short")
                        if os.pwrite(file, some, place) != len(some):
                            raise OSError("no room for the papers")
                        size, place = size - len(some), place + len(some)

        with ThreadPoolExecutor(readers) as pool:
            list(pool.map(carry, batches))
    finally:
        for file in files:
            os.close(file)


def fetch(todo, papers, processes, ahead, kept, keep, sample, arranged):
    """Fills the folder `papers` with one folder for each group, never more than `ahead` besides the one that's being loaded, and `sample` with some of each,
    unless they're sorted: sort.py keeps some of them itself."""
    os.setsid()
    end_with(multiprocessing.parent_process().pid)
    os.nice(10)
    for i, group in todo:
        place, coming = papers / f"{i:04}", papers / f"{i:04}.new"
        while len([p for p in papers.iterdir() if not p.suffix]) > ahead:
            time.sleep(1)
        for left in range(9, -1, -1):
            shutil.rmtree(coming, ignore_errors=True)
            try:
                gather(group, str(coming), arranged, processes) if arranged else dealt(group, counted(group), str(coming), processes, 1, kept, keep)
                break
            except OSError as error:
                print(f"group {i} didn't come: {error}", flush=True)
                if not left:
                    raise
                time.sleep(60)
        # sic knows an upload by the name of its file.
        for file in coming.iterdir():
            file.rename(coming / f"{i:04}-{file.name}")
        chance = random.Random(i)
        if not arranged:
            (sample / f"{i:04}.ndjson").write_bytes(some(chance.choice(sorted(coming.iterdir())), 1000, chance))
        coming.rename(place)


def some(file, count, chance):
    """Papers picked from a packed file, as they stand there. Each has the same chance."""
    with gzip.open(file) as f:
        lines = f.readlines()
    return b"".join(chance.sample(lines, min(count, len(lines))))


def in_manifest(store):
    """What the manifest on the disk says, which may be some uploads behind: of how many papers, how many models their segments have and how many papers are in
    segments without any, how many papers there were when sic last took a new model, and how many are in large segments. Of these `tried` are at least so
    many as sic learned from before a join, whether or not it took the model then."""
    out, models = {"as_of": 0, "models": 0, "without_model": 0, "trained_for": 0, "in_large": 0, "tried": 0}, set()
    for path in store.glob("data/indexes/*/manifest"):
        found = json.loads(path.read_bytes()[:-8])
        pieces, large = found["pieces"], [p for p in found["pieces"] if p["docs"] >= LARGE]
        models |= {(path, p["model"]) for p in pieces if p["model"]}
        out["as_of"] += found["docs"]
        out["without_model"] += sum(p["docs"] for p in pieces if not p["model"])
        out["trained_for"] = max(out["trained_for"], found["trained_for"])
        out["in_large"] += sum(p["docs"] for p in large)
        out["tried"] += sum(min(p["docs"], p["fitted"]) for p in large)
    return {**out, "models": len(models)}


def moment(text):
    """The seconds since 1970 of a time that sic tells."""
    return calendar.timegm(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S")) + float(f"0{text[19:-1]}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("work", type=Path), p.add_argument("sic"), p.add_argument("--every", type=int)
    p.add_argument("--files", type=Path), p.add_argument("--keep", action="store_true"), p.add_argument("--sorted", type=Path)
    p.add_argument("--cores", type=int, default=16), p.add_argument("--fetchers", type=int, default=12), p.add_argument("--ahead", type=int, default=2)
    p.add_argument("--room", type=float, default=60), p.add_argument("--memory", default="2GiB")
    a = p.parse_args()
    if a.keep and not a.files:
        p.error("--keep needs --files")
    if a.ahead < 2:
        p.error("--ahead has to be 2 at least: a group is only done once the next upload was sent, and that may be from the second one after it")
    if a.sorted and a.files:
        p.error("sorted papers don't need --files")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("ended from outside; the same command goes on"))
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:a.cores])
    cores, work = len(os.sched_getaffinity(0)), a.work.resolve()
    store, papers, sample = work / "store", work / "papers", work / "sample"
    [p.mkdir(parents=True, exist_ok=True) for p in (store, papers, sample, *([a.files] if a.files else []))]
    if not (work / "manifest.json").exists():
        with urllib.request.urlopen(PLACE + "data/jsonl/works/manifest.json") as f:
            write(work / "manifest.json", f.read().decode())
    listed = json.loads((work / "manifest.json").read_text())
    files = chosen(listed)
    # So many times the bytes of the files so far are those of the whole snapshot.
    share = lambda some: packed(files) / packed(some)
    picked, (server, known) = chosen(listed, a.every), program(a.sic, work)
    if a.sorted:
        cut = json.loads((a.sorted / "plan.json").read_text())
        if sorted(cut["order"]) != list(range(len(cut["files"]))) or counted(cut["files"]) != counted(picked):
            raise SystemExit("other papers were sorted than these: --every has to be the same")
        if cut.get("rules") != rules(listed):
            raise SystemExit(f"{a.sorted} was sorted from another snapshot or by other rules ({cut.get('rules', 'it has none')}) than now ({rules(listed)}): sort into a new folder")
        picked = [cut["files"][i] for i in cut["order"]]
    whole = groups(picked)
    expected = counted(picked)
    names = [[f"{i:04}-{n:04}.ndjson.zst" for n in range(len(group))] if a.sorted else
             [f"{i:04}-{n:04}.ndjson.gz" for n in range(max(1, counted(group) // 100_000))] for i, group in enumerate(whole)]
    print(f"snapshot of {listed['date']}: {sum(map(len, whole)):,} files, {sum(map(counted, whole)):,} records, "
          f"{sum(map(packed, whole)) / 1e9:.1f} GB packed, {len(whole)} groups", flush=True)
    # A group has all its files open while it's put together.
    may_open = min(65536, resource.getrlimit(resource.RLIMIT_NOFILE)[1])
    resource.setrlimit(resource.RLIMIT_NOFILE, (may_open, may_open))
    if may_open < max(map(len, names)) + a.fetchers + 100:
        raise SystemExit(f"only {may_open} files may be open at once, too few for a group of {max(map(len, names))}")
    # A store tells its uploads apart by their numbers only. Those of another plan would count as sent.
    plan = f"{expected:,} papers in {sum(map(len, names)):,} uploads, {hashlib.sha256(json.dumps([rules(listed), names, whole]).encode()).hexdigest()[:16]}"
    run = Run(str(store))
    state = run.state
    begun = state.get("plan")
    if (store / "data").exists() and begun != plan:
        raise SystemExit(f"{store} was begun with another plan ({begun or 'it has no name'}) than this ({plan}): load into a new WORK")
    rested = store / "at-rest.json"
    if rested.exists() and (work / "load.txt").exists():
        saved = json.loads(rested.read_text())
        if saved["documents"] != expected or saved.get("succeeded") != sum(map(len, names)):
            raise SystemExit("the saved load doesn't account for every file and paper")
    else:
        for name in ("starts", "loaded", "files", "packed"):
            state.setdefault(name, 0)
        state["starts"] += 1
        state["plan"] = plan
        run.save()
        # A power cut can leave a sorted group with all its names but only part of its contents.
        for path in papers.iterdir():
            if path.suffix or int(path.name) < state["loaded"] or a.sorted or begun != plan:
                shutil.rmtree(path)
        for file in a.sorted.glob("*.ndjson") if a.sorted else ():
            shutil.copy(file, sample)
        # The group that's loaded, those that wait and the one before, which is being deleted, are there at once. The store has --room besides if it's on that disk.
        # Once there is one, only `coming` looks there: sic has to run before what a join left that was killed is gone.
        beside = papers.stat().st_dev == store.stat().st_dev
        if state["loaded"] < len(whole) and not (beside and (store / "data").exists()):
            sizes = [0 if (papers / f"{i:04}").exists() else sum(n for f in group for _, _, n in f["pieces"]) if a.sorted else packed(group) for i, group in enumerate(whole)]
            most = max(sum(sizes[i:i + a.ahead + 2]) for i in range(max(0, state["loaded"] - 1), len(whole))) + beside * a.room * 1e9
            if shutil.disk_usage(papers).free < most:
                raise SystemExit(f"{papers} has {shutil.disk_usage(papers).free / 1e9:.1f} GB free, and the papers of {a.ahead + 2} groups need {most / 1e9:.1f} GB with --room")
        todo = [(i, group) for i, group in enumerate(whole) if i >= state["loaded"] and not (papers / f"{i:04}").exists()]
        fetching = NEW.Process(target=fetch, args=(todo, papers, a.fetchers, a.ahead, a.files and str(a.files.resolve()), a.keep, sample, a.sorted and str(a.sorted.resolve())))
        # Besides itself it ends what it began, for which it has a group of its own.
        guard = None

        def arrived(i):
            """The files of a group, once it's here."""
            here = papers / f"{i:04}"
            while not here.exists():
                if fetching.exitcode is not None and not here.exists():
                    raise SystemExit("the papers didn't come: the same command tries again")
                time.sleep(0.2)
            dealt_out = sorted(map(str, here.iterdir()), key=numbered)
            if list(map(os.path.basename, dealt_out)) != names[i]:
                raise SystemExit(f"group {i} has the wrong files")
            if a.sorted:
                for path, given in zip(dealt_out, whole[i]):
                    if os.path.getsize(path) != sum(size for _, _, size in given["pieces"]):
                        raise SystemExit(f"{path} doesn't match the sorted plan")
            return dealt_out

        def coming():
            for i in range(state["loaded"], len(whole)):
                if shutil.disk_usage(work).free < a.room * 1e9:
                    return
                yield from arrived(i)

        left, waits, free, deleting = [set(group) for group in names], [], 0.0, None

        def note(what, **more):
            run.note(what, starts=state["starts"], idle_seconds=round(sum(waits), 1), longest_idle=round(max(waits, default=0), 1), **in_manifest(store), **more)
            waits.clear()

        def done(name):
            """Notes each group that sic has all of. By then it works on the next one."""
            nonlocal free, deleting
            waits.append(max(0, moment(tasks[name]["enqueuedAt"]) - free))
            free = max(free, moment(tasks[name]["finishedAt"]))
            left[int(name.split("-")[0])].remove(name)
            while state["loaded"] < len(whole) and not left[state["loaded"]]:
                i = state["loaded"]
                here = papers / f"{i:04}"
                with run.lock:
                    state["loaded"], state["files"] = i + 1, state["files"] + len(names[i])
                    state["packed"] += sum(f.stat().st_size for f in here.iterdir())
                    run.save()
                # It has several gigabytes. Only one is deleted at a time, or there could be more at once than were reckoned with.
                if deleting:
                    deleting.join()
                deleting = threading.Thread(target=shutil.rmtree, args=(here.rename(here.with_suffix(".gone")),))
                deleting.start()
                so_far = [f for g in whole[:i + 1] for f in g]
                note(f"{packed(so_far) / 1e9:.1f} GB of files", of_all=share(so_far))
                # Then sic packs all that comes like what it knows, until it's started anew.
                if run.crashed or "Merging segments:" in (store / "log").read_text(errors="replace"):
                    raise SystemExit("sic broke down or couldn't join, and may have stopped learning: the same command goes on. WORK/store/log says more until then")

        try:
            fetching.start()
            guard = tied(-fetching.pid)
            # Whenever sic has nothing to do it joins what it has, however much that is, and learns from it. So it only starts once nothing keeps it waiting:
            # of the first group little may be left to send.
            began = clock()
            for i in range(state["loaded"], min(state["loaded"] + 2, len(whole))):
                arrived(i)
            gathered = round(clock() - began, 1)
            # After a stop two uploads may be waiting. As one batch they would count as one upload with the papers of both.
            process, client, _ = start(server, str(store), "--max-indexing-memory", a.memory, "--max-indexing-threads", str(cores),
                                       "--experimental-max-number-of-batched-tasks", "1", tied=True)
            free = time.time()
            try:
                configure(client, OPENALEX)
                # Opening the store reclaims an interrupted join's files before the space check.
                to_merge(client)
                run.watch(process, client.port, sys.maxsize)
                tasks = taken(client)
                check_uploads(tasks, names[:state["loaded"]])
                note("started", gathered_seconds=gathered)
                try:
                    load(process, client, coming(), tasks, done)
                    if state["loaded"] < len(whole):
                        raise SystemExit(f"less than {a.room:.0f} GB left: {state['loaded']} of {len(whole)} groups are loaded")
                except BaseException:
                    # No upload will end the pause that sic may be in. If its newest task is over, it has nothing to do.
                    with contextlib.suppress(OSError, http.client.HTTPException, SystemExit):
                        last = client.ask("GET", "/tasks?limit=1")["results"][0]["finishedAt"]
                        waits.append(max(0, time.time() - moment(last)) if last else 0)
                        note("stopped")
                    raise
                check_uploads(taken(client), names)
                note("all can be searched")
                count = run.rest(process, client, expected)
                if "Merging segments:" in (store / "log").read_text(errors="replace"):
                    raise SystemExit("a join failed during the final wait")
                found = {"written by": short(known), "documents": count, "bytes": disk(str(store)), "succeeded": sum(map(len, names)),
                         "segments": len(glob.glob(f"{store}/data/indexes/*/*.seg")), "records": expected, **in_manifest(store)}
                of_all = share([f for g in whole for f in g])
            finally:
                run.end()
                for name, n in written(process).items():
                    state[name] = state.get(name, 0) + n
                run.save()
                stop(process)
        finally:
            if guard:
                guard.communicate()
            if fetching.pid:
                fetching.kill()
                fetching.join()
        write(work / "load.txt", told_load(found, state, state["files"], state["packed"], cores) + f"\n\nat rest, for the whole snapshot by the bytes of its files: {found['bytes'] * of_all / 1e9:.0f} GB\n"
            f"{found['models']} models, the last one taken when there were {found['trained_for'] / 1e6:.2f} million papers\n"
            f"nothing to do for {sum(m.get('idle_seconds', 0) for m in state['marks']):.1f} s while loading, at most {max(m.get('longest_idle', 0) for m in state['marks']):.1f} s at once\n"
            f"all {found['succeeded']:,} uploads succeeded, {count:,} papers as expected, no join pending\n")
        write(rested, json.dumps(found))
    print((work / "load.txt").read_text(), flush=True)


if __name__ == "__main__":
    main()
