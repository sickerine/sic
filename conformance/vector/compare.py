"""Measure sic parts, Meilisearch HTTP and IVF and graph baselines on identical input."""
import argparse
from pathlib import Path
from statistics import median
import subprocess
import tempfile
import time
import numpy as np
import orjson
from reference import server


def blocks(x):
    for start in range(0, len(x), 4096):
        block = x[start:start+4096]
        yield start, np.asarray(block) if block.dtype == np.float32 else block.astype(np.float32) - 128


def unit(x):
    return x / np.linalg.norm(x, axis=1, keepdims=True)


def exact(x, queries):
    # The ground truth has only one batch of scores and ten winners per query.
    best = np.empty((len(queries), 0))
    ids = np.empty((len(queries), 0), dtype=int)
    for start, block in blocks(x):
        scores = unit(queries) @ unit(block).T
        scores = np.hstack([best, scores])
        numbers = np.hstack([ids, np.broadcast_to(np.arange(start, start+len(block)),
                                                  (len(queries), len(block)))])
        keep = np.argpartition(-scores, 9, axis=1)[:, :10]
        best = np.take_along_axis(scores, keep, axis=1)
        ids = np.take_along_axis(numbers, keep, axis=1)
    return ids


def run_sic(mode):
    lines = subprocess.check_output([args.sic, str(d), mode, folder/'data', folder/'queries',
                                     folder/'part'], text=True).splitlines()
    build, size = map(int, lines[0].split())
    times, hits = [], []
    for line in lines[1:]:
        elapsed, *found = map(int, line.split())
        times.append(elapsed/1e6)
        hits.append(found)
    return build/1e9, size, times, hits


def run_meili():
    with server(args.meili, folder) as (call, task, db):
        route = '/indexes/data'
        config = dict(source='userProvided', dimensions=d, binaryQuantized=args.binary)
        result = task(route+'/settings', {'embedders': {'m': config}}, 'PATCH')
        assert result['status'] == 'succeeded', result
        def disk():
            return sum(p.stat().st_blocks*512 for p in (db/'indexes').rglob('data.mdb'))
        empty = disk()
        start = time.perf_counter()
        for base, block in blocks(x):
            docs = [{'id': base+i, '_vectors': {'m': row}} for i, row in enumerate(block if args.corpus else block.astype(np.int16))]
            result = task(route+'/documents', orjson.dumps(docs, option=orjson.OPT_SERIALIZE_NUMPY))
            assert result['status'] == 'succeeded', result
        build = time.perf_counter()-start
        size = disk()-empty
        times, hits = [], []
        for q in queries:
            body = dict(vector=q.tolist(), hybrid=dict(embedder='m', semanticRatio=1), limit=10)
            start = time.perf_counter()
            result = call(route+'/search', body)
            times.append((time.perf_counter()-start)*1000)
            hits.append([row['id'] for row in result['hits']])
        return build, size, times, hits


def run_graph():
    import faiss
    faiss.omp_set_num_threads(4)
    idx = faiss.IndexHNSWFlat(d, 16, faiss.METRIC_INNER_PRODUCT)
    idx.hnsw.efConstruction = 80
    idx.hnsw.efSearch = 128
    start = time.perf_counter()
    for _, block in blocks(x):
        idx.add(unit(block))
    build = time.perf_counter()-start
    times, hits = [], []
    for q in unit(queries):
        start = time.perf_counter()
        _, found = idx.search(q[None], 10)
        times.append((time.perf_counter()-start)*1000)
        hits.append(found[0])
    return build, len(faiss.serialize_index(idx)), times, hits


def run_ivf():
    # Bound resident vectors when the full index would compete with the machine's
    # other users. Each slice shares the same centroids and probes. Sum the times
    # of the individual searches. The cross-slice merge is outside this timer.
    import faiss
    faiss.omp_set_num_threads(4)
    lists = int(len(x)**.5)
    idx = faiss.IndexIVFFlat(faiss.IndexFlatIP(d), d, lists, faiss.METRIC_INNER_PRODUCT)
    idx.nprobe = max(1, lists//10)
    start = time.perf_counter()
    sample = x[:lists*40]
    idx.train(unit(sample if args.corpus else sample.astype(np.float32)-128))
    build = time.perf_counter()-start
    times = [0.0 for _ in queries]
    hits = [[] for _ in queries]
    for base in range(0, n, args.slice_size):
        idx.reset()
        start = time.perf_counter()
        for _, block in blocks(x[base:base+args.slice_size]):
            idx.add(unit(block))
        build += time.perf_counter()-start
        for i,q in enumerate(unit(queries)):
            start = time.perf_counter()
            scores, found = idx.search(q[None], 10)
            times[i] += (time.perf_counter()-start)*1000
            hits[i].extend((s, base+int(j)) for s,j in zip(scores[0], found[0]) if j >= 0)
    return build, n*(idx.code_size+8)+lists*d*4, times, [
        [j for _,j in sorted(row,reverse=True)[:10]] for row in hits]


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('sic', type=Path)
    parser.add_argument('meili', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('n', type=int)
    parser.add_argument('dimensions', type=int)
    parser.add_argument('--slice-size', type=int, default=2**32)
    parser.add_argument('--queries', type=int, default=20)
    parser.add_argument('--rounds', type=int, default=5)
    parser.add_argument('--methods', nargs='+', default=['sic', 'meili', 'ivf'])
    parser.add_argument('--binary', action='store_true')
    parser.add_argument('--corpus', type=Path)
    args = parser.parse_args()
    n, d = args.n, args.dimensions
    with tempfile.TemporaryDirectory(dir=args.work) as tmp:
        folder = Path(tmp)
        if args.corpus:
            x = np.memmap(args.corpus/'data', dtype=np.float32, mode='r', shape=(n,d))
            queries = np.fromfile(args.corpus/'queries', dtype=np.float32).reshape(-1,d)[:args.queries]
            if any(m not in ('meili','graph','ivf') for m in args.methods):
                parser.error('pass --methods meili ivf graph for real vectors')
        else:
            rng = np.random.default_rng(2026)
            x = np.memmap(folder/'data', dtype=np.uint8, mode='w+', shape=(n,d))
            for i in range(0, n, 4096):
                x[i:i+4096] = rng.integers(1, 256, (min(4096, n-i), d), dtype=np.uint8)
            x.flush()
            raw = rng.integers(1, 256, (args.queries, d), dtype=np.uint8)
            raw.tofile(folder/'queries')
            queries = raw.astype(np.float32) - 128
        truth = exact(x, queries)
        for r in range(args.rounds):
            for name in args.methods:
                if name == 'meili':
                    row = run_meili()
                elif name == 'graph':
                    row = run_graph()
                elif name == 'ivf':
                    row = run_ivf()
                else:
                    row = run_sic('binary' if args.binary else name)
                build, size, times, hits = row
                recall = sum(len(set(a).intersection(b)) for a,b in zip(hits,truth,strict=True))/(10*len(truth))
                print(n,d,r,name,build,size/n,times[0],median(times[1:]),recall,flush=True)
