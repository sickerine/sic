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


def numbers(values, width):
    """Whole numbers of `width` bytes each, seven bits in a byte, lowest first."""
    out = bytearray()
    for v in values:
        assert 0 <= v < 1 << 7 * width, v
        for i in range(width):
            out.append(v >> 7 * i & 127)
    return bytes(out)


def wide_numbers(values, width):
    """Whole numbers of `width` bytes each, with all eight bits, lowest first."""
    return b"".join(int(v).to_bytes(width, "little") for v in values)


def packed(values, width):
    """Numbers of `width` bits, one right after the other. More bytes follow, so that 32 can be read wherever a
    number starts."""
    out, have, n = bytearray(), 0, 0
    for v in values:
        assert 0 <= v < 1 << width, v
        have |= int(v) << n
        n += width
        while n >= 8:
            out.append(have & 255)
            have >>= 8
            n -= 8
    return bytes(out) + bytes([have]) + bytes(32)


class Parts:
    """A string, and where each part of it starts."""

    def __init__(self):
        self.data = bytearray()
        self.places = {}

    def add(self, name, data):
        self.places[name] = len(self.data)
        self.data += data


class Pieces:
    """What is kept of a language: the fields of one value of the type `kind`, each a constant of its own."""

    def __init__(self, name, kind):
        self.name, self.kind, self.fields, self.constants = name, kind, [], []

    def add(self, name, data):
        """Bytes, a number, or other pieces."""
        if isinstance(data, Pieces):
            self.constants += data.constants
            data = data.value()
        elif isinstance(data, bytes):
            constant = f"{self.name}_{name}".upper()
            self.constants.append((constant, data))
            data = constant
        self.fields.append(f"{name}: {data}")

    def value(self):
        return f"{self.kind} {{ {', '.join(self.fields)} }}"


def lists_of(words):
    """The words as lists of nodes, from the end of the words to their beginnings, so that those of the root are the
    last. A node is a character's number, what a word is that ends there, or None, and the place of the list that
    comes after it, or None. Lists that are the same are there once."""
    lists, places, open, prev = [], {}, [[]], ()

    def close(depth):
        while len(open) > depth + 1:
            nodes = tuple(open.pop())
            if nodes and nodes not in places:
                places[nodes] = len(lists)
                lists.append(nodes)
            open[-1][-1] = (*open[-1][-1], places.get(nodes))

    for word, what in sorted(words):
        same = 0
        while same < min(len(word), len(prev)) and word[same] == prev[same]:
            same += 1
        close(same)
        for i in range(same, len(word)):
            open[-1].append((word[i], what if i + 1 == len(word) else None))
            open.append([])
        prev = word
    close(0)
    return lists + [tuple(open[0])]


def graph(name, words):
    """The graph of the words, which are given with what each is, as pieces. Also returns what the words are that end
    at its nodes, in order, and the characters by their numbers less one."""
    # Characters that start a word come first, so that they are the numbers of the root's nodes.
    first = sorted({w[0] for w in words})
    letters = first + sorted({c for w in words for c in w} - set(first))
    number = {c: i + 1 for i, c in enumerate(letters)}
    pages = {}
    for c, i in number.items():
        pages.setdefault(ord(c) >> 6, [0] * 64)[ord(c) & 63] = i
    of_page = [0] * (max(pages) + 1)
    for i, k in enumerate(sorted(pages)):
        of_page[k] = i + 1
    lists = lists_of([(tuple(number[c] for c in w), what) for w, what in words.items()])
    # Lists in the order in which nodes first lead to them.
    order, places = [len(lists) - 1], {}
    labels, ends, has_list, is_far, last, far, starts = [0], [None], [True], [False], [True], [], []
    for at in order:
        starts.append(len(labels))
        for i, (letter, what, then) in enumerate(lists[at]):
            labels.append(letter)
            ends.append(what)
            has_list.append(then is not None)
            is_far.append(then in places)
            last.append(i + 1 == len(lists[at]))
            if then in places:
                far.append(places[then])
            elif then is not None:
                places[then] = len(order)
                order.append(then)
    marks, kinds, before = bytearray(), [[x is not None for x in ends], has_list, is_far], [0, 0, 0]
    for at in range(0, len(labels), 256):
        marks += wide_numbers(before, 3)
        for k, flags in enumerate(kinds):
            block = flags[at:at + 256]
            marks += sum(1 << i for i, x in enumerate(block) if x).to_bytes(32, "little")
            before[k] += sum(block)
    high_bits, far_bits = max(0, len(letters).bit_length() - 8), len(order).bit_length()
    p = Pieces(name, "Words")
    p.add("pages", wide_numbers(of_page, 2))
    p.add("letters", wide_numbers([x for k in sorted(pages) for x in pages[k]], 2))
    # 32 of these are looked at at once.
    p.add("labels", bytes(x & 255 for x in labels) + bytes(32))
    p.add("highs", packed([x >> 8 for x in labels], high_bits) if high_bits else b"")
    p.add("high_bits", high_bits)
    p.add("marks", bytes(marks) + bytes(8))
    p.add("last", packed(last, 1))
    p.add("starts", wide_numbers(starts[::8], 3) + bytes(1))
    p.add("far", packed(far, far_bits))
    p.add("far_bits", far_bits)
    print(f"  {len(words)} words, {len(letters)} letters, {len(labels)} nodes, {len(lists)} lists, {len(far)} far")
    return p, [x for x in ends if x is not None], letters


def small_numbers(name, values):
    """Numbers of which most are small: see `Numbers`."""
    p, out, starts = Pieces(name, "Numbers"), [], []
    for i, v in enumerate(values):
        if i % 32 == 0:
            starts.append(len(out))
        while v >= 8:
            out.append(v & 7)
            v >>= 3
        out.append(v | 8)
    p.add("data", packed(out, 4))
    p.add("starts", wide_numbers(starts, 3) + bytes(1))
    return p


def literal(data):
    out = bytes(data).replace(b"\\", b"\\\\").replace(b'"', b'\\"').replace(b"$", b"$$")
    return out.replace(b"\n", b"\\n").replace(b"\r", b"\\r")


SHOWN = [chr(i) if 32 <= i < 127 and i not in b'"\\' else f"\\x{i:02x}" for i in range(256)]


def write_pieces(language, p, files):
    """Writes the constants, those whose names contain the first of a pair in `files` into the file of the second, and
    the function that hands them out."""
    text = {name: "namespace sic.dictionaries\n\n// Written by conformance/text/dictionaries.py.\n" for _, name in files}
    for name, data in p.constants:
        # Blood takes no longer ones.
        assert len(data) <= 1 << 20, (name, len(data))
        text[next(x for part, x in files if part in name)] += f'\nconst {name}: [u8; {len(data)}] = b"{"".join(SHOWN[x] for x in data)}"\n'
    text[language] += f"\n/// Calls `then` with the {language.capitalize()} dictionary.\n"
    text[language] += f"pub fn {language}<T>(then: {p.kind} -> T) -> T {{\n    then({p.value()})\n}}\n"
    for name, x in text.items():
        (OUT / f"{name}.blood").write_text(x, newline="\n")
        print(f"{name}: {len(x)} bytes")
    print(f"{language}: {sum(len(x) for _, x in p.constants)} bytes in {', '.join(f'{n} {len(x)}' for n, x in p.constants)}")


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
    write_pieces(language, graph(language, {w: True for w in words if len(w) > 1})[0], [("", language)])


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
    words, ends, _ = graph("chinese_words", weight)
    weights = [x for x, _ in collections.Counter(ends).most_common()]
    kind = {x: i for i, x in enumerate(weights)}
    p = Pieces("chinese", "Weighted")
    p.add("words", words)
    p.add("weight_of", small_numbers("chinese_weight_of", [kind[x] for x in ends]))
    p.add("weights", struct.pack(f"<{len(weights)}d", *weights))
    p.add("other", 0.0 - total)
    write_pieces("chinese", p, [("", "chinese")])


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
    from hopeless import without_hopeless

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
    words = without_hopeless(words, unknown, table)
    words, unknown, table, right_class = only_used(words, unknown, table, right_class)
    # What follows from the last character isn't kept: Korean has classes that only say whether it's closed.
    closed_of, open_of = closed_classes(of["right-id.def"], right_class)
    is_closed = lambda c: 0xAC00 <= ord(c) <= 0xD7A3 and (ord(c) - 0xAC00) % 28 > 0

    def either(right, c):
        """The class after a word that ends with an open character and with a closed one."""
        if is_closed(c):
            return (open_of[right], right) if right in open_of else (right, right)
        return (right, closed_of[right]) if right in closed_of else (right, right)

    # What a word can be, from the last to the first.
    lists = {w: tuple((left, *either(right, w[-1]), cost) for (left, right), cost in list(x.items())[::-1]) for w, x in words.items()}
    unknown = {c: tuple((left, right, right, cost) for left, right, cost in x) for c, x in unknown.items()}
    p = Pieces(language, "Costed")
    known, ends, letters = graph(f"{language}_words", lists)
    p.add("words", known)
    p.add("costs", f"{language.upper()}_COSTS")
    # A kind is the classes and a cost that is added to the entry's own, so that that is small.
    different = list(dict.fromkeys([x for x, _ in collections.Counter(ends).most_common()] + list(unknown.values())))
    uses = collections.Counter((left, open, closed, cost >> 13) for x in different for left, open, closed, cost in x)
    kinds = [x for x, _ in uses.most_common()]
    kind_of = {x: i for i, x in enumerate(kinds)}
    entries, place = [], {}
    for x in different:
        place[x] = len(entries)
        entries += [kind_of[left, open, closed, cost >> 13] << 14 | (i + 1 == len(x)) << 13 | cost & 0x1FFF for i, (left, open, closed, cost) in enumerate(x)]
    p.add("entry_of", small_numbers(f"{language}_entry_of", [place[x] for x in ends]))
    p.add("entries", packed(entries, 27))
    p.add("kinds", wide_numbers([x for left, open, closed, step in kinds for x in (left, open, closed, step + 1)], 2))
    p.add("closed", packed([0] + [is_closed(c) for c in letters], 1))
    sums = Parts()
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
    p.add("list_pages", bytes(distinct.index(x) for x in pages))
    p.add("list_of", bytes(x for page in distinct for x in page))
    assert max(map(len, category_lists)) <= 3
    p.add("lists", bytes(x for l in category_lists for x in [len(l)] + [category[n] for n in l] + [0] * (3 - len(l))))
    # One more byte, since four are read for a number of three.
    p.add("categories", b"".join(bytes([always | group << 1]) + wide_numbers([place[unknown[name]]], 3) for name, always, group in names) + bytes(1))
    print(f"  {len(rows)} rows, {len(entries)} entries in {len(different)} lists, {len(kinds)} kinds")
    print(f"  {len(sums.data)} bytes: {', '.join(sums.places)}")
    what = f"the {language.capitalize()} dictionary"
    write_numbers(f"{language}_shared", f"The rows and columns that the costs of {what} share.", shared, 18)
    write(f"{language}_costs", f"The costs of {what}.", "Costs", value("Costs", sums))
    write_pieces(language, p, [("_WORDS_", f"{language}_words"), ("", language)])


def only_used(words, unknown, table, right_class):
    """Without the classes that no word has any more, and then once more without rows and columns that are the same."""
    import numpy as np

    used = [{0}, {0}]
    for x in list(words.values()) + [[k[:2] for k in x] for x in unknown.values()]:
        for k in x:
            used[0].add(k[0])
            used[1].add(k[1])
    of = []
    for side in used:
        kept = sorted(side)
        _, first, same = np.unique(table[kept], axis=0, return_index=True, return_inverse=True)
        place = np.argsort(np.argsort(first))
        of.append({c: int(place[i]) for c, i in zip(kept, same.ravel())})
        table = table[np.array(kept)[np.sort(first)]].T.copy()
    after, before = of
    # Of two that have the same classes now, the cheaper one counts, and the later one of two as cheap.
    fewer = {}
    for w, x in words.items():
        fewer[w] = {}
        for (left, right), cost in x.items():
            key = after[left], before[right]
            if key not in fewer[w] or cost <= fewer[w][key]:
                fewer[w].pop(key, None)
                fewer[w][key] = cost
    unknown = {c: [(after[left], before[right], cost) for left, right, cost in x] for c, x in unknown.items()}
    print(f"  {table.shape[0]} and {table.shape[1]} classes are used")
    return fewer, unknown, table, [before.get(c, 0) for c in right_class]


def closed_classes(features, class_of):
    """Classes that only differ by whether a word's last character is closed, which is T or F for true or false in the
    third feature: from the open one to the closed one, and back."""
    of = collections.defaultdict(dict)
    for line in features.splitlines():
        i, x = line.split(" ", 1)
        x = x.split(",")
        if x[2] in ("T", "F"):
            of[tuple(x[:2] + x[3:])].setdefault(x[2], class_of[int(i)])
    pairs = [(x["F"], x["T"]) for x in of.values() if len(x) == 2 and x["F"] != x["T"]]
    return {a: b for a, b in pairs[::-1]}, {b: a for a, b in pairs[::-1]}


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
