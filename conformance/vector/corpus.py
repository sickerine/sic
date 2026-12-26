"""Prepare held-out title queries and searchable OpenAlex vectors, or ANN-Benchmarks GloVe."""
import argparse
import gzip
from pathlib import Path
import numpy as np


def normalize(rows):
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-20)


def titles(files):
    import orjson
    for f in files:
        with (gzip.open if f.suffix == '.gz' else open)(f, 'rb') as source:
            for line in source:
                title = orjson.loads(line).get('title')
                if title and title.strip():
                    yield title


def encode(model, files, width):
    from tokenizers import Tokenizer
    from safetensors import safe_open
    from itertools import islice
    tokenizer = Tokenizer.from_file(str(model / 'tokenizer.json'))
    if hasattr(tokenizer, 'compile'):
        tokenizer = tokenizer.compile()
    with safe_open(model / 'model.safetensors', framework='numpy') as state:
        weights = state.get_tensor('embedding.weight')[:, :width].copy()
    stream = titles(files)
    while batch := list(islice(stream, 2048)):
        pieces = tokenizer.encode_batch(batch, add_special_tokens=False)
        ids = [p.ids for p in pieces if p.ids]
        starts = np.cumsum([0] + list(map(len, ids)))[:-1]
        sums = np.add.reduceat(weights[np.concatenate(ids)], starts, axis=0)
        yield normalize(sums[np.any(sums, axis=1)])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('output', type=Path)
    p.add_argument('source', type=Path)
    p.add_argument('files', nargs='*', type=Path)
    p.add_argument('--width', type=int, default=384)
    p.add_argument('--queries', type=int, default=100)
    p.add_argument('--limit', type=int, default=10000000)
    args = p.parse_args()
    args.output.mkdir(exist_ok=True)
    if args.source.suffix == '.h5':
        import h5py
        with h5py.File(args.source) as f, open(args.output/'data', 'wb') as out:
            normalize(f['test'][:args.queries]).tofile(args.output/'queries')
            f['neighbors'][:args.queries,:10].tofile(args.output/'neighbors')
            for i in range(0, len(f['train']), 8192):
                normalize(f['train'][i:i+8192]).tofile(out)
    else:
        queries = args.queries
        n = 0
        with open(args.output/'data', 'wb') as out, open(args.output/'queries', 'wb') as query:
            for rows in encode(args.source, args.files, args.width):
                if queries:
                    count = min(queries, len(rows))
                    rows[:count].tofile(query)
                    rows = rows[count:]
                    queries -= count
                rows = rows[:args.limit-n]
                rows.tofile(out)
                n += len(rows)
                if n == args.limit:
                    break
        print(n, 'titles', args.width, 'dimensions')
