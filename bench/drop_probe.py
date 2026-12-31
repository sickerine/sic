#!/usr/bin/env python3
"""Count the work of each step when the last words may be dropped, with a ten-hit page.
20 runs ranking without materializing hits. 21 caps the count at ten.
22 and 23 stop after the buckets at those two caps. 24 stops on the first drop
in lookups, or after buckets if there was no lookup. 25 stops before wide ranking
after dropping. 26 bypasses the literal trial before 22. 27 and 28 force and
disable reusing the reachable rows. 29 and 30 check those two pages.
"""
import argparse, json, os, signal, struct, sys, tempfile, time
from pathlib import Path
from bench import processes, start, stop
from count import opened

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance/versions"))
from common import copy


def counts(client, process, questions, read, out):
    settings = dict(searchCutoffMs=60000, rankingRules=None, pagination=None, prefixSearch="disabled", typoTolerance={"enabled": False})
    client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(settings))["taskUid"])
    current = client.ask("GET", "/indexes/docs/settings")
    stats = client.ask("GET", "/indexes/docs/stats")
    if stats["isIndexing"] or current["pagination"]["maxTotalHits"] != 1000 or current["searchCutoffMs"] != 60000:
        sys.exit("Store busy or settings did not take")
    result = {"documents": stats["numberOfDocuments"], "settings": {k: current[k] for k in settings}, "rows": []}

    def ask(q, mode, details=False, all_words=False):
        body = dict(q=q, limit=mode, attributesToRetrieve=["id"] if details else ["title"])
        if all_words: body["matchingStrategy"] = "all"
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
        _, ref = ask(q, 10, True)
        _, full = ask(q, 10, True, True)
        errors = [mode for mode in (29, 30) if (r := ask(q, mode, True)[1])["hits"] != ref["hits"] or r["estimatedTotalHits"] != ref["estimatedTotalHits"]]
        values = [[] for _ in range(9)]
        flags = []
        pages = []
        for turn in range(3):
            before = faults()
            for mode in (range(20, 29) if turn % 2 == 0 else reversed(range(20, 29))):
                n, r = ask(q, mode)
                values[mode - 20].append(n)
                if not turn: flags.append(r["estimatedTotalHits"])
            pages.append(faults() - before)
        n = [min(v) for v in values]
        row = dict(q=q, errors=errors, total=ref["estimatedTotalHits"], full=full["estimatedTotalHits"],
                   n=n, flags=flags, all=values, faults=pages, hits=ref["hits"])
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
