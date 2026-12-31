#!/usr/bin/env python3
"""products.py STEP FOLDER OUT [STATUS]: what the race on changing products has so far, in at most 50 lines, and in OUT as JSON without the single times.

With the STATUS of steps.sh it ends with RIGHT, WRONG or INCOMPLETE, and with 0, 1 or 3. Without it the job is still running, or was ended."""
import glob, json, os, statistics, sys

step, folder, out = sys.argv[1:4]
WHO = {"sic": "sic", "Meilisearch": "Meilisearch", "asked": "Elastic., asked", "100 ms": "Elastic., 100 ms"}


def who(name):
    return next(v for k, v in WHO.items() if k in name) if "Elastic" in name else name.split(",")[0]


def middle(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def ms(v):
    return "-" if v is None else "over a minute" if v >= 60000 else f"{v:,.0f}" if v >= 10 else f"{v:.1f}"


runs, aside = {}, {}
for path in sorted(glob.glob(f"{folder}/*/results.jsonl")):
    part = path.split("/")[-2]
    if part.startswith("a-") and step != "a":
        continue
    runs[part] = [json.loads(line) for line in open(path)]
    if os.path.exists(path.replace("results", "thrown-away")):
        aside[part] = [json.loads(line) for line in open(path.replace("results", "thrown-away"))]
kept, wrong = {"step": step, "runs": []}, []
versions, load, most, warm = {}, [], [0, 0, 0, 0], []
rows = {}
for part, lines in runs.items():
    for x in lines[1:]:
        r = x["result"] or {}
        name = who(x["name"])
        versions.setdefault(name.split(",")[0].replace("Elastic.", "Elasticsearch"), set()).add(r.get("version", "?"))
        if x["ended"] != 0 or r.get("wrong") not in (0, "not compared, changes still wait"):
            wrong.append(f"{part} round {x['round']}, {name}: ended with {x['ended']}, wrong answers: {r.get('wrong', 'not compared')}")
        if u := r.get("used"):
            load.append(u["load"]["most"])
            most = [max(a, b) for a, b in zip(most, (u["others"], u["stolen"], u.get("throttled", 0), max((b["clients"]["busy"] for b in r.get("both", [])), default=0)))]
        if (w := r.get("warm")) and part == "b":
            by = {}
            for at, t in w.get("times", {}).get("visible", []) + [[at + 1000, t] for at, t in r["both"][0].get("times", {}).get("visible", [])] if r.get("both") else []:
                by.setdefault(int(at // 10), []).append(t)
            warm.append((name, [ms(statistics.median(v)) for k, v in sorted(by.items()) if k < 100][:12], [ms(statistics.median(v)) for k, v in sorted(by.items()) if k >= 100][:3]))
        for b in r.get("both", []):
            rows.setdefault((part, b["kind"], b["a second"]), {}).setdefault(name, []).append(b)
        short = {k: v for k, v in r.items() if k not in ("both", "warm")}
        slim = lambda b: {k: v for k, v in b.items() if k not in ("times", "behind")}
        kept["runs"].append({"part": part, **{k: v for k, v in x.items() if k != "result"}, **short, "warm": slim(r.get("warm", {})), "both": [slim(b) for b in r.get("both", [])]})
kept["machine"] = {part: lines[0]["machine"] for part, lines in runs.items()}
kept["thrown away"] = {part: [[x["round"], x["name"], x.get("disturbed", "stopped in the middle")] for x in some] for part, some in aside.items()}
with open(out + ".new", "w") as f:
    json.dump(kept, f)
os.replace(out + ".new", out)

names = list(dict.fromkeys(n for r in rows.values() for n in r))
print(f"\n{', '.join(f'{k} ' + '/'.join(sorted(v)) for k, v in versions.items())}")
print("Milliseconds until a change is seen by a search, middle / 99 of 100, then 99 of 100 searches beside. The middle of the rounds. * its changes pile up\n")
print(f"{'':32}{'rounds':>7}" + "".join(f"{n:>30}" for n in names))
for (part, kind, rate), of in rows.items():
    cells = []
    for n in names:
        b = of.get(n, [])
        v = lambda k: middle([x["visible"].get(k) for x in b])
        cells.append(f"{ms(v('p50'))} / {ms(v('p99'))}, {ms(middle([x['searches']['all'].get('p99') for x in b]))}{'*' if any(x['piles up'] or 'fell behind after' in x for x in b) else ' '}" if b else "")
    print(f"{part.split('-')[0]:6}{kind:8}{rate:>9,.0f} a second  {max(map(len, of.values())):>6}" + "".join(f"{c:>30}" for c in cells))
for name, before, after in warm:
    print(f"warm-up, {name}: middle by ten seconds {', '.join(before)}; then counted: {', '.join(after)}")
print(f"\nOthers had at most {most[0]:.1%} of our processors' time in a run, the host {most[1]:.1%}, made to wait {most[2]:.1%}; the clients were busy for {most[3]:.0%} at most. Load of the whole node up to {max(load, default=0):.0f}")
for part, some in aside.items():
    again = {x["round"] for x in some if "disturbed" in x}
    print(f"thrown away in {part}: round {', '.join(map(str, sorted({x['round'] for x in some})))}, {len(some)} runs{', disturbed: ' + str(sorted(again)) if again else ', stopped in the middle'}")
print(*wrong[:6], sep="\n")
if len(sys.argv) > 4:
    status = sys.argv[4]
    said = {"0": "RIGHT: every round counts", "1": "INCOMPLETE: not every round counts" if not wrong else "WRONG", "3": "INCOMPLETE: stopped"}.get(status, "WRONG")
    print(f"{said} (steps.sh ended with {status})")
    sys.exit(0 if said.startswith("RIGHT") else 3 if said.startswith("INCOMPLETE") else 1)
print("NOT THROUGH: what's here counts, send the same job again to go on")
