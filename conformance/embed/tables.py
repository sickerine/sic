#!/usr/bin/env python3
"""Writes embed/tables.blood: what BERT's own normalizer and splitter do with every character.

    tables.py > embed/tables.blood

Needs the `tokenizers` package (measured with 0.23), which is what models are published for.
"""
import textwrap

from tokenizers.normalizers import BertNormalizer
from tokenizers.pre_tokenizers import BertPreTokenizer

normalizer = BertNormalizer(clean_text=True, handle_chinese_chars=True, strip_accents=None, lowercase=True)
splitter = BertPreTokenizer()
BLOCK = 128
SAME, HANGUL, DROP, SPACE, ALONE, LETTERS = range(6)

texts, blocks, at = b"", {}, []


def place(b):
    """Where `b` is in `texts`, added if it isn't."""
    global texts
    i = texts.find(b)
    if i < 0:
        i = len(texts)
        texts += b
    return i


def value(c):
    if 0xAC00 <= c < 0xD7A4:
        return HANGUL
    if 0xD800 <= c < 0xE000:
        return DROP
    s = normalizer.normalize_str(chr(c))
    words = [w for w, _ in splitter.pre_tokenize_str("a" + s + "b")]
    if words == ["ab"]:
        return DROP
    if words == ["a", "b"]:
        return SPACE
    kind = LETTERS
    if len(words) == 3:
        assert words[0] == "a" and words[2] == "b"
        kind, s = ALONE, words[1]
    else:
        assert words == ["a" + s + "b"]
    if s == chr(c):
        return SAME if kind == LETTERS else ALONE
    b = s.encode()
    return kind | len(b) << 3 | place(b) << 8


for start in range(0, 0x110000, BLOCK):
    row = tuple(value(c) for c in range(start, start + BLOCK))
    at.append(blocks.setdefault(row, len(blocks)))


def show(doc, name, kind, xs):
    print(f"\n/// {doc}\npriv const {name}: [{kind}; {len(xs)}] = [")
    print(textwrap.fill(", ".join(map(str, xs)), 118, initial_indent="    ", subsequent_indent="    ") + ",\n]")


print("namespace sic.embed\n\n// Written by conformance/embed/tables.py from what the original tokenizer does.")
show("Per 128 characters, their block in `CHARS`.", "CHARS_AT", "u16", at)
show(
    "Per character, what becomes of it: bits 0 to 2 are its kind, 3 to 7 the length of what replaces\n"
    "/// it and the rest where that starts in `REPLACED`. Length 0 keeps the character as it is.",
    "CHARS", "u32", [v for row in blocks for v in row],
)
show("The replacements.", "REPLACED", "u8", texts)
