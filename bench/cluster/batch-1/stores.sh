#!/bin/bash
# stores.sh   Which finished stores lie under $SHARE, whoever loaded them. A job takes the one that its own commits wrote. Without one it takes, of those of its format, the one that was finished last, and its result says so: that one is marked LAST, and linked where they look.
#   Another one: 1b-count.sh and 5-first465.sh take the whole path of any store, 1b-count.sh also a name in $SHARE/sic-batch/stores. Starts nothing and copies nothing. Look here before anything is loaded again.
set -uo pipefail; : "${SHARE:?say where the lasting storage is}"; exec python3 - "$SHARE" <<'P'
import json, os, subprocess, sys, time
from pathlib import Path

share = Path(sys.argv[1]).resolve()
own, found = share / "sic-batch", []
at = {10300310: own / "stores", 93036792: own / "stores93"}
listed = subprocess.run(["find", f"{share}/", "-path", str(own / "source"), "-prune", "-o", "-path", "*/store/data/VERSION", "-print"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout
for version in map(Path, listed.splitlines()):
    store = version.parent.parent
    try:
        rested = json.loads((store / "at-rest.json").read_text())
        found.append(((store / "at-rest.json").stat().st_mtime, version.read_text().strip(), rested["documents"], rested.get("written by", "?"), rested.get("segments", "?"), rested.get("bytes", 0), store.parent))
    except (OSError, ValueError, KeyError):
        continue  # Not finished.
found.sort(key=lambda one: (-one[2], one[1], -one[0]))
taken = {}
for ended, kind, papers, by, segments, size, load in found:
    first = papers in at and taken.setdefault((papers, kind), load) == load
    print(f"{kind}, {papers} papers, written by {by}, {segments} segments, {size / 1e9:.1f} GB, finished {time.strftime('%d %b %H:%M', time.gmtime(ended))} UTC: {load}" + "   LAST" * first)
for (papers, kind), load in taken.items():
    folder = at[papers]
    folder.mkdir(parents=True, exist_ok=True)
    # Links from before may stay: the jobs too take what was finished last, whichever way they find it.
    if load.parent != folder:
        new = folder / f".new-{os.getpid()}"
        new.symlink_to(load)
        new.replace(folder / f"linked-{kind.replace(' ', '-')}")
print(len(found), "stores")
P
