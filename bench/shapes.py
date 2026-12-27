#!/usr/bin/env python3
"""Writes the made-up documents of bench.py's sets whose shapes real titles don't have.

    shapes.py NAME FOLDER [--count N]

Files go to FOLDER/shapes/NAME, the same ones each time. Words are made up, and used as often as in a language: the second
half as often as the first, the third a third as often. A file ending in .delete.json lists documents to delete.
"""
import argparse, itertools, json, os, random

COUNTS = {"deep": 1_000_000, "spread": 1_000_000, "twins": 1_000_000, "every": 1_000_000, "changes": 1_000_000, "huge": 20_000}
PARTS = 10


def main():
    p = argparse.ArgumentParser()
    p.add_argument("name", choices=COUNTS), p.add_argument("folder"), p.add_argument("--count", type=int)
    a = p.parse_args()
    count = a.count or COUNTS[a.name]
    chance = random.Random(a.name)
    syllables = [c + v for c in "b c d f g l m n p r s t v st tr".split() for v in ("a", "e", "i", "o", "u", "an", "er")]
    words = list(dict.fromkeys("".join(chance.choices(syllables, k=1 + min(i // 40, chance.randint(1, 3)))) for i in range(60_000)))
    weights = list(itertools.accumulate(1 / (i + 1) for i in range(len(words))))
    few = words[:12]
    alike = [chance.choices(words, cum_weights=weights, k=15) for _ in range(500)]

    def usual(n):
        return " ".join(chance.choices(words, cum_weights=weights, k=n))

    def deep(i):
        """Common words, but only after forty rare ones."""
        return {"text": " ".join(chance.choices(words[2000:], k=40)) + " " + usual(80)}

    def spread(i):
        """Ten fields, a word being as likely in each."""
        return {f"text{k or ''}": usual(6) for k in range(10)}

    def twins(i):
        """500 texts, over and over with one word changed."""
        text = list(alike[i % 500])
        text[chance.randrange(15)] = chance.choice(words)
        return {"text": " ".join(text)}

    def every(i):
        """The same word first everywhere, and the rest out of twelve."""
        return {"text": few[0] + " " + " ".join(chance.choices(few, k=20))}

    def changes(i):
        return {"text": usual(8)}

    def huge(i):
        """A book in a field."""
        return {"text": usual(5000)}

    make = {"deep": deep, "spread": spread, "twins": twins, "every": every, "changes": changes, "huge": huge}[a.name]
    folder = os.path.join(a.folder, "shapes", a.name)
    os.makedirs(folder, exist_ok=True)

    def write(name, ids):
        with open(os.path.join(folder, name), "w") as out:
            out.writelines(json.dumps({"id": i, **make(i), "year": 1990 + chance.randrange(35), "n": chance.randrange(count)}) + "\n" for i in ids)

    for k in range(PARTS):
        write(f"{k}.ndjson", range(count * k // PARTS, count * (k + 1) // PARTS))
    if a.name == "changes":
        # Three rounds that each replace a tenth and delete a twentieth, from all over.
        for k in range(PARTS, PARTS + 6, 2):
            write(f"{k}.ndjson", chance.sample(range(count), count // 10))
            with open(os.path.join(folder, f"{k + 1}.delete.json"), "w") as out:
                json.dump(chance.sample(range(count), count // 20), out)


if __name__ == "__main__":
    main()
