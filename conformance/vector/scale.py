"""Compare a mapped list index with exact cosine on float32 unit vectors."""
import argparse
import os
import sys
import tempfile
from pathlib import Path
import subprocess
import numpy as np
from corpus import normalize


def vectors(file, width):
    return np.memmap(file, mode='r', dtype='<f4').reshape(-1, width)


def prepare(src, dst, width, d, n):
    if src.resolve() == dst.resolve():
        raise ValueError('Use a separate directory for the benchmark files')
    dst.mkdir(exist_ok=True)
    if (src/'data').exists():
        data = vectors(src/'data', width)
    else:
        data = np.memmap(src/'data.f16', mode='r', dtype='<f2').reshape(-1, width)
    assert n <= len(data) and d <= width
    q = normalize(vectors(src/'queries', width)[:, :d])
    q.tofile(dst/'queries')
    similarity = np.empty(n, dtype='f4')
    with open(dst/'data', 'wb') as out:
        for start in range(0, n, 8192):
            chunk = normalize(data[start:min(n,start+8192), :d].astype("f4", copy=False))
            chunk.tofile(out)
            similarity[start:start+len(chunk)] = chunk @ q[0]
    for label, ids in [('random', np.random.default_rng(1234).permutation(n)),
                       ('topic', np.argsort(-similarity))]:
        for permille in (1, 10, 100, 500):
            mask = np.zeros(n, dtype='u1')
            mask[ids[:n*permille//1000]] = 1
            mask.tofile(dst/f'{label}{permille}')
    if (src/'neighbors').exists() and d == width and n == len(data):
        (dst/'published').write_bytes((src/'neighbors').read_bytes())


def truth(folder, d, source=None):
    x = vectors(folder/'data', d) if source is None else source
    q = vectors(folder/'queries', d)
    masks = {f.name: np.fromfile(f, dtype='u1') for f in folder.iterdir()
             if f.name.startswith(('topic','random'))}
    masks['all'] = np.ones(len(x), dtype='u1')
    # Only the best 10 from previous blocks and one block of scores are live.
    best = {m: (np.empty((len(q),0),dtype='f4'), np.empty((len(q),0),dtype='i4')) for m in masks}
    for i in range(0, len(x), 8192):
        block = x[i:i+8192]
        if source is not None:
            block = normalize(block[:,:d].astype('f4'))
        scores = q @ block.T
        for m,mask in masks.items():
            ids = np.flatnonzero(mask[i:i+8192])
            if not len(ids):
                continue
            old, winners = best[m]
            merged = np.hstack((old,scores[:,ids]))
            numbers = np.hstack((winners,np.broadcast_to(i+ids,(len(q),len(ids)))))
            keep = np.argpartition(-merged, min(9,merged.shape[1]-1), axis=1)[:,:10]
            # Repeated titles often straddle the cutoff. Preserve the lowest
            # global numbers, including across block boundaries.
            cutoff = np.take_along_axis(merged,keep[:,-1:],1)
            for row in np.flatnonzero(np.sum(merged >= cutoff,axis=1) > 10):
                better = np.flatnonzero(merged[row] > cutoff[row,0])
                tied = np.flatnonzero(merged[row] == cutoff[row,0])
                tie_order = np.argsort(numbers[row,tied])[:10-len(better)]
                keep[row] = np.concatenate((better,tied[tie_order]))
            best[m] = np.take_along_axis(merged,keep,1), np.take_along_axis(numbers,keep,1)
    result = {m: pair[1] for m,pair in best.items()}
    if (folder/'published').exists():
        published = np.fromfile(folder/'published', dtype='<i4').reshape(-1,10)
        print('agreement with published ground truth',recall(result['all'],published))
        result['all'] = published
    np.savez(folder/'truth.npz', **result)


def recall(ids, wanted):
    return sum(len(set(a) & set(b)) for a,b in zip(ids,wanted,strict=True))/(10*len(wanted))


def build(binary, folder, d, groups, leaves, bits):
    n = len(vectors(folder/'data',d))
    result = subprocess.check_output([binary,'build',folder,*map(str,[d,n,groups,leaves,bits])],text=True)
    ns, train, table, size = map(int,result.split())
    assert table+size == sum((folder/f).stat().st_size for f in ('centers','lists'))
    print('rows',n,'d',d,'groups',groups,'leaves',leaves,'bits',bits,
          'seconds',ns/1e9,'training',train/1e9,'bytes/row',(table+size)/n,flush=True)


def evicted(command, folder, rounds, mask):
    # POSIX_FADV_DONTNEED acts on the list file alone. Leave the shared
    # machine's other data alone. Starting a new reader also releases the
    # previous query's mapping. The fixture times only the search itself.
    with tempfile.TemporaryDirectory(dir=folder) as tmp, open(folder/'lists','rb') as index:
        target = Path(tmp)
        for name in ['centers','lists'] + ([] if mask=='all' else [mask]):
            (target/name).symlink_to((folder/name).resolve())
        os.fsync(index.fileno())
        d = int.from_bytes(index.read(8)[4:], 'little')
        rows = vectors(folder/'queries', d)
        out = []
        for r in range(rounds):
            for i,row in enumerate(rows):
                row.tofile(target/'queries')
                os.posix_fadvise(index.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                line = subprocess.check_output([*command[:2],target,*command[3:6],'1'],text=True)
                out.append(f'{r} {i} '+line.split(maxsplit=2)[2])
        return ''.join(out)


def query(binary, folder, probes, mask='all', k=10, rounds=5, cold=False, filtered=False):
    command = [binary,'cold' if cold else 'query',folder,str(probes),str(k),mask,str(rounds)]
    if filtered:
        command.append('filtered')
    if cold and sys.platform == 'linux':
        if filtered:
            raise ValueError('Building a filter lookup reads the whole file before search')
        result = evicted(command, folder, rounds, mask)
    else:
        result = subprocess.check_output(command,text=True)
    ids, scores, stats = [], [], []
    for line in result.splitlines():
        r,i,ns,pages,size,*hits = line.split()
        if int(r) == 0:
            ids.append(list(map(int,hits[::2])))
            scores.append(list(map(float,hits[1::2])))
        stats.append((int(ns)/1e6,int(pages),int(size)))
    return ids, scores, np.asarray(stats)


def sweep(binary, folder, probes, filters, cold=False, filtered=False, ceiling=False):
    with np.load(folder/'truth.npz') as wanted:
        for m in (list(wanted) if filters else ['all']):
            if filtered and m == "all":
                continue
            rows = []
            for count in probes:
                ids,_,stats = query(binary, folder, count, m, cold=cold, filtered=filtered)
                if cold:
                    check,_,_ = query(binary, folder, count, m, rounds=1, filtered=filtered)
                    assert check == ids
                per_run = stats.reshape(-1,len(ids),3)
                ms,pages,size = np.median(np.median(per_run,axis=1),axis=0)
                rows.append((count,ids,round(ms,5),round(np.percentile(stats[:,0],95),5),pages,size))
            reference = rows[-1][1]
            if ceiling:
                with open(folder/'lists','rb') as f:
                    lists = int.from_bytes(f.read(16)[12:16],'little')
                reference,_,_ = query(binary, folder, lists, m, rounds=1)
                print(m,'full',lists,round(recall(reference,wanted[m]),4),flush=True)
            for count,ids,*numbers in rows:
                print(m,count,round(recall(ids,wanted[m]),4),round(recall(ids,reference),4),
                      *numbers,flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('folder', type=Path)
    p.add_argument('dims', type=int)
    p.add_argument('--source', type=Path)
    p.add_argument('--width', type=int)
    p.add_argument('--n', type=int, default=1000000)
    p.add_argument('--binary', type=Path)
    p.add_argument('--build', nargs=3, type=int, metavar=('GROUPS','LEAVES','BITS'))
    p.add_argument('--probes', nargs='+', type=int)
    p.add_argument('--filters', action='store_true')
    p.add_argument('--allowed', action='store_true',help='Count allowed rows instead of lists')
    p.add_argument('--cold', action='store_true')
    p.add_argument('--ceiling',action='store_true',help='Compare with one exhaustive code scan')
    a = p.parse_args()
    if a.source:
        prepare(a.source,a.folder,a.width or a.dims,a.dims,a.n)
        truth(a.folder,a.dims)
    if a.build:
        build(a.binary,a.folder,a.dims,*a.build)
    if a.probes:
        sweep(a.binary,a.folder,a.probes,a.filters or a.allowed,a.cold,a.allowed,a.ceiling)
