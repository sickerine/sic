"""Compares what sic and Meilisearch say about random filters, well formed or not.

    python3 conformance/filter/read.py FILTER_TOOL MEILISEARCH [COUNT] [SEED]
"""
import json
import random
import subprocess
import sys

from reference import Reference

WORDS = ["a", "b.c", "title", "_geo", "_geoPoint", "_geoDistance", "_geoRadius", "_geoBoundingBox", "_geoPolygon", "_foreign", "_vectors",
         "_vectors.x", "_vectors.x.userProvided", "_vectors.x.fragments.y", "_vectors.x.fragments", "_vectors.x.userprovided",
         "_vectors.x.documentTemplate.regenerate", "_vectors.", "_vectors.'x'.\"userProvided\"", "_vectors.x.renderingError", "_shard",
         "AND", "OR", "NOT", "IN", "TO", "IS", "NULL", "EMPTY", "EXISTS", "CONTAINS", "STARTS", "WITH", "STARTS WITH", "and", "or", "not", "Is",
         "1", "-3.5", "1e3", ".5", "5.", "1e", "+2", "crab-fish", "été", "東京", "🦀", "x_🦀", "٣", "½", "ⅷ", "́x", "\u200d", "inf", "nan",
         "'a b'", '"a b"', "'it\\'s'", '"\\""', "'\\n'", "'\\q'", "'\\x4'", "'\\x41'", "'\\xzz'", "'\\u0041'", "'\\u{1F980}'", "'\\u{110000}'",
         "'\\ud800'", "'\\101'", "'\\9'", "'\\777'", "'\\u{'", "'\\u{}'", "'\\u{+41}'", "'open", '"open', "'\\", "''", '""', "'\\\\'", "'\\\\\\''"]
MARKS = ["=", "!=", "<", "<=", ">", ">=", "!", "==", "(", ")", "[", "]", ",", ",", "(", ")", ".", ";", "\\", "*", "/"]
SPACES = ["", " ", " ", " ", " ", "  ", "\t", "\n", "\r\n", "\u00a0", "\u2003", "\u3000", "\v"]


def value(r):
    return r.choice(["a", "b.c", "title", "1", "-3.5", "1e3", "'a b'", '"x\\"y"', "été", "'\\n'", "''", "x"])


def number(r):
    return r.choice(["1", "2.5", "-3", "+4", ".5", "5.", "1e2", "1E-2", "100", "0", "91", "181", "1e", "x", ""])


def gap(r):
    return r.choice(["", "", " ", "\t"])


def numbers(r, n):
    return ",".join(gap(r) + (number(r) if r.random() < .3 else r.choice(["1", "2.5", "-3"])) + gap(r) for _ in range(n)) + ("," if r.random() < .05 else "")


def corners(r, n):
    return ",".join(gap(r) + "[" + numbers(r, 2 if r.random() < .9 else r.randrange(1, 4)) + "]" + gap(r) for _ in range(n)) + ("," if r.random() < .15 else "")


def leaf(r, depth):
    f = value(r)
    k = r.randrange(17)
    if k < 4:
        return f + gap(r) + r.choice(["=", "!=", "<", "<=", ">", ">="]) + gap(r) + value(r)
    if k == 4:
        return f"{f} {value(r)} TO {value(r)}"
    if k == 5:
        return f"{f} {r.choice(['', 'NOT '])}EXISTS"
    if k == 6:
        return f"{f} IS {r.choice(['', 'NOT '])}{r.choice(['NULL', 'EMPTY'])}"
    if k == 7:
        return f"{f} {r.choice(['', 'NOT '])}{r.choice(['CONTAINS', 'STARTS WITH'])} {value(r)}"
    if k < 10:
        inside = ("," + gap(r)).join(value(r) for _ in range(r.randrange(4)))
        return f"{f} {r.choice(['', 'NOT '])}IN{gap(r)}[{gap(r)}{inside}{r.choice(['', '', ', ', ','])}]"
    if k == 10:
        return f"_geoRadius({numbers(r, r.choice([2, 3, 3, 3, 4, 5]))})"
    if k == 11:
        return f"_geoBoundingBox({corners(r, r.choice([1, 2, 2, 2, 3]))})"
    if k == 12:
        return f"_geoPolygon({corners(r, r.choice([1, 2, 3, 4, 5]))})"
    if k == 13:
        return f"_vectors{r.choice(['', '.x', '.x.userProvided', '.x.regenerate', '.x.documentTemplate', '.x.fragments.y', '.x.fragmentz', '.x.', '.x.y'])} {r.choice(['', 'NOT '])}EXISTS"
    if k == 14:
        return f"_foreign({gap(r)}{value(r)}{gap(r)},{gap(r)}{tree(r, depth + 1)}{gap(r)})"
    return "(" + tree(r, depth + 1) + ")"


def tree(r, depth=0):
    if depth > 3:
        return "a = 1"
    parts = [("NOT " * r.choice([0, 0, 0, 1, 2]) if r.random() < .3 else "") + leaf(r, depth) for _ in range(r.choice([1, 1, 1, 2, 3]))]
    out = parts[0]
    for p in parts[1:]:
        out += r.choice([" ", "\n", "  "]) + r.choice(["AND", "OR"]) + r.choice([" ", "\t"]) + p
    return out


def soup(r):
    out = r.choice(SPACES)
    for _ in range(r.randrange(1, 9)):
        out += r.choice(WORDS if r.random() < .7 else MARKS) + r.choice(SPACES)
    return out


def broken(r):
    s = tree(r)
    for _ in range(r.choice([1, 1, 2, 3])):
        i = r.randrange(len(s) + 1)
        j = min(len(s), i + r.choice([0, 1, 1, 2, 5]))
        s = s[:i] + r.choice(["", "", *MARKS, *WORDS, *SPACES]) + s[j:]
    return s


def deep(r):
    n = r.choice([10, 35, 36, 37, 38, 39, 145, 146, 147, 148, 149, 150, 151])
    k = r.randrange(4)
    if k == 0:
        return "(" * n + "a = 1" + ")" * n
    if k == 1:
        return "NOT " * n + "a = 1"
    if k == 2:
        return "a = 1 OR (" * n + "a = 1" + ")" * n
    return "_foreign(x, " * n + "a = 1" + ")" * n


def text(r):
    k = r.random()
    return tree(r) if k < .25 else soup(r) if k < .6 else broken(r) if k < .98 else deep(r)


ODD = [None, True, 3, -4, 1.5, 1e300, 1e-9, 100000000000000000000, -0.0, 0.00001, 1e16, 123456789.125, {"b": 1, "a": [1.0, "\n\u007fé\"/"]}, {}]


def filter(r):
    k = r.random()
    if k < .8:
        return text(r)
    if k < .82:
        return r.choice(ODD)
    return [text(r) if r.random() < .6 else r.choice(ODD) if r.random() < .1 else [text(r) if r.random() < .95 else r.choice(ODD + [["a = 1"]]) for _ in range(r.randrange(4))]
            for _ in range(r.randrange(4))]


def main():
    tool, binary = sys.argv[1:3]
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 20000
    r = random.Random(int(sys.argv[4]) if len(sys.argv) > 4 else 1)
    filters = [json.dumps(filter(r)) for _ in range(count)]
    wrong = good = bad = 0
    with Reference(binary) as m:
        m.write("POST", "/indexes", {"uid": "i", "primaryKey": "id"})
        m.write("PATCH", "/indexes/i/settings", {"filterableAttributes": ["*"]})
        for features in (True, False):
            m.call("PATCH", "/experimental-features", {f: features for f in ("containsFilter", "foreignKeys", "network", "multimodal")})
            some = filters if features else filters[:count // 4]
            ours = subprocess.run([tool, "read"] + ([] if features else ["plain"]), input="\n".join(some).encode(), stdout=subprocess.PIPE, check=True).stdout.splitlines()
            for f, line in zip(some, ours):
                ours = json.loads(line)
                _, theirs = m.call("POST", "/indexes/i/search", '{"filter":' + f + "}")
                said = theirs.get("message")
                # What's wrong with a filter only when it's applied is for compare.py.
                applied = said is not None and said.startswith("Index `i`: ")
                if isinstance(ours, dict):
                    bad += 1
                    code = "invalid_search_filter" if ours["code"] == "invalid_filter" else ours["code"]
                    same = said == ours["message"] and theirs["code"] == code
                else:
                    good += 1
                    same = said is None or applied
                if not same:
                    wrong += 1
                    if wrong <= 10:
                        print("filter", f, "\n  ours  ", line.decode(), "\n  theirs", json.dumps(theirs, ensure_ascii=False))
    print(f"{good + bad} filters, {good} read, {bad} refused, {wrong} differ")
    sys.exit(wrong > 0)


main()
