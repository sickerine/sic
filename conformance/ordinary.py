#!/usr/bin/env python3
"""Asks Meilisearch and another program for what's in real documents, as people would, and counts the answers that differ.

    ordinary.py BINARY MEILISEARCH FILE [--title title] [--text overview] [--documents 5000] [--questions 6000] [--seed 1]
                [--settings JSON] [--ask JSON] [--chosen 0.5] [--thresholds] [--out FILE]

FILE is a JSON array or has a document per line; only the title and the text are taken. A question is two to five words
of one document, mostly in a row. Some are misspelt or written as one, and often the last isn't finished. All questions
go to an index with the default ranking rules, and the first half also to one that puts nearness before typos.
"""
import argparse
import collections
import itertools
import json
import random
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare import Side, differences

RULES = {"default rules": None, "nearness first": ["words", "proximity", "typo", "exactness"]}


def documents(options, r):
    """A random choice from the first documents of the file that have a title."""
    with options.file.open() as file:
        array = file.read(1) == "["
        file.seek(0)
        all_ = json.load(file) if array else map(json.loads, file)
        usable = ({"title": d[options.title], "text": d.get(options.text) or ""} for d in all_ if d.get(options.title))
        some = list(itertools.islice(usable, options.documents * 10))
    return [{"id": i, **d} for i, d in enumerate(r.sample(some, min(options.documents, len(some))))]


def misspelt(word, r):
    if len(word) < 5:
        return word
    i = r.randrange(1, len(word) - 1)
    return r.choice([word[:i] + word[i + 1:], word[:i] + word[i + 1] + word[i] + word[i + 2:], word[:i] + r.choice("aeiorst") + word[i + 1:]])


def question(options, documents, r):
    while True:
        field = r.choice(["title", "text"])
        words = re.findall(r"[^\W\d_]{2,}", r.choice(documents)[field].lower())
        if len(words) > 1:
            break
    count = min(r.choice([2, 2, 3, 3, 4, 5]), len(words))
    first = r.randrange(len(words) - count + 1)
    asked = words[first:first + count] if r.random() < .6 else r.sample(words, count)
    if r.random() < .3:
        i = r.randrange(count)
        asked[i] = misspelt(asked[i], r)
    if r.random() < .1 and count > 2:
        asked[:2] = [asked[0] + asked[1]]
    if r.random() < .4:
        asked[-1] = asked[-1][:r.randint(1, len(asked[-1]))]
    q = {"q": " ".join(asked), "attributesToRetrieve": ["id"], "showRankingScore": True}
    if r.random() < options.chosen:
        q["attributesToSearchOn"] = [field]
    if options.thresholds:
        q["rankingScoreThreshold"] = r.choice([.1, .3, .5, .6, .7, .8, .9, .95])
    return q | options.ask


def kind(real, other):
    """What differs in two answers, the worst first."""
    if "hits" not in real or "hits" not in other:
        return "an error"
    if [hit["id"] for hit in real["hits"]] != [hit["id"] for hit in other["hits"]]:
        return "documents or their order"
    return "scores" if differences(real["hits"], other["hits"], 1e-9) else "how many there are"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("binary", type=Path)
    parser.add_argument("meilisearch", type=Path)
    parser.add_argument("file", type=Path)
    parser.add_argument("--title", default="title")
    parser.add_argument("--text", default="overview")
    parser.add_argument("--documents", type=int, default=5000)
    parser.add_argument("--questions", type=int, default=6000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--settings", type=json.loads, default={}, help="more settings of both indexes")
    parser.add_argument("--ask", type=json.loads, default={}, help="what every search has besides its words")
    parser.add_argument("--chosen", type=float, default=0, help="the share of searches in one field, the title or the text")
    parser.add_argument("--thresholds", action="store_true", help="give each search a rankingScoreThreshold")
    parser.add_argument("--out", type=Path, help="gets the searches whose answers differ")
    options = parser.parse_args()
    r = random.Random(options.seed)
    records = documents(options, r)
    questions = [question(options, records, r) for _ in range(options.questions)]
    found, asked, hits = [], 0, 0
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(2) as pool:
        sides = [Side(binary.resolve(), f"{folder}/{name}") for name, binary in (("real", options.meilisearch), ("other", options.binary))]

        def both(method, path, body):
            answers = list(pool.map(lambda side: side.ask({"method": method, "path": path, "body": body}), sides))
            for answer in answers:
                if answer.get("task", {}).get("status", "succeeded") != "succeeded" or not isinstance(answer["body"], dict):
                    raise SystemExit(f"{method} {path}: {str(answer)[:500]}")
            return [answer["body"] for answer in answers]

        try:
            for i, (name, rules) in enumerate(RULES.items()):
                settings = {"searchableAttributes": ["title", "text"], "searchCutoffMs": 60000, **({"rankingRules": rules} if rules else {}), **options.settings}
                both("PATCH", f"/indexes/{i}/settings", settings)
                both("POST", f"/indexes/{i}/documents", records)
                some, differ = questions[:len(questions) // (i + 1)], collections.Counter()
                for q in some:
                    real, other = both("POST", f"/indexes/{i}/search", q)
                    asked += 1
                    hits += bool(real.get("hits"))
                    if differences(real, other, 1e-9):
                        differ[kind(real, other)] += 1
                        found.append({"settings": settings, "q": q, "expected": real, "got": other})
                print(f"{name}: {len(some)} searches, {sum(differ.values())} differ {dict(differ) or ''}", flush=True)
        finally:
            for side in sides:
                side.stop()
    for one in found[:10]:
        print(f"  {kind(one['expected'], one['got'])}: {json.dumps(one['q'], ensure_ascii=False)}")
    if options.out:
        options.out.write_text(json.dumps(found, indent=1, ensure_ascii=False))
    print(f"seed {options.seed}: {asked} searches of {len(records)} documents, {hits} with hits, {len(found)} differ")
    sys.exit(bool(found))


if __name__ == "__main__":
    main()
