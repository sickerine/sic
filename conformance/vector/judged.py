"""Compare clustered and exact rankings with the embed benchmark's BM25 runs and qrels."""
import argparse
from pathlib import Path
import sys
import numpy as np
from scale import build, query, normalize, recall, vectors

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'embed'))
from score import each, fuse, gap, measure, top
from sets import load


def compare(args, name):
    dataset = load(name)
    def read(key):
        data = np.load(args.saved/f'emb/{name}.{args.model}.{key}.npy',mmap_mode='r')
        assert data.shape[1] >= args.dims
        return normalize(data[:,:args.dims].astype('f4'))
    docs, queries = read('d'), read('q')
    assert np.all(np.any(queries,axis=1))
    # A blank document still competes in BM25 and keeps its original id.
    numbers = np.flatnonzero(np.any(docs,axis=1))
    print(name, 'documents without a direction',len(docs)-len(numbers), flush=True)
    inverse = {int(n):i for i,n in enumerate(numbers)}
    run = args.saved/f'runs/{name}/bm25.npz' if not args.extra else args.words
    with np.load(run) as state:
        words = state['i'], state['s']
        extra = int(state['count']) if args.extra else 0
    with open(args.output/'data','wb') as out:
        docs[numbers].tofile(out)
        if extra:
            titles = vectors(args.extra/'data',args.dims)
            assert len(titles) >= extra
            titles[:extra].tofile(out)
            numbers = np.concatenate((numbers,len(docs)+np.arange(extra)))
    docs = vectors(args.output/'data',args.dims)
    queries.tofile(args.output/'queries')
    judged = dataset['judged']
    ids, scores = top(queries, docs, skip=[inverse.get(i) for i in dataset['skip']])
    exact = numbers[ids], scores
    baseline = each(fuse(words, exact), judged)

    def report(label, run):
        # Keep the same first hundred semantic scores for the API comparison.
        raw = run[1][:,:100]
        if label == 'exact':
            raw = (1+raw)*.5
        np.savez(args.output/f'{name}.{label}.npz',i=run[0][:,:100],s=raw)
        dense = measure(run[0], judged)
        hybrid = each(fuse(words, run), judged)
        delta, margin = gap(hybrid[:,0], baseline[:,0])
        result = [*dense, *hybrid.mean(axis=0), delta, margin]
        overlap = recall(run[0][:,:10], exact[0][:,:10])
        print(name, len(docs), len(queries), label, round(overlap,4),
              *[round(v,3) for v in result], flush=True)

    print(name, 'BM25', *measure(words[0], judged), flush=True)
    report('exact', exact)
    groups = 8 if len(docs)<10000 else (16 if len(docs)<200000 else 32)
    build(args.binary, args.output, args.dims, groups, groups, args.bits)
    for probes in args.probes or [groups, groups*groups//2, groups*groups]:
        ids, scores, _ = query(args.binary, args.output, probes, 'all', 1001, 1)
        result = np.full((len(queries),1000),-1,dtype='i4')
        values = np.full((len(queries),1000),-1e9,dtype='f4')
        for i,(found,sc) in enumerate(zip(ids,scores,strict=True)):
            pairs = [(numbers[x],y) for x,y in zip(found,sc) if numbers[x] != dataset['skip'][i]][:1000]
            for j,(x,y) in enumerate(pairs):
                result[i,j],values[i,j] = x,y
        report(probes, (result,values))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('binary', type=Path)
    p.add_argument('saved', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('sets', nargs='+')
    p.add_argument('--model', default='lattice')
    p.add_argument('--dims', type=int, default=256)
    p.add_argument('--bits', type=int, default=2)
    p.add_argument('--extra',type=Path,help='Directory of additional unjudged unit vectors')
    p.add_argument('--words',type=Path,help='BM25 run refitted with those titles')
    p.add_argument('--probes',type=int,nargs='+')
    a = p.parse_args()
    if bool(a.extra) != bool(a.words) or (a.extra and len(a.sets)!=1):
        p.error('Pass --extra and --words together for a single judged corpus')
    a.output.mkdir(exist_ok=True)
    for dataset in a.sets:
        compare(a, dataset)
