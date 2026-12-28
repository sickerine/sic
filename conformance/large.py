#!/usr/bin/env python3
"""Asks Meilisearch and another program the same searches of an index with many documents: sorted ones, ones with
distinct values, and pages far down.

    large.py BINARY MEILISEARCH [--seed 1] [--documents 200000] [--questions 300] [--out FILE]

It asks them in four states of the index: loaded in parts, after deletions and updates, after other settings, and after
a restart. Three seeds in a row have three orders of the ranking rules. FILE gets the searches whose answers differ.
"""
import argparse
import collections
import json
import random
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare import Side, differences
from engine import Engine

WORDS = ("mountain mountains fountain maintain river rivers driver silver slither the of science sciences conscience neural neuron network "
         "networks computer computers commuter analysis analyses paper people people's maple model models modern").split()
RULES = [["sort", "words", "typo", "proximity", "attribute", "exactness"], ["words", "sort", "typo", "proximity", "attribute", "exactness"],
         ["words", "typo", "proximity", "attributeRank", "sort", "wordPosition", "exactness"]]
FIELDS = ["up", "down", "few", "late", "name"]


class World:
    """Random documents and searches of them."""

    def __init__(self, seed, count):
        self.r, self.count = random.Random(seed), count
        self.words = self.r.sample(WORDS, len(WORDS))
        self.weights = [1 / (i + 1) ** .8 for i in range(len(WORDS))]

    def title(self):
        return " ".join(self.r.choices(self.words, self.weights, k=self.r.randint(1, 6)))

    def document(self, i):
        r = self.r
        d = {"id": i, "title": self.title(), "body": self.title() if r.random() < .5 else "",
             # Values that rise and fall with the numbers of the documents, a few that many share, and one with its largest at the end.
             "up": i // r.choice([1, 1000]), "down": (self.count - i) // 500, "few": r.randint(0, 4),
             "late": 1000 if i > self.count * .9 and r.random() < .01 else r.randint(0, 20), "name": r.choice("abcdefgh") * r.randint(1, 3)}
        if r.random() < .2:
            del d["few"]
        if r.random() < .02:
            d["late"] = [r.randint(0, 2000), r.randint(0, 20)]
        if r.random() < .3:
            d["name"] = None
        return d

    def typo(self, word):
        if len(word) < 5:
            return word
        i = self.r.randint(1, len(word) - 2)
        return self.r.choice([word[:i] + word[i + 1:], word[:i] + self.r.choice("aeiou") + word[i:],
                              word[:i] + word[i + 1] + word[i] + word[i + 2:], word[:i] + self.r.choice("xyz") + word[i + 1:]])

    def question(self, kind):
        r = self.r
        word = r.choice(WORDS)
        q = {"attributesToRetrieve": ["id"], "showRankingScore": True}
        if kind == "deep":
            q["q"] = r.choice([word, word + " ", "the", "of", self.typo(word)])
        else:
            q["q"] = r.choice([word, word + " ", word[:r.randint(1, 4)], self.typo(word), "the", "of", f'"{word}"', word + " " + r.choice(WORDS), ""])
        if kind == "sort" or kind == "distinct" and r.random() < .5:
            q["sort"] = [f"{field}:{r.choice(['asc', 'desc'])}" for field in r.sample(FIELDS, r.choice([1, 1, 1, 2, 3]))]
        if kind == "distinct":
            q["distinct"] = r.choice(["few", "down", "up", "late"])
        if r.random() < .2:
            q["filter"] = r.choice(["few = 1", "late > 500", f"up < {self.count // 2}", "few NOT EXISTS"])
        if r.random() < .15:
            q["rankingScoreThreshold"] = r.choice([0, .3, .7, .9])
        if r.random() < .2:
            q["facets"] = ["few"]
        if r.random() < .2:
            q["matchingStrategy"] = r.choice(["all", "frequency"])
        if r.random() < .35:
            size = r.choice([1, 5, 20, 100])
            q |= {"page": r.randint(1, max(1, 3000 // size) if kind == "deep" else 4), "hitsPerPage": size}
        else:
            q |= {"offset": r.choice([20, 500, 980, 995, 2990, 2999] if kind == "deep" else [0, 0, 0, 1, 20, 300]), "limit": r.choice([1, 5, 20, 100])}
        return q


class Kept(Side):
    """A server that can start again with what it has."""

    def again(self):
        self.connection.close()
        self.engine.stop()
        self.engine = Engine(self.binary, self.engine.folder)
        self.connection.port = self.engine.port


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("binary", type=Path)
    parser.add_argument("meilisearch", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--documents", type=int, default=200000)
    parser.add_argument("--questions", type=int, default=300, help="in each state")
    parser.add_argument("--out", type=Path)
    options = parser.parse_args()
    began, count = time.monotonic(), options.documents
    world = World(options.seed, count)
    r, found, asked, differ = world.r, [], collections.Counter(), collections.Counter()

    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(2) as pool:
        sides = [Kept(binary.resolve(), f"{folder}/{name}") for name, binary in (("real", options.meilisearch), ("other", options.binary))]

        def both(method, path, body):
            step = {"method": method, "path": path, "body": body}
            answers = list(pool.map(lambda side: side.ask(step), sides))
            for answer in answers:
                if answer["status"] not in (200, 202) or answer.get("task", {}).get("status", "succeeded") != "succeeded":
                    raise SystemExit(f"{method} {path}: {str(answer)[:500]}")
            return answers

        def compare(state):
            before = sum(differ.values())
            for i in range(options.questions):
                kind = ("sort", "distinct", "sort", "deep")[i % 4]
                q = world.question(kind)
                real, other = both("POST", "/indexes/i/search", q)
                asked[kind] += 1
                asked["hits"] += len(real["body"]["hits"])
                if places := differences(real["body"], other["body"]):
                    differ[kind] += 1
                    found.append({"state": state, "settings": settings, "q": q, "expected": real["body"], "got": other["body"]})
                    if len(found) <= 10:
                        print(f"  {state}, {kind}: {json.dumps(q)}\n    {len(places)} places, first {str(places[0])[:200]}", flush=True)
            print(f"{state}: {options.questions} searches, {sum(differ.values()) - before} differ, {time.monotonic() - began:.0f} s", flush=True)

        try:
            settings = {"searchableAttributes": ["title", "body"], "filterableAttributes": FIELDS[:4], "sortableAttributes": FIELDS,
                        "rankingRules": RULES[options.seed % 3], "pagination": {"maxTotalHits": r.choice([1000, 3000])}, "searchCutoffMs": 60000}
            both("POST", "/indexes", {"uid": "i", "primaryKey": "id"})
            both("PATCH", "/indexes/i/settings", settings)
            documents = [world.document(i) for i in range(count)]
            for part in range(4):
                both("POST", "/indexes/i/documents", documents[count * part // 4:count * (part + 1) // 4])
            compare("loaded in parts")
            both("POST", "/indexes/i/documents/delete-batch", r.sample(range(count), count // 50))
            both("POST", "/indexes/i/documents", [world.document(i) for i in r.sample(range(count), count // 50)])
            compare("after deletions and updates")
            settings |= {"searchableAttributes": ["body", "title"], "rankingRules": RULES[(options.seed + 1) % 3], "stopWords": ["of"],
                         "distinctAttribute": r.choice([None, "few", "down"])}
            both("PATCH", "/indexes/i/settings", settings)
            compare("after other settings")
            for side in sides:
                side.again()
            compare("after a restart")
        finally:
            for side in sides:
                side.stop()
    if options.out:
        options.out.write_text(json.dumps(found, indent=1, ensure_ascii=False))
    hits = asked.pop("hits")
    print(f"seed {options.seed}: {sum(asked.values())} searches of {count} documents with {hits} hits, {len(found)} differ; asked {dict(asked)}, differ {dict(differ)}")
    sys.exit(bool(found))


if __name__ == "__main__":
    main()
