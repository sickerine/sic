#!/usr/bin/env python3
"""Writes text/trigrams.blood: how often letters come together in each language, from whatlang (MIT licence).

    trigrams.py WHATLANG > text/trigrams.blood

WHATLANG is the source of whatlang 0.18.0. Only the scripts in which charabia lets it choose a
language are kept.
"""
import re
import sys

src = sys.argv[1] + "/src"
profiles = open(f"{src}/trigrams/profiles.rs", encoding="utf-8").read()
alphabets = open(f"{src}/alphabets/latin.rs", encoding="utf-8").read()
order = re.findall(r"Lang::(\w+)", re.search(r"const LATIN_LANGS.*?\];", open(f"{src}/scripts/lang_mapping.rs").read(), re.S).group(0))


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "$$") + '"'


print("""namespace sic.text

// Written by conformance/text/trigrams.py from whatlang 0.18.0 (MIT licence, by Sergey Potapov).
""")
for script in ("LATIN", "ARABIC"):
    body = profiles[profiles.index(f"pub static {script}_LANGS"):]
    body = body[:body.index("\n];")]
    out = []
    for lang, block in re.findall(r"Lang::(\w+),\s*&\[(.*?)\],\s*\)", body, re.S):
        t = re.findall(r"Trigram\('(\\?.[^']*)', '(\\?.[^']*)', '(\\?.[^']*)'\)", block)
        chars = "".join("".join(x) for x in t).replace("\\'", "'").replace("\\u{", "?")
        assert len(t) == 300 and len(chars) == 900 and "?" not in chars, (lang, len(t), len(chars))
        out.append((lang, chars))
    print(f"/// Per language of the script, its 300 most frequent trigrams, most frequent first.")
    print(f"priv const {script}_TRIGRAMS: [(u8, str); {len(out)}] = [")
    for lang, chars in out:
        print(f"    ({lang.upper()}, {quote(chars)}),")
    print("]\n")
letters = dict(re.findall(r'const (\w+): &str =\s*"([^"]*)"', alphabets))
assert all(len(set(a)) == len(a) for a in letters.values())
print("/// The letters of each language, in the order in which whatlang breaks ties.")
print(f"priv const LATIN_ALPHABETS: [(u8, str); {len(order)}] = [")
for lang in order:
    print(f"    ({lang.upper()}, {quote(letters[lang.upper()])}),")
print("]")
