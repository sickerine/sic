"""Estimate logical writes by replaying join choices on row counts.

    python3 bench/join_replay.py [packed-lengths.txt]

Assume consecutive new rows, one task per batch, uninterrupted intake unless
stated, 16 workers and 4 GiB for indexing. The ordinary and full budgets follow
index/merge.blood and tasks/work_loop.blood at f52c166bd. All groups pass the
other format, model and disk checks. Constant bytes per row approximate packed
uploads, first segments, joined segments and spilled streams. Ignore changes in
compression, training, metadata and filesystem effects. This estimates bytes,
not time. Halfway means half the planned writes, not half the elapsed time.

"Always" prefers the first full group at rest. "Guarded" only changes an
ordinary choice for clean indexes over 100,000 rows when the full group starts
at the same place and covers at least 4.5 times as many rows. The price model
uses a separate memory budget and tracks rows replaced in each round.

For paired uploads each file has 100,000 rows. Use five synthetic orders or
supply one positive packed byte length per line in load order. Repeat the
sequence to 465 million rows. File lengths determine grouping, not how much
space the server uses when it repacks the uploads.
"""
import argparse
from dataclasses import dataclass, replace
from pathlib import Path
from random import Random

MIB = 1 << 20
MEMORY = 4096 * MIB
CURSOR = 512 * 16
CHARGE = 458
ROWS = 465_000_000


@dataclass(frozen=True)
class Papers:
    rows: int
    run: int
    words: float
    stored: float
    spill: float
    raw: int

    def written(self, joined, spilled):
        return self.rows * self.raw / 6.6 + (self.rows + joined) * self.stored + spilled * self.spill


SAMPLES = (Papers(10_300_310, 14_500, 208, 537.87, 188, 9075),
           Papers(50_027_017, 12_500, 228.1, 697.27, 215, 10375),
           Papers(ROWS, 12_500, 228.1, 670, 210.2, 10400))


def limit(memory):
    return min(MEMORY, max(memory - min(memory // 2, 128 * MIB), min(memory, 16 * MIB)))


def between(rows):
    return limit(min(MEMORY, max(16 * MIB, rows * 20_000)))


def enough(largest, total):
    return 9 * largest <= 2 * total


def ordinary(parts, room, charge, idle):
    for start, first in enumerate(parts):
        rows = largest = 0
        stop = start
        for i in range(start, len(parts)):
            count = parts[i]
            if (rows + count) * charge + (i + 1 - start) * CURSOR > room:
                if 5 * largest <= 4 * rows:
                    stop = i
                break
            rows += count
            largest = max(largest, count)
            fits = (5 * largest <= 4 * rows or count > first) if idle else enough(largest, rows)
            if fits:
                stop = i + 1
        if stop > start + 1:
            return start, stop


def full(parts, room, cost):
    for start in range(len(parts) - 4):
        rows = largest = 0
        stop = start
        for i in range(start, len(parts)):
            rows += parts[i]
            if rows * cost + (i + 1 - start) * (CURSOR + 24) > room // 8 * 7:
                break
            largest = max(largest, parts[i])
            if enough(largest, rows):
                stop = i + 1
        if stop > start:
            return start, stop


def at_rest(parts, policy, room, charge, cost, clean):
    small = ordinary(parts, room, charge, True)
    if not small:
        return full(parts, room, cost)
    if policy == "today" or (policy == "guarded" and not clean):
        return small
    large = full(parts, room, cost)
    if not large or policy == "always":
        return large or small
    start, end = small
    if large[0] == start and large[1] > end and enough(sum(parts[start:end]), sum(parts[start:large[1]])):
        return large
    return small


def upload(parts, rows, papers, charge, fixed=0):
    parts.extend(min(papers.run, rows - i) for i in range(0, rows, papers.run))
    room = between(rows)
    threshold = (room - 2 * CURSOR) * 4
    joined = spilled = 0
    while len(parts) + fixed > 24 and fixed + sum(n * charge * 5 <= threshold for n in parts) > 24:
        group = ordinary(parts, room, charge, False)
        if not group:
            break
        start, end = group
        count = sum(parts[start:end])
        parts[start:end] = [count]
        joined += count
        if count * papers.words * 10 > room:
            spilled += count
    return joined, spilled


def intake(papers, batch, charge):
    """Skip repeating tails for equal uploads. Mixed sizes can unlock an earlier group."""
    parts, prefix, seen = [], [], {}
    done = joined = spilled = fixed = 0
    if not isinstance(batch, int):
        for size in batch:
            added, side = upload(parts, size, papers, charge)
            joined += added
            spilled += side
            done += size
        if done != papers.rows:
            raise ValueError("uploads do not cover the load")
        return parts, joined, spilled

    room = between(batch)
    while done < papers.rows:
        state = fixed, tuple(parts)
        if state in seen:
            previous, boundary, written, temporary = seen[state]
            cycles = (papers.rows - done) // (done - previous)
            if cycles:
                prefix.extend(prefix[boundary:] * cycles)
                joined += (joined - written) * cycles
                spilled += (spilled - temporary) * cycles
                done += (done - previous) * cycles
                continue
        else:
            seen[state] = done, len(prefix), joined, spilled
        size = min(papers.rows - done, batch)
        if size < batch:
            # The last upload can change which earlier pieces count as eligible.
            parts = prefix + parts
            prefix = []
            fixed = 0
        added, side = upload(parts, size, papers, charge, fixed)
        joined += added
        spilled += side
        done += size
        # These pieces cannot fit with their neighbour until the budget grows.
        # They can still count toward the 24 eligible pieces.
        while parts:
            eligible = parts[0] * charge * 5 <= (room - 2 * CURSOR) * 4
            if eligible and (len(parts) == 1 or (parts[0] + parts[1]) * charge + 2 * CURSOR <= room):
                break
            fixed = min(25, fixed + eligible)
            prefix.append(parts.pop(0))
    return prefix + parts, joined, spilled


def settle(papers, busy, policy, charge=CHARGE, late=0):
    inputs, joined, spilled = busy
    parts = inputs.copy()
    lost = interrupted = 0
    room = limit(MEMORY)
    while True:
        group = at_rest(parts, policy, room, charge, 39.76, papers.rows > 100_000)
        if not group:
            if late:
                raise ValueError("no long join to interrupt")
            break
        start, end = group
        rows = sum(parts[start:end])
        side = rows if rows * papers.words * 10 > room else 0
        if late and rows >= 40_000_000:
            # The unpublished output and streams are discarded. All originals
            # are still live when the delayed upload gets its turn.
            interrupted = rows
            lost = (rows * papers.stored + side * papers.spill) / 2
            added, temporary = upload(parts, late, papers, charge)
            joined += added
            spilled += temporary
            late = 0
            continue
        parts[start:end] = [rows]
        joined += rows
        spilled += side
    if sum(parts) != papers.rows:
        raise ValueError("wrong final row count")
    return (papers.written(joined, spilled) + lost) / 1e9, interrupted, lost / 1e9


def lengths(seed):
    """A synthetic 930-file sample. Shuffle clusters, keeping the large neighbours together."""
    # The middle two lengths are both 109 MB. Of 930 files, 31 exceed
    # 300 MB. The three largest adjacent sums are 733, 929 and 843 MB.
    sizes = [60 + i * 49 // 464 for i in range(464)] + [109, 109]
    sizes += [110 + int(180 * (i / 430) ** 2) for i in range(431)]
    sizes += [301 + i for i in range(28)] + [351, 382, 294, 635, 208]
    clusters = [sizes[i:i + 10] for i in range(0, len(sizes), 10)]
    Random(seed).shuffle(clusters)
    return [size * 1_000_000 for cluster in clusters for size in cluster]


def paired(sizes):
    """Take an adjacent pair up to 300 MB, otherwise send the first alone.
    Approximate 7.5 GB source group boundaries by scaling packed lengths.
    """
    files = [sizes[i % len(sizes)] for i in range(ROWS // 100_000)]
    target = sum(files) * 7_500_000_000 / 675_298_528_246
    uploads = []
    pending = total = 0
    for size in files:
        if pending and pending + size <= 300_000_000:
            uploads.append(200_000)
            pending = 0
        else:
            if pending:
                uploads.append(100_000)
            pending = size
        total += size
        if total >= target:
            if pending:
                uploads.append(100_000)
            pending = total = 0
    if pending:
        uploads.append(100_000)
    return uploads


def prices(policy, pause, documents):
    """120 rounds on a finished index, as in tasks/engine_tests.blood but longer.
    Use 1 GiB, replacement rows and 350 bytes per row for ordinary joins.
    Represent live IDs by intervals in each residue class modulo three.
    """
    random = Random(2865)
    pieces = [(documents, [(i, 0, (documents + 2 - i) // 3) for i in range(3)])]
    actions = []
    for turn in range(1, 121):
        start = random.randrange(documents // 2)
        count = 3000 + random.randrange(3000)
        first, residue = divmod(start, 3)
        last = first + count
        retained = []
        for physical, ranges in pieces:
            keep = []
            for mod, low, high in ranges:
                if mod != residue or high <= first or low >= last:
                    keep.append((mod, low, high))
                else:
                    if low < first:
                        keep.append((mod, low, first))
                    if high > last:
                        keep.append((mod, last, high))
            if keep:
                retained.append((physical, keep))
        pieces = retained + [(count, [(residue, first, last)])]
        for idle in ([False, True] if pause and turn % pause == 0 else [False]):
            room = limit(1 << 30) if idle else between(count)
            while True:
                parts = [physical for physical, _ in pieces]
                if idle:
                    clean = documents > 100_000 and sum(parts) == documents
                    group = at_rest(parts, policy, room, 350, 68, clean)
                elif sum(n * 350 * 5 <= (room - 2 * CURSOR) * 4 for n in parts) > 24:
                    group = ordinary(parts, room, 350, False)
                else:
                    break
                if not group:
                    break
                left, right = group
                live = [interval for _, ranges in pieces[left:right] for interval in ranges]
                output = sum(high - low for _, low, high in live)
                actions.append((turn, idle, left, right, output))
                pieces[left:right] = [(output, live)]
    return actions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lengths", nargs="?", type=Path)
    args = parser.parse_args()
    print("Logical GB including uploads and temporary streams")
    print("     rows  per upload     today    always   guarded   saved %")
    for papers in SAMPLES:
        for batch in (1000, 10_000, 100_000, 200_000):
            busy = intake(papers, batch, CHARGE)
            old, raw, new = [settle(papers, busy, policy)[0] for policy in ("today", "always", "guarded")]
            print(f"{papers.rows:9}  {batch:10} {old:9.3f} {raw:9.3f} {new:9.3f} {100 * (1 - new / old):9.2f}")

    papers = SAMPLES[-1]
    for charge in (400, 477.7, 530, 600):
        savings = []
        for batch in (1000, 10_000, 100_000, 200_000):
            busy = intake(papers, batch, charge)
            savings.append(settle(papers, busy, "today", charge)[0] - settle(papers, busy, "guarded", charge)[0])
        print(f"465M, {charge} B/row, guarded GB saved in upload order:", *(round(x, 2) for x in savings))

    if args.lengths:
        orders = [[int(line) for line in args.lengths.read_text().splitlines() if line.strip()]]
        if not orders[0] or min(orders[0]) <= 0:
            parser.error("expected one positive byte count per line")
    else:
        orders = [lengths(seed) for seed in range(5)]
    print("465M, 300 MB pairs,", "supplied lengths" if args.lengths else "synthetic lengths")
    totals = []
    for order in orders:
        batches = paired(order)
        busy = intake(papers, batches, CHARGE)
        old, new = [settle(papers, busy, policy)[0] for policy in ("today", "guarded")]
        totals.append((old, new, old - new))
        print(f"{batches.count(200_000)} pairs, {batches.count(100_000)} singles, {old:.3f} -> {new:.3f} GB")
    for name, values in zip(("today", "guarded", "saved"), zip(*totals)):
        print(f"{name} GB: {min(values):.3f} to {max(values):.3f}")

    print("465M, last upload delayed until halfway through the first idle join of at least 40M rows")
    schedules = [("100k", 100_000), ("200k", 200_000)]
    schedules.extend((f"paired {i}", paired(order)) for i, order in enumerate(orders, 1))
    for name, batches in schedules:
        busy = intake(papers, batches, CHARGE)
        earlier, batch = (batches, batches) if isinstance(batches, int) else (batches[:-1], batches[-1])
        before = intake(replace(papers, rows=ROWS - batch), earlier, CHARGE)
        for policy in ("today", "guarded"):
            clean = settle(papers, busy, policy)[0]
            total, rows, lost = settle(papers, before, policy, late=batch)
            print(f"{name} {policy}: {rows} rows, discarded {lost:.3f} GB, net extra {total - clean:.3f} GB")

    print("Price changes, joined rows over 120 rounds")
    for documents in (48_000, 2_000_000):
        for pause in (0, 120, 10, 1):
            old, raw, new = [prices(policy, pause, documents) for policy in ("today", "always", "guarded")]
            counts = [sum(action[-1] for action in actions) for actions in (old, raw, new)]
            print(f"{documents} rows, pause interval {pause or 'none'}: today, always, guarded", *counts,
                  "same guarded choices" if old == new else "different guarded choices")


if __name__ == "__main__":
    main()
