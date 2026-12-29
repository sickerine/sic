#!/usr/bin/env python3
"""Checks the answers of `lucene` against BM25 written out plainly, over a small set.

    check.py LUCENE STORE SIDE FILE [QUESTIONS]

FILE has the records of the index, one per line. Questions are pieces of titles and abstracts, with and without a filter. Totals have to be the same, scores the same within a hundred-thousandth, and every document that
scores more than the tenth has to be there.
"""
import collections, json, math, random, subprocess, sys

lucene, store, side, file = sys.argv[1:5]
count = int(sys.argv[5]) if len(sys.argv) > 5 else 300


def split(lines):
    text = subprocess.run([lucene, "words", "title", "abstract", "authorships.author.display_name"], input=lines, stdout=subprocess.PIPE, check=True).stdout
    return [json.loads(l) for l in text.split(b"\n")[:-1]]


records = split(open(file, "rb").read())
rows = [[w for w in r["text"].split("\n")[:-1] if w != "."] for r in records]
lists = collections.defaultdict(dict)
for d, words in enumerate(rows):
    for w, n in collections.Counter(words).items():
        lists[w][d] = n
filled = sum(1 for r in rows if r)
number = {r["id"]: d for d, r in enumerate(records)}
average = sum(map(len, rows)) / filled


def rounded(n):
    """The length Lucene remembers of a field with `n` words, in one byte."""
    if n < 40:
        return n
    shift = (n - 24).bit_length() - 4
    return 24 + ((n - 24) >> shift << shift)


norm = [1.2 * (0.25 + 0.75 * rounded(len(r)) / average) for r in rows]


def plain(words, some, fits):
    scores, seen = collections.Counter(), collections.Counter()
    for w in words:
        idf = math.log(1 + (filled - len(lists[w]) + 0.5) / (len(lists[w]) + 0.5))
        for d, n in lists[w].items():
            scores[d] += 2.2 * idf * n / (n + norm[d])
            seen[d] += 1
    found = [(d, s) for d, s in scores.items() if (some or seen[d] == len(words)) and fits(records[d])]
    return sorted(found, key=lambda x: -x[1])


FILTERS = [(None, lambda r: True), ("publication_year >= 2015", lambda r: (r["publication_year"] or 0) >= 2015),
           ("type = article AND cited_by_count > 10", lambda r: r["type"] == "article" and (r["cited_by_count"] or 0) > 10)]
chance, questions = random.Random(1), []
while len(questions) < count:
    r = chance.choice(records)
    text = (chance.choice([r["title"], r.get("abstract")]) or "").split()
    if text:
        at = chance.randrange(len(text))
        questions.append({"title": " ".join(text[at:at + chance.choice([1, 2, 3, 5, 12])])})
questions = [(q["title"], [w for w in q["text"].split("\n")[:-1] if w != "."]) for q in split("\n".join(map(json.dumps, questions)).encode() + b"\n")]
program = subprocess.Popen([lucene, "answer", store, side, '["publication_year","type","cited_by_count"]'],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
program.stdout.readline()
wrong = ties = 0
for asked, words in questions:
    text, fits = chance.choice(FILTERS)
    some = chance.random() < 0.5
    program.stdin.write(json.dumps({"text": asked, "any": some, "count": True, "tell": True, "filter": text}) + "\n")
    program.stdin.flush()
    a, best = json.loads(program.stdout.readline()), plain(words, some, fits)
    scores = [s for _, s in a["hits"]]
    ok = a["count"] == len(best) and len(scores) == min(10, len(best))
    ok = ok and all(abs(s - b[1]) <= 1e-5 * b[1] for s, b in zip(scores, best))
    if ok and len(best) > 10:
        there = {number[key] for key, _ in a["hits"]}
        ok = all(d in there for d, s in best[:10] if s > best[9][1] * 1.00001)
        ties += {d for d, _ in best[:10]} != there
    if not ok:
        wrong += 1
        print("WRONG", asked, some, text, a["count"], len(best), scores[:3], best[:3])
print(f"{count} questions over {len(rows)} records: {wrong} wrong, {ties} with other documents at the edge that score the same")
sys.exit(wrong > 0)
