#!/usr/bin/env python3
"""Tells from a result of large.py with questions/in_titles.json, one search to a line, whether an idea for searches in titles is worth it.

    in_titles.py titles PAIR.json    a store of titles only, asked without attributesToSearchOn, against one of all fields asked with it
    in_titles.py bit PAIR.json       bits that say which fields a paper has a word in, against a store without them

The numbers are the lowest of all rounds. It ends with 0 for yes, 1 for no and 2 if it isn't clear or can't be told. For `titles` a yes is that the middle one of
the 20 ordinary searches gets at least 3 times cheaper: the middle of the 20 ratios. The two middles compared are only told beside it. The replies may differ,
for fewer words let limits on spellings and endings cut elsewhere. For `bit` a yes is 8% fewer instructions for each of the two kinds together, none of the ten
searches that take most without the bits over 5% dearer with them, and all replies the same. The kind `dear`, two common words in titles that an earlier
form of the bits made dearer, only counts among those ten."""
import json, statistics, sys

what, result = sys.argv[1], json.load(open(sys.argv[2]))
asked, rounds = result["questions"], result["rounds"]
kinds = list(dict.fromkeys(kind for kind, _ in asked))
best = [[min((r["faults"][n][i] > 0, r["counts"][n][i]) for r in rounds) for i in (0, 1)] for n in range(len(asked))]
counts = [[count / 1e6 for _, count in sides] for sides in best]
ms = [[min(r["ms"][n][i] for r in rounds) for i in (0, 1)] for n in range(len(asked))]


def apart(replies):
    """Which of IDs, order, scores and totals differ."""
    if any("refused" in reply for reply in replies):
        return "refused"
    hits = [[(hit["id"], hit.get("_rankingScore")) for hit in reply["hits"]] for reply in replies]
    ids, scores = [[i for i, _ in side] for side in hits], [sorted(s for _, s in side) for side in hits]
    totals = [reply.get("estimatedTotalHits", reply.get("totalHits")) for reply in replies]
    found = [name for name, a, b in (("IDs", *map(sorted, ids)), ("order", *ids), ("scores", *scores), ("total", *totals)) if a != b]
    return " ".join(x for x in found if x != "order" or "IDs" not in found) or "other fields"


different = {d["question"]: apart(d["replies"]) for r in rounds for d in r["different"]}
print(f"{result['base']} and {result['new']}, {len(rounds)} rounds: million instructions | ms | what differs")
for n, (kind, body) in enumerate(asked):
    print(f"{counts[n][0]:.1f} {counts[n][1]:.1f} | {ms[n][0]:.1f} {ms[n][1]:.1f} | {different.get(n, 'same')} | {kind}: {body['q']}")
print(f"{len(different)} of {len(asked)} replies differ; {sum(any(late for late, _ in sides) for sides in best)} searches had pages from the disk in every round")
ratio, share = {}, {}
for kind in kinds:
    some = [n for n, (k, _) in enumerate(asked) if k == kind]
    for name, table, unit in (("instructions", counts, "million"), ("time", ms, "ms")):
        middles, sums = ([f(table[n][i] for n in some) for i in (0, 1)] for f in (statistics.median, sum))
        if name == "instructions":
            between, ratio[kind], share[kind] = middles[0] / middles[1], statistics.median(table[n][0] / table[n][1] for n in some), sums[1] / sums[0]
        print(f"{kind}, {name}: middle {middles[0]:.1f} -> {middles[1]:.1f} {unit}, together {sums[0]:.1f} -> {sums[1]:.1f}, {(sums[1] / sums[0] - 1) * 100:+.1f}%")
    print(f"{kind}: {ratio[kind]:.2f} times fewer instructions in the middle of the ratios, {between:.2f} between the two middles")
if "refused" in different.values():
    print("NOT CLEAR: a search was refused"), sys.exit(2)
if what == "titles":
    yes = ratio[kinds[0]] >= 3
    print("YES: at least 3 times" if yes else "NO: less than 3 times")
    sys.exit(not yes)
if different:
    print("NOT CLEAR: replies differ, and they have to be the same"), sys.exit(2)
slowest = sorted(range(len(asked)), key=lambda n: -counts[n][0])[:10]
dearer = [f"{asked[n][1]['q']} {(counts[n][1] / counts[n][0] - 1) * 100:+.1f}%" for n in slowest if counts[n][1] > counts[n][0] * 1.05]
print("the ten that take most: " + ", ".join(f"{asked[n][1]['q']} {(counts[n][1] / counts[n][0] - 1) * 100:+.1f}%" for n in slowest))
fewer = all(share[kind] <= 0.92 for kind in kinds if kind != "dear")
print("YES: at least 8% fewer for each kind, and none of the ten slowest over 5% dearer" if fewer and not dearer else
      "NO: " + " and ".join([*(["less than 8% for a kind"] if not fewer else []), *(["dearer by over 5%: " + ", ".join(dearer)] if dearer else [])]))
sys.exit(not fewer or bool(dearer))
