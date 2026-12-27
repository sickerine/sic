#!/usr/bin/env python3
"""Makes Boolean questions from searches that reviewers published, as sic's language has them.

    questions.py SEED SR4CS TITLES > questions.json

SEED is overall_collection.jsonl of https://github.com/ielab/sysrev-seed-collection (MIT licence): searches of PubMed for medical
reviews, from Wang et al., "From Little Things Big Things Grow", SIGIR 2022. SR4CS is sr4cs.json of
https://doi.org/10.5281/zenodo.17163932 (CC BY 4.0): searches for reviews in computer science, by Achkar, Gollub and Potthast.
TITLES has a JSON list of questions with `words` and `filter`, as engines/race.py makes them.

Field codes of PubMed, Scopus and Web of Science are taken out, headings become phrases, all brackets become round, and searches
that still can't be read are left out by whoever reads them. The questions are changed that way, so counts say nothing about
the reviews.
"""
import json, random, re, sys

CODES = re.compile(r'\b(?:TITLE[- ]?ABS(?:TR)?(?:[- ]?KEY)?|AUTHKEY|ALLINTITLE|INTITLE|TITLE|ABSTRACT|ABS|KEYWORDS?|KEY|ALL|TOPIC|noft|exact|(?:TS|TI|AB|AK|KP|SU|ALL|TX|TO|TD) ?[=:]|(?:TI|AB|TX)(?= *\())(?: *[=:])? *(?=[("“])', re.I)


def pubmed(text):
    """`hurtle cell[tiab]` is a phrase there and `"Neoplasms, Second Primary"[Mesh]` a heading."""
    def term(m):
        words, code = m.group(1).strip(), m.group(2).lower()
        before = ""
        if not re.match(r'["“”]', words):
            # What stands before the last operator isn't part of the term.
            cut = [x.end() for x in re.finditer(r'\b(?:AND|OR|NOT)\b', words)]
            before, words = (words[:cut[-1]] + " ", words[cut[-1]:].strip()) if cut else ("", words)
        words = words.strip('"“” *')
        if code.startswith(("mesh", "majr", "supp")) and words.count(", ") == 1:
            words = " ".join(reversed(words.split(", ")))
        if not words:
            return " " + before
        return " " + before + ("title:" if code == "ti" else "") + (f'"{words}"' if " " in words else words)
    return re.sub(r'(["“”][^"“”]*["“”]|[^()\[\]"“”]+)\s*\[([^\]]*)\]', term, text)


def plain(text):
    text = CODES.sub(" ", text).replace("{", '"').replace("}", '"').replace("[", "(").replace("]", ")")
    text = re.sub(r"\bAND\s+NOT\b", "NOT", re.sub(r"\b(and|or|not)\b(?=\s*[(\"“])|(?<=[)\"”])\s*\b(and|or|not)\b", lambda m: m.group(0).upper(), text))
    # Words with too few letters before their star are searched as they are.
    text = re.sub(r"(?<![^\s\"“(])([^\s\"“(*]{1,2})\*", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def main():
    seed, sr4cs, titles = sys.argv[1:]
    chance = random.Random(1)
    reviews = [{"from": "seed " + r["id"], "text": plain(pubmed(r["query"]))} for r in map(json.loads, open(seed))]
    for r in json.load(open(sr4cs)):
        for i, text in enumerate(r["search_strings_boolean"] or []):
            if not re.search(r"LIMIT-TO|EXCLUDE|PUBYEAR|DOCTYPE|LANGUAGE|\bPY\b|\bpd\(", text):
                reviews.append({"from": f"sr4cs {r['id']} {i}", "text": plain(text)})
    seen, out = set(), []
    for r in reviews:
        if r["text"].lower() not in seen:
            seen.add(r["text"].lower())
            out.append(r)
    chance.shuffle(out)
    json.dump({"reviews": out, "titles": [{"words": q["words"], "filter": q["filter"]} for q in json.load(open(titles))]}, sys.stdout, indent=0, ensure_ascii=False)


if __name__ == "__main__":
    main()
