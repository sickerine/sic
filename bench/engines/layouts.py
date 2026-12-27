#!/usr/bin/env python3
"""How many bytes the words of a data set take in different layouts, worked out without writing an index.

    layouts.py read FOLDER FLAT...     the words of files of flat.py as arrays in FOLDER
    layouts.py sizes FOLDER N...       sizes with the first N documents
    layouts.py positions FOLDER N      where positions take their space, and what searching without them would read
    layouts.py pairs FOLDER N          what lists for pairs of common words that stand next to each other would take
    layouts.py together FOLDER FLAT SET N   how many documents have all words of a question

`now` is index/invert.blood at 9ea6ac3: a gap and all positions per document, in variable-length bytes. Needs numpy and
orjson, and about 40 bytes of memory per word.
"""
import json, os, sys
import numpy as np

FIELDS = 3
var = lambda x: 1 + (x >= 1 << 7).astype(np.int64) + (x >= 1 << 14) + (x >= 1 << 21) + (x >= 1 << 28)
bits = lambda x: np.ceil(np.log2(np.asarray(x, np.float64) + 1)).astype(np.int64)


def read(folder, files):
    import orjson
    os.makedirs(folder, exist_ok=True)
    ids, docs, out = {}, 0, {n: open(f"{folder}/{n}.raw", "wb") for n in ("term", "doc", "field", "pos")}
    for file in files:
        for line in open(file, "rb"):
            for f, text in enumerate(orjson.loads(line)["text"]):
                words = text.encode().split()[:65535]
                n = len(words)
                if n:
                    out["term"].write(np.fromiter((ids.setdefault(w, len(ids)) for w in words), np.int32, n))
                    out["doc"].write(np.full(n, docs, np.int32)), out["field"].write(np.full(n, f, np.int8)), out["pos"].write(np.arange(n, dtype=np.uint16))
            docs += 1
    [f.close() for f in out.values()]
    names = sorted(ids)
    rank = np.empty(len(ids), np.int32)
    rank[np.fromiter((ids[n] for n in names), np.int64, len(names))] = np.arange(len(names))
    del ids
    open(folder + "/names", "wb").write(b"\n".join(names))
    order = np.argsort(rank[np.fromfile(folder + "/term.raw", np.int32)], kind="stable")
    np.save(folder + "/term.npy", rank[np.fromfile(folder + "/term.raw", np.int32)][order])
    for n, kind in ("doc", np.int32), ("field", np.int8), ("pos", np.uint16):
        np.save(f"{folder}/{n}.npy", np.fromfile(f"{folder}/{n}.raw", kind)[order])
    [os.remove(f"{folder}/{n}.raw") for n in out]
    print(docs, "documents,", len(order), "words,", len(names), "distinct")


def runs(new):
    """Where each run starts and how long it is."""
    at = np.flatnonzero(new)
    return at, np.diff(np.append(at, len(new)))


def changes(*arrays):
    new = np.zeros(len(arrays[0]), bool)
    new[0] = True
    for x in arrays:
        new[1:] |= x[1:] != x[:-1]
    return new


def packed(values, starts, counts, size, cost=1.0, patched=False):
    """Bytes for blocks of `size` within each list at one width, the last block however short, one value alone in bytes.
    `patched` leaves values too large for the width to a list of exceptions, two bytes each and more for large ones."""
    at = np.arange(len(values)) - np.repeat(starts, counts)
    first = np.flatnonzero(at % size == 0)
    many = np.diff(np.append(first, len(values)))
    top = np.maximum.reduceat(values, first)
    need = bits(top)
    best = (need * many + 7) // 8 + cost
    if patched:
        width = bits(values)
        for b in range(int(need.max())):
            over = np.add.reduceat(np.where(width > b, 1 + np.ceil((width - b) / 8), 0), first)
            best = np.minimum(best, (b * many + 7) // 8 + cost + over)
    return np.where(many == 1, var(top), best).sum()


def rice(values, starts, counts, size, cost=1.0):
    """The same blocks in Rice codes: the lowest k bits as they are, the rest as that many ones and a zero."""
    at = np.arange(len(values)) - np.repeat(starts, counts)
    first = np.flatnonzero(at % size == 0)
    best = np.minimum.reduce([np.add.reduceat((values >> k) + 1 + k, first) for k in range(26)])
    return ((best + 7) // 8 + cost * (np.diff(np.append(first, len(values))) > 1)).sum()


def elias_fano(ends, starts, counts, size, limit):
    """Blocks of document numbers in Elias-Fano codes, between the last number of the block before and that of this one."""
    at = np.arange(len(ends)) - np.repeat(starts, counts)
    first = np.flatnonzero(at % size == 0)
    many = np.diff(np.append(first, len(ends)))
    low = np.where(at[first] == 0, 0, ends[first - 1] + 1)
    room = np.maximum(ends[first + many - 1] + 1 - low, many)
    width = np.floor(np.log2(room / many)).astype(np.int64)
    return ((many * width + many + (room >> width) + 7) // 8 + 1).sum()


def pieces(folder, limit):
    """The occurrences in the first `limit` documents, sorted by word, a few million at a time, whole words together."""
    term, doc, field, pos = (np.load(f"{folder}/{n}.npy", mmap_mode="r") for n in ("term", "doc", "field", "pos"))
    at = 0
    while at < len(term):
        end = min(at + 6_000_000, len(term))
        if end < len(term):
            end = max(np.searchsorted(term, term[end]), np.searchsorted(term, term[at], "right"))
        keep = doc[at:end] < limit
        if keep.any():
            yield tuple(np.asarray(x[at:end])[keep] for x in (term, doc, field, pos))
        at = end


def postings(t, d):
    post, tf = runs(changes(t, d))
    starts, df = runs(changes(t[post]))
    inside = np.arange(len(post)) - np.repeat(starts, df)
    pd = d[post].astype(np.int64)
    gap = np.where(inside == 0, pd, pd - np.append(0, pd[:-1]))
    return post, tf, starts, df, inside, pd, gap


def steps(t, d, f, x):
    """The step from the occurrence before in the same field of the same document, or the position itself."""
    same = ~changes(t, d, f)
    x = x.astype(np.int64)
    return np.where(same, x - np.append(0, x[:-1]), x), same


def field_lengths(folder, limit):
    lengths = np.zeros((limit, FIELDS), np.int64)
    for _, d, f, x in pieces(folder, limit):
        np.maximum.at(lengths, (d, f), x.astype(np.int64) + 1)
    return lengths


def sizes(folder, limits):
    names = open(folder + "/names", "rb").read().split(b"\n")
    for limit in limits:
        begin = np.cumsum(np.pad(field_lengths(folder, limit), ((0, 0), (1, 0))), 1)
        total, spelled, listed_all = {}, [], []
        add = lambda k, v: total.__setitem__(k, total.get(k, 0) + float(v))
        for t, d, f, x in pieces(folder, limit):
            post, tf, starts, df, inside, pd, gap = postings(t, d)
            add("words", len(t)), add("distinct", len(df)), add("once", (df == 1).sum()), add("postings", len(post)), add("short", df[df <= 128].sum())
            place = var((x.astype(np.int64) << 3) | f)
            size = np.add.reduceat(place, post)
            code = var(np.where(inside % 128 == 0, pd, gap) << 1)
            add("now", (code + size + np.where(size > 1, var(size), 0)).sum() + 8 * np.ceil(df[df > 128] / 128).sum() + var(df).sum())
            add("skips", 8 * np.ceil(df[df > 128] / 128).sum())
            gaps = gap - (inside != 0)
            for patched in (False, True):
                add(f"documents{'+' * patched}", packed(gaps, starts, df, 128, 1, patched))
                step, _ = steps(t, d, f, x)
                add(f"counts{'+' * patched}", packed(tf - 1, starts, df, 128, 0.5, patched))
                add(f"positions{'+' * patched}", packed((step << 2) | f, post[starts], np.add.reduceat(tf, starts), 128, 1, patched))
            few = np.repeat(df <= 128, df)
            add("documents rice", rice(gaps, starts, df, 128))
            add("documents ef", elias_fano(pd, starts, df, 128, limit))
            if few.any():
                at = np.append(0, np.cumsum(df[df <= 128])[:-1])
                add("few documents", packed(gaps[few], at, df[df <= 128], 128)), add("few documents rice", rice(gaps[few], at, df[df <= 128], 128))
            add("counts unary", ((np.add.reduceat(tf, np.flatnonzero(inside % 128 == 0)) + 7) // 8).sum())
            add("positions rice", rice((step << 2) | f, post[starts], np.add.reduceat(tf, starts), 128))
            whole, _ = steps(t, d, np.zeros(len(t), np.int8), x.astype(np.int64) + begin[d, f])
            add("positions in the document", packed(whole, post[starts], np.add.reduceat(tf, starts), 128))
            add("positions in the document+", packed(whole, post[starts], np.add.reduceat(tf, starts), 128, 1, True))
            add("positions in the document rice", rice(whole, post[starts], np.add.reduceat(tf, starts), 128))
            spelled.append(t[post[starts]]), listed_all.append(np.stack([df, np.add.reduceat(code + size, starts)]))
        ids, (df, listed) = np.concatenate(spelled), np.concatenate(listed_all, 1)
        mine = [names[i] for i in ids]
        length = np.array([len(n) for n in mine])
        common = np.array([0] + [len(os.path.commonprefix((u, v))) for u, v in zip(mine, mine[1:])])
        head = np.arange(len(mine)) % 32 == 0
        c = np.where(head, 0, common)
        add("spellings now", 8 * len(mine) + length.sum())
        add("spellings by 32", (length - c).sum() + len(mine) + (np.minimum(c, 15) == 15).sum() + var(df).sum() + var(listed).sum() + head.sum() * 12)
        print(json.dumps({"documents": limit, **{k: round(v / limit, 2) for k, v in total.items() if k not in ("distinct", "once", "short")},
                          "distinct": int(total["distinct"]), "seen once": round(total["once"] / total["distinct"], 3),
                          "postings in lists up to 128": round(total["short"] / total["postings"], 3)}), flush=True)


def positions(folder, limit):
    lengths = field_lengths(folder, limit)
    print("words in each field", (lengths.sum(0) / limit).round(1), "a document, where there are any", [round(l[l > 0].mean(), 1) if l.any() else 0 for l in lengths.T])
    factorial = np.append(0, np.cumsum(np.log2(np.arange(1, 65537))))
    choose = lambda n, k: factorial[n] - factorial[k] - factorial[n - k]
    edges = [0, 1 / 1000, 1 / 100, 1 / 20, 1 / 5, 1.01]
    names, table = ["steps packed by 128", "steps patched by 128", "width from the field's length", "least possible, knowing lengths and counts"], {}
    for t, d, f, x in pieces(folder, limit):
        post, tf, starts, df, *_ = postings(t, d)
        step, same = steps(t, d, f, x)
        words, at = np.add.reduceat(tf, starts), post[starts]
        share = np.repeat(np.repeat(df, df), tf) / limit
        long = lengths[d, f]
        left = np.where(same, long - np.append(0, x[:-1].astype(np.int64)) - 1, long)
        fixed = bits(np.maximum(left - 1, 0))
        head, many = runs(~same)
        least = choose(long[head], many)
        for i in range(FIELDS):
            for lo, hi in zip(edges, edges[1:]):
                pick = (f == i) & (share > lo) & (share <= hi)
                if not pick.any():
                    continue
                s, n = runs(changes(t[pick]))
                v = step[pick]
                row = table.setdefault((i, hi), np.zeros(5))
                row += [pick.sum(), packed(v, s, n, 128), packed(v, s, n, 128, 1, True), fixed[pick].sum() / 8, least[pick[head]].sum() / 8]
    print("field, words in up to this share of documents: occurrences a document, then bytes a document:", ", ".join(names))
    for key in sorted(table):
        print(key, (table[key] / limit).round(2))
    for i in range(FIELDS):
        print("field", i, (sum(v for k, v in table.items() if k[0] == i) / limit).round(2) if any(k[0] == i for k in table) else "")
    total = sum(table.values())
    print("all", (total / limit).round(2), "bits each", (total[1:] * 8 / total[0]).round(2))


def pairs(folder, limit):
    """Pairs of the most common words, one after the other in a field: documents they are in, against those with both."""
    t, d, f, x = (np.load(f"{folder}/{n}.npy", mmap_mode="r") for n in ("term", "doc", "field", "pos"))
    keep = np.flatnonzero(d < limit)
    t, d, f, x = t[keep], d[keep], f[keep], x[keep].astype(np.int64)
    many = np.bincount(t[changes(t, d)])
    order = np.lexsort((x, f, d))
    t, d, f, x = t[order], d[order], f[order], x[order]
    next_to = (d[1:] == d[:-1]) & (f[1:] == f[:-1]) & (x[1:] == x[:-1] + 1)
    for top in (32, 128, 512, 2048):
        common = np.zeros(len(many), bool)
        common[np.argsort(-many)[:top]] = True
        at = np.flatnonzero(next_to & common[t[:-1]] & common[t[1:]])
        pair = t[at].astype(np.int64) * len(many) + t[at + 1]
        order = np.lexsort((d[at], pair))
        pair, doc = pair[order], d[at][order]
        new = changes(pair, doc)
        pair, doc = pair[new], doc[new]
        starts, df = runs(changes(pair))
        gaps = np.append(doc[0], np.where(changes(pair)[1:], doc[1:], doc[1:] - doc[:-1] - 1)).astype(np.int64)
        print(f"{top} words in at least {np.sort(many)[-top]} documents: {len(starts)} pairs, {len(doc) / limit:.1f} postings and "
              f"{packed(gaps, starts, df, 128) / limit:.1f} bytes a document; with pairs in 128 documents or more only: "
              f"{(df >= 128).sum()} pairs, {packed(gaps[np.repeat(df >= 128, df)], np.append(0, np.cumsum(df[df >= 128])[:-1]), df[df >= 128], 128) / limit:.1f} bytes")


def together(folder, flat, name, limit):
    """For questions of several words: how many documents have them all, and how many texts a search without positions reads."""
    from questions import questions
    names = {n: i for i, n in enumerate(open(folder + "/names", "rb").read().split(b"\n"))}
    term, doc, field = (np.load(f"{folder}/{n}.npy", mmap_mode="r") for n in ("term", "doc", "field"))

    def has(w, long):
        i = names.get(w.encode(), -1)
        lo, hi = np.searchsorted(term, i), np.searchsorted(term, i, "right")
        d = np.asarray(doc[lo:hi])
        return np.unique(d[(np.asarray(field[lo:hi]) == 1) & (d < limit)] if long else d[d < limit])
    for kind in "phrase", "all":
        for long in False, True:
            found = []
            for q in questions(name, flat, 200)[kind]:
                both = None
                for w in set(q["words"]):
                    both = has(w, long) if both is None else np.intersect1d(both, has(w, long), True)
                found.append(len(both))
            found = np.sort(found)
            print(kind, "all words in the second field" if long else "all words anywhere", {f"p{p}": int(found[len(found) * p // 100]) for p in (25, 50, 75, 90, 99)}, "of", limit)


if __name__ == "__main__":
    step, folder, *rest = sys.argv[1:]
    if step == "read":
        read(folder, rest)
    elif step == "sizes":
        sizes(folder, list(map(int, rest)))
    elif step == "positions":
        positions(folder, int(rest[0]))
    elif step == "pairs":
        pairs(folder, int(rest[0]))
    else:
        together(folder, rest[0], rest[1], int(rest[2]))
