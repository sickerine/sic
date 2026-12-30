#!/usr/bin/env python3
"""Copies a store that somebody else keeps to a disk of this computer, and only reads it there. No server of sic may write to it meanwhile.

    bring.py STORE TARGET [--link]

STORE is a folder with data/, from a finished load or from one that still has segments to join. It ends with 1, and leaves nothing, if there isn't room for
10 GB more than it has, or if a file of it changed while it was copied. TARGET/at-rest.json says what's in it, which other scripts here read.
With --link the segments are linked instead, which takes seconds and no room, on the same disk: a state that stays while the store goes on and joins them.
"""
import argparse, json, os, shutil, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def held(store):
    """The papers, segments and format of all indexes, by their manifests."""
    found = [json.loads(path.read_bytes()[:-8]) for path in sorted(store.glob("data/indexes/*/manifest"))]
    pieces = [p for m in found for p in m["pieces"]]
    return {"documents": sum(p["docs"] - p["removed"] for p in pieces), "segments": len(pieces), "ids": sorted(p["id"] for p in pieces), "format": max(m["format"] for m in found)}


def listed(store):
    return {str(f.relative_to(store)): (s.st_size, s.st_mtime_ns) for f in (store / "data").rglob("*") if f.is_file() for s in [f.stat()]}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("store", type=Path), p.add_argument("target", type=Path), p.add_argument("--link", action="store_true")
    a = p.parse_args()
    if a.target.exists():
        raise SystemExit(f"{a.target.name} is there already")
    files, about, began = listed(a.store), held(a.store), time.time()
    size, new = sum(size for size, _ in files.values()), a.target.with_name(a.target.name + ".new")
    a.target.parent.mkdir(parents=True, exist_ok=True)
    if not a.link and size + 10e9 > (free := shutil.disk_usage(a.target.parent).free):
        raise SystemExit(f"STORE TOO LARGE: it has {size / 1e9:.1f} GB, and {free / 1e9:.1f} GB are free. Nothing was copied")
    shutil.rmtree(new, ignore_errors=True)
    for place in {Path(f).parent for f in files}:
        (new / place).mkdir(parents=True, exist_ok=True)
    # Segments and models never change. The rest does, so it has to be a copy.
    bring = lambda f: os.link(a.store / f, new / f) if a.link and f.endswith((".seg", ".part")) else shutil.copyfile(a.store / f, new / f)
    try:
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(bring, files))
        if listed(a.store) != files or {f: size for f, (size, _) in listed(new).items()} != {f: size for f, (size, _) in files.items()}:
            raise OSError("the store changed while it was copied: a server still writes to it")
    except OSError as error:
        shutil.rmtree(new, ignore_errors=True)
        raise SystemExit(f"NOT COPIED: {error}")
    rested = a.store / "at-rest.json"
    by = json.loads(rested.read_text()).get("written by", "?") if rested.exists() else "?"
    (new / "at-rest.json").write_text(json.dumps({**about, "bytes": size, "written by": by}))
    os.rename(new, a.target)
    print(f"{about['documents']:,} papers, {about['segments']} segments, {size / 1e9:.1f} GB, format {about['format']}, {'linked' if a.link else 'copied'} in {time.time() - began:.0f} s")


if __name__ == "__main__":
    main()
