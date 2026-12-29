#!/usr/bin/env python3
"""Stable paper ordering. Supply uncompressed NDJSON paths in arrival order, or - for stdin."""
import argparse
from array import array
from contextlib import ExitStack
from itertools import islice
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import numpy as np

TRAIN, WINDOW, DEPTH, SEED = 1_000_000, 65_536, 12, 1
WORDS = re.compile(r"[^\W_]+")


def papers(paths):
    for name in paths:
        if name == "-":
            yield from sys.stdin.buffer
        else:
            with open(name, "rb") as source:
                yield from source


def words(line, title_only):
    paper = json.loads(line)
    text = [paper.get("title") or ""]
    if not title_only:
        text.append(paper.get("abstract") or "")
        for person in paper.get("authorships") or []:
            text.append((person.get("author") or {}).get("display_name") or "")
        if not paper.get("authorships"):
            authors = paper.get("authors") or []
            for author in [authors] if isinstance(authors, str) else authors:
                text.append(author if isinstance(author, str) else author.get("display_name") or "")
    return dict.fromkeys(WORDS.findall(" ".join(text).casefold()))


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


def assign(lines, title_only):
    # Keep integer word IDs for the first million. Count each word once per
    # paper, then drop words above 2% before both training and routing.
    vocab, offsets, ids = {}, [0], array("I")
    for line in islice(lines, TRAIN):
        ids.extend(vocab.setdefault(w, len(vocab)) for w in words(line, title_only))
        offsets.append(len(ids))
    n = len(offsets) - 1
    if not n:
        raise ValueError("empty input")
    print("training papers", n, file=sys.stderr, flush=True)
    rows = np.asarray(offsets, dtype=np.int64)
    src = np.frombuffer(ids, np.uint32)
    df = np.bincount(src, minlength=len(vocab))
    step = max(1, n // 100_000)
    sample = np.repeat(np.arange(n) % step == 0, np.diff(rows))
    seen = np.bincount(src[sample], minlength=len(vocab))
    keep = np.flatnonzero((seen >= min(8, max(1, n // 1000))) & (df * 50 <= n))
    lookup = np.full(len(vocab), -1, np.int32)
    lookup[keep] = np.arange(len(keep))
    index = {w: int(lookup[i]) for w, i in vocab.items() if lookup[i] >= 0}
    del vocab, sample, seen, df, offsets
    compact = lookup[src]
    del src, ids, lookup
    valid = compact >= 0
    rows = np.r_[np.int64(0), np.cumsum(valid, dtype=np.int64)][rows]
    terms = compact[valid]
    del compact, valid
    weights, threshold = fit(rows, terms, len(index))
    print("vocabulary", len(index), file=sys.stderr, flush=True)

    def route(ranges, tokens):
        node = np.ones(len(ranges) - 1, np.int32)
        r = np.repeat(np.arange(len(node)), np.diff(ranges))
        for _ in range(DEPTH):
            total = np.bincount(r, weights[node[r], tokens], minlength=len(node))
            node = 2 * node + (total <= threshold[node])
        return (node - len(weights)).astype("<u2")

    for i in range(0, n, 16384):
        z = rows[i:i + 16385]
        yield route(z, terms[z[0]:z[-1]])
    del rows, terms
    while True:
        batch, ends = array("I"), [0]
        for line in islice(lines, 16384):
            batch.extend(index[w] for w in words(line, title_only) if w in index)
            ends.append(len(batch))
        if len(ends) == 1:
            break
        yield route(ends, np.frombuffer(batch, np.uint32))


def ordered(lines, labels, subjects, temp):
    def take():
        line = next(lines, None)
        if line is None:
            raise ValueError("fewer papers than labels")
        return line if line.endswith(b"\n") else line + b"\n"

    out = sys.stdout.buffer
    if subjects:
        shift = DEPTH - (subjects.bit_length() - 1)
        for i in range(0, len(labels), WINDOW):
            keys = labels[i:i + WINDOW] >> shift
            batch = [take() for _ in keys]
            out.writelines(batch[j] for j in np.argsort(keys, kind="stable"))
    else:
        # Partition on the high seven bits. Each partition is read in
        # arrival order and scattered into 32 streams for the low bits.
        paths = [temp / str(i) for i in range(128)]
        with ExitStack() as stack:
            files = [stack.enter_context(p.open("wb", buffering=262144)) for p in paths]
            for group in labels >> 5:
                files[group].write(take())
        order = np.argsort(labels >> 5, kind="stable")
        counts = np.bincount(labels >> 5, minlength=len(paths))
        start = 0
        for path, count in zip(paths, counts):
            if count:
                keys = labels[order[start:start + count]] & 31
                start += count
                if keys.min() == keys.max():
                    with path.open("rb") as stream:
                        for chunk in iter(lambda: stream.read(1048576), b""):
                            out.write(chunk)
                else:
                    with ExitStack() as stack, path.open("rb") as stream:
                        parts = [stack.enter_context((temp / f"part{i}").open("w+b")) for i in range(32)]
                        for key in keys:
                            parts[key].write(next(stream))
                        for part in parts:
                            part.seek(0)
                            for chunk in iter(lambda: part.read(1048576), b""):
                                out.write(chunk)
            path.unlink()
    if next(lines, None) is not None:
        raise ValueError("more papers than labels")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="+", help="NDJSON files in arrival order, or -")
    p.add_argument("--title-only", action="store_true")
    p.add_argument("--window", type=int, choices=(16, 64, 256, 4096), help="subjects per 65,536 papers")
    p.add_argument("--tmp", help="directory for temporary files")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--labels", type=Path, help="also save one little-endian uint16 per paper in arrival order")
    group.add_argument("--labels-only", type=Path, help="write labels without sorting")
    group.add_argument("--use-labels", type=Path, help="reuse labels for exactly the same input")
    a = p.parse_args()
    if "-" in a.files and a.files != ["-"]:
        p.error("use - alone")
    with TemporaryDirectory(dir=a.tmp) as tmp:
        temp = Path(tmp)
        if a.use_labels:
            if a.use_labels.stat().st_size % 2:
                p.error("partial label")
            labels = np.fromfile(a.use_labels, "<u2")
            if not len(labels) or labels.max() >= 4096:
                p.error("invalid labels")
        else:
            lines = papers(a.files)
            if a.files == ["-"] and not a.labels_only:
                def spool(source):
                    with (temp / "input").open("wb") as f:
                        for line in source:
                            f.write(line)
                            yield line
                lines = spool(lines)
                a.files = [temp / "input"]
            labels = np.concatenate(list(assign(lines, a.title_only)))
            if a.labels_only or a.labels:
                labels.tofile(a.labels_only or a.labels)
        print("papers", len(labels), "occupied leaves", len(np.unique(labels)), file=sys.stderr, flush=True)
        if not a.labels_only:
            ordered(papers(a.files), labels, a.window, temp)


if __name__ == "__main__":
    main()
