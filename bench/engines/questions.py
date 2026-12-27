"""The data sets as flat.py writes them, and the same questions about them for every engine.

A question has `words`. All of them have to be in a document, unless `any` is set. `phrase` wants them next to each
other, `prefix` takes the last one as the start of a word, and `fuzzy` allows one wrong, missing or extra letter in
words of five letters and more. `filter` is a list of (field, "=" or ">=", value), `sort` a field, highest first,
`facets` fields to count values of, and `docs` asks for whole documents where otherwise the keys are enough.
"""
import json, os, random, re

SETS = {
    "movies": {"numbers": ["date"], "names": [], "lists": ["genres"], "flags": [], "sort": "date", "facets": ["genres"],
               "filters": [[["genres", "=", "Comedy"], ["date", ">=", 1000000000]], [["genres", "=", "Drama"]]]},
    "hackernews": {"numbers": ["score", "time"], "names": ["by"], "lists": [], "flags": [], "sort": "score", "facets": ["by"],
                   "filters": [[["score", ">=", 10]], [["time", ">=", 1420070400], ["score", ">=", 3]]]},
    "openalex": {"numbers": ["year", "cited"], "names": ["type", "language", "field"], "lists": [], "flags": ["oa"], "sort": "cited",
                 "facets": ["type", "year", "language"],
                 "filters": [[["year", ">=", 2015], ["type", "=", "article"]], [["oa", "=", True], ["language", "=", "en"], ["cited", ">=", 10]]]},
}
KINDS = ["word", "documents", "all", "any", "phrase", "prefix", "misspelled", "filter", "sort", "facets"]


def questions(name, flat, count):
    """For each kind, `count` questions made of words that stand together in a title. With QUESTIONS in the environment
    they come from that file instead: an object with a list of questions for each kind it has."""
    if "QUESTIONS" in os.environ:
        return json.load(open(os.environ["QUESTIONS"]))
    plan, chance, titles = SETS[name], random.Random(1), []
    with open(flat, "rb") as f:
        for i, line in enumerate(f):
            if i % (3 if name == "movies" else 25) == 0:
                title = json.loads(line)["text"][0]
                if re.fullmatch(r"[a-z]{2,}( [a-z]{2,}){2,}", title):
                    titles.append(title.split())

    def words(n):
        title = chance.choice(titles)
        at = chance.randrange(max(1, len(title) - n + 1))
        return title[at:at + n]

    def misspelled():
        while max(map(len, out := words(chance.randint(1, 3)))) < 5:
            pass
        i = max(range(len(out)), key=lambda i: len(out[i]))
        at = chance.randrange(1, len(out[i]) - 1)
        out[i] = out[i][:at] + chance.choice("abcdefghijklmnopqrstuvwxyz") + out[i][at + 1:]
        return out

    def typed():
        out = words(chance.randint(1, 3))
        out[-1] = out[-1][:chance.randint(2, max(2, len(out[-1]) - 1))]
        return out

    one, few = (lambda: words(1)), (lambda: words(chance.randint(2, 4)))
    some = lambda: words(chance.randint(1, 2))
    make = {
        "word": lambda: {"words": one()},
        "documents": lambda: {"words": one(), "docs": True},
        "all": lambda: {"words": few()},
        "any": lambda: {"words": few(), "any": True},
        "phrase": lambda: {"words": words(2), "phrase": True},
        "prefix": lambda: {"words": typed(), "prefix": True},
        "misspelled": lambda: {"words": misspelled(), "fuzzy": True},
        "filter": lambda: {"words": some(), "filter": chance.choice(plan["filters"])},
        "sort": lambda: {"words": some(), "sort": plan["sort"]},
        "facets": lambda: {"words": some(), "facets": plan["facets"]},
    }
    return {kind: [make[kind]() for _ in range(count)] for kind in KINDS}
