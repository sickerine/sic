"""Compares which documents fit random filters in sic and in Meilisearch, or what's said against the filter.

    python3 conformance/filter/apply.py FILTER_TOOL MEILISEARCH [ROUNDS] [DOCUMENTS] [FILTERS] [SEED]
"""
import json
import random
import sys
import tempfile

import both
import documents
from reference import Reference


def main():
    tool, binary = sys.argv[1:3]
    rounds, count, filters, seed = [int(x) for x in sys.argv[3:]] + [4, 3000, 2000, 1][len(sys.argv) - 3:]
    checked = refused = wrong = 0
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        settings = {"filterableAttributes": documents.RULES[n % len(documents.RULES)]}
        with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
            b = both.Both(tool, m, dir, settings, both.batches(r, count))
            questions = [{"filter": documents.tree(r)} for _ in range(filters)]
            for q, a in zip(questions, b.ask(questions)):
                ours = json.loads(a)
                status, theirs = m.call("POST", "/indexes/i/documents/fetch", {"fields": ["id"], "limit": 1000000, **q})
                checked += 1
                if status != 200:
                    refused += 1
                    said = theirs["message"].replace("Index `i`: ", "", 1)
                    same = ours.get("message") == said and theirs["code"] in ("invalid_document_filter", "invalid_search_filter")
                else:
                    want = sorted(str(d["id"]) for d in theirs["results"])
                    same = "keys" in ours and sorted(ours["keys"]) == want
                if not same:
                    wrong += 1
                    if wrong <= 5:
                        show(n, q, ours, status, theirs, b.newest)
    print(f"{checked} filters on {rounds} indexes of {count} documents, {refused} refused, {wrong} differ")
    sys.exit(wrong > 0)


def show(n, q, ours, status, theirs, newest):
    print("round", n, json.dumps(q)[:600])
    if status != 200 or "keys" not in ours:
        print("  ours  ", json.dumps(ours)[:500], "\n  theirs", json.dumps(theirs)[:500])
        return
    a, b = set(ours["keys"]), {str(d["id"]) for d in theirs["results"]}
    print(f"  ours {len(a)}, theirs {len(b)}")
    for k in list(a - b)[:2]:
        print("  only ours  ", ascii(newest[k])[:600])
    for k in list(b - a)[:2]:
        print("  only theirs", ascii(newest[k])[:600])


main()
