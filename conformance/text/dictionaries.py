"""Writes the dictionaries of the package `dictionaries` from the originals.

usage: dictionaries.py FOLDER LANGUAGE...

FOLDER holds the originals, under the names below, as their own sites give them out. LANGUAGE is one
of thai, khmer, chinese, japanese and korean.

  words_th.txt   https://github.com/PyThaiNLP/pythainlp, pythainlp/corpus/words_th.txt at bbba2c7f
  khmerdict.txt  https://github.com/unicode-org/icu, icu4c/source/data/brkitr/dictionaries at release-77-1
  dict.txt       https://github.com/fxsjy/jieba, jieba/dict.txt at v0.42.1
  unidic-mecab-2.1.2_src.zip           https://clrd.ninjal.ac.jp/unidic_archive/cwj/2.1.2/
  mecab-ko-dic-2.1.1-20180720.tar.gz   https://bitbucket.org/eunjeon/mecab-ko-dic/downloads/

Japanese and Korean need numpy and numba. `dictionaries/README.md` says how the files are laid out.
"""

import collections, csv, hashlib, io, math, pathlib, re, struct, sys, tarfile, unicodedata, zipfile

SUMS = {
    "words_th.txt": "71fe3a906e5cb1da9759a85ec24c51a5c61342fb7998da620dae67c1af792a34",
    "khmerdict.txt": "87bee2d17cd5148aa36957eb05409eefc124de8ad519b81b789298ef3e60b5d9",
    "dict.txt": "7197c3211ddd98962b036cdf40324d1ea2bfaa12bd028e68faa70111a88e12a8",
    "unidic-mecab-2.1.2_src.zip": "6cce98269214ce7de6159f61a25ffc5b436375c098cc86d6aa98c0605cbf90d4",
    "mecab-ko-dic-2.1.1-20180720.tar.gz": "fd62d3d6d8fa85145528065fabad4d7cb20f6b2201e71be4081a4e9701a5b330",
}
OUT = pathlib.Path(__file__).resolve().parents[2] / "dictionaries"


def original(folder, name):
    data = (folder / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != SUMS[name]:
        sys.exit(f"{name} is not the version this was made from")
    return data


def packed(flags):
    """Bits, seven in a byte. More bytes follow, so that eight can be read at once."""
    return bytes(sum(1 << j for j, f in enumerate(flags[i:i + 7]) if f) for i in range(0, len(flags), 7)) + bytes(16)


def numbers(values, width):
    """Whole numbers of `width` bytes each, seven bits in a byte, lowest first."""
    out = bytearray()
    for v in values:
        assert 0 <= v < 1 << 7 * width, v
        for i in range(width):
            out.append(v >> 7 * i & 127)
    return bytes(out)


def bits(flags):
    """Bits in blocks of 224: how many are set before the block in 4 bytes, and the bits in 32.
    After the last block, how many there are in all."""
    out = bytearray()
    before = 0
    for at in range(0, len(flags) + 1, 224):
        block = flags[at:at + 224]
        out += numbers([before], 4)
        for i in range(0, 224, 7):
            out.append(sum(1 << j for j, f in enumerate(block[i:i + 7]) if f))
        before += sum(block)
    return bytes(out + numbers([before], 4))


class Parts:
    """A string, and where each part of it starts. With a name it's a constant of its own."""

    def __init__(self, name=None):
        self.name = name
        self.data = bytearray()
        self.places = {}

    def add(self, name, data):
        self.places[name] = len(self.data)
        self.data += data


def add_words(p, words):
    """Adds a tree of the words. Returns them in the order in which the tree numbers them."""
    # Characters that start a word come first, so that they are the numbers of the root's children.
    first = sorted({w[0] for w in words})
    letters = first + sorted({c for w in words for c in w} - set(first))
    number = {c: i + 1 for i, c in enumerate(letters)}
    pages = {}
    for c, i in number.items():
        pages.setdefault(ord(c) >> 6, [0] * 64)[ord(c) & 63] = i
    of_page = [0] * (max(pages) + 1)
    for i, k in enumerate(sorted(pages)):
        of_page[k] = i + 1
    p.places["page_count"] = len(of_page)
    p.add("pages", numbers(of_page, 2))
    p.add("letters", numbers([x for k in sorted(pages) for x in pages[k]], 2))
    # Nodes level by level, the children of a node next to each other and in order.
    level = sorted([number[c] for c in w] for w in words)
    level = [(level, 0)]
    labels, inner, last, ends, order = [0], [], [1], [], []
    while level:
        following = []
        for group, depth in level:
            ends.append(len(group[0]) == depth)
            if ends[-1]:
                order.append("".join(letters[i - 1] for i in group[0]))
                group = group[1:]
            inner.append(bool(group))
            at = 0
            while at < len(group):
                to = at
                while to < len(group) and group[to][depth] == group[at][depth]:
                    to += 1
                labels.append(group[at][depth])
                last.append(to == len(group))
                following.append((group[at:to], depth + 1))
                at = to
        level = following
    wide = len(letters) > 127
    p.places["wide"] = wide
    p.add("labels", numbers(labels, 2 if wide else 1))
    p.add("inner", bits(inner))
    p.add("last", packed(last))
    # Where the children of every 8th node that has any start.
    starts = [i + 1 for i, x in enumerate(last) if x][:sum(inner)]
    p.add("starts", numbers(starts[::8], 3))
    p.add("ends", bits(ends))
    print(f"  {len(words)} words, {len(letters)} letters, {len(labels)} nodes, {len(p.data)} bytes")
    return order


def literal(data):
    out = bytes(data).replace(b"\\", b"\\\\").replace(b'"', b'\\"').replace(b"$", b"$$")
    return out.replace(b"\n", b"\\n").replace(b"\r", b"\\r")


def show(v):
    return str(v).lower() if isinstance(v, bool) else str(v)


def value(kind, p, inside=()):
    """A value of the type `kind`, with the parts of `p` as its fields and what is `inside` it."""
    fields = ", ".join(f"{k}: {show(v)}" for k, v in p.places.items()).encode()
    data = p.name.encode() if p.name else b'"' + literal(p.data) + b'"'
    return kind.encode() + b" {\n" + fields + b"\n" + b"".join(k.encode() + b": " + v + b"\n" for k, v in inside) + b"data: " + data + b"\n}"


def write(name, what, kind, value):
    text = f"namespace sic.dictionaries\n\n// Written by conformance/text/dictionaries.py.\n\n/// {what}\n".encode()
    text += f"{'pub ' if kind != 'str' else ''}const {name.upper()}: {kind} = ".encode() + value + b"\n"
    (OUT / f"{name}.blood").write_bytes(text)
    print(f"{name}: {len(text)} bytes")


def plain_words(language, words):
    # A letter alone is a token whether it's in the list or not.
    p = Parts()
    add_words(p, sorted({w for w in words if len(w) > 1}))
    write(language, f"The words of the {language.capitalize()} dictionary.", "Tree", value("Tree", p))


def thai(folder):
    plain_words("thai", original(folder, "words_th.txt").decode().split("\n"))


def khmer(folder):
    lines = original(folder, "khmerdict.txt").decode("utf-8-sig").split("\n")
    plain_words("khmer", [x.split("\t")[0].strip() for x in lines if not x.lstrip().startswith("#")])


def is_chinese(c):
    """Whether jieba looks for words with the character, among those that can be next to Chinese ones
    in charabia: it never puts letters there."""
    x = ord(c)
    return (0x4E00 <= x <= 0x9FFF or 0x3400 <= x <= 0x4DBF or 0xF900 <= x <= 0xFAFF or 0x20000 <= x <= 0x2A6DF
            or 0x2A700 <= x <= 0x2EBEF or 0x2F800 <= x <= 0x2FA1F or c in "0123456789+#&._%-")


def chinese(folder):
    lines = original(folder, "dict.txt").decode().split("\n")
    uses = {x.split()[0]: int(x.split()[1]) for x in lines if x.strip()}
    total = math.log(sum(uses.values()))
    weight = {w: math.log(n) - total for w, n in uses.items() if all(map(is_chinese, w))}
    words, p = Parts(), Parts()
    order = add_words(words, sorted(weight))
    weights = sorted(set(weight.values()))
    kind = {x: i for i, x in enumerate(weights)}
    p.places["other"] = 0.0 - total
    p.add("kinds", numbers([kind[weight[w]] for w in order], 2))
    p.add("weights", numbers([struct.unpack("<Q", struct.pack("<d", x))[0] for x in weights], 10))
    write("chinese", "The words of the Chinese dictionary.", "Weighted", value("Weighted", p, [("words", value("Tree", words))]))


def files(folder, name):
    """The files in an archive, by their names without folders."""
    data = io.BytesIO(original(folder, name))
    if name.endswith(".zip"):
        with zipfile.ZipFile(data) as z:
            return {x.rsplit("/", 1)[-1]: z.read(x).decode() for x in z.namelist() if x.endswith((".csv", ".def"))}
    with tarfile.open(fileobj=data) as t:
        inside = [m for m in t.getmembers() if m.name.endswith((".csv", ".def")) and m.name.count("/") == 1]
        return {m.name.rsplit("/", 1)[-1]: t.extractfile(m).read().decode() for m in inside}


def costs(text):
    """matrix.def as a table with a row for each left id of a word and a column for each right id of the
    one before. The same rows and columns become one: returns the table and the class of each id."""
    import numpy as np

    head, rest = text.split("\n", 1)
    before, after = map(int, head.split())
    x = np.array(rest.split(), np.int32).reshape(-1, 3)
    table = np.zeros((after, before), np.int32)
    table[x[:, 1], x[:, 0]] = x[:, 2]
    classes = []
    for _ in range(2):
        _, at, of = np.unique(table, axis=0, return_index=True, return_inverse=True)
        place = np.argsort(np.argsort(at))
        classes.append(place[of.ravel()].tolist())
        table = table[np.sort(at)].T.copy()
    return table, classes[0], classes[1]


def check_costs(language, table):
    """Stops when text/lattice.blood couldn't tell two costs apart that it keeps: it has 13 bits for each class
    of a word and 16 for a cost."""
    for classes, where in zip(table.shape, ("after", "before")):
        if classes > 1 << 13:
            sys.exit(f"{language}: words have {classes} classes {where} others, more than the 8192 that text/lattice.blood can tell apart")
    low, high = table.min(), table.max()
    if low < -1 << 15 or high >= 1 << 15:
        sys.exit(f"{language}: costs go from {low} to {high}, and text/lattice.blood can only keep those from -32768 to 32767")


def add_costs(p, rests, table):
    """Adds the table as a sum: one of 127 rows for each row, one of 127 columns for each column, and
    what is left over where that isn't it."""
    import numpy as np
    from fit import fit

    many = min(127, len(table) // 15)
    rows, columns, row_of, column_of = fit(table, many)
    rows, columns = np.clip(rows, -8192, 8191), np.clip(columns, -8192, 8191)
    rest = (table - rows[row_of] - columns[column_of].T).ravel()
    left = rest[rest != 0]
    values, counts = np.unique(left, return_counts=True)
    number = np.empty(len(values), np.int64)
    number[np.argsort(-counts, kind="stable")] = np.arange(len(values))
    of = number[np.searchsorted(values, left)]
    rare = of >= 128
    p.add("rows", numbers((rows + 8192).ravel().tolist(), 2))
    p.add("columns", numbers((columns.T + 8192).ravel().tolist(), 2))
    p.add("row_of", numbers(row_of.tolist(), 1))
    p.add("column_of", numbers(column_of.tolist(), 1))
    p.add("others", bits((rest != 0).tolist()))
    p.add("rare", bits(rare.tolist()))
    rests.add("common_rest", numbers(of[~rare].tolist(), 1))
    rests.add("rare_rest", numbers(of[rare].tolist(), 2))
    rests.add("rests", numbers((values[np.argsort(number)] + (1 << 20)).tolist(), 3))
    p.add("row_least", numbers((table.min(axis=1) + (1 << 20)).tolist(), 3))
    p.places["column_count"] = table.shape[1]
    p.places["many"] = many
    print(f"  costs {table.shape}, {rare.size / rest.size:.1%} left over, {rare.mean():.1%} of them rare")


def words_with_costs(folder, archive, language, foreign):
    """Words as MeCab's dictionaries have them. `foreign` is what the names of letters start with that
    charabia never puts next to those of the language."""
    of = files(folder, archive)
    table, left_class, right_class = costs(of["matrix.def"])
    check_costs(language, table)
    rows = []
    for name in sorted(of):
        if name.endswith(".csv"):
            rows += [(r[0].strip(), int(r[1]), int(r[2]), int(r[3])) for r in csv.reader(io.StringIO(of[name], newline=""))]
    rows.sort(key=lambda r: r[0].encode())
    known = {}
    words = {}
    for word, left, right, cost in rows:
        if any(known.setdefault(c, unicodedata.name(c, "").startswith(foreign)) for c in word) or not word:
            continue
        # The way through a text never takes the dearer of two that connect the same way. Of two as
        # cheap it takes the later one, and it looks at a word's entries from the last to the first.
        entries = words.setdefault(word, {})
        key = left_class[left], right_class[right]
        if key not in entries or cost <= entries[key]:
            entries.pop(key, None)
            entries[key] = cost
    unknown = collections.defaultdict(list)
    for r in csv.reader(io.StringIO(of["unk.def"], newline="")):
        unknown[r[0]].append((left_class[int(r[1])], right_class[int(r[2])], int(r[3])))
    # A kind is the two classes and a cost that is added to the entry's own, so that that is small.
    uses = collections.Counter()
    for entries in words.values():
        for (left, right), cost in entries.items():
            uses[left, right, cost >> 13] += 1
    for entries in unknown.values():
        for left, right, cost in entries:
            uses[left, right, cost >> 13] += 1
    lowest = {}
    for left, right, step in sorted(uses):
        # Entries in neighbouring steps can share a kind.
        if lowest.get((left, right), [None])[-1] != step - 1:
            lowest.setdefault((left, right), []).append(step)
    kinds = [(left, right, step) for (left, right), steps in lowest.items() for step in steps]
    kind_of = {k: i for i, k in enumerate(kinds)}

    def entry(left, right, cost, last):
        step = cost >> 13
        step = step if (left, right, step) in kind_of else step - 1
        return numbers([kind_of[left, right, step] << 1 | last, cost - (step << 13)], 2)

    # A source file has to stay below 8 MB.
    apart = language == "japanese"
    tree, p, sums, rests = Parts(), Parts(), Parts(), Parts(f"{language.upper()}_RESTS" if apart else None)
    order = add_words(tree, sorted(words))
    out = bytearray()
    starts = []
    for i, word in enumerate(order):
        if i % 16 == 0:
            starts.append(len(out) // 4)
        entries = list(words[word].items())[::-1]
        for j, ((left, right), cost) in enumerate(entries):
            out += entry(left, right, cost, j == len(entries) - 1)
    p.add("entries", bytes(out))
    p.add("starts", numbers(starts, 4))
    p.add("kinds", numbers([x for left, right, step in kinds for x in (left, right, step + 1)], 2))
    add_costs(sums, rests, table)
    # Characters have categories, one or more, and unknown words are made of characters of the same one.
    names, ranges = [], []
    for line in of["char.def"].split("\n"):
        x = line.split("#")[0].split()
        if x and x[0].startswith("0x"):
            a, _, b = x[0].partition("..")
            ranges.append((int(a, 16), int(b or a, 16), x[1:]))
        elif x:
            names.append((x[0], x[1] == "1", x[2] == "1"))
    number = {n: i for i, (n, _, _) in enumerate(names)}
    lists = [["DEFAULT"]]
    of_character = [0] * 0x10000
    for c in range(0x10000):
        have = list(dict.fromkeys(n for a, b, ns in ranges if a <= c <= b for n in ns))
        if have:
            if have not in lists:
                lists.append(have)
            of_character[c] = lists.index(have)
    pages = [tuple(of_character[i:i + 64]) for i in range(0, 0x10000, 64)]
    distinct = list(dict.fromkeys(pages))
    p.add("list_pages", numbers([distinct.index(x) for x in pages], 1))
    p.add("list_of", numbers([x for page in distinct for x in page], 1))
    assert max(map(len, lists)) <= 3
    p.add("lists", numbers([x for l in lists for x in [len(l)] + [number[n] for n in l] + [0] * (3 - len(l))], 1))
    made, categories = bytearray(), []
    for name, always, group in names:
        categories += [always | group << 1, len(made) // 4]
        for j, e in enumerate(unknown[name]):
            made += entry(*e, j == len(unknown[name]) - 1)
    p.add("unknown", bytes(made))
    p.add("categories", numbers(categories, 1))
    print(f"  {len(rows)} rows, {len(out) // 4} entries, {len(kinds)} kinds")
    for x in (tree, p, sums, rests):
        print(f"  {len(x.data)} bytes: {', '.join(x.places)}")
    what = f"the {language.capitalize()} dictionary"
    if apart:
        write(f"{language}_rests", f"What is left of the costs of {what}.", "str", b'"' + literal(rests.data) + b'"')
    inside = [("rests", value("Rests", rests))]
    if apart:
        write(f"{language}_costs", f"The costs of {what}.", "Costs", value("Costs", sums, inside))
    inside = [("words", value("Tree", tree)), ("costs", f"{language.upper()}_COSTS".encode() if apart else value("Costs", sums, inside))]
    write(language, f"The words of {what}.", "Costed", value("Costed", p, inside))


def japanese(folder):
    foreign = ("LATIN ", "GREEK ", "CYRILLIC ", "HANGUL ", "FULLWIDTH ", "HALFWIDTH ")
    words_with_costs(folder, "unidic-mecab-2.1.2_src.zip", "japanese", foreign)


def korean(folder):
    foreign = ("LATIN ", "GREEK ", "CYRILLIC ", "HIRAGANA ", "KATAKANA ", "CJK UNIFIED ", "CJK COMPATIBILITY ")
    words_with_costs(folder, "mecab-ko-dic-2.1.1-20180720.tar.gz", "korean", foreign)


def main():
    folder = pathlib.Path(sys.argv[1])
    for language in sys.argv[2:]:
        globals()[language](folder)


if __name__ == "__main__":
    main()
