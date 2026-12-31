#!/usr/bin/env python3
"""Copies a store that somebody else keeps to a disk of this computer, and only reads it there. No server of sic may write to it meanwhile.

    bring.py STORE TARGET [--link] [--minutes N] [--servers N]

STORE is a folder with data/, from a finished load or from one that still has segments to join. It ends with 1, and leaves nothing, if there isn't room for
10 GB more than it has, or if a file of it changed while it was copied. TARGET/at-rest.json says what's in it, which other scripts here read.
Large files are copied in pieces, eight at a time, and only what the disk has counts as copied: memory would take many GB first. After the
first minute it's judged each second by the last two: once it would take more than --minutes in all, it ends. --servers is how many servers will have
copies of the small files at once, for which there has to be room too.
With --link the segments are linked instead, which takes seconds and no room, on the same disk: a state that stays while the store goes on and joins them.
"""
import argparse, collections, json, os, shutil, signal, sys, threading, time
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from pathlib import Path

PIECE, READ, SPARE = 256 << 20, 16 << 20, 10e9
JUDGED, LAST = 60, 120  # seconds after which the speed is known, and of which it is from then on
# Waits until the disk has what was written to a file. macOS only has the second.
through = getattr(os, "fdatasync", os.fsync)


def held(store):
    """The papers, segments and format of all indexes, by their manifests."""
    found = [json.loads(path.read_bytes()[:-8]) for path in sorted(store.glob("data/indexes/*/manifest"))]
    pieces = [p for m in found for p in m["pieces"]]
    return {"documents": sum(p["docs"] - p["removed"] for p in pieces), "segments": len(pieces), "ids": sorted(p["id"] for p in pieces), "format": max(m["format"] for m in found)}


def listed(store):
    return {str(f.relative_to(store)): (s.st_size, s.st_mtime_ns) for f in (store / "data").rglob("*") if f.is_file() for s in [f.stat()]}


def bring(store, target, link=False, minutes=None, servers=0):
    """What main() does, for other scripts. It returns what's in the store, or raises OSError and leaves nothing. If it would take longer than so many
    minutes, it says so as soon as that shows, after the first at the earliest. `servers` is how many copies of the small files the disk has to hold at once besides, as each server has its own."""
    files, about, began = listed(store), held(store), time.time()
    # Segments and models never change. The rest does, so it has to be a copy.
    lasting = {f for f in files if f.endswith((".seg", ".part"))}
    size, own = sum(size for size, _ in files.values()), sum(files[f][0] for f in files if f not in lasting)
    linked, new = lasting if link else set(), target.with_name(target.name + ".new")
    target.parent.mkdir(parents=True, exist_ok=True)
    needed, free = sum(files[f][0] for f in files if f not in linked) + own * servers, shutil.disk_usage(target.parent).free
    if needed + (0 if link else SPARE) > free:
        raise OSError(f"STORE TOO LARGE: {needed / 1e9:.1f} GB and {SPARE / 1e9:.0f} GB more are needed, and {free / 1e9:.1f} GB are free. Nothing was copied")
    shutil.rmtree(new, ignore_errors=True)
    for place in {Path(f).parent for f in files}:
        (new / place).mkdir(parents=True, exist_ok=True)
    done, todo, over = [], [], threading.Event()

    def part(f, at, end):
        with open(store / f, "rb", buffering=0) as source, open(new / f, "r+b", buffering=0) as copy:
            while at < end and not over.is_set():
                some = os.pread(source.fileno(), min(READ, end - at), at)
                if not some:
                    raise OSError(f"{f} became shorter")
                if over.is_set():
                    return
                written = os.pwrite(copy.fileno(), some, at)
                at += written
                through(copy.fileno())
                done.append(written)

    try:
        for f, (long, _) in files.items():
            if f in linked:
                os.link(store / f, new / f)
            else:
                with open(new / f, "wb") as copy:
                    copy.truncate(long)
                todo += [(f, at, min(at + PIECE, long)) for at in range(0, long, PIECE)]
        whole, pool = sum(end - at for _, at, end in todo), ThreadPoolExecutor(8)
        try:
            waiting, started, judged = {pool.submit(part, *one) for one in todo}, time.time(), False
            steps = collections.deque([(started, 0)])
            while waiting:
                ended, waiting = wait(waiting, 1, FIRST_EXCEPTION)
                [one.result() for one in ended]
                now, there = time.time(), sum(done)
                steps.append((now, there))
                while now - steps[1][0] >= LAST:
                    steps.popleft()
                if minutes and now - started > JUDGED:
                    speed = max(1, there - steps[0][1]) / (now - steps[0][0])
                    if not judged:
                        print(f"{speed / 1e6:.0f} MB/s: {whole / 1e9:.1f} GB take some {whole / speed / 60:.0f} minutes", flush=True)
                    judged = True
                    if now - started + (whole - there) / speed > minutes * 60:
                        raise OSError(f"TOO SLOW: {there / 1e9:.1f} GB were there after {now - started:.0f} s, at {speed / 1e6:.0f} MB/s by then. That's more than the {minutes:g} minutes there are")
        finally:
            # Nobody waits for the pieces under way: each ends after its 16 MB, and what it writes to is removed meanwhile.
            over.set()
            pool.shutdown(wait=False, cancel_futures=True)
        if listed(store) != files or {f: size for f, (size, _) in listed(new).items()} != {f: size for f, (size, _) in files.items()}:
            raise OSError("the store changed while it was copied: a server still writes to it")
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    rested = store / "at-rest.json"
    by = json.loads(rested.read_text()).get("written by", "?") if rested.exists() else "?"
    (new / "at-rest.json").write_text(json.dumps({**about, "bytes": size, "written by": by}))
    os.rename(new, target)
    print(f"{about['documents']:,} papers, {about['segments']} segments, {size / 1e9:.1f} GB, format {about['format']}, {'linked' if link else 'copied'} in {time.time() - began:.0f} s", flush=True)
    return about


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("store", type=Path), p.add_argument("target", type=Path), p.add_argument("--link", action="store_true")
    p.add_argument("--minutes", type=float), p.add_argument("--servers", type=int, default=0)
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("ended from outside"))
    if a.target.exists():
        raise SystemExit(f"{a.target.name} is there already")
    try:
        bring(a.store, a.target, a.link, a.minutes, a.servers)
    except OSError as error:
        raise SystemExit(f"NOT {'LINKED' if a.link else 'COPIED'}: {error}")


if __name__ == "__main__":
    main()
