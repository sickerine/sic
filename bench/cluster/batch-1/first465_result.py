"""first465_result.py WORK GUESSES: what 5-first465.sh found, in at most 50 lines."""
import collections, csv, json, os, statistics, sys

work, guesses = sys.argv[1:3]


def read(name):
    path = os.path.join(work, name)
    return json.load(open(path)) if os.path.exists(path) else {}


rows = {int(r["n"]): r for r in csv.DictReader(open(guesses), delimiter="\t")}
guess = lambda n: next((v for k, v in rows[n].items() if k.startswith("G at 465M") and v), "")
label = lambda n: rows[n]["label"].split(",")[0]
text = lambda n: (lambda b: b.get("boolean") or b.get("q", ""))(json.loads(rows[n]["request"]))[:44]
store, counts, four, eight = read("store.json"), read("counts.json").get("large", {}), {int(n): t for n, t in read("time-4.json").items()}, {int(n): t for n, t in read("time-all.json").items()}
if not store:
    sys.exit("NO ANSWER: no store")
best = {}
for n, turns in counts.items():
    if len(turns) > 1:
        best[int(n) + 1] = [min((t[1][i] > 0, t[0][i], t[2][i]) for t in turns.values())[1:] for i in (0, 1)]
differ = [int(n) + 1 for n, turns in counts.items() if any(t[3] for t in turns.values())]
colds = [read(f"cold-{one}.json") for one in ("base", "new")]
out = [f"{read('server.json').get('documents', store['documents']):,} papers, {store['segments']} segments, {store['bytes'] / 1e9:.1f} GB, format {store['format']}. Before -> now are the two builds"]
if read("server.json").get("joined"):
    out.append(f"SEGMENTS WERE JOINED while the times were taken: {read('server.json')['joined']} are gone")
missing = [f"{len(rows) - len(some)} {what}" for some, what in ((best, "counts"), (four, "times")) if len(some) < len(rows)] + [f"cold searches of {one}" for one, c in zip(("BASE", "NEW"), colds) if not c]
missing += [f"{3 - len(eight)} times on all cores"] if len(eight) < 3 else []
if missing:
    out.append("MISSING: " + ", ".join(missing))
out.append(f"replies: {f'{len(differ)} DIFFER: searches ' + ', '.join(map(str, differ[:12])) if differ else 'all the same with both builds'}")
if four:
    over = [n for n in four if four[n]["ms"] > 50]
    mix = [n for n in four if label(n) == "usual mix"]
    out.append(f"over 50 ms on 4 cores, in memory: {len(over)} of {len(four)} searches" + (f"; of the usual mix {sum(n in over for n in mix)} of {len(mix)}, {100 * sum(n in over for n in mix) / len(mix):.0f}% (guessed 33%, wrong if under 20 or over 45)" if mix else ""))
    if late := sum(t["late"] > 0 for t in four.values()):
        out.append(f"{late} searches still waited for the disk each time: their times are too high")
    kinds = collections.defaultdict(list)
    for n in four:
        kinds[label(n)].append(four[n]["ms"])
    out += ["", "ms on 4 cores: middle, longest, how many over 50"]
    parts = [f"{kind} {statistics.median(ms):,.0f}, {max(ms):,.0f}, {sum(m > 50 for m in ms)} of {len(ms)}" for kind, ms in kinds.items()]
    out += ["  " + " | ".join(parts[i:i + 3]) for i in range(0, min(len(parts), 24), 3)]
if any(colds):
    out += ["", "cold: ms, MB, rounds, waits of the busiest thread, before -> now"]
    middle = lambda c, i, name, unit=1: (lambda some: f"{statistics.median(some) / unit:,.0f}" if some else "?")([s["cold"][name] for s in (c.get("searches") or [[]] * 10)[i] if s["cold"][name] is not None])
    for i, n in enumerate([n for n in rows if label(n) == "segments and cold"][:10]):
        out.append(f"  {n:3} " + " | ".join(f"{middle(colds[0], i, name, unit)} -> {middle(colds[1], i, name, unit)}" for name, unit in (("ms", 1), ("bytes", 1e6), ("rounds", 1), ("in_a_row", 1))) + f" | {text(n)}")
if eight:
    out += ["", "now, ms on 1, 4 and all cores of the job: " + "; ".join(f"{n}: {best[n][1][1] if n in best else 0:,.0f}, {four.get(n, {}).get('ms', 0):,.0f}, {t['ms']:,.0f}" for n, t in sorted(eight.items()))]
some = [n for n in rows if n in best and n < min(m for m in rows if label(m) == "usual mix") and label(n) not in ("segments and cold", "cores")]
if some:
    out += ["", "billions of instructions before -> now (guessed), ms on 4 cores"]
    row = lambda n: f"{n}: {best[n][0][0] / 1e9:,.1f} -> {best[n][1][0] / 1e9:,.1f} ({float(guess(n) or 0):,.0f}), {four.get(n, {}).get('ms', 0):,.0f} {text(n)[:30]}"
    out += ["  " + " | ".join(row(n) for n in some[i:i + 2]) for i in range(0, len(some), 2)]
print("\n".join(line[:200] for line in out[:50]))
