"""How close the built-in model finds the beginnings of saved hits to their question: 200 and 800 bytes of every document.

english.py SET. Reads the first 50 by words (prefixes/again or prefixes/three), the nearest 100 and the lists that readers.py read.
Also the closest passage of 800 bytes within the first 10,000.
Sets without saved nearest documents get them from exact products of the model's own vectors, at most 512 pieces a text.
Grades are applied elsewhere, from the saved ids.
"""
import json, os, subprocess, sys, time
from pathlib import Path
import numpy as np
import readers

ASK = "Represent this sentence for searching relevant passages: "


def close(questions, documents, pairs):
    """Products added up in order, as the server does."""
    out = np.empty(len(pairs), "f4")
    for at in range(0, len(pairs), 50000):
        some = pairs[at:at + 50000]
        out[at:at + 50000] = np.cumsum(questions[some[:, 0]] * documents[some[:, 1]], axis=1)[:, -1]
    return out


def main(name):
    started = time.time()
    if name in ("bright", "wands", "multihop"):
        import three
        docs, asked = three.inputs(name)
        keys, queries, skip = list(asked), [q for q, _ in asked.values()], [s for _, s in asked.values()]
        saved = np.load(f"bench/prefixes/three/{name}.npz")
        where = {k: i for i, k in enumerate(saved["key"].tolist())}
        assert sorted(where) == sorted(keys)
        lists = {"words": saved["words"][[where[k] for k in keys]][:, :50]}
    else:
        queries, docs, _, skip = readers.inputs(name)
        keys, skip = list(range(len(queries))), [[] if s is None else [s] for s in skip]
        lists = dict(np.load(f"bench/prefixes/again/{name}.npz"))
        old = np.load(f"bench/prefixes/{name}.npz")
        lists.update({k: old[k] for k in ("six", "mixed") if k in old})
    if os.environ.get("LIMIT"):  # a dry run on the first questions and documents
        n = int(os.environ["LIMIT"])
        queries, skip, keys = queries[:n], skip[:n], keys[:n]
        lists = {k: np.where(v[:n] < 50 * n, v[:n], -1) for k, v in lists.items()}
        docs = docs[:50 * n]
    assert all(len(v) == len(queries) for v in lists.values())
    if not Path("english.model").exists():
        readers.fetch("english")
        subprocess.run(["./pieces", "round", "english", "english.model", "512"], check=True)
    q = readers.encode([ASK + x for x in queries])
    if "near" not in lists:
        v = readers.encode([d.encode()[:10000].decode(errors="ignore") for d in docs])
        print("read whole", len(docs), round(time.time() - started), "s", flush=True)
        empty, near = [i for i, d in enumerate(docs) if not d], np.full((len(queries), 100), -1, "i4")
        for i in range(len(queries)):
            s = v @ q[i]
            s[empty + skip[i]] = -np.inf
            top = np.argsort(-s, kind="stable")[:100]
            top = top[np.isfinite(s[top])]
            near[i, :len(top)] = top
        lists["near"] = near
        del v
    pairs = np.array([(i, d) for i in range(len(queries)) for d in sorted({int(d) for v in lists.values() for d in v[i] if d >= 0})])
    assert all(d not in skip[i] for i, d in pairs)
    which, at = np.unique(pairs[:, 1], return_inverse=True)
    print(name, "questions", len(queries), "pairs", len(pairs), "documents", len(which), flush=True)
    raw = {}
    for size in (200, 800):
        v = readers.encode([docs[d].encode()[:size].decode(errors="ignore") for d in which])
        raw[f"at{size}"] = close(q, v, np.stack([pairs[:, 0], at.reshape(-1)], 1))
        assert np.isfinite(raw[f"at{size}"]).all()
        print("read", size, round(time.time() - started), "s", flush=True)
    parts, owner = [], []
    for k, d in enumerate(which):
        text = docs[d].encode()[:10000]
        cut = [text[i:i + 800].decode(errors="ignore") for i in range(0, max(1, len(text)), 800)]
        parts += cut
        owner += [k] * len(cut)
    v, first = readers.encode(parts), np.searchsorted(owner, np.arange(len(which) + 1))
    at = at.reshape(-1)
    count = np.diff(first)[at]
    every = np.stack([np.repeat(pairs[:, 0], count), np.concatenate([np.arange(first[k], first[k + 1]) for k in at])], 1)
    raw["best800"] = np.maximum.reduceat(close(q, v, every), np.cumsum(count) - count)
    raw["passages"] = count.astype("i2")
    print("read passages", len(parts), round(time.time() - started), "s", flush=True)
    Path("points").mkdir(exist_ok=True)
    np.savez_compressed(f"points/english-{name}.npz", key=np.array(keys), question=pairs[:, 0].astype("i4"), document=pairs[:, 1].astype("i4"),
                        bytes=np.array([len(docs[d].encode()) for d in which], "i4")[at], **raw, **{"list " + k: v for k, v in lists.items()})


if __name__ == "__main__":
    main(sys.argv[1])
