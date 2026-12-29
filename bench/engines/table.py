#!/usr/bin/env python3
"""Writes the results of run.py as tables in Markdown: table.py RESULTS SET FILES"""
import json, os, sys
from questions import KINDS

folder, name, files = sys.argv[1:]
ORDER = ["sic", "meilisearch", "elasticsearch", "tantivy", "quickwit", "manticore", "typesense", "vespa"]
found = [json.load(open(p)) for e in ORDER if os.path.exists(p := f"{folder}/{e}-{name}-{files}.json")]


def table(head, rows):
    print("| " + " | ".join(head) + " |\n|---|" + "---:|" * (len(head) - 1))
    for r in rows:
        print("| " + " | ".join(r) + " |")
    print()


def short(x):
    return "–" if x is None else f"{x:.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 else f"{x:.2f}"


mb = lambda x: None if x is None else x / 1e6
table(["", "searchable s", "settled s", "processor s", "memory MB", "disk MB", "of it documents MB", "start s", "start cold s"],
      [[f"{r['engine']} {r['version']}", *map(short, (r["load"]["searchable"], r["load"]["settled"], r["load"]["cpu"], mb(r["load"]["peak"]), mb(r["load"]["disk"]),
                                  mb(r["load"].get("documents_disk")), r["warm"]["start_seconds"], r["cold"]["start_seconds"]))] for r in found if "cold" in r])
for title, step, cell in (("Warm, ms: half of the questions within, 95% within", "warm", lambda x: f"{short(x['p50'])} / {short(x['p95'])}"),
                          ("Cold, ms: half of the questions within, MB read, and in how many reads", "cold", lambda x: f"{short(x['p50'])} / {short(x['read'] / 1e6)} / {x['reads']:.0f}")):
    print(title + "\n")
    table(["", *(["nothing"] if step == "warm" else []), *KINDS],
          [[f"{r['engine']} {r['version']}", *([short(r["warm"]["floor"])] if step == "warm" else []), *(cell(r[step][k]) if k in r[step] else "–" for k in KINDS)] for r in found if step in r])
print("Matches of all questions together\n")
table(["", *KINDS], [[f"{r['engine']} {r['version']}", *(f"{sum(r['counts'][k]):,}" if k in r.get("counts", {}) else "–" for k in KINDS)] for r in found])
