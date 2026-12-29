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

# Which operator binds first in the long searches that mix them without brackets. For those of Scopus it's OR:
# https://dev.elsevier.com/sc_search_tips.html, "Order of precedence rules", as it was when they were asked. The others name
# several databases that don't agree, or one that takes AND first, or PubMed, which goes from left to right.
FIRST = {
    "sr4cs 2838599 0": "OR",  # Scopus
    "sr4cs 947132 0": "OR",  # Scopus
    "sr4cs 339262 0": "OR",  # Scopus and Web of Science, written with W/1, which only Scopus has
    "sr4cs 236627 1": "AND",  # Scopus and Web of Science, in the form of the latter
    "sr4cs 236281 1": "AND",  # the same
    "sr4cs 1478061 0": "AND",  # Web of Science
    "sr4cs 1888332 0": "AND",  # Medline, Embase, Cochrane, Web of Science
    "sr4cs 862688 0": "AND",  # IEEE, ACM, ScienceDirect and more
    "sr4cs 301308 0": "AND",  # Scopus, Google Scholar and more
    "sr4cs 1810193 3": "AND",  # ACM, IEEE and more, in the form of arXiv
    "sr4cs 381806 0": "AND",  # PubMed, Scopus, Web of Science
    "sr4cs 3540786 2": "AND",  # ACM, IEEE and more
    "sr4cs 1827922 0": "AND",  # ACM, IEEE, Scopus, Web of Science
    "sr4cs 1888394 0": "AND",  # PubMed, IEEE, ScienceDirect
    "sr4cs 3617040 0": "AND",  # IEEE, Scopus, Web of Science
    "seed 46": "AND",  # PubMed
}
# Long searches in which an operator is missing between two groups, so nobody can say what they ask. race.py leaves them out.
BROKEN = {"sr4cs 1830556 1", "sr4cs 444827 0"}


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


def bracketed(text, first):
    """The same search with brackets around all that `first` joins, wherever the other operator stands beside it."""
    inner, outer = (("OR",), ("AND", "NOT")) if first == "OR" else (("AND", "NOT"), ("OR",))

    def level(pieces):
        runs = [[]]
        for x in pieces:
            if x in outer:
                runs += [[x], []]
            else:
                runs[-1].append(x)
        if len(runs) > 1:
            runs = [[re.sub(r"^(\s*)(.*?)(\s*)$", r"\1(\2)\3", "".join(r))] if any(x in inner for x in r) else r for r in runs]
        return "".join(x for r in runs for x in r)

    open_levels = [[]]
    for x in re.findall(r'"[^"]*"|“[^”]*”|\s+|[^\s()"“”]+|.', text):
        if x == "(":
            open_levels.append([])
        elif x == ")" and len(open_levels) > 1:
            inside = level(open_levels.pop())
            open_levels[-1].append("(" + inside + ")")
        else:
            open_levels[-1].append(x)
    if len(open_levels) > 1:
        raise ValueError("A bracket is never closed: " + text)
    return level(open_levels[0])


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
    out = [{**r, "text": bracketed(r["text"], FIRST[r["from"]])} if r["from"] in FIRST else {**r, "broken": True} if r["from"] in BROKEN else r for r in out]
    json.dump({"reviews": out, "titles": [{"words": q["words"], "filter": q["filter"]} for q in json.load(open(titles))]}, sys.stdout, indent=0, ensure_ascii=False)


if __name__ == "__main__":
    main()
