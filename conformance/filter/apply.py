"""Compares which documents fit random filters in sic and in Meilisearch, or what's said against the filter.

    python3 conformance/filter/apply.py FILTER_TOOL MEILISEARCH [ROUNDS] [DOCUMENTS] [FILTERS] [SEED]
"""
import json
import os
import random
import subprocess
import sys
import tempfile

import documents
from reference import Reference


def main():
    tool, binary = sys.argv[1:3]
    rounds, count, filters, seed = [int(x) for x in sys.argv[3:]] + [4, 3000, 2000, 1][len(sys.argv) - 3:]
    checked = refused = wrong = 0
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        settings = {"filterableAttributes": documents.RULES[n % len(documents.RULES)]}
        # Later batches replace some of the documents of the earlier ones.
        batches = [[documents.document(r, k) for k in r.sample(range(count), count if i == 0 else count // 5)] for i in range(r.choice([1, 3]))]
        if len(batches) > 1:
            batches = [[documents.without_blanks(d) for d in b] for b in batches]
        with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
            m.call("PATCH", "/experimental-features", {f: True for f in ("containsFilter", "foreignKeys", "network", "multimodal")})
            m.write("POST", "/indexes", {"uid": "i", "primaryKey": "id"})
            m.write("PATCH", "/indexes/i/settings", settings)
            files = []
            for i, b in enumerate(batches):
                lines = "\n".join(json.dumps(d) for d in b)
                files.append(f"{dir}/{i}.ndjson")
                with open(files[-1], "w") as f:
                    f.write(lines + "\n")
                m.write("POST", "/indexes/i/documents", json.dumps(b))
            with open(dir + "/settings.json", "w") as f:
                json.dump(settings, f)
            subprocess.run([tool, "load", dir + "/index", dir + "/settings.json", *files], check=True)
            questions = [json.dumps({"filter": documents.tree(r)}) for _ in range(filters)]
            answers = subprocess.run([tool, "ask", dir + "/index", dir + "/settings.json"], input="\n".join(questions).encode(), stdout=subprocess.PIPE, check=True).stdout.splitlines()
            assert len(answers) == len(questions)
            for q, a in zip(questions, answers):
                ours = json.loads(a)
                status, theirs = m.call("POST", "/indexes/i/documents/fetch", '{"fields":["id"],"limit":1000000,' + q[1:])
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
                        print("round", n, q[:600])
                        if status != 200 or "keys" not in ours:
                            print("  ours  ", a.decode()[:500], "\n  theirs", json.dumps(theirs)[:500])
                        else:
                            a, b = set(ours["keys"]), set(want)
                            all = {str(d["id"]): d for b in batches for d in b}
                            print(f"  ours {len(a)}, theirs {len(b)}")
                            for k in list(a - b)[:2]:
                                print("  only ours  ", ascii(all[k])[:600])
                            for k in list(b - a)[:2]:
                                print("  only theirs", ascii(all[k])[:600])
    print(f"{checked} filters on {rounds} indexes of {count} documents, {refused} refused, {wrong} differ")
    sys.exit(wrong > 0)


main()
