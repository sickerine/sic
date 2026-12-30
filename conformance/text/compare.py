"""Compares how `text` splits text with how charabia does.

usage: compare.py ORACLE TEXT KIND [--seed N] [--count N] [--show N] [--only SCRIPT] [--without NAMES] [FILE...]

ORACLE prints charabia's answers and TEXT ours, for the same requests: they are what is built from
oracle/ and from sic.programs.text.main. KIND is one of:
  points    every code point, alone and between letters
  random    random text of every script, with random settings and languages
  words     words from files, one per line and with a tab, a comma or a number after it: together
            without spaces, cut short, and with other things in between
  files     every string in files of JSON, one document per line or one array of them
Nothing of the files is printed unless --show is given.
"""

import argparse, collections, json, random, re, subprocess, sys, tempfile

RANGES = {
    "Latin": [(0x41, 0x5A), (0x61, 0x7A), (0x61, 0x7A), (0x61, 0x7A), (0xC0, 0x24F), (0x1E00, 0x1EFF), (0x300, 0x36F)],
    "Cyrillic": [(0x410, 0x44F), (0x410, 0x44F), (0x400, 0x52F)],
    "Greek": [(0x391, 0x3C9), (0x391, 0x3C9), (0x370, 0x3FF), (0x1F00, 0x1FFF)],
    "Armenian": [(0x531, 0x58F)],
    "Georgian": [(0x10A0, 0x10FF), (0x1C90, 0x1CBF)],
    "Hebrew": [(0x5D0, 0x5EA), (0x5D0, 0x5EA), (0x591, 0x5F4)],
    "Arabic": [(0x621, 0x64A), (0x621, 0x64A), (0x600, 0x6FF), (0x750, 0x77F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)],
    "Devanagari": [(0x900, 0x97F)],
    "Bengali": [(0x980, 0x9FF)],
    "Gurmukhi": [(0xA00, 0xA7F)],
    "Gujarati": [(0xA80, 0xAFF)],
    "Oriya": [(0xB00, 0xB7F)],
    "Tamil": [(0xB80, 0xBFF)],
    "Telugu": [(0xC00, 0xC7F)],
    "Kannada": [(0xC80, 0xCFF)],
    "Malayalam": [(0xD00, 0xD7F)],
    "Sinhala": [(0xD80, 0xDFF)],
    "Thai": [(0xE01, 0xE4E)],
    "Khmer": [(0x1780, 0x17DD)],
    "Myanmar": [(0x1000, 0x109F)],
    "Ethiopic": [(0x1200, 0x139F)],
    "Han": [(0x4E00, 0x9FFF), (0x4E00, 0x51FF), (0x3400, 0x4DBF), (0xF900, 0xFAFF)],
    "Kana": [(0x3041, 0x3096), (0x3041, 0x30FF), (0x30A1, 0x30FA)],
    "Hangul": [(0xAC00, 0xD7A3), (0x1100, 0x11FF), (0x3131, 0x318E), (0xFF00, 0xFFEF)],
    "Other": [(0x2000, 0x2BFF), (0x1F300, 0x1F6FF), (0x1D400, 0x1D7FF), (0x13A0, 0x13FF), (0x3000, 0x303F), (0x3300, 0x33FF)],
}
BETWEEN = [" "] * 12 + [", ", ". ", ".", ",", "-", "_", "'", "’", "\"", "\n", "\t", "/", "\\", "@", "…", "«", "»", "。", "、", "،", "؟", "።", "។ល។", "៖", "(", ")", "|", "\u200b", "\u00a0", "\0", "\x07", "\r\n", "&", "#", "+", "*", ":", ";", "!", "?"]
LANGUAGES = ["eng", "fra", "deu", "swe", "ara", "pes", "urd", "cmn", "zho", "jpn", "kor", "tha", "khm", "ell", "heb", "tur", "vie", "rus"]


def word(r, script):
    if r.random() < 0.08:
        return "".join(r.choice("0123456789") for _ in range(r.randint(1, 5)))
    out = []
    for _ in range(r.choice([1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 17, 40] if r.random() < 0.98 else [90, 260])):
        low, high = r.choice(RANGES[script])
        out.append(chr(r.randint(low, high)))
    return "".join(out)


def text(r, script):
    out = []
    for _ in range(r.randint(1, 14)):
        out.append(word(r, script if r.random() < 0.85 else r.choice(list(RANGES))))
        if r.random() < 0.9:
            out.append(r.choice(BETWEEN))
            if r.random() < 0.15:
                out.append(r.choice(BETWEEN))
    return "".join(out)


def request(r, text):
    q = {"text": text}
    pieces = text.split()
    if r.random() < 0.3:
        q["locales"] = r.sample(LANGUAGES, r.choice([1, 1, 2, 3]))
    if r.random() < 0.15 and pieces:
        q["stop"] = r.sample(pieces, r.randint(1, len(pieces)))
    if r.random() < 0.1:
        q["separators"] = r.sample(["&sep", "a", "|", "e ", "ab", "é", "\u4e00"], r.randint(1, 3))
    if r.random() < 0.1:
        q["nonSeparators"] = r.sample([" ", ".", ". ", ", ", ",", "-", "_", "'", "’", "@", "#", "…"], r.randint(1, 4))
    if r.random() < 0.1 and pieces:
        q["dictionary"] = r.sample(pieces, 1) + ["J. R. R."]
    if r.random() < 0.1:
        q["place"] = r.randint(0, 70000)
    return q


def random_requests(r, count, only):
    for script in RANGES:
        if only and script != only:
            continue
        for _ in range(count):
            yield script, request(r, text(r, script))


def word_requests(r, names, count):
    for name in names:
        with open(name, encoding="utf-8-sig") as f:
            words = [w for w in (re.split("[\t,]| [0-9]", x.strip("\n"))[0] for x in f if not x.startswith("#")) if w]
        for _ in range(count):
            out = []
            for _ in range(r.choice([1, 2, 3, 5, 8, 13, 40])):
                w = r.choice(words)
                x = r.random()
                if x < 0.1:
                    w = w[:r.randint(1, len(w))]
                elif x < 0.2:
                    w = w[r.randint(0, len(w) - 1):]
                elif x < 0.25:
                    w = r.choice(w) * r.randint(1, 12)
                elif x < 0.35:
                    w = r.choice(BETWEEN)
                elif x < 0.4:
                    w = word(r, r.choice(list(RANGES)))
                out.append(w)
            yield name.rsplit("/", 1)[-1], request(r, "".join(out))


def points(only):
    for x in range(0x110000):
        if 0xD800 <= x < 0xE000 or x >= 0x20000 and x % 97:
            continue
        c = chr(x)
        for t in (c, f"a{c}b {c}{c}", f"я{c}Я", f"{c}\u0301 1{c}"):
            yield "points", {"text": t}


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)


def file_requests(names, count):
    n = 0
    for name in names:
        with open(name) as f:
            first = f.read(1)
            f.seek(0)
            for d in json.load(f) if first == "[" else map(json.loads, f):
                for s in strings(d):
                    if n >= count:
                        return
                    n += 1
                    yield "files", {"text": s}


def answers(program, lines):
    with tempfile.TemporaryFile("w+") as given, tempfile.TemporaryFile("w+") as got:
        given.write("".join(lines))
        given.seek(0)
        code = subprocess.run(program, stdin=given, stdout=got).returncode
        got.seek(0)
        out = got.readlines()
        if code or len(out) != len(lines):
            print(f"{program[0]} stopped with {code} after {len(out)} of {len(lines)} answers", file=sys.stderr)
        return out


def agree(theirs, ours, length):
    wanted, got = [t[:4] for t in theirs["tokens"]], ours["tokens"]
    if wanted and wanted[-1][3] < length:
        # Spaces that lindera leaves out move all later tokens of charabia's to the front, which isn't followed.
        wanted, got = [t[:2] for t in wanted], [t[:2] for t in got]
    same = sum((collections.Counter(map(tuple, wanted)) & collections.Counter(map(tuple, got))).values())
    wrong = [k for k, a, b in (
        ("tokens", wanted, got), ("words", theirs["words"], ours["words"]),
        ("place", theirs["place"], ours["place"]),
        ("facet", theirs["facet"], ours["facet"]), ("search", theirs["search"], ours["search"])) if a != b]
    return len(wanted), same, wrong


def main():
    a = argparse.ArgumentParser()
    a.add_argument("oracle")
    a.add_argument("text")
    a.add_argument("kind", choices=["points", "random", "words", "files"])
    a.add_argument("files", nargs="*")
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--count", type=int, default=2000)
    a.add_argument("--show", type=int, default=0)
    a.add_argument("--only")
    a.add_argument("--without", default="", help="scripts and languages, with commas: texts with tokens of theirs are left out")
    a = a.parse_args()
    without = set(a.without.split(","))
    if a.kind == "points":
        every = points(a.only)
    elif a.kind == "random":
        every = random_requests(random.Random(a.seed), a.count, a.only)
    elif a.kind == "words":
        every = word_requests(random.Random(a.seed), a.files, a.count)
    else:
        every = file_requests(a.files, a.count)
    totals = collections.defaultdict(lambda: [0, 0, 0, 0, 0])
    shown = 0
    done = False
    while not done:
        batch = []
        size = 0
        for x in every:
            batch.append(x)
            size += len(x[1]["text"])
            if len(batch) >= 200000 or size > 30_000_000:
                break
        else:
            done = True
        lines = [json.dumps(q, ensure_ascii=False) + "\n" for _, q in batch]
        theirs = answers([a.oracle], lines)
        ours = answers([a.text, "tokens"], lines)
        for (group, q), x, y in zip(batch, theirs, ours):
            x, y = json.loads(x), json.loads(y)
            if any(t[4] in without or t[5] in without for t in x["tokens"]):
                continue
            n, same, wrong = agree(x, y, len(q["text"].encode()))
            t = totals[group]
            t[0] += 1
            t[1] += not wrong
            t[2] += n
            t[3] += same
            t[4] += len(q["text"].encode())
            if wrong and shown < a.show:
                shown += 1
                print(group, wrong, json.dumps(q, ensure_ascii=a.kind == "points"))
                if "tokens" in wrong:
                    p = [z[:4] for z in x["tokens"]]
                    i = next((i for i, (u, v) in enumerate(zip(p, y["tokens"])) if u != v), min(len(p), len(y["tokens"])))
                    print("   theirs", ascii(x["tokens"][i:i + 3]), "\n   ours  ", ascii(y["tokens"][i:i + 3]))
                elif "facet" in wrong or "search" in wrong:
                    print("   theirs", ascii(x["facet"]), ascii(x["search"]), "\n   ours  ", ascii(y["facet"]), ascii(y["search"]))
                else:
                    print("   theirs", ascii(x["words"][-4:]), x["place"], "\n   ours  ", ascii(y["words"][-4:]), y["place"])
    print(f"{'script':12}{'texts':>10}{'agree':>10}{'tokens':>12}{'agree':>10}{'bytes':>14}")
    for group, (texts, right, tokens, same, size) in totals.items():
        print(f"{group:12}{texts:10}{right / texts:10.4%}{tokens:12}{same / max(tokens, 1):10.4%}{size:14}")
    return any(t[0] != t[1] for t in totals.values())


if __name__ == "__main__":
    sys.exit(main())
