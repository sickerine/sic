#!/usr/bin/env python3
"""Writes embed/tables.blood: what the normalizers and splitters of the original do with every character.

    tables.py > embed/tables.blood

Needs the `tokenizers` package (measured with 0.23), which is what models are published for.
"""
import sys
import textwrap
import unicodedata
from pathlib import Path

from tokenizers.normalizers import NFC, BertNormalizer
from tokenizers.pre_tokenizers import BertPreTokenizer, ByteLevel

sys.path.insert(0, str(Path(__file__).parent.parent / "text"))
from sparse import sparse  # noqa: E402

normalizer = BertNormalizer(clean_text=True, handle_chinese_chars=True, strip_accents=None, lowercase=True)
splitter = BertPreTokenizer()
SAME, HANGUL, DROP, SPACE, ALONE, LETTERS = range(6)

texts = b""


def place(b):
    """Where `b` is in `texts`, added if it isn't."""
    global texts
    i = texts.find(b)
    if i < 0:
        i = len(texts)
        texts += b
    return i


def value(c, normalizer=normalizer):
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


rows, at, has, begins, entries = sparse([value(c) for c in range(0x110000)])


def show(doc, name, kind, xs):
    print(f"\n/// {doc}\npriv const {name}: [{kind}; {len(xs)}] = [")
    print(textwrap.fill(", ".join(map(str, xs)), 118, initial_indent="    ", subsequent_indent="    ") + ",\n]")


print("namespace sic.embed\n\n// Written by conformance/embed/tables.py from what the original tokenizer does.")
show("Per 1,024 characters, their row in `CHARS_AT`.", "CHARS_ROWS", "u16", rows)
show("Rows of 16: per 64 characters, their place in `CHARS_HAS` and `CHARS_FROM`.", "CHARS_AT", "u16", at)
show("A bit for each of 64 characters that doesn't stay as it is.", "CHARS_HAS", "u64", has)
show("Where the first of these is in `CHARS`.", "CHARS_FROM", "u16", begins)
show(
    "Per character that doesn't stay, what becomes of it: bits 0 to 2 are its kind, 3 to 7 the length of what replaces\n"
    "/// it and the rest where that starts in `REPLACED`. Length 0 keeps the character as it is.",
    "CHARS", "u32", entries,
)
show("The replacements.", "REPLACED", "u8", texts)


def runs(kind):
    """The starts of runs of characters of one kind, with the kind in the lowest three bits."""
    out, before = [], None
    for c in range(0x110000):
        k = before if 0xD800 <= c < 0xE000 else kind(c)
        if k != before:
            out.append(c << 3 | k)
        before = k
    return out


keeping = BertNormalizer(clean_text=True, handle_chinese_chars=True, strip_accents=None, lowercase=False)


def kept(c):
    v = SAME if 0xAC00 <= c < 0xD7A4 else value(c, keeping)
    assert v < 8, "a character is replaced"
    return v


show("Runs of characters by what becomes of them if capitals and accents stay: the first character of each, times 8, plus the kind.",
     "KEPT", "u32", runs(kept))

byte_level = ByteLevel(add_prefix_space=False, use_regex=True)
REST, LETTER, NUMBER, WHITE = range(4)


def sort(c):
    parts = lambda s: len(byte_level.pre_tokenize_str(s))
    x = chr(c)
    if parts("a" + x + "a") == 1:
        return LETTER
    if parts("1" + x + "1") == 1:
        return NUMBER
    return REST if parts("!" + x + "!") == 1 else WHITE


show("Runs of letters (1), numbers (2), white space (3) and the rest (0), in the same way.", "SORTS", "u32", runs(sort))

nfc = NFC().normalize_str
simple, pairs = {}, {}
for c in range(0x110000):
    if 0xD800 <= c < 0xE000 or 0xAC00 <= c < 0xD7A4:
        continue
    d = unicodedata.decomposition(chr(c))
    if not d or d[0] == "<":
        continue
    d = [int(x, 16) for x in d.split()]
    # What the original's version of Unicode doesn't know yet stays as it is.
    whole = nfc(chr(c))
    if len(d) == 1:
        if whole != chr(c):
            simple[c] = (d[0], 0)
        continue
    if nfc(chr(d[0]) + chr(d[1])) == chr(c):
        simple[c], pairs[tuple(d)] = tuple(d), c
    elif whole != chr(c):
        simple[c] = tuple(d)
mark = lambda c: unicodedata.combining(chr(c))
# Two marks after a letter change places if the first one's class is higher and the original knows both.
known = lambda c: mark(c) and (nfc("a" + chr(c) + "\u0334") != "a" + chr(c) + "\u0334" or mark(c) == 1 or nfc("a\u0345" + chr(c)) != "a\u0345" + chr(c))
ranks, before = [0], 0
for c in range(0x110000):
    k = 0 if 0xD800 <= c < 0xE000 or not known(c) else mark(c)
    if k != before:
        ranks.append(c << 8 | k)
    before = k
seconds = {b for _, b in pairs}


def loose(c):
    return int(0x1160 < c <= 0x11C2 and (c < 0x1176 or c > 0x11A7) or c in seconds or bool(known(c)) or nfc(chr(c)) != chr(c))


show("Runs of marks by the order they go in after a letter, as the first character times 256 plus that.", "RANKS", "u32", ranks)
show("Runs of characters that may change when a text is composed (1) and that never do (0), as in `KEPT`.", "LOOSE", "u32", runs(loose))
show("What a character is composed of, one or two others, in order: three numbers each, 0 for no second.", "PARTS", "u32",
     [x for c in sorted(simple) for x in (c, *simple[c])])
show("Which two characters become one, in order: three numbers each.", "PAIRS", "u32",
     [x for (a, b) in sorted(pairs) for x in (a, b, pairs[a, b])])
