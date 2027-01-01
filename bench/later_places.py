#!/usr/bin/env python3
"""Count the places a search reads of its later words, and how many of those belong to rows that don't get on the page.

python3 bench/later_places.py SERVER STORE bench/later_questions.json OUT
python3 bench/later_places.py show - - OUT     prints the sums again

Run from this checkout with its diagnostic server on Linux, on two cores. STORE is the database folder, or its parent.
A temporary sibling holds a private copy of the manifests and hard links to immutable segment files.
With showPerformanceDetails each number the search counted comes as a step named "probe NUMBER VALUE".
Places are counted by the read order of the words: the first word read, and those after it ("later").
A later place can only be left unread for rows that are ruled out before they reach the page: by a rule (the one each lost by),
before judging, or because they were never handed to judging after being read.
"""
import argparse, json, os, signal, sys, tempfile, time
from pathlib import Path
from bench import start, stop

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance/versions"))
from common import copy

NAMES = {0: "read first", 1: "read second", 2: "read third", 3: "read fourth on", 4: "rows read", 5: "rows judged", 6: "later of judged",
         7: "rows kept", 8: "later of kept", 9: "rows ruled out before judging", 10: "later of those", 13: "rows put off",
         14: "later of rows put off", 30: "places of judged", 50: "windows in contenders' word loop", 51: "of them emptied by a word",
         52: "of those, a more common word was marked first", 53: "rows marked for nothing (more common words before the emptying one)",
         54: "rows marked in the loop, without a field", 55: "windows with rows left after the loop", 56: "rows left after the loop",
         57: "rows marked for the cut last word", 58: "rows marked in the loop, in the best field", 59: "words marked in the loop",
         60: "rows marked before the emptying word, all",
         70: "decoded blocks with 0 candidates", 71: "decoded blocks with 1-4", 72: "decoded blocks with 5-12",
         73: "decoded blocks with 13-18", 74: "decoded blocks with more than 18", 75: "blocks skipped", 76: "lists read with candidates",
         77: "bitmaps asked with candidates"}
RULES = ["words", "typo", "proximity", "attributeRank", "wordPosition", "exactness", "exactWords"]
for i, rule in enumerate(RULES):
    NAMES[15 + i] = f"later of rows lost by {rule}"
    NAMES[22 + i] = f"rows lost by {rule}"


def counts(client, questions, out):
    settings = dict(searchCutoffMs=60000, rankingRules=None, pagination=None, prefixSearch=None, typoTolerance=None)
    client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(settings))["taskUid"])
    current = client.ask("GET", "/indexes/docs/settings")
    stats = client.ask("GET", "/indexes/docs/stats")
    if stats["isIndexing"] or current["searchCutoffMs"] != 60000:
        sys.exit("Store busy or settings did not take")
    result = {"documents": stats["numberOfDocuments"], "rules": current["rankingRules"], "names": NAMES, "rows": []}

    def ask(q, details=False):
        body = dict(q=q, attributesToRetrieve=["id"])
        if details:
            body["showPerformanceDetails"] = True
        return client.ask("POST", "/indexes/docs/search", json.dumps(body))

    def numbers(reply):
        n = [0] * 80
        for step in reply.get("performanceDetails", {}):
            parts = step.split()
            if len(parts) == 5 and parts[2] == "probe" and int(parts[3]) < 80:
                n[int(parts[3])] += int(parts[4])
        return n

    ask("health")
    time.sleep(2)
    for q in questions:
        ref = ask(q)
        first, again = ask(q, True), ask(q, True)
        errors = [name for name, r in (("first", first), ("again", again)) if r["hits"] != ref["hits"]]
        n = numbers(first)
        if numbers(again) != n:
            errors.append("unsteady")
        result["rows"].append(dict(q=q, errors=errors, total=ref["estimatedTotalHits"], n=n))
        if len(result["rows"]) % 20 == 0 or len(result["rows"]) == len(questions):
            tmp = out.with_name(out.name + ".new")
            tmp.write_text(json.dumps(result, ensure_ascii=False))
            tmp.replace(out)
            print(len(result["rows"]), "of", len(questions), flush=True)
    return result


def show(result):
    rows = result["rows"]
    s = [sum(r["n"][i] for r in rows) for i in range(80)]
    later = s[1] + s[2] + s[3]
    lost = sum(s[15:22])
    unjudged = later - s[6]
    print(f"{len(rows)} questions, {result['documents']} documents, {sum(1 for r in rows if r['errors'])} with differing pages or numbers")
    for i in sorted(NAMES):
        print(f"  {NAMES[i]:42} {s[i]:>14,}")
    if not later:
        return
    print(f"places read {s[0] + later:,}, of later words {later:,} ({later / max(1, s[0] + later):.1%})")
    print("of the later places, belonging to rows that:")
    for name, n in [("were read but not judged in the main walk", unjudged), ("were ruled out before judging", s[10]),
                    *[(f"lost by {RULES[i]}", s[15 + i]) for i in range(7)], ("were put off to a second pass", s[14]), ("were kept", s[8])]:
        print(f"  {name:42} {n:>14,} {n / later:7.1%}")
    print(f"at most to save, if every row out by the end had been out after its first word: {(unjudged + s[10] + lost) / later:.1%} of later places, "
          f"{(unjudged + s[10] + lost) / (s[0] + later):.1%} of all")
    def share(n):
        out = n[1] + n[2] + n[3] - n[6] + n[10] + sum(n[15:22])
        return out / max(1, n[0] + n[1] + n[2] + n[3])
    shares = sorted(share(r["n"]) for r in rows)
    print(f"per question, the same share of all places: median {shares[len(shares) // 2]:.1%}, 90th {shares[len(shares) * 9 // 10]:.1%}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("server", type=Path)
    p.add_argument("store", type=Path)
    p.add_argument("questions", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    if args.server.name == "show":
        return show(json.loads(args.out.read_text()))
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
        process, client, _ = start(str(args.server.resolve()), folder, "--log-level", "ERROR")
        try:
            os.sched_setaffinity(0, {cores[-1]})
            result = counts(client, questions, args.out)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            stop(process)
    show(result)


if __name__ == "__main__":
    main()
