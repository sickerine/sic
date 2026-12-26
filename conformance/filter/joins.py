"""Compares filters on other indexes, `_foreign`, with Meilisearch.

    python3 conformance/filter/joins.py FILTER_TOOL MEILISEARCH [ROUNDS] [DOCUMENTS] [FILTERS] [SEED]
"""
import json
import random
import subprocess
import sys
import tempfile

from reference import Reference


def main():
    tool, binary = sys.argv[1:3]
    rounds, count, filters, seed = [int(x) for x in sys.argv[3:]] + [4, 300, 500, 1][len(sys.argv) - 3:]
    checked = refused = found = wrong = 0
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
            m.call("PATCH", "/experimental-features", {"foreignKeys": True, "containsFilter": True})
            keys = [{"foreignIndexUid": i, "fieldName": f} for f, i in (("author", "j"), ("others", "j"), ("like", "i"), ("odd", "j")) if r.random() < .9]
            ask = [tool, "ask"]
            for uid, size in (("j", r.choice([50, count, 5 * count])), ("i", count)):
                settings = {"filterableAttributes": r.choice([["*", "n", "s", "id", "author", "others", "like"], ["n", "id", "author", "others", "like"], ["n", "author"]])}
                files = [f"{dir}/{uid}.{x}" for x in ("index", "json", "ndjson")]
                docs = [document(r, k, uid, count) for k in range(size)]
                with open(files[1], "w") as f:
                    json.dump(settings, f)
                with open(files[2], "w") as f:
                    f.writelines(json.dumps(d) + "\n" for d in docs)
                subprocess.run([tool, "load", *files], check=True)
                ask[2:2] = files[:2]
                m.write("POST", "/indexes", {"uid": uid, "primaryKey": "id"})
                m.write("PATCH", f"/indexes/{uid}/settings", {**settings, "foreignKeys": keys if uid == "i" else []})
                m.write("POST", f"/indexes/{uid}/documents", json.dumps(docs))
            questions = [{"filter": tree(r, count)} for _ in range(filters)]
            answers = subprocess.run(ask, input="\n".join(json.dumps({**q, "foreignKeys": keys}) for q in questions).encode(), stdout=subprocess.PIPE, check=True).stdout.splitlines()
            for q, a in zip(questions, answers):
                ours = json.loads(a)
                status, theirs = m.call("POST", "/indexes/i/documents/fetch", {"fields": ["id"], "limit": 1000000, **q})
                checked += 1
                if status != 200:
                    refused += 1
                    said = theirs["message"]
                    same = ours.get("message") in (said, said.replace("Index `i`: ", "", 1))
                    for _ in range(30):
                        # Which of two bad indexes it complains about is up to chance.
                        same = same or ours.get("message") == m.call("POST", "/indexes/i/documents/fetch", q)[1].get("message")
                else:
                    theirs = sorted(str(d["id"]) for d in theirs["results"])
                    found += theirs != []
                    same = "keys" in ours and sorted(ours["keys"]) == theirs
                if not same:
                    wrong += 1
                    if wrong <= 5:
                        print("round", n, q, "\n  ours  ", json.dumps(ours)[:400], "\n  theirs", json.dumps(theirs)[:400])
    print(f"{checked} filters on {rounds} indexes of {count} documents, {refused} refused, {found} find something, {wrong} differ")
    sys.exit(wrong > 0)


def document(r, key, uid, count):
    d = {"id": key if r.random() < .8 else f"k{key}", "n": r.randrange(100), "s": r.choice(["one", "two", "three"])}
    if uid == "i":
        d.update(author=some_key(r, count), others=[some_key(r, count) for _ in range(r.randrange(4))], like=some_key(r, count))
    return d


def some_key(r, count):
    k = r.randrange(count)
    return r.choice([k, k, str(k), f"k{k}", None])


def test(r, count):
    f = r.choice(["n", "n", "n", "id", "id", "s", "s", "unknown"] if r.random() < .3 else ["n"])
    return f"{f} {r.choice(['<', '>', '<=', '=', '!='])} {r.choice([r.randrange(100), r.randrange(count), 'one'])}" if r.random() < .8 else f"{f} EXISTS"


def tree(r, count, depth=0, inside=False):
    parts = []
    for _ in range(r.choice([1, 1, 2, 3])):
        k = r.random()
        if k < (.03 if inside else .6):
            p = f"_foreign({r.choice(['author', 'author', 'others', 'others', 'like', 'like', 'odd', 'zzz'] if r.random() < .3 else ['author', 'others', 'like'])}, {tree(r, count, depth + 1, True)})"
        elif k < .7 and depth < 3:
            p = f"({tree(r, count, depth + 1, inside)})"
        else:
            p = test(r, count)
        parts.append(("NOT " if r.random() < .15 else "") + p)
    out = parts[0]
    for p in parts[1:]:
        out += r.choice([" AND ", " OR "]) + p
    return out


main()
