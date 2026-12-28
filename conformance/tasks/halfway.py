#!/usr/bin/env python3
"""Starts Meilisearch and sic from dumps that can't be read to their end, and sic on a disk that's too small for it.

    halfway.py MEILISEARCH SIC DUMP [--places N] [--disk FOLDER] [--seed N] [--jobs N]

The dump, which should be small, is cut off at many places and has single bytes changed. A server either refuses such a
file, or has all that it has from the whole one: nothing in between. After a refusal the same folder has to
take the whole dump. FOLDER is a file system of its own, on which there's more and more room until the start succeeds.
At last a dump is given a second time, with and without leave. What Meilisearch does otherwise is told, and isn't an error.
"""

import argparse
import contextlib
import json
import os
import random
import shutil
import signal
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from both import Server, plain
from everything import seen

BEGAN = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def tried(program, folder, *more):
    """What a server has after a start, or why it didn't start. The folder stays."""
    try:
        s = Server(program, folder, *more)
    except SystemExit as e:
        return None, [x for x in str(e).splitlines() if x.strip()][-1][-300:]
    try:
        s.settle()
        # Moments since this began are others at each start.
        return json.dumps(plain(json.loads(json.dumps(seen(s, 1, 0))), BEGAN), sort_keys=True), ""
    finally:
        s.stop(signal.SIGKILL)


def rest(folder):
    """Files that a refused start has left beside those that every folder of a server has."""
    data = folder / "data"
    return sorted(str(p.relative_to(data)) for p in data.rglob("*") if p.is_file() and p.name not in ("VERSION", "lock", "instance-uid")) if data.exists() else []


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("meilisearch", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("sic", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("dump", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("--places", type=int, default=40)
    p.add_argument("--disk", type=Path)
    p.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    p.add_argument("--jobs", type=int, default=4)
    o = p.parse_args()
    r, whole, root, bad = random.Random(o.seed), o.dump.read_bytes(), Path(tempfile.mkdtemp()), []
    print(f"seed {o.seed}, {len(whole)} bytes", flush=True)

    def wrong(what):
        bad.append(what)
        print(f"WRONG {what}", flush=True)

    try:
        good = {}
        for name, program in (("sic", o.sic), ("Meilisearch", o.meilisearch)):
            good[name], why = tried(program, root / f"good-{name}", "--import-dump", str(o.dump))
            if not good[name]:
                sys.exit(f"{name} doesn't take the whole dump: {why}")

        # The last bytes are the sum and the length, and the ones before them the empty end of the archive.
        ends = [1, 4, 8, 9, 12, 20, 40]
        cuts = [("cut", len(whole) - n) for n in ends] + [("cut", r.randrange(1, len(whole))) for _ in range(o.places)]
        flips = [("changed", len(whole) - n) for n in (1, 5, 8, 9)] + [("changed", r.randrange(len(whole))) for _ in range(o.places)]

        def damaged(way):
            n, (what, at) = way
            folder = root / f"{n}"
            folder.mkdir()
            file = folder / "it.dump"
            file.write_bytes(whole[:at] if what == "cut" else whole[:at] + bytes([whole[at] ^ (1 << (n % 8))]) + whole[at + 1 :])
            out = {name: tried(program, folder / name, "--import-dump", str(file)) for name, program in (("sic", o.sic), ("Meilisearch", o.meilisearch))}
            left = [] if out["sic"][0] else rest(folder / "sic")
            again = tried(o.sic, folder / "sic", "--import-dump", str(o.dump))[0] if not out["sic"][0] else good["sic"]
            shutil.rmtree(folder)
            return f"{what} at {at} of {len(whole)}", out, left, again

        counts = {"both refuse": 0, "both take all of it": 0}
        with ThreadPoolExecutor(o.jobs) as pool:
            for what, out, left, again in pool.map(damaged, enumerate(cuts + flips)):
                has = {name: "refuses it" if not found else "has all of it" if found == good[name] else "has something else" for name, (found, _) in out.items()}
                if has["sic"] == "has something else":
                    wrong(f"{what}: sic starts with only a part")
                if left:
                    wrong(f"{what}: a refused start left {left[:5]}")
                if again != good["sic"]:
                    wrong(f"{what}: afterwards the whole dump isn't taken")
                if has["sic"] == has["Meilisearch"]:
                    counts["both refuse" if has["sic"] == "refuses it" else "both take all of it"] += 1
                else:
                    print(f"{what}: sic {has['sic']}, Meilisearch {has['Meilisearch']}\n    sic says {out['sic'][1]}\n    Meilisearch says {out['Meilisearch'][1]}")
        print(f"{len(cuts)} cut and {len(flips)} changed: {json.dumps(counts)}", flush=True)

        if o.disk:
            if not os.path.ismount(o.disk):
                sys.exit(f"{o.disk} isn't a file system of its own.")
            free = lambda: os.statvfs(o.disk).f_bavail * os.statvfs(o.disk).f_frsize
            for name, program in (("sic", o.sic), ("Meilisearch", o.meilisearch)):
                room, refused, whys = 0, 0, {}
                while True:
                    with contextlib.suppress(FileNotFoundError):
                        shutil.rmtree(o.disk / "it")
                    (o.disk / "it").mkdir()
                    os.posix_fallocate(fill := os.open(o.disk / "fill", os.O_CREAT | os.O_WRONLY), 0, max(1, free() - room))
                    os.close(fill)
                    # Meilisearch unpacks a dump in the folder for temporary files, which is on the same disk here.
                    os.environ["TMPDIR"] = str(o.disk / "it")
                    found, why = tried(program, o.disk / "it/server", "--import-dump", str(o.dump))
                    os.environ.pop("TMPDIR")
                    left = rest(o.disk / "it/server")
                    os.unlink(o.disk / "fill")
                    if found:
                        if found != good[name]:
                            print(f"with {room} bytes {name} starts with only a part")
                            if name == "sic":
                                wrong("a full disk")
                        break
                    refused += 1
                    whys[why.split(":")[-1][-90:]] = room
                    if name == "sic" and left:
                        wrong(f"with {room} bytes a refused start left {left[:5]}")
                    if name == "sic" and tried(program, o.disk / "it/server", "--import-dump", str(o.dump))[0] != good[name]:
                        wrong(f"with {room} bytes, once there's room again, the dump isn't taken")
                    if room > free():
                        print(f"{name} never starts from it on this disk")
                        break
                    room = room * 5 // 4 + 40_000
                print(f"{name} refused {refused} times on a full disk and started with {room / 1e6:.1f} MB free: {json.dumps(whys)}", flush=True)

        for more in ([], ["--ignore-dump-if-db-exists"]):
            told = {name: tried(program, root / f"good-{name}", "--import-dump", str(o.dump), *more) for name, program in (("sic", o.sic), ("Meilisearch", o.meilisearch))}
            kept = {name: found == good[name] if found else why for name, (found, why) in told.items()}
            print(f"a second time {' '.join(more) or 'plainly'}: {json.dumps(kept)}")
            if more and kept["sic"] is not True or not more and kept["sic"] is True:
                wrong(f"a second start from the dump {more}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"{len(bad)} wrong" if bad else "all fine")
    sys.exit(len(bad) > 0)


if __name__ == "__main__":
    main()
