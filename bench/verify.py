"""Checks the trial load of every fifth file of OpenAlex, sorted by subject, without the loader's word. Only for stores of nightly.23.

    verify.py WORK SORTED [SIC FOLDER]

It reads WORK/store and changes nothing there: every upload that SORTED/plan.json asks for has to be in sic's own log, its last task has to have succeeded,
and the segments have to hold as many papers as the snapshot's list says. With SIC and a FOLDER on a disk of this computer it also copies the store there,
starts sic on the copy as for loading, and asks whether a join is still pending. It ends with 0 only if all of that is right.
"""
import io, json, os, sys, time
from pathlib import Path


def read(stream, n):
    data = stream.read(n)
    if len(data) != n:
        raise SystemExit("short log record")
    return data


def number(stream):
    return int.from_bytes(read(stream, 4), "little")


def text(stream):
    return read(stream, number(stream))


def tasks(log):
    latest, status = {}, {}
    with log.open("rb") as f:
        if read(f, 24)[:8] != b"sic log4":
            raise SystemExit("not the trial log")
        while True:
            head = f.read(12)
            if not head or not any(head):
                if any(f.read()):
                    raise SystemExit("gap in the log")
                break
            if len(head) != 12:
                raise SystemExit("short log header")
            r = io.BytesIO(read(f, int.from_bytes(head[:4], "little")))
            tag = read(r, 1)[0]
            if tag in (1, 4):
                uid, kind = number(r), read(r, 1)[0]
                read(r, 8)
                index, other, noted, name, job = text(r), text(r), read(r, 1), text(r).decode(), text(r)
                if kind == 0 and index == b"docs":
                    latest[name] = max(uid, latest.get(name, -1))
                if tag == 4:
                    status[uid] = read(r, 1)[0]
            elif tag == 2:
                read(r, 41)
                for _ in range(number(r)):
                    text(r)
                text(r), text(r)
                for _ in range(number(r)):
                    uid, state = number(r), read(r, 1)[0]
                    number(r), text(r), text(r)
                    if not state & 128:
                        status[uid] = state
    return {name: (uid, status.get(uid)) for name, uid in latest.items()}


def wanted(plan):
    if sorted(plan["order"]) != list(range(len(plan["files"]))):
        raise SystemExit("bad sort order")
    expected, group, size, part = {}, 0, 0, 0
    for i in plan["order"]:
        if size >= 7_500_000_000:
            group, size, part = group + 1, 0, 0
        meta = plan["files"][i]["meta"]
        expected[f"{group:04}-{part:04}.ndjson.zst"] = meta["record_count"]
        part += 1
        size += meta["content_length"]
    return expected, group + 1


def main(work, sorted_files):
    items = json.loads((work/"manifest.json").read_text())["files"]
    selected = [x["meta"] for x in items if x["meta"]["record_count"]][1::5]
    n = sum(x["record_count"] for x in selected)
    expect, groups = wanted(json.loads((sorted_files/"plan.json").read_text()))
    if len(selected) != 380 or n != 93_036_792 or sum(expect.values()) != n:
        raise SystemExit("wrong manifest or plan")
    data = work/"store/data"
    actual = tasks(data/"log")
    bad = [(k, actual.get(k)) for k in expect if k not in actual or actual[k][1] != 2]
    if bad or actual.keys() != expect.keys():
        raise SystemExit(f"{len(bad)} missing or unsuccessful, first {bad[:5]}, extra {sorted(actual.keys()-expect.keys())[:5]}")
    manifest, = data.glob("indexes/*/manifest")
    m = json.loads(manifest.read_bytes()[:-8])
    pieces = m["pieces"]
    rest = json.loads((work/"store/at-rest.json").read_text())
    for p in pieces:
        if (manifest.parent/f"{p['id']}.seg").stat().st_size != p["bytes"]:
            raise SystemExit(f"size mismatch in segment {p['id']}")
    live = sum(p["docs"] - p.get("removed", 0) for p in pieces)
    if not (m["docs"] == live == rest["documents"] == rest["records"] == n and rest["segments"] == len(pieces)):
        raise SystemExit("manifest or saved counts disagree")
    if (manifest.parent/"joining").exists():
        raise SystemExit("inspect joining before accepting rest")
    print(n, "live papers,", len(expect), "latest tasks succeeded,", groups, "groups,", len(pieces), "segments")
    print("Minimum free bytes to copy:", 10_000_000_000 + sum(f.stat().st_size for f in data.rglob("*") if f.is_file()))


def pending(work, sic, folder):
    """What sic says itself, twice, on a copy that nobody has opened before."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from all_searches import nearer
    from bench import start, stop
    if (folder/"store").exists():
        raise SystemExit(f"{folder}/store is there already: the copy has to be a new one")
    n = json.loads((work/"store/at-rest.json").read_text())["documents"]
    here, seconds = nearer(work/"store", folder)
    manifest, = here.glob("data/indexes/*/manifest")
    before = manifest.read_bytes()
    process, client, _ = start(os.path.abspath(sic), str(here), "--max-indexing-memory", "4GiB")
    try:
        for delay in (0, 3):
            time.sleep(delay)
            stats = client.ask("GET", "/indexes/docs/stats?showInternalDatabaseSizes=true")
            found = stats["numberOfDocuments"], stats["isIndexing"], stats["internalDatabaseSizes"]["segmentsToMerge"]
            if found != (n, False, 0):
                raise SystemExit(f"papers, indexing, bytes to join: {found}")
    finally:
        stop(process)
    if manifest.read_bytes() != before or (manifest.parent/"joining").exists():
        raise SystemExit("sic changed the copy")
    print(f"copied in {seconds:.0f} s; sic says {n} papers and nothing to join")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:3]))
    if len(sys.argv) > 3:
        pending(Path(sys.argv[1]).resolve(), sys.argv[3], Path(sys.argv[4]).resolve())
