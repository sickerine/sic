"""Writes the dictionaries of the package `dictionaries` from the originals.

usage: dictionaries.py FOLDER LANGUAGE...

FOLDER holds the originals, under the names below, as their own sites give them out. LANGUAGE is one
of thai, khmer, chinese, japanese and korean.

  words_th.txt   https://github.com/PyThaiNLP/pythainlp, pythainlp/corpus/words_th.txt at bbba2c7f
  khmerdict.txt  https://github.com/unicode-org/icu, icu4c/source/data/brkitr/dictionaries at release-77-1
  dict.txt       https://github.com/fxsjy/jieba, jieba/dict.txt at v0.42.1
  unidic-mecab-2.1.2_src.zip           https://clrd.ninjal.ac.jp/unidic_archive/cwj/2.1.2/
  mecab-ko-dic-2.1.1-20180720.tar.gz   https://bitbucket.org/eunjeon/mecab-ko-dic/downloads/

Japanese and Korean need numpy and numba. Their files were written with numpy 2.5.5 and numba 0.68.1, on Python 3.13.
`dictionaries/README.md` says how the files are laid out.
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
    """A string, and where each part of it starts."""

    def __init__(self):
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
    data = b'"' + literal(p.data) + b'"'
    return kind.encode() + b" {\n" + fields + b"\n" + b"".join(k.encode() + b": " + v + b"\n" for k, v in inside) + b"data: " + data + b"\n}"


def write(name, what, kind, value):
    text = f"namespace sic.dictionaries\n\n// Written by conformance/text/dictionaries.py.\n\n/// {what}\n".encode()
    text += f"pub const {name.upper()}: {kind} = ".encode() + value + b"\n"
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
    """The files in an archive, by their names without folders, as text but for the table of costs."""
    def text(name, data):
        return data if name.endswith("matrix.def") else data.decode()

    data = io.BytesIO(original(folder, name))
    if name.endswith(".zip"):
        with zipfile.ZipFile(data) as z:
            return {x.rsplit("/", 1)[-1]: text(x, z.read(x)) for x in z.namelist() if x.endswith((".csv", ".def"))}
    with tarfile.open(fileobj=data) as t:
        inside = [m for m in t.getmembers() if m.name.endswith((".csv", ".def")) and m.name.count("/") == 1]
        return {m.name.rsplit("/", 1)[-1]: text(m.name, t.extractfile(m).read()) for m in inside}


def costs(data):
    """matrix.def as a table with a row for each left id of a word and a column for each right id of the
    one before. The same rows and columns become one: returns the table and the class of each id."""
    import numpy as np

    at = data.index(b"\n") + 1
    before, after = map(int, data[:at].split())
    table = np.zeros((after, before), np.int32)
    # It's half a gigabyte for Japanese.
    while at < len(data):
        end = data.rfind(b"\n", at, at + (1 << 26)) + 1 or len(data)
        x = np.fromstring(data[at:end], np.int32, sep=" ").reshape(-1, 3)
        table[x[:, 1], x[:, 0]] = x[:, 2]
        at = end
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


def add_costs(p, table, many):
    """Adds the table as a sum rounded towards zero, as MeCab rounded its own: one of `many` rows for each row and
    one of as many columns for each column, in sixteenths, and what is left over where that isn't it. Returns the
    numbers of the shared rows and columns, 18 bits each."""
    import numpy as np
    from fit import PARTS, fit, rounded

    rows, columns, row_of, column_of = fit(table, many)
    # What all of a group's numbers have in common can be on either side: here it's where both fit into 18 bits.
    for k in range(many):
        middle = (rows[k].max() + rows[k].min()) // 2
        rows[k] -= middle
        columns[row_of == k] += middle
    half = 1 << 17
    rows, columns = np.clip(rows, -half, half - 1), np.clip(columns, -half, half - 1)
    rest = table - rounded(rows[row_of] + columns[:, column_of])
    values, counts = np.unique(rest[rest != 0], return_counts=True)
    number = np.empty(len(values), np.int64)
    number[np.argsort(-counts, kind="stable")] = np.arange(len(values))
    # What is left over in 128 columns of a row is next to each other: how many there are, where each is, and
    # what each is, in one byte for most and two for the rare ones, which come last.
    cells, spans, rare, width = bytearray(), [], 0, 128
    for row in rest:
        spans += numbers([len(cells)], 4)
        first = len(cells)
        for start in range(0, len(row), width):
            spans += numbers([len(cells) - first], 2)
            at = start + np.flatnonzero(row[start:start + width])
            what = number[np.searchsorted(values, row[at])]
            order = np.argsort(what >= 128, kind="stable")
            at, what = at[order], what[order]
            if len(at):
                common = what[what < 128].tolist()
                cells += numbers([len(at)] + (at % width).tolist() + common, 1) + numbers((what[len(common):] - 128).tolist(), 2)
                rare += len(at) - len(common)
        spans += numbers([len(cells) - first], 2)
    p.add("row_of", numbers(row_of.tolist(), 1))
    p.add("column_of", numbers(column_of.tolist(), 1))
    p.add("spans", bytes(spans))
    # 32 of these are looked at at once.
    p.add("cells", bytes(cells) + bytes(32))
    p.add("rests", numbers((values[np.argsort(number)] + (1 << 20)).tolist(), 3))
    p.add("row_least", numbers((table.min(axis=1) + (1 << 20)).tolist(), 3))
    p.places["column_count"] = table.shape[1]
    p.places["row_spans"] = len(spans) // len(table)
    p.places["many"] = many
    p.places["columns"] = many * table.shape[1]
    print(f"  costs {table.shape}, {(rest != 0).mean():.2%} left over, {rare / (rest != 0).sum():.1%} of them rare")
    return (np.concatenate([rows.ravel(), columns.ravel()]) + half).tolist()


def write_numbers(name, what, values, width):
    """Writes numbers of `width` bits, one right after the other, as an array of 64 bits each."""
    all = sum_bits(values, width)
    lines = [", ".join(map(str, all[i:i + 8])) for i in range(0, len(all), 8)]
    text = f"namespace sic.dictionaries\n\n// Written by conformance/text/dictionaries.py.\n\n/// {what}\n"
    text += f"const {name.upper()}: [u64; {len(all)}] = [\n" + ",\n".join(lines) + "\n]\n"
    (OUT / f"{name}.blood").write_text(text, newline="\n")
    print(f"{name}: {len(text)} bytes for {len(all) * 8}")


def sum_bits(values, width):
    out, have, n = [], 0, 0
    for v in values:
        assert 0 <= v < 1 << width
        have |= v << n
        n += width
        if n >= 64:
            out.append(have & (1 << 64) - 1)
            have >>= 64
            n -= 64
    # One more, so that two can always be read.
    return out + [have, 0]


def words_with_costs(folder, archive, language, foreign, many):
    """Words as MeCab's dictionaries have them. `foreign` is what the names of letters start with that
    charabia never puts next to those of the language."""
    of = files(folder, archive)
    table, left_class, right_class = costs(of.pop("matrix.def"))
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
    tree, p, sums = Parts(), Parts(), Parts()
    order = add_words(tree, sorted(words))
    # Many words have the same entries. They are kept once, those of most words first.
    lists = [tuple(((left, right), cost) for (left, right), cost in list(words[word].items())[::-1]) for word in order]
    number = {x: i for i, (x, _) in enumerate(collections.Counter(lists).most_common())}
    out, starts = bytearray(), []
    for i, entries in enumerate(number):
        if i % 16 == 0:
            starts.append(len(out) // 4)
        for j, ((left, right), cost) in enumerate(entries):
            out += entry(left, right, cost, j == len(entries) - 1)
    p.add("entries", bytes(out))
    p.add("starts", numbers(starts, 4))
    # Each word's number among them: six bits in a byte, lowest first, and 64 more in the last one.
    out, starts = bytearray(), []
    for i, entries in enumerate(lists):
        if i % 16 == 0:
            starts.append(len(out))
        x = number[entries]
        while x >= 64:
            out.append(x & 63)
            x >>= 6
        out.append(x | 64)
    # As many as 16 words take can be looked at at once.
    p.add("lists_of", bytes(out) + bytes(64))
    p.add("lists_at", numbers(starts, 3))
    p.add("kinds", numbers([x for left, right, step in kinds for x in (left, right, step + 1)], 2))
    sums.places["language"] = f".{language.capitalize()}"
    shared = add_costs(sums, table, many)
    # Characters have categories, one or more, and unknown words are made of characters of the same one.
    names, ranges = [], []
    for line in of["char.def"].split("\n"):
        x = line.split("#")[0].split()
        if x and x[0].startswith("0x"):
            a, _, b = x[0].partition("..")
            ranges.append((int(a, 16), int(b or a, 16), x[1:]))
        elif x:
            names.append((x[0], x[1] == "1", x[2] == "1"))
    category = {n: i for i, (n, _, _) in enumerate(names)}
    category_lists = [["DEFAULT"]]
    of_character = [0] * 0x10000
    for c in range(0x10000):
        have = list(dict.fromkeys(n for a, b, ns in ranges if a <= c <= b for n in ns))
        if have:
            if have not in category_lists:
                category_lists.append(have)
            of_character[c] = category_lists.index(have)
    pages = [tuple(of_character[i:i + 64]) for i in range(0, 0x10000, 64)]
    distinct = list(dict.fromkeys(pages))
    p.add("list_pages", numbers([distinct.index(x) for x in pages], 1))
    p.add("list_of", numbers([x for page in distinct for x in page], 1))
    assert max(map(len, category_lists)) <= 3
    p.add("lists", numbers([x for l in category_lists for x in [len(l)] + [category[n] for n in l] + [0] * (3 - len(l))], 1))
    made, categories = bytearray(), []
    for name, always, group in names:
        categories += [always | group << 1, len(made) // 4]
        for j, e in enumerate(unknown[name]):
            made += entry(*e, j == len(unknown[name]) - 1)
    p.add("unknown", bytes(made))
    p.add("categories", numbers(categories, 1))
    print(f"  {len(rows)} rows, {sum(map(len, number))} entries in {len(number)} lists, {len(kinds)} kinds")
    for x in (tree, p, sums):
        print(f"  {len(x.data)} bytes: {', '.join(x.places)}")
    what = f"the {language.capitalize()} dictionary"
    write_numbers(f"{language}_shared", f"The rows and columns that the costs of {what} share.", shared, 18)
    if apart:
        write(f"{language}_costs", f"The costs of {what}.", "Costs", value("Costs", sums))
    inside = [("words", value("Tree", tree)), ("costs", f"{language.upper()}_COSTS".encode() if apart else value("Costs", sums))]
    write(language, f"The words of {what}.", "Costed", value("Costed", p, inside))


def japanese(folder):
    foreign = ("LATIN ", "GREEK ", "CYRILLIC ", "HANGUL ", "FULLWIDTH ", "HALFWIDTH ")
    words_with_costs(folder, "unidic-mecab-2.1.2_src.zip", "japanese", foreign, 127)


def korean(folder):
    foreign = ("LATIN ", "GREEK ", "CYRILLIC ", "HIRAGANA ", "KATAKANA ", "CJK UNIFIED ", "CJK COMPATIBILITY ")
    words_with_costs(folder, "mecab-ko-dic-2.1.1-20180720.tar.gz", "korean", foreign, 72)


def main():
    folder = pathlib.Path(sys.argv[1])
    for language in sys.argv[2:]:
        globals()[language](folder)


if __name__ == "__main__":
    main()
