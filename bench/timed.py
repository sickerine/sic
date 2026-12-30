#!/usr/bin/env python3
"""How long searches take on so many cores with their part of the store in memory: one server, one search at a time.

    timed.py OUT SIC STORE FOLDER QUESTIONS [--cores N] [--only FROM-TO] [--minutes N]

STORE is a folder with data/ and at-rest.json, FOLDER on the same disk, for the small files; the segments are linked. The server and all it starts may only
use N cores (4). Each search is asked three times, and a fourth time if it still waited for pages of the disk; the least of the times that followed the first
counts. sic's own limit of 1.5 s is lifted. OUT gets a JSON list, a search each: ms, first_ms, late (pages it still waited for), total. server.json
beside it says how many papers there are, and how many segments the server joined meanwhile.
It begins no search after --minutes (30), and the same command goes on.
"""
import argparse, json, os, shutil, sys, time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from all_searches import missed
from bring import held
from bench import clock, settle, start, stop
from cold_words import copy
from grow import write
from large import tied
from survey import read


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out", type=Path), p.add_argument("sic"), p.add_argument("store", type=Path), p.add_argument("folder", type=Path), p.add_argument("questions", type=Path)
    p.add_argument("--cores", type=int, default=4), p.add_argument("--only", type=lambda text: tuple(map(int, text.split("-")))), p.add_argument("--minutes", type=float, default=30)
    a = p.parse_args()
    until, asked = time.time() + a.minutes * 60, read(a.questions)
    first, last = a.only or (1, len(asked))
    found = json.loads(a.out.read_text()) if a.out.exists() else {}
    place = a.folder / f"timed-{os.getpid()}"
    shutil.copytree(a.store / "data", place / "data", copy_function=copy)
    cores = sorted(os.sched_getaffinity(0))
    if len(cores) < a.cores:
        raise SystemExit(f"only {len(cores)} cores may be used")
    os.sched_setaffinity(0, cores[:a.cores])
    process, client, _ = start(os.path.abspath(a.sic), str(place), "--log-level", "ERROR", "--experimental-ask")
    guard = tied(process.pid)
    try:
        client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps({"searchCutoffMs": 600_000}))["taskUid"])
        for body in ({"q": "a"}, {"boolean": "zebra OR violin", "showRankingScore": True}):
            client.ask("POST", "/indexes/docs/search", json.dumps(body))
        settle(process)
        for n in range(first, last + 1):
            if str(n) in found or time.time() > until:
                continue
            kind, body = asked[n - 1]
            path, times, late = f"/indexes/docs/{'ask' if kind.startswith('ask') else 'search'}", [], []
            while len(times) < 3 or (late[-1] and len(times) < 4):
                before, began = sum(missed(process).values()), clock()
                reply = json.loads(client.send("POST", path, json.dumps(body)))
                times.append((clock() - began) * 1000)
                late.append(max(0, sum(missed(process).values()) - before))
            clean = [t for t, waited in zip(times[1:], late[1:]) if not waited] or times[1:]
            found[str(n)] = {"ms": min(clean), "first_ms": times[0], "late": min(late[1:]), "total": reply.get("estimatedTotalHits")}
            write(a.out, json.dumps(found))
        gone = set(held(a.store)["ids"]) - set(held(place)["ids"])
        write(a.out.with_name("server.json"), json.dumps({"joined": len(gone), "documents": client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]}))
    finally:
        guard.kill(), guard.communicate(), stop(process)
        shutil.rmtree(place, ignore_errors=True)
    print(f"{len(found)} of {last - first + 1} searches on {a.cores} cores", flush=True)


if __name__ == "__main__":
    main()
