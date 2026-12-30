"""Where the parts of a segment are, as index/segment.blood, lists.blood, dictionary.blood and spellings/table.blood describe."""
import os, struct

FORMATS = {b"SIC.S9.6", b"SIC.N9.6"}


def parts(path):
    """Where each part of a segment starts, in order."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        def u64s(at, n):
            f.seek(at)
            return struct.unpack(f"<{n}Q", f.read(8 * n))
        f.seek(size - 8)
        magic = f.read(8)
        if magic not in FORMATS:
            raise SystemExit(f"{path}: another format than this script knows")
        documents, columns, words, vectors, _ = u64s(size - 40, 5)
        table = u64s(columns - 8, 1)[0]
        inside = [words + x for x in u64s(vectors - 32, 4)]
        inside.append(inside[3] + u64s(vectors - 64, 1)[0])
        header = u64s(inside[0], 1)[0]
        rows = header & ((1 << 63) - 1)
        prefix = u64s(inside[0] + 8, 1)[0] if rows else 0
        if header >> 63:
            prefix >>= 30
        spans = 0
        start, zero, ends, rest = u64s(inside[0] + 8, 4) if inside[1] - inside[0] >= 48 else (0, 1, 0, 0)
        columns_of_counts = zero == 0
        if columns_of_counts:
            prefix, spans = ends, ends - start
        elif prefix:
            f.seek(words + 2)
            if struct.unpack("<H", f.read(2))[0] == 3:
                spans = rows + (rows + 7) // 8
        ranking = inside[0] - rows - 17
        if spans > prefix or words + prefix > ranking:
            raise SystemExit(f"{path}: invalid start of word counts")
        sums = u64s(size - 56, 1)[0]
    names = ["count table", "lists", "positions", "spellings", "top of the spellings"]
    return [(0, "keys"), (documents, "records"), (documents + table, "record table"), (columns, "columns"),
            (words, "prefixes"), (words + prefix - spans, "field spans"),
            *([(words + ends, "field ends"), (words + rest, "word counts")] if columns_of_counts else [(words + prefix, "word counts")]),
            (ranking, "ranking"), *zip(inside, names), (vectors, "vectors"), (sums, "sums, footer")]
