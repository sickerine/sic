"""Compare the supplied-vector HTTP paths on prefixes of the same Leaf IR corpus."""
import argparse
import hashlib
import os
from pathlib import Path
import sys
import time
from contextlib import ExitStack
from tempfile import TemporaryDirectory

import numpy as np
import orjson

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'bench'))
from bench import disk, start, stop

INDEX = '/indexes/papers'
K = 20
SIZES = (10_000, 100_000, 1_000_000)


def unit(x):
    length = np.linalg.norm(x, axis=1)
    assert np.all(np.isfinite(length) & (length > 0))
    return x / length[:, None]


class Corpus:
    def __init__(self, folder, width, queries):
        def read(name):
            return np.load(folder / (name + '.npy'), mmap_mode='r')
        self.source = read('crowd.leaf-ir.d')
        self.basis = read('leaf-ir.basis') if width == 384 else None
        q = read('scifact.leaf-ir.q')
        self.queries = self.encode(q[np.arange(queries) * len(q) // queries])
        assert self.source.shape == (1_000_000, 768)
        assert self.queries.shape == (queries, width)

    def encode(self, x):
        # Same float32 input for HTTP and the independent float64 oracle.
        y = np.asarray(x, dtype=np.float32)
        if self.basis is not None:
            y = unit(unit(y) @ self.basis)
        return np.ascontiguousarray(y)

    def batch(self, start, stop):
        return self.encode(self.source[start:stop])


def best(scores, ids):
    if scores.shape[1] < K:
        return scores, ids
    # Break a tie at place 20 by document id, even across batch boundaries.
    winners = []
    for i, row in enumerate(scores):
        threshold = np.partition(row, -K)[-K]
        above = np.flatnonzero(row > threshold)
        tied = np.flatnonzero(row == threshold)
        chosen = np.r_[above, tied[np.argsort(ids[i, tied])[:K - len(above)]]]
        winners.append(chosen[np.lexsort((ids[i, chosen], -row[chosen]))])
    return tuple(np.take_along_axis(a, np.array(winners), axis=1) for a in (scores, ids))


def oracle(corpus, args):
    q = unit(corpus.queries.astype(np.float64))
    state = {}
    start = 0
    for size in SIZES:
        if size > args.rows:
            break
        while start < size:
            stop = min(size, start + args.batch)
            values = unit(corpus.batch(start, stop).astype(np.float64))
            scores = q @ values.T
            ids = np.arange(start, stop)
            for name, step in [('all', 1), ('tenth', 10)]:
                offset = (-start) % step
                group = scores[:, offset::step]
                labels = np.broadcast_to(ids[offset::step], group.shape)
                if name in state:
                    group = np.hstack((state[name][0], group))
                    labels = np.hstack((state[name][1], labels))
                state[name] = best(group, labels)
            start = stop
        np.savez(args.work / f'exact-{args.width}-{size}.npz',
                 queries=corpus.queries, **{n: items[1] for n, items in state.items()})
        print('oracle', args.width, size, flush=True)


def memory(proc):
    # Blood can launch the server as a child. Read the whole tree and use
    # proportional accounting to avoid counting shared mappings twice.
    result = dict(processes=0, Rss=0, Pss=0)
    pending = [proc.pid]
    while pending:
        pid = pending.pop()
        root = Path(f'/proc/{pid}')
        try:
            for thread in (root / 'task').glob('*/children'):
                try:
                    pending.extend(map(int, thread.read_text().split()))
                except FileNotFoundError:
                    pass
            info = (root / 'smaps_rollup').read_text()
        except (FileNotFoundError, ProcessLookupError):
            continue
        result['processes'] += 1
        for line in info.splitlines():
            key, _, value = line.partition(':')
            if key in ('Rss', 'Pss'):
                result[key] += int(value.split()[0]) * 1024
    assert result['processes'] and result['Pss']
    return result


def stream(corpus, begin, end, args, digest):
    for i in range(begin, end, args.batch):
        block = corpus.batch(i, min(i + args.batch, end))
        chunk = b''.join(orjson.dumps(dict(id=j, bucket=j % 10, _vectors=dict(m=row)),
                                      option=orjson.OPT_SERIALIZE_NUMPY | orjson.OPT_APPEND_NEWLINE)
                         for j, row in enumerate(block, i))
        digest.update(chunk)
        yield chunk


def inspect(client, corpus, size, args):
    stats = client.ask('GET', INDEX + '/stats')
    assert stats['numberOfDocuments'] == size, stats
    if 'numberOfEmbeddings' in stats:
        assert stats['numberOfEmbeddings'] == size, stats
    for i in (0, size // 2, size - 1):
        doc = client.ask('GET', INDEX + f'/documents/{i}?retrieveVectors=true')
        got = np.array(doc['_vectors']['m']['embeddings'], dtype=np.float32)
        # Use the same block shape as the projection at upload.
        previous = max(n for n in (0, *SIZES) if n <= i)
        end = min(n for n in SIZES if n > i)
        a = previous + (i - previous) // args.chunk * args.chunk
        b = min(a + args.chunk, end)
        a += (i - a) // args.batch * args.batch
        expect = corpus.batch(a, min(b, a + args.batch))[i - a]
        assert np.array_equal(got[0].view(np.uint32), expect.view(np.uint32)), i


def upload(args, corpus, binary, folder, begin, end, digest, state):
    proc, client, _ = start(str(binary), folder)
    try:
        if begin == 0:
            assert client.ask('GET', '/version')['pkgVersion'] == '1.60.2'
            config = dict(source='userProvided', dimensions=args.width)
            settings = dict(embedders=dict(m=config), filterableAttributes=['bucket'])
            client.wait(client.ask('POST', '/indexes', orjson.dumps(dict(uid='papers', primaryKey='id')))['taskUid'])
            client.wait(client.ask('PATCH', INDEX + '/settings', orjson.dumps(settings))['taskUid'])
            state['empty'] = disk(folder)
        for first in range(begin, end, args.chunk):
            last = min(first + args.chunk, end)
            body = stream(corpus, first, last, args, digest)
            t = time.monotonic()
            task = client.ask('POST', INDEX + '/documents', body, 'application/x-ndjson')
            state['receive'] += time.monotonic() - t
            client.wait(task['taskUid'])
            state['load'] += time.monotonic() - t
            state['loaded'] = memory(proc)
            print('loaded', binary.name, last, round(state['load'], 3), state['loaded'], flush=True)
        inspect(client, corpus, end, args)
    finally:
        cpu, rss = stop(proc)
    state['cpu'] += cpu
    state['peak'] = max(state['peak'], rss)
    state['bytes'] = disk(folder) - state['empty']
    state['sha256'] = digest.hexdigest()


def measurements(args, corpus, clients, exact):
    assert np.array_equal(exact['queries'], corpus.queries)
    cases = []
    for q in corpus.queries:
        base = dict(vector=q, hybrid=dict(embedder='m', semanticRatio=1), limit=K)
        cases.append([orjson.dumps(body, option=orjson.OPT_SERIALIZE_NUMPY) for body in
                      (base, dict(base, filter='bucket = 0'))])
    times = np.empty((len(clients), 2, args.rounds, len(cases)))
    overlap = np.empty_like(times)
    for turn in range(-1, args.rounds):
        for i, pair in enumerate(cases):
            if turn < 0 and i == 5:
                break
            for j in (0, 1):
                group = j ^ ((turn + i) & 1)
                correct = exact['tenth' if group else 'all'][i]
                order = range(len(clients))
                for side in (reversed(order) if (turn + i) % 2 else order):
                    t = time.perf_counter_ns()
                    raw = clients[side].send('POST', INDEX + '/search', pair[group])
                    elapsed = (time.perf_counter_ns() - t) / 1e6
                    reply = orjson.loads(raw)
                    hits = [h['id'] for h in reply['hits']]
                    assert len(set(hits)) == len(hits) <= K, reply
                    assert not group or all(d % 10 == 0 for d in hits)
                    if turn >= 0:
                        times[side, group, turn, i] = elapsed
                        overlap[side, group, turn, i] = len(set(hits).intersection(correct)) / K
        print('pass', turn, time.strftime('%H:%M:%S'), flush=True)
    for side in range(len(clients)):
        result = {}
        for i, name in enumerate(['all', 'tenth']):
            p50, p95 = np.percentile(times[side, i], [50, 95])
            result[name] = dict(p50=p50, p95=p95, overlap=overlap[side, i].mean(),
                                passes=np.median(times[side, i], axis=1).tolist())
        yield result


def preload(folders):
    # The largest pair can outgrow the available file cache on a shared host.
    buf = bytearray(1024 * 1024)
    for folder in folders:
        for file in (Path(folder) / 'data').rglob('*'):
            if file.is_file() and file.stat().st_size > 256000:
                with file.open('rb', buffering=0) as f:
                    while f.readinto(buf):
                        pass


def bench(corpus, args):
    os.environ['MEILI_MAX_INDEXING_THREADS'] = str(args.threads)
    os.environ['MEILI_MAX_INDEXING_MEMORY'] = '2GiB'
    os.environ['BLOOD_THREADS'] = str(args.threads)
    os.environ['RAYON_NUM_THREADS'] = str(args.threads)
    binaries = [b.resolve() for b in args.binary]
    with ExitStack() as stack:
        folders = [stack.enter_context(TemporaryDirectory(dir=args.work)) for b in binaries]
        digests = [hashlib.sha256() for b in binaries]
        states = [dict(binary=b.name, width=args.width, load=0., receive=0., peak=0, cpu=0.) for b in binaries]
        begin = 0
        for level, size in enumerate(SIZES):
            if size > args.rows:
                break
            with np.load(args.work / f'exact-{args.width}-{size}.npz') as data:
                exact = {key: data[key] for key in data}
            order = range(len(binaries))
            for i in (reversed(order) if level % 2 else order):
                step = args.chunk if args.reopen else size - begin
                for start_at in range(begin, size, step):
                    stop_at = min(size, start_at + step)
                    upload(args, corpus, binaries[i], folders[i], start_at, stop_at, digests[i], states[i])
            assert len({d.hexdigest() for d in digests}) == 1
            begin = size
            if args.preload and size == SIZES[-1]:
                preload(folders)
            with ExitStack() as opened:
                clients, procs = [], []
                for binary, folder in zip(binaries, folders):
                    proc, client, _ = start(str(binary), folder)
                    opened.callback(stop, proc)
                    clients.append(client)
                    procs.append(proc)
                for i, fields in enumerate(measurements(args, corpus, clients, exact)):
                    record = dict(**states[i], rows=size, search=memory(procs[i]), **fields)
                    print(orjson.dumps(record, option=orjson.OPT_SERIALIZE_NUMPY).decode(), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('work', type=Path)
    p.add_argument('width', type=int, choices=(384, 768))
    p.add_argument('--binary', type=Path, nargs='+', help='Without this, compute exact neighbours')
    p.add_argument('--rows', type=int, choices=SIZES, default=SIZES[-1])
    p.add_argument('--threads', type=int, default=8)
    p.add_argument('--batch', type=int, default=8192)
    p.add_argument('--chunk', type=int, default=100000)
    p.add_argument('--reopen', action='store_true', help='Restart each server between upload batches')
    p.add_argument('--preload', action='store_true', help='Read both databases before the million-row searches')
    p.add_argument('--rounds', type=int, default=5)
    p.add_argument('--queries', type=int, default=60)
    a = p.parse_args()
    if not 0 < a.queries <= 300 or min(a.batch, a.rounds, a.chunk, a.threads) <= 0:
        p.error('Expected positive arguments and at most 300 questions')
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=True)
    data = Corpus(a.source, a.width, a.queries)
    if a.binary:
        bench(data, a)
    else:
        oracle(data, a)
