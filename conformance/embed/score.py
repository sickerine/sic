"""Ranking by vectors, joining two rankings, and measuring rankings against judgments.

A ranking is a pair of arrays with a row per question: document numbers, best first, and their scores.
A score of -1e9 marks a document that wasn't found.
"""
import math
import numpy as np


def top(questions, documents, k=1000, skip=None, cook=lambda rows: rows):
    """The best k documents by inner product. `documents` may be mapped: 16,384 rows are read at a time and
    passed through `cook`. `skip` has a document per question to leave out, or None."""
    k = min(k, len(documents))
    ids = scores = None
    for start in range(0, len(documents), 16384):
        s = questions @ cook(np.asarray(documents[start:start + 16384], 'f4')).T
        for row, document in enumerate(skip or []):
            if document is not None and start <= document < start + s.shape[1]:
                s[row, document - start] = -1e9
        i = np.broadcast_to(np.arange(start, start + s.shape[1]), s.shape)
        if ids is not None:
            s, i = np.concatenate([scores, s], 1), np.concatenate([ids, i], 1)
        if s.shape[1] > k:
            best = np.argpartition(-s, k - 1, axis=1)[:, :k]
            s, i = np.take_along_axis(s, best, 1), np.take_along_axis(i, best, 1)
        ids, scores = i, s
    order = np.argsort(-scores, axis=1, kind='stable')
    return np.take_along_axis(ids, order, 1), np.take_along_axis(scores, order, 1)


def fuse(first, second, weight=0.5):
    """Document numbers by `weight` of the first ranking's scores and the rest of the second's, each ranking
    scaled per question so that its best is 1 and its last is 0."""
    out = []
    for first_ids, first_scores, second_ids, second_scores in zip(*first, *second):
        total = {}
        for ids, scores, share in ((first_ids, first_scores, weight), (second_ids, second_scores, 1 - weight)):
            found = scores > -1e8
            ids, scores = ids[found], scores[found]
            if len(ids):
                low, high = scores.min(), scores.max()
                for document, score in zip(ids, (scores - low) / (high - low + 1e-9) * share):
                    total[document] = total.get(document, 0) + score
        out.append([document for document, _ in sorted(total.items(), key=lambda pair: -pair[1])[:1000]])
    return out


def each(ids, judged):
    """nDCG@10 and recall@100 of every question, in hundredths."""
    rows = []
    for found, grades in zip(ids, judged):
        gain = sum(grades.get(int(d), 0) / math.log2(place + 2) for place, d in enumerate(found[:10]))
        ideal = sorted(grades.values(), reverse=True)[:10]
        rows.append((gain / sum(grade / math.log2(place + 2) for place, grade in enumerate(ideal)),
                     len(set(map(int, found[:100])) & grades.keys()) / len(grades)))
    return 100 * np.array(rows)


def first(ids, judged):
    """One divided by the place of the first right answer among ten, 0 without one, of every question, in hundredths."""
    return 100 * np.array([next((1 / (place + 1) for place, d in enumerate(found[:10]) if int(d) in grades), 0.)
                           for found, grades in zip(ids, judged)])


def measure(ids, judged):
    """nDCG@10 and recall@100, averaged over the questions."""
    return tuple(each(ids, judged).mean(axis=0))


def gap(a, b):
    """How much better `a` is than `b` over the same questions, and how large that must be to mean something
    (95%, paired)."""
    difference = np.asarray(a) - np.asarray(b)
    return difference.mean(), 1.96 * difference.std(ddof=1) / math.sqrt(len(difference))
