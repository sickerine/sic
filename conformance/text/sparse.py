"""Tables with an entry for every character of which most are 0, small and still read in place. See `entry_of` in text/chars.blood."""


def sparse(values):
    """Which row of blocks each 1,024 characters have, the rows of 16 blocks, for each block of 64 a bit for every character whose
    entry isn't 0 and where the first of these is, and the entries. Blocks and entries that are alike are written once."""
    blocks, rows = {}, {}
    at = [blocks.setdefault(tuple(values[i:i + 64]), len(blocks)) for i in range(0, len(values), 64)]
    places = [rows.setdefault(tuple(at[i:i + 16]), len(rows)) for i in range(0, len(at), 16)]
    has = [sum(1 << i for i, x in enumerate(b) if x) for b in blocks]
    lists = [tuple(x for x in b if x) for b in blocks]
    entries, found, begins = [], {(): 0}, {}
    for x in sorted(set(lists), key=lambda x: (-len(x), x)):
        if x in found:
            continue
        n = len(x)
        at_ = next((p for p in begins.get(x[0], ()) if tuple(entries[p:p + n]) == x), None)
        if at_ is None:
            k = next(k for k in range(min(n, len(entries)), -1, -1) if tuple(entries[len(entries) - k:]) == x[:k])
            at_ = len(entries) - k
            for y in x[k:]:
                begins.setdefault(y, []).append(len(entries))
                entries.append(y)
        found[x] = at_
    assert max(found.values()) < 1 << 16 and len(rows) < 1 << 16
    return places, [b for r in rows for b in r], has, [found[x] for x in lists], entries
