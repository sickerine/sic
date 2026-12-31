"""decide.py check RESULTS...: ends with 1 and says why if sic lost a change, showed a wrong one or failed.
decide.py b|c a-*/results.jsonl: what step a says about the steps after it, by the rules on the page. Prints the rate and Elasticsearch's way for b, or its way and RATE:KIND,KIND... for c.

An engine holds a rate if its changes didn't pile up or fall behind at it nor at a lower one. A kind's common rate is 2,000 if all three hold
it, otherwise the highest that all three hold, and the lowest tried if one holds none. Elasticsearch takes the way to refresh that is better in
more kinds: the one that holds the higher common rate, or with the same rate the lower 99 of 100 until visible. With as many kinds each, `asked`."""
import json, sys

if sys.argv[1] == "check":
    bad = [f"{p}: round {x['round']}, {x['name']} ended with {x['ended']}, wrong answers: {(x['result'] or {}).get('wrong', 'not compared')}" for p in sys.argv[2:] for x in list(map(json.loads, open(p)))[1:]
           if x["name"].startswith("sic") and (x["ended"] not in (0, "too slow") or x["ended"] == 0 and (x["result"] or {}).get("wrong", 1) not in (0, "not compared, changes still wait"))]
    print(*bad, sep="\n", end="\n" if bad else "")
    sys.exit(bool(bad))
runs, kinds, rates = {}, [], []
for x in [x for p in sys.argv[2:] for x in map(json.loads, open(p))]:
    if "how" in x:
        kinds += x["how"]["kinds"]
        rates = sorted(x["how"]["rates"])
        continue
    r = x["result"]
    if x["ended"] != 0 or not r or isinstance(r.get("wrong"), int) and r["wrong"]:
        sys.exit(f"{x['name']} ended with {x['ended']}, wrong {r and r.get('wrong')}: look at it first")
    who = "sic" if x["name"].startswith("sic") else "meilisearch" if x["name"].startswith("Meili") else "100ms" if "100 ms" in x["name"] else "asked"
    runs.setdefault(who, {}).update({(b["kind"], b["a second"]): b for b in r["both"]})
if {*runs} != {"sic", "meilisearch", "asked", "100ms"}:
    sys.exit(f"only {sorted(runs)} are there")
if sorted(kinds) != ["delete", "field", "label", "price", "text", "whole"] or any({k for k, _ in r} != {*kinds} for r in runs.values()):
    sys.exit(f"step a isn't through: {kinds}, {({w: sorted({k for k, _ in r}) for w, r in runs.items()})}")

# What's deleted comes last, as it's gone then.
kinds = ["price", "label", "text", "field", "whole", "delete"]

def holds(who, kind):
    best = 0
    for rate in rates:
        b = runs[who].get((kind, rate))
        if not b or b["piles up"] or "fell behind after" in b:
            break
        best = rate
    return best

def common(way, kind):
    least = min(holds(w, kind) for w in ("sic", "meilisearch", way))
    return max(min(2000, least), rates[0])

won = {"asked": 0, "100ms": 0}
for kind in kinds:
    held = {w: (common(w, kind), min(holds(w, kind), common(w, kind))) for w in won}
    p99 = {w: runs[w][kind, held[w][0]]["visible"]["p99"] if (kind, held[w][0]) in runs[w] else 1e9 for w in won}
    better = min(won, key=lambda w: (-held[w][0], -held[w][1], p99[w]))
    won[better] += 1
    print(f"{kind}: holds {({w: holds(w, kind) for w in runs})}, 99 of 100 {p99}, better {better}", file=sys.stderr)
way = "100ms" if won["100ms"] > won["asked"] else "asked"
at = {}
for kind in kinds:
    at.setdefault(common(way, kind), []).append(kind)
print(f"Elasticsearch: {way}, better in {won[way]} of {len(kinds)}; rates {at}", file=sys.stderr)
groups = sorted(at.items(), key=lambda g: ("delete" in g[1], -g[0]))
print(f"{common(way, 'price')} {way}" if sys.argv[1] == "b" else way + " " + " ".join(f"{r}:{','.join(k)}" for r, k in groups))
