"""Splits a table of costs into a sum of rows shared by many rows and columns shared by many columns, so
that few cells are left over. Part of dictionaries.py.

MeCab's costs are sums of numbers that depend on what kind of word comes after what kind, on the word
itself after a kind, and on a kind after the word itself, all with fractions, and only the sum is rounded
towards zero. So the shared rows and columns have fractions too: they are in PARTS of a cost."""

import numba, numpy

# Room for negative values.
ZERO = 40000

PARTS = 16


@numba.njit(parallel=True)
def nearest(table, centers, order, starts):
    """For each row the center that it differs from in the fewest cells, when what's most common in each
    group of columns is taken off first, and in how many. `order` has the columns group by group."""
    of = numpy.zeros(len(table), numpy.int64)
    cost = numpy.zeros(len(table), numpy.int64)
    for i in numba.prange(len(table)):
        seen = numpy.zeros(2 * ZERO, numpy.int32)
        best = table.shape[1] + 1
        for k in range(len(centers)):
            differ = 0
            for g in range(len(starts) - 1):
                most = 0
                for x in range(starts[g], starts[g + 1]):
                    v = table[i, order[x]] - centers[k, order[x]] + ZERO
                    seen[v] += 1
                    most = max(most, seen[v])
                differ += starts[g + 1] - starts[g] - most
                for x in range(starts[g], starts[g + 1]):
                    seen[table[i, order[x]] - centers[k, order[x]] + ZERO] = 0
                if differ >= best:
                    break
            if differ < best:
                best = differ
                of[i] = k
        cost[i] = best
    return of, cost


@numba.njit(parallel=True)
def common(table, of, many):
    """For each group of rows, the most common value in each column."""
    out = numpy.zeros((many, table.shape[1]), numpy.int32)
    order = numpy.argsort(of, kind="mergesort")
    starts = numpy.zeros(many + 1, numpy.int64)
    starts[1:] = numpy.cumsum(numpy.bincount(of, minlength=many))
    for j in numba.prange(table.shape[1]):
        seen = numpy.zeros(2 * ZERO, numpy.int32)
        for k in range(many):
            most = 0
            for x in range(starts[k], starts[k + 1]):
                v = table[order[x], j] + ZERO
                seen[v] += 1
                if seen[v] > most:
                    most = seen[v]
                    out[k, j] = v - ZERO
            for x in range(starts[k], starts[k + 1]):
                seen[table[order[x], j] + ZERO] = 0
    return out


def groups(of, many):
    starts = numpy.zeros(many + 1, numpy.int64)
    starts[1:] = numpy.cumsum(numpy.bincount(of, minlength=many))
    return numpy.argsort(of, kind="stable"), starts


def far_apart(table, many, random):
    """Rows that differ much from each other."""
    one = groups(numpy.zeros(table.shape[1], numpy.int64), 1)
    chosen = [0]
    cost = nearest(table, table[[0]], *one)[1]
    while len(chosen) < many:
        some = random.choice(len(table), min(8, int((cost > 0).sum())), p=cost / cost.sum(), replace=False)
        costs = [numpy.minimum(cost, nearest(table, table[[i]], *one)[1]) for i in some]
        best = int(numpy.argmin([c.sum() for c in costs]))
        chosen.append(int(some[best]))
        cost = costs[best]
    return table[chosen]


def whole(table, many, random):
    """Shared rows and columns without fractions, to begin with."""
    rows = far_apart(table, many, random)
    row_of = nearest(table, rows, *groups(numpy.zeros(table.shape[1], numpy.int64), 1))[0]
    columns = far_apart((table - rows[row_of]).T.copy(), many, random)
    for _ in range(3):
        column_of = nearest(table.T.copy(), columns, *groups(row_of, many))[0]
        rows = common(table - columns[column_of].T, row_of, many)
        columns = common((table - rows[row_of]).T.copy(), column_of, many)
        row_of = nearest(table, rows, *groups(column_of, many))[0]
        columns = common((table - rows[row_of]).T.copy(), column_of, many)
        rows = common(table - columns[column_of].T, row_of, many)
    return rows, columns.T, row_of, column_of


def rounded(sums):
    return numpy.sign(sums) * (abs(sums) // PARTS)


@numba.njit
def ends(cost):
    """The least and the greatest sum that is rounded to a cost."""
    if cost > 0:
        return cost * PARTS, cost * PARTS + PARTS - 1
    if cost < 0:
        return cost * PARTS - PARTS + 1, cost * PARTS
    return 1 - PARTS, PARTS - 1


@numba.njit
def overlap(low, high, n):
    """The middle of where most of `n` ranges overlap, and how many do."""
    low[:n].sort()
    high[:n].sort()
    most, at, ended = 0, 0, 0
    for begun in range(n):
        while high[ended] < low[begun]:
            ended += 1
        if begun - ended + 1 > most:
            most = begun - ended + 1
            at = (low[begun] + high[ended]) // 2
    return at, most


@numba.njit(parallel=True)
def averages(table, other, of, starts, old, near):
    """For each group of rows, the average in each column of what's missing beside `other`, among the cells
    where that is less than `near` from the old one."""
    out = old.copy()
    for k in numba.prange(len(old)):
        total = numpy.zeros(table.shape[1], numpy.float32)
        many = numpy.zeros(table.shape[1], numpy.float32)
        for x in range(starts[k], starts[k + 1]):
            for j in range(table.shape[1]):
                off = table[of[x], j] - other[of[x], j] - old[k, j]
                if abs(off) < near:
                    total[j] += off
                    many[j] += 1
        for j in range(table.shape[1]):
            if many[j]:
                out[k, j] += total[j] / many[j]
    return out


@numba.njit(parallel=True)
def middles(table, other, of, starts):
    """For each group of rows, the number in each column that makes most cells right beside `other`."""
    out = numpy.zeros((len(starts) - 1, table.shape[1]), numpy.int32)
    for j in numba.prange(table.shape[1]):
        low = numpy.empty(len(table), numpy.int32)
        high = numpy.empty(len(table), numpy.int32)
        for k in range(len(starts) - 1):
            n = 0
            for x in range(starts[k], starts[k + 1]):
                a, b = ends(table[of[x], j])
                low[n] = a - other[of[x], j]
                high[n] = b - other[of[x], j]
                n += 1
            found = overlap(low, high, n)
            out[k, j] = found[0]
    return out


@numba.njit(parallel=True)
def choose(table, rows, order, starts):
    """For each row of the table the shared row that makes most cells right, when the best number is taken for
    each group of columns; how many it does, and how many the second best."""
    of = numpy.zeros(len(table), numpy.int64)
    first = numpy.zeros(len(table), numpy.int64)
    second = numpy.zeros(len(table), numpy.int64)
    for i in numba.prange(len(table)):
        n_all = table.shape[1]
        low = numpy.empty(n_all, numpy.int32)
        high = numpy.empty(n_all, numpy.int32)
        from_ = numpy.empty(n_all, numpy.int32)
        to = numpy.empty(n_all, numpy.int32)
        for x in range(n_all):
            a, b = ends(table[i, order[x]])
            from_[x] = a
            to[x] = b
        best, next_best = -1, -1
        for k in range(len(rows)):
            right, left = 0, n_all
            for g in range(len(starts) - 1):
                n = 0
                for x in range(starts[g], starts[g + 1]):
                    low[n] = from_[x] - rows[k, order[x]]
                    high[n] = to[x] - rows[k, order[x]]
                    n += 1
                found = overlap(low, high, n)
                right += found[1]
                left -= n
                if right + left <= next_best:
                    break
            if right > best:
                next_best = best
                best = right
                of[i] = k
            elif right > next_best:
                next_best = right
        first[i] = best
        second[i] = next_best
    return of, first, second


def settle(table, across, rows, columns, row_of, column_of, times):
    """Finds better numbers for groups that stay as they are."""
    for _ in range(times):
        columns = middles(across, rows[row_of].T.copy(), *groups(column_of, columns.shape[1])).T.copy()
        rows = middles(table, columns[:, column_of], *groups(row_of, len(rows)))
    return rows, columns


def without_least(table, rows, order, starts, many):
    """Leaves out the shared rows that the fewest cells need, down to `many`."""
    of, first, second = choose(table, rows, order, starts)
    needed = numpy.bincount(of, first - second, minlength=len(rows))
    rows = rows[numpy.sort(numpy.argsort(-needed, kind="stable")[:many])]
    return rows, choose(table, rows, order, starts)[0]


def fit(table, many, times=20):
    """Returns `rows`, `columns`, `row_of` and `column_of`: table[i][j] is mostly
    rounded(rows[row_of[i]][j] + columns[i][column_of[j]]). Takes some minutes."""
    table = table.astype(numpy.int32)
    across = table.T.copy()
    random = numpy.random.default_rng(1)
    rows, columns, row_of, column_of = whole(table, many, random)
    middle = (table + 0.5 * numpy.sign(table)).astype(numpy.float32)
    rows, columns = rows.astype(numpy.float32) + 0.5, columns.astype(numpy.float32)
    for near in [2.6] * 2 + [1.6] * 3 + [1.1] * 5:
        rows = averages(middle, columns[:, column_of], *groups(row_of, many), rows, near)
        columns = averages(middle.T.copy(), rows[row_of].T.copy(), *groups(column_of, many), columns.T.copy(), near).T.copy()
    rows, columns = (numpy.round(x * PARTS).astype(numpy.int32) for x in (rows, columns))
    rows, columns = settle(table, across, rows, columns, row_of, column_of, 3)
    # Some new groups begin with rows and columns that have much left over, then those that are needed least go.
    best = None
    for time in range(times + 1):
        rest = table != rounded(rows[row_of] + columns[:, column_of])
        print(f"  {time}: {rest.mean():.2%} left over", flush=True)
        if best is None or rest.sum() < best[0]:
            best = rest.sum(), rows, columns, row_of, column_of
        if time == times:
            return best[1:]
        some = [random.choice(len(x), max(8, many // 8), False, x / x.sum()) for x in (rest.sum(1) ** 2.0, rest.sum(0) ** 2.0)]
        middle = table * PARTS + numpy.sign(table) * (PARTS // 2)
        rows = numpy.vstack([rows, middle[some[0]] - columns[some[0]][:, column_of]])
        columns = numpy.hstack([columns, middle[:, some[1]] - rows[row_of][:, some[1]]])
        row_of = choose(table, rows, *groups(column_of, columns.shape[1]))[0]
        rows, columns = settle(table, across, rows, columns, row_of, column_of, 1)
        column_of = choose(across, columns.T.copy(), *groups(row_of, len(rows)))[0]
        rows, columns = settle(table, across, rows, columns, row_of, column_of, 1)
        rows, row_of = without_least(table, rows, *groups(column_of, columns.shape[1]), many)
        rows, columns = settle(table, across, rows, columns, row_of, column_of, 1)
        columns, column_of = without_least(across, columns.T.copy(), *groups(row_of, many), many)
        rows, columns = settle(table, across, rows, columns.T.copy(), row_of, column_of, 2)
