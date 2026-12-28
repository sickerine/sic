#!/usr/bin/env python3
"""Compare two changes to loading on the papers kept by large.py.

    python3 bench/load_pairs.py WORK PLAIN,PACKED BASE,POSITIONS [--papers DIR] [--files N] [--rounds 2]

By default use the 10,300,310 OpenAlex records in WORK/papers. With --papers use the
papers-*.jsonl.gz in DIR and the settings of papers.json. --files takes the first N
in number order. For either option, count records before timing unless --documents
gives the expected total.

Give each version as a detached checkout with its packages fetched, or a release server.
On Linux, use eight cores, 16 GB of memory and 20 GB of free disk beside the papers,
programs and search store. No counters, root or git needed.
Both pairs run in order, then both in reverse. Repeat the command after a stop, or
increase --rounds by two for another pass. Keep the job on the same node.

Each load has its own file under WORK/loads. Only a complete load counts. Seconds and
process I/O start after settings. Memory and disk are sampled every 100 ms. The control
group includes the sender and cache, and its kernel peak can predate the current load.
"""
import argparse
import collections
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import sys

import bench
from grow import numbered, processor
from large import OPENALEX, PAPERS, index_settings, program, short, write
from moving import Watch


def digest(file):
    h = hashlib.sha256()
    with file.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def group():
    for line in Path("/proc/self/cgroup").read_text().splitlines():
        _, kinds, name = line.split(":", 2)
        if not kinds:
            root = Path("/sys/fs/cgroup")
            path = root / name.lstrip("/")
            return path if (path / "memory.current").exists() else root


def value(folder, name):
    if folder:
        try:
            return int((folder / name).read_text())
        except (OSError, ValueError):
            pass


def counters(pids):
    totals = collections.Counter()
    for pid in pids:
        root = Path("/proc") / pid
        stat = (root / "stat").read_text().rsplit(")", 1)[1].split()
        totals.update(dict(zip(("minor", "major", "user", "system"), (int(stat[i]) for i in (7, 9, 11, 12)))))
        for line in (root / "io").read_text().splitlines():
            key, n = line.split(":")
            totals[key] += int(n)
    return totals


def change(pids, before):
    now = counters(pids)
    now.subtract(before)
    for key in ("user", "system"):
        now[key] /= os.sysconf("SC_CLK_TCK")
    now["cpu"] = now["user"] + now["system"]
    return dict(now)


class Body:
    """Like a pipe. No file descriptor from which HTTP might take the compressed length."""
    def __init__(self, source):
        self.source = source

    def read(self, n):
        return self.source.read(n)


def send(client, files, folder):
    # Content-Encoding would make even the old server pack uploads. Keep up to
    # eight waiting, as in the comparison with Elasticsearch.
    tasks, receipts = [], {}
    for i, file in enumerate(files, 1):
        with gzip.open(file, "rb") as source:
            reply = client.ask("POST", "/indexes/docs/documents", Body(source), "application/x-ndjson")
        tasks.append(reply["taskUid"])
        for path in folder.glob("*"):
            if path.name not in receipts:
                try:
                    with path.open("rb") as stream:
                        receipts[path.name] = (os.fstat(stream.fileno()).st_size, stream.read(1) == b"\0")
                except FileNotFoundError:
                    pass
        if i > 8:
            client.wait(tasks[-9])
        if i % 10 == 0:
            print(f"  {i}/{len(files)} uploads accepted", flush=True)
    for task in tasks[-8:]:
        client.wait(task)
    return {"seen": len(receipts), "packed": sum(p for _, p in receipts.values()), "bytes": sum(n for n, _ in receipts.values())}


def load(server, folder, files, plan):
    # Each full file already fills a batch. Keep the same boundaries on small
    # samples, where the time of arrival would otherwise change segment IDs.
    process, client, _ = bench.start(server, str(folder), "--max-indexing-threads", str(plan["cores"]),
                                     "--experimental-max-number-of-batched-tasks", "1")
    cg = group()
    peak = {}
    published = {}
    manifest = folder / "data/indexes/0/manifest"

    def sample():
        n = value(cg, "memory.current")
        if n is not None:
            peak["group"] = max(n, peak.get("group", 0))
        try:
            state = json.loads(manifest.read_bytes()[:-8])
        except FileNotFoundError:
            return
        published.setdefault(state["generation"], (state["docs"], {p["id"]: p["bytes"] for p in state["pieces"]}))

    try:
        bench.create(client, plan["settings"])
        watch = Watch(folder, sample)
        watch.process = process
        try:
            pids = bench.processes(process)
            before = counters(pids)
            start = bench.clock()
            receipts = send(client, files, folder / "data/files")
            ready = bench.clock() - start
            first = change(pids, before)
            print(f"  ready {ready:.2f} s, CPU {first['cpu']:.2f} s, uploads {receipts}", flush=True)
            settled = max(ready, bench.settle(process, client) - start)
            last = change(pids, before)
            if bench.processes(process) != pids or bench.to_merge(client):
                raise SystemExit("Server restarted or still has work to join")
            count = client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]
            expected = plan["documents"]
            if count != expected:
                raise SystemExit(f"Expected {expected} papers, found {count}")
            if not watch.thread.is_alive() or not watch.own:
                raise SystemExit("Missing memory samples")
        finally:
            watch.end()
        sample()
        peak.update(anonymous=watch.own, disk=watch.disk, group_lifetime=value(cg, "memory.peak"))
    finally:
        bench.stop(process)

    # Missed generations would silently undercount the intermediate segments.
    output = collections.Counter()
    docs, previous = 0, {}
    if len(published) == max(published) - min(published) + 1 and published[min(published)][0] == 0:
        for rows, pieces in published.values():
            output["first" if rows > docs else "joins"] += sum(pieces[k] for k in pieces.keys() - previous.keys())
            docs, previous = rows, pieces
    segments = {p.name: digest(p) for p in sorted((folder / "data/indexes").glob("*/*.seg"))}
    if not segments:
        raise SystemExit("No segments to compare")
    return dict(ready=ready, settled=settled, first=first, last=last, peak=peak, segments=segments,
                documents=count, uploads=receipts, output=dict(output) or None)


def table(rows):
    lines = ["load version   ready s   CPU ready/end s   written/logical GB   anon/group/disk GB   hash"]
    if len(rows) > 8:
        lines.insert(0, f"Last 8 of {len(rows)} loads. Each load has its own JSON file.")
    for tag, row in list(rows.items())[-8:]:
        first, last, peak = row["first"], row["last"], row["peak"]
        group = "-" if "group" not in peak else f"{peak['group']/1e9:.2f}"
        h = hashlib.sha256(json.dumps(row["segments"], sort_keys=True).encode()).hexdigest()[:12]
        lines.append(f"{tag} {row['version']} {row['ready']:8.2f}   {first['cpu']:.2f}/{last['cpu']:.2f}   "
                     f"{last['write_bytes']/1e9:.3f}/{last['wchar']/1e9:.3f}   {peak['anonymous']/1e9:.3f}/{group}/{peak['disk']/1e9:.2f}   {h}")
    different = [tag[:-1] for tag in rows if tag.endswith("B") and tag[:-1]+"A" in rows
                 and rows[tag]["segments"] != rows[tag[:-1]+"A"]["segments"]]
    if different:
        lines.append("Different segments in " + ", ".join(different[:8]))
    else:
        lines.append("Segment hashes agree in completed pairs.")
    return "\n".join(lines), different


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("work", type=Path)
    parser.add_argument("pairs", nargs=2, metavar="BASE,NEW")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--papers", type=Path)
    parser.add_argument("--files", type=int)
    parser.add_argument("--documents", type=int)
    args = parser.parse_args()
    work = args.work.resolve()
    sources = args.papers.glob("papers-*.jsonl.gz") if args.papers else (work / "papers").glob("*.ndjson.gz")
    files = sorted(sources, key=numbered)[:args.files]
    if not files or args.files is not None and len(files) != args.files:
        parser.error(f"Check the number of files in {args.papers or work / 'papers'}")
    if args.rounds < 2 or args.rounds % 2 or any(pair.count(",") != 1 for pair in args.pairs):
        parser.error("Give two pairs and an even number of rounds")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("Stopped. Repeat the command to resume."))
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:8])
    cores = len(os.sched_getaffinity(0))
    root = work / "loads"
    root.mkdir(parents=True, exist_ok=True)
    lock = (root / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    known = root / "plan.json"
    folder = root / "current"
    if folder.exists() and not known.exists():
        parser.error("WORK/loads/current is already in use")
    if any(folder.resolve() in file.resolve().parents for file in files):
        parser.error("Keep the papers outside WORK/loads/current")
    settings = index_settings(PAPERS if args.papers else OPENALEX)
    documents = args.documents
    if documents is None:
        if args.papers or args.files:
            documents = 0
            for file in files:
                with gzip.open(file, "rb") as source:
                    documents += sum(1 for line in source if not line.isspace())
        else:
            documents = 10_300_310
    pairs = [[program(name, work) for name in pair.split(",")] for pair in args.pairs]
    plan = dict(cores=cores, processor=processor(), documents=documents, settings=settings, batch_tasks=1,
                versions=[[about for _, about in pair] for pair in pairs], files={f.name: digest(f) for f in files})
    if known.exists() and json.loads(known.read_text()) != plan:
        raise SystemExit("Inputs, server builds or machine changed since the previous load")
    write(known, json.dumps(plan))
    if folder.exists():
        shutil.rmtree(folder)
    rows = {}
    print(f"{len(files)} files, {cores} cores, {plan['processor']}", flush=True)
    for turn in range(args.rounds):
        for name, pair in zip(("pack", "positions"), pairs):
            for i in ((1, 0) if turn % 2 else (0, 1)):
                server, about = pair[i]
                tag = f"{name}{turn+1}{'AB'[i]}"
                result = root / (tag + ".json")
                if not result.exists():
                    print(f"{tag} {short(about)} starting", flush=True)
                    folder.mkdir()
                    try:
                        data = load(server, folder, files, plan)
                        write(result, json.dumps(dict(version=short(about), **data)))
                    finally:
                        shutil.rmtree(folder)
                rows[tag] = json.loads(result.read_text())
                print(tag, json.dumps(rows[tag]), flush=True)
                text, different = table(rows)
                write(root / "summary.txt", text)
    print(text, flush=True)
    return int(bool(different))


if __name__ == "__main__":
    sys.exit(main())
