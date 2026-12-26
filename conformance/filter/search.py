"""Compares searches for the values of a field: which are found, in what order, how they're spelled and how often they occur.

    python3 conformance/filter/search.py FILTER_TOOL MEILISEARCH [ROUNDS] [DOCUMENTS] [QUESTIONS] [SEED]
"""
import json
import random
import sys
import tempfile

import both
import documents
from reference import Reference

WORDS = ["action", "Actor", "acting", "adventure", "Adventurous", "Animation", "anime", "comedy", "Comédie", "comic", "crime", "Drama", "drame", "Dramatic arts", "fantasy", "Fantasia",
         "Science Fiction", "science-fiction", "sci-fi", "Straße", "Strasse", "thriller", "Thrilling", "西部", "西部片", "ドラマ", "どらま", "Ελλάδα", "ελλαδα", "Привет", "привёт", "שלום", "Žižek", "zizek",
         "Łódź", "lodz", "Çilek", "İzmir", "Izmir", "ırmak", "smørrebrød", "encyclopædia", "encyclopaedia", "an", "and", "the end", "The End", "1984", "19 84", "x", "xy", "漢字", "汉字"]
LOCALES = ["eng", "fra", "deu", "jpn", "cmn", "tur", "rus", "ell", "heb", "swe", "fr", "ja", "zh", "tr"]


def main():
    tool, binary = sys.argv[1:3]
    rounds, count, questions, seed = [int(x) for x in sys.argv[3:]] + [8, 500, 100, 1][len(sys.argv) - 3:]
    checked = refused = wrong = found = 0
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        settings = {"filterableAttributes": documents.RULES[n % len(documents.RULES)]}
        if r.random() < .7:
            settings["localizedAttributes"] = [{"attributePatterns": r.choice([["*"], ["s"], ["m", "o.*"], ["l*", "s"]]), "locales": r.sample(LOCALES, r.choice([1, 1, 2, 4]))} for _ in range(r.choice([1, 2]))]
        if r.random() < .3:
            settings["stopWords"] = ["the", "and", "of"]
        words = documents.TEXTS + WORDS * 2
        batches = [[with_words(r, d, words) for d in b] for b in both.batches(r, count)]
        with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
            b = both.Both(tool, m, dir, settings, batches, at_once=True)
            for _ in range(8):
                orders = {r.choice(documents.FIELDS): r.choice(["alpha", "count", "sampledCount"]) for _ in range(4)}
                orders["*"] = r.choice(["alpha", "count"])
                settings["faceting"] = {"maxValuesPerFacet": r.choice([0, 1, 2, 3, 5, 20, 100, 100, 1000]), "sortFacetValuesBy": orders}
                one = r.choice([0, 1, 3, 5, 5, 5])
                settings["typoTolerance"] = {
                    "enabled": r.random() < .85, "minWordSizeForTypos": {"oneTypo": one, "twoTypos": one + r.choice([0, 2, 4, 4])},
                    "disableOnWords": r.sample(words, r.choice([0, 3, 20])), "disableOnAttributes": r.choice([[], [], ["s"], ["o"], ["o.*"], ["list.x", "m"]])}
                settings["displayedAttributes"] = r.choice([["*"], ["*"], ["s", "n"], ["o", "id"]])
                b.change(settings)
                asked = [question(r, words) for _ in range(questions)]
                for q, a in zip(asked, b.ask(asked)):
                    status, theirs = m.call("POST", "/indexes/i/facet-search", q)
                    checked += 1
                    ours = json.loads(a)
                    if status != 200:
                        refused += 1
                        same = isinstance(ours, dict) and (ours["message"], ours["code"].replace("invalid_filter", "invalid_search_filter")) == (theirs["message"].replace("Index `i`: ", "", 1), theirs["code"])
                    else:
                        theirs = [[h["value"], h["count"]] for h in theirs["facetHits"]]
                        found += theirs != []
                        same = ours == theirs
                    if not same:
                        wrong += 1
                        if wrong <= 5:
                            print("round", n, ascii(q), json.dumps(settings)[:1500], "\n  ours  ", json.dumps(ours)[:500], "\n  theirs", json.dumps(theirs)[:500])
    print(f"{checked} questions on {rounds} indexes of {count} documents, {refused} refused, {found} with values, {wrong} differ")
    sys.exit(wrong > 0)


def with_words(r, d, words):
    if r.random() < .8:
        d["s"] = r.choice(words) if r.random() < .8 else r.choice(words) + " " + r.choice(words)
    if r.random() < .3:
        d["list"] = [{"x": r.choice(words)} for _ in range(r.randrange(4))]
    return d


def question(r, words):
    q = {"facetName": r.choice(["s", "s", "s", "list.x", "m", "o.a", "o", "n", "id", "deep.list.y", "rare", "unknown"])}
    if r.random() < .9:
        w = r.choice(words)
        w = w[:r.randrange(1, len(w) + 1)] if w else w
        for _ in range(r.choice([0, 0, 1, 1, 2, 3])):
            i = r.randrange(len(w) + 1)
            w = r.choice([w[:i] + w[i + 1:], w[:i] + r.choice("aeixé西") + w[i:], w[:i] + r.choice("aeixé西") + w[i + 1:], w[:i] + w[i + 1:i + 2] + w[i:i + 1] + w[i + 2:]])
        q["facetQuery"] = r.choice([w, w, w.upper(), w.lower()])
    if r.random() < .4:
        q["locales"] = r.sample(LOCALES, r.choice([0, 1, 1, 2, 3]))
    if r.random() < .3:
        q["filter"] = r.choice(["n > 10", "n < 0 OR n > 50", "id < 100", "NOT n EXISTS"])
    return q


main()
