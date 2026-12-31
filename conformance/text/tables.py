#!/usr/bin/env python3
"""Writes text/tables.blood: what charabia 0.10.0 does with every character, worked out from Unicode data.

    tables.py UCD CHARABIA > text/tables.blood

UCD is a folder with these files of Unicode 18, which the Rust that Meilisearch is built with follows
(its decompositions are still of Unicode 17): UnicodeData.txt, SpecialCasing.txt, DerivedAge.txt,
DerivedCoreProperties.txt. CHARABIA is a checkout of charabia; its lists of separators and of
Chinese character variants are read from there.
"""
import re
import sys

from sparse import sparse

ucd, charabia = sys.argv[1:3]
LIMIT = 0x30000  # Nothing beyond has a script, a decomposition or a case.
BLOCK = 64


def ranges(name):
    for line in open(f"{ucd}/{name}"):
        line = line.split("#")[0].strip()
        if line:
            r, *rest = [x.strip() for x in line.split(";")]
            a, _, b = r.partition("..")
            yield int(a, 16), int(b or a, 16), rest


category, combining, decomposition, lower = {}, {}, {}, {}
first = None
for line in open(f"{ucd}/UnicodeData.txt"):
    f = line.rstrip("\n").split(";")
    c = int(f[0], 16)
    if f[1].endswith("First>"):
        first = c
    for x in range(first if f[1].endswith("Last>") else c, c + 1):
        category[x] = f[2]
    if f[5]:
        decomposition[c] = [int(x, 16) for x in re.sub(r"<.*?> ?", "", f[5]).split()]
    if f[13]:
        lower[c] = [int(f[13], 16)]
for a, _, rest in ranges("SpecialCasing.txt"):
    if len(rest) == 4 or not rest[3]:
        x = [int(v, 16) for v in rest[0].split()]
        if x != [a]:
            lower[a] = x

props = {}
for a, b, rest in ranges("DerivedCoreProperties.txt"):
    if rest[0] in ("Uppercase", "Cased", "Case_Ignorable"):
        props.setdefault(rest[0], set()).update(range(a, b + 1))
age = {}
for a, b, rest in ranges("DerivedAge.txt"):
    for c in range(a, b + 1):
        age[c] = tuple(int(x) for x in rest[0].split("."))

# charabia's list of nonspacing marks is that of Unicode 6.1 with these differences.
decomposition = {c: x for c, x in decomposition.items() if age[c] <= (17, 0)}
MARKS = {c for c, k in category.items() if k == "Mn" and age[c] <= (6, 1)}
MARKS -= {0x1885, 0x1886, 0x1A1B, 0x1BAC, 0x1BAD, 0xA9BD}
MARKS |= {0x93E, 0x1734}

HANGUL = range(0xAC00, 0xD7A4)


def nfkd(c):
    if c in decomposition:
        return [y for x in decomposition[c] for y in nfkd(x)]
    return [c]


def is_control(c):
    return (c < 0x20 or 0x7F <= c < 0xA0) and c not in (9, 10, 11, 12, 13, 0x85)


def low(c):
    return lower.get(c, [c])


def each(f, cs):
    return [y for c in cs for y in f(c)]


def unmark(c):
    return [] if c in MARKS else [c]


def latin(c):
    c = 0x27 if c in (0x2019, 0x2018, 0x201B) else c
    return {0x153: [111, 101], 0x152: [111, 101], 0xE6: [97, 101], 0xC6: [97, 101],
            0x111: [100], 0xF0: [100], 0x110: [100], 0xD0: [100], 0x131: [105]}.get(c, [c])


def arabic(c):
    if c == 0x640:
        return []
    return [{0x623: 0x627, 0x625: 0x627, 0x622: 0x627, 0x671: 0x627, 0x649: 0x64A, 0x629: 0x647}.get(c, c)]


def persian(c):
    if c == 0x200C:
        return []
    if c == 0xFDFC:
        return list(b"RIAL")
    if 0x6F0 <= c <= 0x6F9:
        return [c - 0x6F0 + 48]
    return [{0x64A: 0x6CC, 0x649: 0x6CC, 0x6C0: 0x6CC, 0x643: 0x6A9, 0x60C: 44, 0x61F: 63}.get(c, c)]


variants = {}
for line in open(f"{charabia}/irg-kvariants/dictionaries/source/kVariants.tsv"):
    a, _, b = line.rstrip("\n").split("\t")
    variants[ord(a[0])] = [ord(b[0])]


def base(c):
    return [x for x in nfkd(c) if not is_control(x)]


MAPS = [
    ("BASE", "decomposed, without control characters", base),
    ("LOWER", "also lowercase", lambda c: each(low, base(c))),
    ("LATIN", "also without marks and special letters", lambda c: each(unmark, each(latin, each(low, base(c))))),
    ("UNMARKED", "`BASE` without marks", lambda c: each(unmark, base(c))),
    ("GREEK", "`LOWER` without marks", lambda c: each(unmark, each(low, base(c)))),
    ("ARABIC", "`BASE` with one form of each letter, without marks", lambda c: each(unmark, each(arabic, base(c)))),
    ("PERSIAN", "the same for Persian", lambda c: each(unmark, each(arabic, each(persian, base(c))))),
    ("CHINESE", "`BASE` with variants replaced", lambda c: each(lambda x: variants.get(x, [x]), base(c))),
    ("CASE", "lowercase and nothing else", low),
]

# A letter that isn't uppercase but has a lowercase form would be lowered depending on the rest of its word.
odd = [hex(c) for c in range(LIMIT) for x in base(c) if low(x) != [x] and x not in props["Uppercase"]]
assert not odd, odd

source = open(f"{charabia}/charabia/src/separators.rs", encoding="utf-8").read()


def rust_list(name):
    body = source[source.index(f"pub const {name}"):]
    body = body[body.index("&[", body.index("=")):body.index("];")]
    out = []
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|//[^\n]*', body):
        if m.group(1) is not None:
            s = re.sub(r"\\u\{([0-9A-Fa-f]+)\}", lambda k: chr(int(k.group(1), 16)), m.group(1))
            for a, b in (("\\0", "\0"), ("\\n", "\n"), ("\\r", "\r"), ("\\t", "\t"), ('\\"', '"'), ("\\\\", "\\")):
                s = s.replace(a, b)
            out.append(s)
    return out


SEPARATORS, HARD = rust_list("DEFAULT_SEPARATORS"), set(rust_list("CONTEXT_SEPARATORS"))
assert {s for s in SEPARATORS if len(s) > 1} == {". ", ", ", "។ល។"}
SET = set(SEPARATORS)
SINGLE = {ord(s) for s in SEPARATORS if len(s) == 1}

SCRIPTS = [  # In the order in which charabia looks.
    ("Latin", [(97, 122), (65, 90), (0x80, 0x2AF), (0x1D00, 0x1DBF), (0x1E00, 0x1EFF), (0x2100, 0x214F),
               (0x2C60, 0x2C7F), (0xA720, 0xA7FF), (0xAB30, 0xAB6F)]),
    ("Cyrillic", [(0x400, 0x484), (0x487, 0x52F), (0x2DE0, 0x2DFF), (0xA640, 0xA69D), (0x1D2B, 0x1D2B),
                  (0x1D78, 0x1D78), (0xA69F, 0xA69F)]),
    ("Arabic", [(0x600, 0x6FF), (0x750, 0x7FF), (0x8A0, 0x8FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF),
                (0x10E60, 0x10E7F), (0x1EE00, 0x1EEFF)]),
    ("Devanagari", [(0x900, 0x97F), (0xA8E0, 0xA8FF), (0x1CD0, 0x1CFF)]),
    ("Hebrew", [(0x590, 0x5FF)]),
    ("Ethiopic", [(0x1200, 0x139F), (0x2D80, 0x2DDF), (0xAB00, 0xAB2F)]),
    ("Georgian", [(0x10A0, 0x10FF)]),
    ("Bengali", [(0x980, 0x9FF)]),
    ("Hangul", [(0xAC00, 0xD7AF), (0x1100, 0x11FF), (0x3130, 0x318F), (0x3200, 0x32FF), (0xA960, 0xA97F),
                (0xD7B0, 0xD7FF), (0xFF00, 0xFFEF)]),
    ("Hiragana", [(0x3040, 0x309F)]),
    ("Katakana", [(0x30A0, 0x30FF)]),
    ("Mandarin", [(0x2E80, 0x2E99), (0x2E9B, 0x2EF3), (0x2F00, 0x2FD5), (0x3005, 0x3005), (0x3007, 0x3007),
                  (0x3021, 0x3029), (0x3038, 0x303B), (0x3400, 0x4DB5), (0x4E00, 0x9FCC), (0xF900, 0xFA6D),
                  (0xFA70, 0xFAD9)]),
    ("Greek", [(0x370, 0x3FF)]),
    ("Kannada", [(0xC80, 0xCFF)]),
    ("Tamil", [(0xB80, 0xBFF)]),
    ("Thai", [(0xE00, 0xE7F)]),
    ("Gujarati", [(0xA80, 0xAFF)]),
    ("Gurmukhi", [(0xA00, 0xA7F)]),
    ("Telugu", [(0xC00, 0xC7F)]),
    ("Malayalam", [(0xD00, 0xD7F)]),
    ("Oriya", [(0xB00, 0xB7F)]),
    ("Myanmar", [(0x1000, 0x109F)]),
    ("Sinhala", [(0xD80, 0xDFF)]),
    ("Khmer", [(0x1780, 0x17FF), (0x19E0, 0x19FF)]),
    ("Armenian", [(0x530, 0x58F), (0xFB13, 0xFB17)]),
]
script = [0] * LIMIT
for i, (_, rs) in reversed(list(enumerate(SCRIPTS, 1))):
    for a, b in rs:
        script[a:b + 1] = [i] * (b + 1 - a)


def traits(c):
    text = "".join(map(chr, base(c)))
    if c in SINGLE:
        kind = 3 if text not in SET else 2 if text in HARD else 1
    else:
        kind = 0 if text not in SET else 5 if text in HARD else 4
    numeric = category.get(c, "")[:1] == "N" or 33 <= c <= 47 or 58 <= c <= 64 or 91 <= c <= 96 or 123 <= c <= 126
    return script[c] | kind << 5 | numeric << 8 | is_control(c) << 9


pool = bytearray()


def entry(f, c):
    if c in HANGUL:
        return 1
    to = f(c)
    if to == [c]:
        return 0
    s = "".join(map(chr, to)).encode()
    if len(s) <= 3:
        return 0x80 | len(s) | int.from_bytes(s, "little") << 8
    at = pool.find(s)
    if at < 0:
        at = len(pool)
        pool.extend(s)
    assert len(s) < 64
    return 0xC0 | len(s) | at << 8


def split(values):
    """Two tables: which block each 64 characters are in, and the blocks, each written once."""
    blocks, index, seen = [], [], {}
    for i in range(0, LIMIT, BLOCK):
        b = tuple(values[i:i + BLOCK])
        if b not in seen:
            seen[b] = len(blocks)
            blocks.append(b)
        index.append(seen[b])
    return index, [x for b in blocks for x in b]


def array(doc, name, type_, xs):
    print(f"/// {doc}\npriv const {name}: [{type_}; {len(xs)}] = [")
    line = "   "
    for x in xs:
        if len(line) + len(str(x)) + 2 > 118:
            print(line)
            line = "   "
        line += f" {x},"
    print(line + "\n]\n")


print(f"""namespace sic.text

// Written by conformance/text/tables.py from Unicode 17 data and charabia's lists of separators and
// variants. Characters from {LIMIT:#x} on have no script and stay as they are, but for the marks
// from 0xE0100 to 0xE01EF.
""")
index, blocks = split([traits(c) for c in range(LIMIT)])
array("Per 64 characters, their block in `TRAITS`.", "TRAITS_AT", "u16", index)
array("Per character: 5 bits script, 3 bits class, whether it's a digit or ASCII punctuation, whether it's a control character.",
      "TRAITS", "u16", blocks)
every = []
for _, _, f in MAPS:
    every += [entry(f, c) for c in range(LIMIT)]
for i, (name, doc, _) in enumerate(MAPS):
    print(f"/// {doc[0].upper() if doc[0] != '`' else doc[0]}{doc[1:]}.\npriv const {name}: u64 = {i * (LIMIT // BLOCK)}")
print()
rows, index, has, begins, entries = sparse(every)
array("Per way of normalizing and 1,024 characters, their row in `MAPPED_AT`.", "MAPPED_ROWS", "u16", rows)
array("Rows of 16: per 64 characters, their place in `MAPPED_HAS` and `MAPPED_FROM`.", "MAPPED_AT", "u16", index)
array("A bit for each of 64 characters that doesn't stay as it is.", "MAPPED_HAS", "u64", has)
array("Where the first of these is in `MAPPED`.", "MAPPED_FROM", "u16", begins)
array("Per character that doesn't stay: 1 for a Hangul syllable, or else bit 7, the length in bytes and in the upper three "
      "bytes the new text, or with bit 6 where it is in `MAPPED_BYTES`.", "MAPPED", "u32", entries)
print(f"/// Texts of more than three bytes that characters turn into.\npriv const MAPPED_BYTES: [u8; {len(pool)}] = b\"" +
      "".join(f"\\x{b:02x}" for b in pool) + '"\n')
for name in ("Cased", "Case_Ignorable"):
    s, out, last = sorted(props[name]), [], None
    for c in s:
        if last is not None and c == last + 1:
            out[-1] = c + 1
        else:
            out += [c, c + 1]
        last = c
    array(f"Unicode's {name}: starts of runs of characters with and without it, in turn.", name.upper(), "u32", out)
sys.stderr.write(f"mapped {len(has)} blocks, {len(entries)} entries, pool {len(pool)}\n")
