"""Prepare held-out title queries and searchable OpenAlex vectors, or ANN-Benchmarks GloVe."""
import argparse
import gzip
import json
from pathlib import Path
import numpy as np


def normalize(rows):
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-20)


def texts(files, abstracts):
    import orjson
    for f in files:
        with (gzip.open if f.suffix == '.gz' else open)(f, 'rb') as source:
            for line in source:
                work = orjson.loads(line)
                title = work.get('title')
                if not title or not title.strip():
                    continue
                if not abstracts:
                    yield title
                    continue
                abstract = work.get('abstract')
                if not abstract and work.get('abstract_inverted_index'):
                    positions = [(i,word) for word,indices in work['abstract_inverted_index'].items()
                                 for i in indices]
                    abstract = ' '.join(word for _,word in sorted(positions))
                if abstract and abstract.strip():
                    yield title.strip()+' '+abstract.strip()


def encode(model, files, width, abstracts=False):
    from tokenizers import Tokenizer
    from safetensors import safe_open
    from itertools import islice
    tokenizer = Tokenizer.from_file(str(model / 'tokenizer.json'))
    if hasattr(tokenizer, 'compile'):
        tokenizer = tokenizer.compile()
    with safe_open(model / 'model.safetensors', framework='numpy') as state:
        weights = state.get_tensor('embedding.weight')[:, :width].copy()
    stream = texts(files, abstracts)
    while batch := list(islice(stream, 2048)):
        pieces = tokenizer.encode_batch(batch, add_special_tokens=False)
        valid = [(title,p.ids) for title,p in zip(batch,pieces,strict=True) if p.ids]
        if not valid:
            continue
        ids = [row for _,row in valid]
        starts = np.cumsum([0] + list(map(len, ids)))[:-1]
        sums = np.add.reduceat(weights[np.concatenate(ids)], starts, axis=0)
        keep = np.flatnonzero(np.any(sums, axis=1))
        yield [valid[i][0] for i in keep], normalize(sums[keep])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('output', type=Path)
    p.add_argument('source', type=Path)
    p.add_argument('files', nargs='*', type=Path)
    p.add_argument('--width', type=int, default=384)
    p.add_argument('--half', action='store_true',help='Write the title matrix as little-endian float16')
    p.add_argument('--queries', type=int, default=100)
    p.add_argument('--titles',type=int,default=0,help='Keep the first N indexed texts for BM25')
    p.add_argument('--abstracts',action='store_true',help='Require and append the abstract')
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
        filename = 'data.f16' if args.half else 'data'
        with (open(args.output/filename, 'wb') as out, open(args.output/'queries', 'wb') as query,
              open(args.output/'titles.jsonl','w') as titles_out):
            for names,rows in encode(args.source, args.files, args.width, args.abstracts):
                if queries:
                    count = min(queries, len(rows))
                    rows[:count].tofile(query)
                    rows = rows[count:]
                    names = names[count:]
                    queries -= count
                rows = rows[:args.limit-n]
                for title in names[:max(0,min(args.titles-n,len(rows)))]:
                    print(json.dumps(title,ensure_ascii=False),file=titles_out)
                rows.astype('<f2' if args.half else '<f4',copy=False).tofile(out)
                n += len(rows)
                if n%100000 < len(rows):
                    print(n,flush=True)
                if n == args.limit:
                    break
        print(n, 'titles', args.width, 'dimensions')
