#!/usr/bin/env python3
"""Puts OpenAlex's papers in the order of their subjects, for all_papers.py --sorted. Nothing is unpacked or packed twice.

    sort.py PROGRAM MANIFEST FILES OUT [--every N] [--cores N] [--order LIST]

PROGRAM is main.blood, built with `blood build --release sic.subjects.main`. MANIFEST is the snapshot's list and FILES a folder with its files, as
openalex.py --keep leaves them; with --every each Nth from the second on. OUT gets the papers as openalex.py would make them.

First 4,096 subjects are learned from 200,000 papers of some 100 files, the way order.py does. Then PROGRAM reads all files once, --cores (16) at a time,
and packs their papers by subject, 4 GB of files to a batch. 3 million papers, evenly drawn from all, or a quarter if that's less, come before the first subject: sic learns how to pack
papers for good from the first one or two million it gets, and papers of a few subjects would teach it too little. In the end OUT/plan.json says which parts of the batches make up the files to load,
of 125,000 papers each and then, by subject, of 30,000. all_papers.py puts them together without unpacking them, so OUT takes about as much room as FILES.

The files are numbered in this order and loaded in it, or in that of the numbers in LIST, a JSON list of all of them. The same command with another LIST only changes that. If it's stopped, the same command goes on with the batches that are missing.

It needs Linux, NumPy and some 20 GB of memory with 16 cores.
"""
import argparse, json, os, struct, subprocess, sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
from openalex import chosen, kept_as
from order import DEPTH, fit

SAMPLE, BATCH = 200_000, 4_000_000_000
# They are drawn from all over so many files or up to twice as many: the first papers of a file aren't like the others.
LEARNED = 100
# So many papers come first, whatever their subject.
MIXED = 3_000_000
# So many are in a file to load, of these and of those that follow by subject. The more papers an upload has, the more sic joins at once after it, and from
# 1.5 million on it learns from what it joins. By subject that would be a few subjects, and what comes next would be packed like them. After 30,000 papers it
# joins about a million. After as few it would learn from too few in the beginning, and once more from all in the end.
FIRST, SORTED = 125_000, 30_000
# So many papers are kept as they are for all_searches.py.
SAMPLED = 20_000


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


def plan(out, files, batches, rare, order):
    """Cuts the batches into files to load. One in `rare` papers comes first."""
    parts = []
    for batch in range(batches):
        rows = np.fromfile(out / f"{batch:04}.index", "<u4").reshape(-1, 3).astype(np.int64)
        ends = rows[:, 2].cumsum()
        if ends[-1] != (out / f"{batch:04}.zst").stat().st_size:
            raise SystemExit(f"batch {batch} isn't whole")
        # Those that come first take turns between the batches, so that the very first files have papers of all.
        turn = np.where(rows[:, 0] == 0, np.arange(len(rows)), 0)
        parts.append(np.column_stack((rows[:, 0], np.full(len(rows), batch), rows[:, 1], ends - rows[:, 2], rows[:, 2], turn)))
    parts = np.concatenate(parts)
    parts = parts[np.lexsort((parts[:, 3], parts[:, 1], parts[:, 5], parts[:, 0]))]
    found, wanted = int(parts[:, 2].sum()), sum(f["meta"]["record_count"] for f in files)
    if found != wanted:
        raise SystemExit(f"{found:,} papers instead of {wanted:,}")
    first = parts[:, 0] == 0
    mixed = int(parts[first, 2].sum())
    # Batches that were there already are taken as they are.
    if mixed != -(-found // rare):
        raise SystemExit(f"{out} was sorted with {mixed:,} papers before the first subject, not {-(-found // rare):,}: sort into a new folder")
    # What a file to load would have had among the snapshot's bytes: all_papers.py reckons with those.
    share = sum(f["meta"]["content_length"] for f in files) / int(parts[:, 4].sum())
    before = parts[:, 2].cumsum() - parts[:, 2]
    # Those that come first have numbers of their own, below 0.
    file = np.where(first, -1 - before // FIRST, (before - mixed) // SORTED)
    cut = []
    for some in np.split(parts, np.flatnonzero(np.diff(file)) + 1):
        pieces = []
        for _, batch, _, at, size, _ in some.tolist():
            if pieces and pieces[-1][0] == batch and pieces[-1][1] + pieces[-1][2] == at:
                pieces[-1][2] += size
            else:
                pieces.append([batch, at, size])
        cut.append({"meta": {"record_count": int(some[:, 2].sum()), "content_length": round(int(some[:, 4].sum()) * share)}, "pieces": pieces})
    order = json.loads(order.read_text()) if order else list(range(len(cut)))
    if sorted(order) != list(range(len(cut))):
        raise SystemExit(f"the order has to have each number from 0 to {len(cut) - 1} once")
    (out / "plan.new").write_text(json.dumps({"files": cut, "order": order}))
    os.replace(out / "plan.new", out / "plan.json")
    subjects = len(np.unique(parts[parts[:, 0] > 0, 0]))
    print(f"{found:,} papers of {subjects:,} subjects in {len(cut):,} files to load, {int(parts[:, 4].sum()) / 1e9:.1f} GB; {mixed:,} of them come first", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("program"), p.add_argument("manifest", type=Path), p.add_argument("files"), p.add_argument("out", type=Path)
    p.add_argument("--every", type=int), p.add_argument("--cores", type=int, default=16), p.add_argument("--order", type=Path)
    a = p.parse_args()
    files, out = chosen(json.loads(a.manifest.read_text()), a.every), a.out
    missing = [f for f in files if not os.path.exists(kept_as(a.files, f))]
    if missing:
        raise SystemExit(f"{len(missing)} of {len(files)} files aren't there yet")
    out.mkdir(parents=True, exist_ok=True)
    batch, filled, lines = 0, 0, []
    total = sum(f["meta"]["record_count"] for f in files)
    for file in files:
        size = file["meta"]["content_length"]
        if filled and filled + size > BATCH:
            batch, filled = batch + 1, 0
        filled += size
        lines.append(f"{batch} {file['meta']['record_count']} {os.path.abspath(kept_as(a.files, file))}\n")
    (out / "files").write_text("".join(lines))
    run = lambda *given: subprocess.run([os.path.abspath(a.program), *map(str, given)], check=True, env={**os.environ, "BLOOD_THREADS": str(a.cores)})
    if not (out / "tree").exists():
        step = max(1, len(files) // LEARNED)
        (out / "sample").write_text("".join(lines[step // 2::step]))
        run("words", out / "sample", out / "sample", max(1, sum(f["meta"]["record_count"] for f in files[step // 2::step]) // SAMPLE))
        learn(out)
    rare = max(4, total // MIXED)
    run("sort", out / "tree", out, out / "files", max(1, total // SAMPLED), rare)
    plan(out, files, batch + 1, rare, a.order)


if __name__ == "__main__":
    main()
