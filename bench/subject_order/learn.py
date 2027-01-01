"""Fit a subject tree from the hashes written by subjects words."""
import os
import struct
import sys
from pathlib import Path

import numpy as np

DEPTH, SEED = 12, 1


def fit(rows, terms, width):
    # A document belongs to one side of every split. Try exchanging pairs
    # that reduce the sum of the estimated posting lengths of the two sides.
    weights = np.zeros((1 << DEPTH, width), np.int8)
    threshold = np.zeros(1 << DEPTH, np.int32)
    n = len(rows) - 1
    step = max(1, n // 100_000)
    train = np.arange(0, n, step)
    tune = np.arange(step // 2, n, step)
    np.random.default_rng(SEED).shuffle(train)
    log = np.log2(np.arange(1, 2 * len(train) + 5, dtype=float))
    cost = np.arange(len(log)) * log

    def edges(docs):
        size = rows[docs + 1] - rows[docs]
        ends = size.cumsum()
        start = np.repeat(rows[docs] + size - ends, size)
        return np.repeat(np.arange(len(docs)), size), terms[start + np.arange(len(start))]

    def split(docs, node):
        m = len(docs)
        if node >= len(weights) or m < 8:
            return
        r, t = edges(docs)
        if not len(t):
            return
        ids, t = np.unique(t, return_inverse=True)
        count = np.bincount(t)
        h = m // 2
        left, right = np.arange(h), np.arange(h, m)
        side = np.zeros(m, bool)
        side[left] = True
        # Difference in x*log2(x+1) when one posting crosses the cut.
        for _ in range(20):
            member = side[r]
            a = np.bincount(t[member], minlength=len(ids))
            b = count - a
            delta = cost[a + 1] + cost[b - 1] - cost[a] - cost[b] + np.log2((m - h) / h)
            back = cost[a - 1] + cost[b + 1] - cost[a] - cost[b] + np.log2(h / (m - h))
            gain = np.bincount(r, np.where(member, back[t], delta[t]), minlength=m)
            left = left[np.argsort(-gain[left], kind="stable")]
            right = right[np.argsort(-gain[right], kind="stable")]
            k = np.count_nonzero(gain[left] + gain[right[:h]] > 1e-9)
            side[left[:k]], side[right[:k]] = False, True
            left[:k], right[:k] = right[:k].copy(), left[:k].copy()
            if k * 100 < m:
                break
        a = np.bincount(t[side[r]], minlength=len(ids))
        score = np.rint(10 * (log[2 * a] - log[2 * (count - a)]))
        weights[node, ids] = np.where(count >= 2, score.clip(-127, 127), 0)
        split(docs[left], 2 * node)
        split(docs[right], 2 * node + 1)

    split(train, 1)
    # Tune thresholds on different rows when the sample is large enough.
    r, t = edges(tune)
    node = np.ones(len(tune), np.int32)
    for _ in range(DEPTH):
        score = np.bincount(r, weights[node[r], t], minlength=len(node))
        order = np.lexsort((score, node))
        keys, counts = np.unique(node, return_counts=True)
        use = counts >= 32
        threshold[keys[use]] = score[order[(counts.cumsum() - counts + counts // 2)[use]]]
        node = node * 2 + (score <= threshold[node])
    return weights, threshold


def learn(out):
    """The tree of subjects from the words of some papers. Words in more than 2% of these are left out, and those in fewer than eight that train it."""
    papers, words = np.fromfile(out / "sample.papers", "<u4"), np.fromfile(out / "sample.words", "<u8")
    n, rows = len(papers), np.r_[np.int64(0), np.cumsum(papers, dtype=np.int64)]
    hashes, terms = np.unique(words, return_inverse=True)
    del words
    trained = np.repeat(np.arange(n) % max(1, n // 100_000) == 0, papers)
    kept = (np.bincount(terms[trained], minlength=len(hashes)) >= min(8, max(1, n // 1000))) & (np.bincount(terms) * 50 <= n)
    if not kept.any():
        raise SystemExit("too few papers to learn subjects from")
    valid = kept[terms]
    rows, terms = np.r_[np.int64(0), np.cumsum(valid)][rows], (np.cumsum(kept) - 1)[terms[valid]]
    weights, thresholds = fit(rows, terms, int(kept.sum()))
    with open(out / "tree.new", "wb") as f:
        f.write(struct.pack("<Q", kept.sum()))
        for part, kind in ((hashes[kept], "<u8"), (thresholds, "<i4"), (weights.T, "i1")):
            f.write(np.ascontiguousarray(part, kind).tobytes())
    os.replace(out / "tree.new", out / "tree")
    print(f"learned from {n:,} papers and {kept.sum():,} words", flush=True)


if __name__ == "__main__":
    learn(Path(sys.argv[1]))
