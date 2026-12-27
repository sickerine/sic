"""Splits a table into a sum of rows shared by many rows and columns shared by many columns, so that
few cells are left over. Part of dictionaries.py."""

import numba, numpy

# Room for negative values.
ZERO = 40000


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
def middles(table, of, many):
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


def fit(table, many):
    """Returns `rows`, `columns`, `row_of` and `column_of`: table[i][j] is mostly
    rows[row_of[i]][j] + columns[column_of[j]][i]."""
    table = table.astype(numpy.int32)
    random = numpy.random.default_rng(1)
    rows = far_apart(table, many, random)
    row_of = nearest(table, rows, *groups(numpy.zeros(table.shape[1], numpy.int64), 1))[0]
    columns = far_apart((table - rows[row_of]).T.copy(), many, random)
    for _ in range(3):
        column_of = nearest(table.T.copy(), columns, *groups(row_of, many))[0]
        rows = middles(table - columns[column_of].T, row_of, many)
        columns = middles((table - rows[row_of]).T.copy(), column_of, many)
        row_of = nearest(table, rows, *groups(column_of, many))[0]
        columns = middles((table - rows[row_of]).T.copy(), column_of, many)
        rows = middles(table - columns[column_of].T, row_of, many)
    return rows, columns, row_of, column_of
