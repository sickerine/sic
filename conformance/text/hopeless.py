"""Finds what a word can be but never is in the cheapest way through a text, whatever stands before and after it.
Part of dictionaries.py.

Something a word can be is left out when another way through its characters costs less for each class that the
word before can have and each class that the word after can have. That way is made of shorter words, or is the same
word as something else. All of them can go at once: a way that uses one of them only leads to a cheaper one. At
least one known word still starts where the word did, so no unknown words come up in its place."""

import numba, numpy

# Long words cost more, as text/lattice.blood has it, but for the last word of a text.
HAN, OTHER = (2, 3000), (7, 1700)
MOST_WAYS = 512


@numba.njit(parallel=True)
def highest(table):
    """For each two rows, by how much the first is higher than the second where it is most."""
    out = numpy.empty((len(table), len(table)), numpy.int32)
    for x in numba.prange(len(table)):
        for y in range(len(table)):
            most = -1 << 30
            for j in range(table.shape[1]):
                most = max(most, table[x, j] - table[y, j])
            out[x, y] = most
    return out


@numba.njit
def place(keys, key):
    """Where a key is in a table of keys, or where it would be."""
    mask = len(keys) - 1
    at = (key * 0x1E3779B97F4A7C15 >> 20) & mask
    while keys[at] != -1 and keys[at] != key:
        at = (at + 1) & mask
    return at


@numba.njit
def tree_of(letters, starts):
    """The words as a tree: where characters lead to from its nodes, and which word ends at a node, or -1."""
    keys, nodes = numpy.full(1 << 22, -1, numpy.int64), numpy.zeros(1 << 22, numpy.int32)
    word_at = numpy.full(len(letters) + 1, -1, numpy.int32)
    many = 1
    for word in range(len(starts) - 1):
        node = 0
        for i in range(starts[word], starts[word + 1]):
            at = place(keys, node << 21 | letters[i])
            if keys[at] == -1:
                keys[at] = node << 21 | letters[i]
                nodes[at] = many
                many += 1
            node = nodes[at]
        word_at[node] = word
    return keys, nodes, word_at


@numba.njit
def penalty(letters):
    size, han = 0, True
    for c in letters:
        size += 1 if c < 0x80 else 2 if c < 0x800 else 3 if c < 0x10000 else 4
        han &= 0x4E00 <= c <= 0x9FAF or 0x3400 <= c <= 0x4DBF
    few, each = HAN if han else OTHER
    return max(0, size // 3 - few) * each


@numba.njit(parallel=True)
def find(letters, starts, tree, firsts, after, before, cost, gone, table, above_after, above_before):
    """Marks what never is in the cheapest way, and returns how many it found."""
    keys, nodes, word_at = tree
    new = numpy.zeros(len(gone), numpy.bool_)
    for word in numba.prange(len(starts) - 1):
        own = letters[starts[word]:starts[word + 1]]
        many = len(own)
        ways = numpy.zeros((many, MOST_WAYS, 2), numpy.int64)
        for x in range(firsts[word], firsts[word + 1]):
            if gone[x]:
                continue
            # The cheapest other way, compared with x at its worst, before other words and as the last.
            amid, last = 1 << 40, 1 << 40
            found = numpy.zeros(many, numpy.int64)
            for start in range(many):
                if start > 0 and found[start] == 0:
                    continue
                node = 0
                for end in range(start + 1, many + 1):
                    at = place(keys, node << 21 | own[end - 1])
                    if keys[at] == -1:
                        break
                    node = nodes[at]
                    if word_at[node] < 0:
                        continue
                    more = penalty(own[start:end])
                    for y in range(firsts[word_at[node]], firsts[word_at[node] + 1]):
                        if y == x or gone[y]:
                            continue
                        if start == 0:
                            least = above_after[after[y], after[x]]
                        else:
                            least = 1 << 40
                            for k in range(found[start]):
                                least = min(least, ways[start, k, 1] + table[after[y], ways[start, k, 0]])
                        least += cost[y]
                        if end == many:
                            amid = min(amid, least + more + above_before[before[y], before[x]])
                            last = min(last, least + table[0, before[y]] - table[0, before[x]])
                        elif found[end] < MOST_WAYS:
                            ways[end, found[end], 0] = before[y]
                            ways[end, found[end], 1] = least + more
                            found[end] += 1
            new[x] = amid < cost[x] + penalty(own) and last < cost[x]
    gone |= new
    return new.sum()


def without_hopeless(words, unknown, table):
    """`words` are by their characters, each with costs by its two classes. The class 0 is the end of a text."""
    order = sorted(words)
    letters = numpy.array([ord(c) for w in order for c in w], numpy.int64)
    starts = numpy.cumsum([0] + [len(w) for w in order])
    firsts = numpy.cumsum([0] + [len(words[w]) for w in order])
    entries = numpy.array([(*k, cost) for w in order for k, cost in words[w].items()], numpy.int64)
    after, before, cost = (entries[:, i].copy() for i in range(3))
    table = table.astype(numpy.int32)
    tree = tree_of(letters, starts)
    others = [(left, right) for x in unknown.values() for left, right, _ in x]
    gone = numpy.zeros(len(entries), numpy.bool_)
    while True:
        # Only classes that something still has can be before and after. The end of a text is looked at by itself.
        rows = numpy.unique(numpy.append(after[~gone], [x for x, _ in others]))
        columns = numpy.unique(numpy.append(before[~gone], [0] + [x for _, x in others]))
        above = highest(table[:, columns].copy()), highest(table[rows].T.copy())
        if not find(letters, starts, tree, firsts, after, before, cost, gone, table, *above):
            break
    out = {}
    for i, w in enumerate(order):
        left = {k: c for (k, c), x in zip(words[w].items(), gone[firsts[i]:firsts[i + 1]]) if not x}
        if left:
            out[w] = left
    print(f"  {gone.sum()} of {len(gone)} entries never are in the cheapest way, {len(words) - len(out)} words with them")
    return out
