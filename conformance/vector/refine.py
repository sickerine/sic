"""Build paired list files and score a 200-document second pass with the embed fixtures."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'embed'))
from sets import load
from score import each, fuse, gap

SETS = ['scifact', 'nfcorpus', 'scidocs', 'litsearch', 'trec-covid']


def unit(x):
    x = np.nan_to_num(np.asarray(x, 'f4'))
    return x / np.maximum(np.sqrt(np.einsum('ij,ij->i', x, x))[:, None], 1e-20)


def model(args, name):
    return np.load(args.embed / 'emb' / f'{name}.npy', mmap_mode='r')


def projected(args, rows):
    return unit(unit(rows) @ model(args, 'leaf-ir.basis'))


def source(args):
    if args.crowd == '1m':
        return model(args, 'crowd.leaf-ir.d')
    state = json.loads(args.input.with_suffix('.json').read_text())
    assert state['shards'] == 100
    return np.memmap(args.input, '<f2', 'r', shape=(state['rows'], 384))


def build(a):
    folder = a.output
    folder.mkdir(exist_ok=True, parents=True)
    crowd = source(a)
    start = time.monotonic()
    # Use contiguous pages from throughout the input without faulting every page.
    first = np.linspace(0, len(crowd)-256, 24*a.groups**2//256, dtype=int)
    take = (first[:, None] + np.arange(256)).ravel()
    if a.crowd == "1m":
        take = np.linspace(0, len(crowd)-1, 24*a.groups**2, dtype=int)
    sample = crowd[take]
    sample = projected(a, sample) if a.crowd == '1m' else unit(sample)
    sample = sample[np.any(sample, axis=1)]
    sample.tofile(folder/'data')
    argv = [a.exe, 'build', folder, '384', str(len(sample)), str(a.groups), str(a.groups), 'train']
    subprocess.run(argv, check=True, stdout=subprocess.DEVNULL)
    (folder/'data').unlink()
    trained = time.monotonic()
    base = len(crowd)
    sets = {}
    runs = []
    for name in [None] + SETS:
        rows = crowd if name is None else model(a, name+'.leaf-ir.d')
        offset = 0 if name is None else base
        if name is not None:
            sets[name] = [base, len(rows)]
            base += len(rows)
        for first in range(0, len(rows), 65536):
            runs.append((len(runs), offset + first, rows, first, name is not None or a.crowd == '1m'))

    def partition(run):
        i, at, rows, first, project = run
        part = rows[first:first+65536]
        with tempfile.NamedTemporaryFile(dir=a.temp) as f:
            (projected(a, part) if project else unit(part)).tofile(f)
            f.flush()
            subprocess.run([a.exe, 'partition', folder, str(at), 'refine', str(i), f.name], check=True)

    with ThreadPoolExecutor(a.workers) as pool:
        for i, _ in enumerate(pool.map(partition, runs)):
            if i % 16 == 15:
                print('runs', i+1, 'of', len(runs), round(time.monotonic()-trained, 2), flush=True)
    packed = time.monotonic()
    subprocess.run([a.exe, 'combine', folder, str(len(runs)), 'refine'], check=True)
    merged = time.monotonic()
    for i, *_ in runs:
        for name in ['run', 'details']:
            (folder/f'{name}-{i}').unlink()
    sizes = {name: (folder/name).stat().st_size for name in ['centers', 'lists', 'details']}
    with open(folder/'lists', 'rb') as f:
        head = np.frombuffer(f.read(16), '<u4')
        ends = np.frombuffer(f.read(8*(int(head[3])+1)), '<u8')
    count = int(ends[-1]-ends[0])//72
    stats = dict(sets=sets, crowd=len(crowd), slots=base, vectors=count, sizes=sizes,
                 training=trained-start, packing=packed-trained, merging=merged-packed,
                 total=merged-start, workers=a.workers, bytes_per_vector=sum(sizes.values())/count)
    (folder/'catalog.json').write_text(json.dumps(stats))
    print(stats, flush=True)


def inputs(a, name, ds, catalog, words):
    folder = a.output
    base, count = catalog['sets'][name]
    assert len(ds['title']) == count
    keep = np.zeros(catalog['slots'], 'u1')
    keep[:catalog['crowd']] = 1
    if a.crowd == '10m':
        keep[np.load(a.embed/'ten'/f'{name}.same.npy')] = 0
    keep[base:base+count] = 1
    keep.tofile(folder/'mask')
    n = a.limit or len(ds['query'])
    projected(a, model(a, name+'.leaf-ir.q')[:n]).tofile(folder/'queries')
    np.asarray([0xffffffff if d is None else base+d for d in ds['skip'][:n]], '<u4').tofile(folder/'skip')
    ids, scores = words[0][:n].astype('i8'), words[1][:n]
    packed = np.empty(ids.shape, dtype=[('doc','<u4'), ('score','<f4')])
    packed['doc'] = np.where(scores < -1e8, 0xffffffff, np.where(ids<count, ids+base, ids-count))
    packed['score'] = scores
    packed.tofile(folder/'words')
    return base


def score(a):
    folder = a.output
    catalog = json.loads((folder/'catalog.json').read_text())
    groups = []
    lexical = []
    for name in a.sets:
        ds = load(name)
        def pair(method):
            with np.load(a.embed/'runs'/f'{name}+{a.crowd}'/f'{method}.npz') as f:
                return f['i'], f['s']
        words = pair('bm25')
        base = inputs(a, name, ds, catalog, words)
        before = time.monotonic()
        cmd = [a.exe, 'cold' if a.cold else 'query', folder, str(a.rows), '1000', 'mask', str(a.rounds), 'refine']
        times, ranks = [], []
        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as p:
            for line in p.stdout:
                row = np.fromstring(line.decode(), sep=' ', dtype='i8')
                times.append(row[2:6])
                if row[0] == 0:
                    assert len(row)==3006 and row[1]==len(ranks)
                    ids = row[6:].reshape(3,1000)
                    ranks.append(np.where(ids>=base,ids-base,ids+len(ds['title'])))
        assert p.returncode == 0 and len(ranks) == (a.limit or len(ds['query']))
        times = np.array(times).reshape(a.rounds,len(ranks),4)
        assert times[:,:,3].max() <= 200
        timing = np.median(times[1:] if a.rounds>1 else times,axis=0)
        ranking = np.asarray(ranks).transpose(1,0,2)
        mode = 'cold' if a.cold else 'warm'
        np.savez(folder/f'{name}-{a.rows}-{mode}.npz', ranks=ranking, times=times)
        judged = ds['judged'][:len(ranks)]
        lexical.append(each(words[0][:len(ranks)],judged).mean(axis=0))
        results = [each(r,judged) for r in ranking]
        print(name,mode,a.rows,'s',round(time.monotonic()-before,2),'p50 p95 ms (all, scan, refine)',
              np.quantile(timing[:,:3],[.5,.95],axis=0).round().astype(float)/1e6,
              'max reads',int(times[:,:,3].max()),'nDCG@10 final, first, dense',np.array(results).mean(axis=1)[:,0].round(3),flush=True)
        try:
            exact = each(fuse(words,pair('leaf-ir'),weight=0.3)[:len(ranks)],judged)
        except FileNotFoundError:
            continue
        groups.append([*results,exact])
        print('vs exact', np.round(gap(results[0][:,0],exact[:,0]),3),flush=True)
    if len(groups)==len(a.sets):
        values=np.array([np.mean(g,axis=1) for g in groups])
        diffs=[g[0][:,0]-g[-1][:,0] for g in groups]
        margin=1.96*np.sqrt(sum(d.var(ddof=1)/len(d) for d in diffs))/len(diffs)
        print('words alone',np.mean(lexical,axis=0).round(3))
        print('macro nDCG@10 and recall@100 final, first, dense, exact hybrid',values.mean(axis=0).round(3),
              'paired difference',round(np.mean([v.mean() for v in diffs]),3),'margin',round(margin,3))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['build','score'])
    p.add_argument('exe',type=Path)
    p.add_argument('embed',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--input',type=Path)
    p.add_argument('--crowd',choices=['1m','10m'],default='1m')
    p.add_argument('--workers',type=int,default=2)
    p.add_argument('--groups',type=int,default=32)
    p.add_argument('--rows',type=int,default=196608)
    p.add_argument('--cold',action='store_true')
    p.add_argument('--temp',type=Path)
    p.add_argument('--rounds',type=int,default=1)
    p.add_argument('--limit',type=int)
    p.add_argument('--sets',nargs='+',default=SETS)
    args=p.parse_args()
    import sets
    sets.FOLDER = str(args.embed/'data')
    (build if args.action=='build' else score)(args)
