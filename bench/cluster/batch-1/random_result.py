"""What batch.sh found, in at most 50 lines: the counts, and for each difference its case, its last request and what's different."""
import collections, glob, json, os, re, sys
out = sys.argv[1]
rows = [line.split() for line in open(out + "/done")]
if not rows:
    sys.exit(1)
lines, kinds, shown = open(out + "/summary.txt").read().splitlines()[:1], collections.defaultdict(lambda: [0, 0, 0, 0]), set()
for name, asked, new in rows:
    one = kinds[name.rsplit("-", 1)[0]]
    one[0] += 1; one[1] += int(asked); one[2] += int(new) if new != "broken" else 0; one[3] += new == "broken"
lines.append(f"{'kind':12} {'rounds':>7} {'replies':>10} {'new':>5} {'broke off':>10}")
lines += [f"{kind:12} {a:7} {b:10,} {c:5} {d:10}" for kind, (a, b, c, d) in kinds.items()]
lines.append(("WRONG: " if any(one[2] or one[3] for one in kinds.values()) else "RIGHT: ") + f"{sum(one[1] for one in kinds.values()):,} replies, {sum(one[2] for one in kinds.values())} new differences")
for name in sorted(os.listdir(out + "/new")):
    log = open(f"{out}/new/{name}/{name}.txt", errors="replace").read()
    for found in re.finditer(r"^(\d+)\. (.*?)  \[(case [^,\]]*).*\]\n((?:  .*\n)*)", log, re.M):
        number, kind, case, body = found.groups()
        if kind in shown:
            continue
        shown.add(kind)
        last = next((l.strip() for l in reversed(body.splitlines()) if re.match(r"  (far: )?(GET|POST|PUT|PATCH|DELETE) ", l)), "")
        lines += [f"{name}/{number}.json, {case}: {kind}"[:170], f"    {last}"[:170]]
    for ended in re.finditer(r"^ended: .*", log, re.M):
        lines.append(f"{name}: {ended[0].split('  [')[0]}"[:170])
if len(lines) > 50:
    lines = lines[:49] + [f"and {len(lines) - 49} lines more in the files"]
print("\n".join(lines))
