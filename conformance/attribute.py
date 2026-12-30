"""Compare whole pages with Meilisearch when nearness goes by field.

    python3 conformance/attribute.py MEILISEARCH SIC [SIC...] --seeds 100

Run two revisions together to see if a fix also spoils an answer. The exit
status is for the last. Include the scores even when the order is unchanged.
"""
import argparse
import collections
import contextlib
import json
import random
import tempfile
from pathlib import Path

from compare import Side, differences


def cases(seeds):
    near = ["words", "typo", "proximity"]
    small = {"typoTolerance": {"minWordSizeForTypos": {"oneTypo": 3, "twoTypos": 5}}}
    yield "suffix", {"synonyms": {"flower": ["the sunn"]}}, [
        ("flower", "sunn the sunfower"), ("sunn sunflower", "flowers"), ("", "fower")
    ], [{"q": "flower sunfower-flowers sunn sunflower"}]
    yield "prefix", dict(small, synonyms={"map": ["the maps", "red the re"]}), [
        ("the maps remap", ""), ("re ma", ""), ("the remap red", "")
    ], [{"q": "res map"}]
    yield "sort", dict(small, synonyms={"mad": ["red"]}, rankingRules=["p:asc", "typo", "proximity"],
                       sortableAttributes=["p"]), [
        ("red", "sea flowers", 1), ("seas flowers red", "", 2),
        ("", "seas flowers", 3), ("flowers seas", "reds map", 2)
    ], [{"q": "seas flower mad reds "}]
    for seed in range(seeds):
        r = random.Random(seed)
        # The left has two one-edit spellings. There is only one at two
        # edits on the right. Does an unseen synonym change the second hit?
        x, y = r.sample(["pant", "pains", "paints", "pint", "point"], 2)
        last = r.choice(["brass", "brand", "brake"])
        right = {"bravo": ["cheers"]} if seed % 2 else {}
        order = dict(small, synonyms=right, rankingRules=["p:asc", "typo", "proximity"], sortableAttributes=["p"])
        yield f"pair{seed}", order, [(x + " " + last, "", 0), (y + " " + last, "", 1)], [
            {"q": "paint bravo ", "matchingStrategy": "all"}]
        a, b = r.choice([("map", "mad"), ("sea", "seas"), ("red", "reds")])
        syn = {a: [b, "sky sea"]} if seed % 2 else {}
        rules = r.choice([near, ["words", "proximity", "typo"], ["p:asc", "typo", "proximity"]])
        settings = dict(small, synonyms=syn, rankingRules=rules, sortableAttributes=["p"])
        words = [a, b, "red", "reds", "sky", "sea", "seas", "skysea", "map", "mad", "re"]
        def field():
            return " ".join(r.choices(words, k=r.randint(1, 5)))
        rows = [(a, b, 0), (b, "", 1), ("sky sea", a, 2)]
        rows += [(field(), field(), r.randrange(3)) for _ in range(r.randint(2, 30))]
        qs = [{"q": f"{a} {b} {a} "}, {"q": f"{b} {a} {b}"}, {"q": f"{a} skysea sea seas", "matchingStrategy": "frequency"}]
        for _ in range(17):
            terms = [a, b, *r.choices(words, k=r.randrange(4))]
            r.shuffle(terms)
            qs.append({"q": " ".join(terms) + r.choice(["", " "]), "matchingStrategy": r.choice(["all", "last", "frequency"])})
        yield seed, settings, rows, qs


def run(sides, seeds):
    counts = [collections.Counter() for _ in sides[1:]]
    for seed, settings, rows, questions in cases(seeds):
        index = f"/indexes/a{seed}"
        settings = dict(settings, searchableAttributes=["t", "b"], proximityPrecision="byAttribute")
        docs = [dict(id=i, t=row[0], b=row[1], **({"p": row[2]} if len(row) == 3 else {})) for i, row in enumerate(rows)]
        for side in sides:
            for method, path, body in [("PATCH", "/settings", settings), ("POST", "/documents", docs)]:
                answer = side.ask(dict(method=method, path=index + path, body=body))
                if answer.get("task", {}).get("status") != "succeeded":
                    raise RuntimeError(answer)
        for q in questions:
            body = dict(q, limit=100, attributesToRetrieve=["id"], showRankingScore=True, showRankingScoreDetails=True)
            pages = [side.ask(dict(method="POST", path=index + "/search", body=body))["body"] for side in sides]
            if any("hits" not in page for page in pages):
                raise RuntimeError(pages)
            old = differences(pages[0], pages[1], 1e-9)
            for i, (page, count) in enumerate(zip(pages[1:], counts)):
                diff = differences(pages[0], page, 1e-9)
                count["asked"] += 1
                label = "synonyms" if settings["synonyms"] else "plain"
                count[label] += bool(diff)
                if diff and (count[label] <= 4 or not old and count["new"] < 3):
                    print(sides[i + 1].binary.name, seed, json.dumps(q), diff[0], flush=True)
                if i:
                    count["new"] += bool(diff and not old)
                    count["fixed"] += bool(old and not diff)
    for side, count in zip(sides[1:], counts):
        print(side.binary.name, dict(count))
    return bool(counts[-1]["plain"] or counts[-1]["synonyms"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("meilisearch", type=Path)
    parser.add_argument("sic", type=Path, nargs="+")
    parser.add_argument("--seeds", type=int, default=100)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as closing:
        sides = []
        for i, binary in enumerate([args.meilisearch, *args.sic]):
            side = Side(binary.resolve(), f"{folder}/{i}")
            closing.callback(side.stop)
            sides.append(side)
        return run(sides, args.seeds)


if __name__ == "__main__":
    raise SystemExit(main())
