#!/usr/bin/env python3
"""Count the marginal work of ranking the same 20 hits, with and without a supplied page.

python3 bench/page_probe.py SERVER STORE bench/page_questions.json OUT

Run from this checkout with its diagnostic server on Linux. STORE is the database folder, or its parent.
A temporary sibling holds a private copy of the manifests and hard links to immutable segment files.
The first pass gets the reference page. A second pass in the same request changes one condition.
Modes 20 and 28 do only the first pass. Mode 21 repeats it, 22 supplies winners, 23 caps the count
at 20 and 24 stops after the word and typo buckets when possible. Mode 25 asks only for a count.
Modes 26 and 27 are 22 and 24 at cap 20. Use differences between the modes, including negative ones.
"""
import argparse, json, os, signal, struct, sys, tempfile, time
from pathlib import Path
from bench import processes, start, stop
from count import opened

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance/versions"))
from common import copy


def counts(client, process, questions, read, out):
    settings = dict(searchCutoffMs=60000, rankingRules=None, pagination=None, prefixSearch=None, typoTolerance=None)
    client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(settings))["taskUid"])
    current = client.ask("GET", "/indexes/docs/settings")
    stats = client.ask("GET", "/indexes/docs/stats")
    if stats["isIndexing"] or current["pagination"]["maxTotalHits"] != 1000 or current["searchCutoffMs"] != 60000:
        sys.exit("Store busy or settings did not take")
    result = {"documents": stats["numberOfDocuments"], "settings": {k: current[k] for k in settings}, "rows": []}

    def ask(q, mode, details=False):
        body = dict(q=q, limit=mode, attributesToRetrieve=["id"] if details else ["title"])
        if details:
            body.update(showRankingScore=True, showRankingScoreDetails=True)
        before = read()
        reply = client.ask("POST", "/indexes/docs/search", json.dumps(body))
        return read() - before, reply

    def faults():
        return sum(int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[9]) for pid in processes(process))

    ask("health", 20)
    time.sleep(5)
    for q in questions:
        errors = []
        for mode in range(20, 29):
            _, r = ask(q, mode, True)
            if mode == 20:
                ref = r
            total = ref["estimatedTotalHits"]
            if (mode != 25 and r["hits"] != ref["hits"]) or r["estimatedTotalHits"] != (min(20, total) if mode in (23, 26, 27) else total):
                errors.append(mode)
        values = [[] for _ in range(9)]
        control = []
        pages = []
        for turn in range(3):
            before = faults()
            for mode in (range(20, 29) if turn % 2 == 0 else reversed(range(20, 29))):
                n, _ = ask(q, mode)
                values[mode - 20].append(n)
            control.append(ask(q, 10)[0])
            pages.append(faults() - before)
        n = [min(v) for v in values]
        a, b, c, d, e, f, g, h, t = n
        row = dict(q=q, errors=errors, total=total, n=n, all=values, faults=pages, ten=control,
                   find=b-c, proof=c-t-(b-d), cap=b-d, reply=a-(b-t), floor=e-t, seeded20=g-t, floor20=h-t,
                   hits=ref["hits"])
        result["rows"].append(row)
        if len(result["rows"]) % 10 == 0 or len(result["rows"]) == len(questions):
            tmp = out.with_name(out.name + ".new")
            tmp.write_text(json.dumps(result, ensure_ascii=False))
            tmp.replace(out)
            print(len(result["rows"]), "of", len(questions), flush=True)
    if any(r["errors"] for r in result["rows"]):
        print("Some diagnostic replies differ. Review errors before comparing.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("server", "store", "questions", "out"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    store = args.store.resolve()
    if (store / "data").is_dir() and not (store / "VERSION").exists():
        store /= "data"
    if not store.is_dir() or store == store.parent:
        sys.exit("Supply the server database directory")
    questions = json.loads(args.questions.read_text())
    cores = sorted(os.sched_getaffinity(0))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    signal.signal(signal.SIGALRM, lambda *_: sys.exit("Stopped before the 20-minute limit"))
    signal.alarm(1100)
    with tempfile.TemporaryDirectory(dir=store.parent) as folder:
        copy(store, folder + "/data")
        os.sched_setaffinity(0, {cores[0]})
        whole, own = opened(1, True), opened(1, False)

        def read():
            return struct.unpack("Q", os.read(whole, 8))[0] - struct.unpack("Q", os.read(own, 8))[0]

        process, client, _ = start(str(args.server.resolve()), folder, "--log-level", "ERROR")
        try:
            os.sched_setaffinity(0, {cores[-1]})
            counts(client, process, questions, read, args.out)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            stop(process)
            os.close(whole)
            os.close(own)


if __name__ == "__main__":
    main()
