#!/usr/bin/env python3
"""Loads all of OpenAlex's papers into sic, or as many as asked for, on a disk that couldn't hold them besides the store.

    all_papers.py WORK SIC [--records N] [--cores N] [--fetchers N] [--ahead N] [--room GB] [--memory SIZE] [--near FOLDER]

It downloads the files of OpenAlex's free snapshot in an order dealt by chance, some 5 million records at a time, deals their records out to
packed files as openalex.py does, sends these to sic and deletes them. --ahead (2) such groups wait while one is loaded. The list of the
snapshot stays in WORK/manifest.json, so that a later snapshot doesn't mix with this one.

If the disk has less than --room (60) GB left, it loads no further group and goes on as if all were there. If it's stopped, the same command
goes on: what was downloaded stays, and what sic has taken isn't sent again. Each file of the snapshot has to have as many
records as its manifest says, or it's fetched again, and in the end the store has to have as many papers as all these files together.

In the end it waits until nothing is left to join. WORK/load.txt and WORK/store/grow.json tell how the load went, WORK/searches.txt how long
searches take. large.py compares versions in the same WORK. WORK/papers may be a link to a folder on another disk.
With --near the finished store is copied to FOLDER and searched there, for a WORK on a disk that's shared with other machines and slow to
answer. That needs 10 GB more than the store has; if they aren't free, it ends with 1 and neither copies nor searches.

It needs the internet, Linux and Python 3.8. All 465 million papers are 675 GB to download.
"""
import argparse, glob, json, os, random, shutil, signal, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# A process that's started from here also has the folder conformance in its path, with another large.py.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench import create, disk, questions, settle, start, stop, to_merge
from grow import Run, load, numbered, processor, search
from large import NEW, OPENALEX, index_settings, kinds, program, short, tied, told_load, write, written
from openalex import PLACE, dealt

GROUP = 5_000_000


def groups(listed, records):
    """The files of the snapshot, or the first of them that have so many records, in groups that are loaded together."""
    files = [f for f in listed["files"] if f["meta"]["record_count"]]
    random.Random(7).shuffle(files)
    out, group, total = [], [], 0
    for file in files:
        if records and total >= records:
            break
        group.append(file)
        total += file["meta"]["record_count"]
        if counted(group) >= GROUP:
            out.append(group)
            group = []
    return out + [group] if group else out


def counted(files):
    return sum(f["meta"]["record_count"] for f in files)


def fetch(todo, papers, processes, ahead):
    """Fills the folder `papers` with one folder for each group, never more than `ahead` besides the one that's being loaded."""
    os.setsid()
    os.nice(10)
    for i, group in todo:
        place, coming = papers / f"{i:04}", papers / f"{i:04}.new"
        while len([p for p in papers.iterdir() if p.suffix != ".new"]) > ahead:
            time.sleep(1)
        for left in range(9, -1, -1):
            shutil.rmtree(coming, ignore_errors=True)
            try:
                dealt(group, counted(group), str(coming), processes, 1)
                break
            except OSError as error:
                print(f"group {i} didn't come: {error}", flush=True)
                if not left:
                    raise
                time.sleep(60)
        # sic knows an upload by the name of its file.
        for file in coming.iterdir():
            file.rename(coming / f"{i:04}-{file.name}")
        coming.rename(place)


def nearer(store, folder):
    """Copies the store to the folder and returns where it is, and in how many seconds it came."""
    here, began = folder / "store", time.time()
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
    if short := [str(f) for f in files if (here / f).stat().st_size != (store / f).stat().st_size]:
        raise SystemExit(f"not copied whole: {', '.join(short)}")
    return here, time.time() - began


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("work", type=Path), p.add_argument("sic"), p.add_argument("--records", type=int)
    p.add_argument("--cores", type=int, default=16), p.add_argument("--fetchers", type=int, default=12), p.add_argument("--ahead", type=int, default=2)
    p.add_argument("--room", type=float, default=60), p.add_argument("--memory", default="4GiB")
    p.add_argument("--near", type=Path)
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("ended from outside; the same command goes on"))
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:a.cores])
    cores, work = len(os.sched_getaffinity(0)), a.work.resolve()
    store, papers = work / "store", work / "papers"
    store.mkdir(parents=True, exist_ok=True), papers.mkdir(exist_ok=True)
    if not (work / "manifest.json").exists():
        with urllib.request.urlopen(PLACE + "data/jsonl/works/manifest.json") as f:
            write(work / "manifest.json", f.read().decode())
    listed = json.loads((work / "manifest.json").read_text())
    whole, (server, known) = groups(listed, a.records), program(a.sic, work)
    print(f"snapshot of {listed['date']}: {sum(map(len, whole)):,} files, {sum(map(counted, whole)):,} records, "
          f"{sum(f['meta']['content_length'] for group in whole for f in group) / 1e9:.1f} GB to download, {len(whole)} groups", flush=True)
    if not (store / "at-rest.json").exists():
        run = Run(str(store))
        state = run.state
        for name in ("starts", "loaded", "files", "packed"):
            state.setdefault(name, 0)
        state["starts"] += 1
        # What's here of a group that's in the store already would never be deleted.
        for path in papers.iterdir():
            if path.suffix == ".new" or int(path.name) < state["loaded"]:
                shutil.rmtree(path)
        todo = [(i, group) for i, group in enumerate(whole) if i >= state["loaded"] and not (papers / f"{i:04}").exists()]
        fetching = NEW.Process(target=fetch, args=(todo, papers, a.fetchers, a.ahead))
        process, client, _ = start(server, str(store), "--max-indexing-memory", a.memory, "--max-indexing-threads", str(cores))
        guards = [tied(process.pid)]
        try:
            fetching.start()
            guards.append(tied(-fetching.pid))
            if not client.ask("GET", "/indexes")["total"]:
                create(client, index_settings(OPENALEX))
            run.watch(process, client.port, GROUP)
            for i in range(state["loaded"], len(whole)):
                if shutil.disk_usage(work).free < a.room * 1e9:
                    print(f"less than {a.room:.0f} GB left: {i} of {len(whole)} groups are loaded", flush=True)
                    break
                here = papers / f"{i:04}"
                while not here.exists():
                    if fetching.exitcode is not None and not here.exists():
                        raise SystemExit("the papers didn't come: the same command tries again")
                    time.sleep(0.2)
                files = sorted(glob.glob(f"{here}/*.gz"), key=numbered)
                if not (work / "questions.json").exists():
                    write(work / "questions.json", json.dumps(kinds(OPENALEX, files[:12], 20), ensure_ascii=False))
                    write(work / "timed.json", json.dumps(questions(OPENALEX, files[:12], 56), ensure_ascii=False))
                load(process, client, files)
                with run.lock:
                    state["loaded"], state["files"] = i + 1, state["files"] + len(files)
                    state["packed"] += sum(map(os.path.getsize, files))
                    run.save()
                shutil.rmtree(here)
            run.note("all can be searched")
            guards.pop().communicate()
            fetching.join()
            for path in papers.iterdir():
                shutil.rmtree(path)
            run.note("at rest", settle(process, client))
            if to_merge(client):
                raise SystemExit("sic doesn't finish joining: the same command tries again")
            found = {"written by": short(known), "documents": client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"], "bytes": disk(str(store)),
                     "segments": len(glob.glob(f"{store}/data/indexes/*/*.seg")), "records": sum(map(counted, whole[:state["loaded"]]))}
        finally:
            run.end()
            for name, n in written(process).items():
                state[name] = state.get(name, 0) + n
            run.save()
            for guard in guards[1:]:
                guard.communicate()
            guards[0].kill(), guards[0].communicate()
            stop(process)
        write(store / "at-rest.json", json.dumps(found))
        write(work / "load.txt", told_load(found, state, state["files"], state["packed"], cores) + f"\n" + (
            "as many papers as the snapshot's list says\n" if found["documents"] == found["records"] else f"PAPERS MISSING: the snapshot's list says {found['records']:,}\n"))
    print((work / "load.txt").read_text(), flush=True)
    if not (work / "searches.txt").exists():
        place, took = nearer(store, a.near.resolve()) if a.near else (store, 0)
        result = search(server, str(place), [], json.loads((work / "timed.json").read_text()), 16, 60)
        write(work / "searches.json", json.dumps(result))
        lines = [f"{processor()}; opened in {result['open_seconds']} s" + (f", on a copy made in {took:.0f} s" if a.near else ""), "kind: milliseconds of the middle, of 95 in 100 and of the longest search, one client, then 16"]
        lines += [f"{kind:14} " + " | ".join(f"{t.get('p50', '-')} {t.get('p95', '-')} {t.get('max', '-')}" for t in (found["first"], found["16 clients"]))
                  for kind, found in result["searches"].items()]
        write(work / "searches.txt", "\n".join(lines) + "\n")
    print((work / "searches.txt").read_text(), flush=True)


if __name__ == "__main__":
    main()
