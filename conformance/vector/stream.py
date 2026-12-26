"""Train on one sample, build bounded runs and merge them using the Blood fixture."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import time
import numpy as np
from scale import build, normalize, sweep, truth, vectors


class Source:
    """Release each input mapping after the block or strided sample is copied."""
    def __init__(self,file,n):
        self.file = file
        self.n = n

    def __len__(self):
        return self.n

    def __getitem__(self,key):
        rows, columns = key if isinstance(key,tuple) else (key,slice(None))
        if isinstance(rows,slice):
            first,end,_ = rows.indices(self.n)
            take = slice(None)
        else:
            first,end = int(rows[0]),int(rows[-1])+1
            take = rows-first
        chunk = np.memmap(self.file,dtype='<f2',mode='r',offset=first*1024,shape=(end-first,512))
        return np.array(chunk[take,columns],copy=True)


def main(args):
    src,folder,d,n = args.input,args.output,args.dims,args.rows
    folder.mkdir(exist_ok=True)
    data = Source(src/'data.f16',n)
    normalize(vectors(src/'queries',512)[:,:d]).tofile(folder/'queries')
    truth(folder,d,data)
    started = time.monotonic()
    # With TMPDIR on tmpfs only the compact runs and merged index touch disk.
    with tempfile.TemporaryDirectory() as scratch:
        (folder/'data').symlink_to(Path(scratch).resolve()/'chunk')
        try:
            runs = partition(args,data)
        finally:
            (folder/'data').unlink()
    subprocess.run([args.binary,'combine',folder,str(len(runs))],check=True)
    elapsed = time.monotonic()-started
    size = sum((folder/f).stat().st_size for f in ['centers','lists'])
    for path in runs:
        path.unlink()
    print('merged',n,'dimensions',d,'seconds',elapsed,'bytes/row',size/n,flush=True)
    sweep(args.binary,folder,args.probes,False)


def partition(args,data):
    folder,d,n = args.output,args.dims,args.rows
    sample = min(n,24*args.groups*args.leaves)
    ids = np.arange(sample)*n//sample
    with open(folder/'data','wb') as out:
        for i in range(0,sample,4096):
            normalize(data[ids[i:i+4096],:d].astype('f4')).tofile(out)
    bits = 1 if d==512 else 2
    build(args.binary,folder,d,args.groups,args.leaves,bits)
    (folder/'lists').unlink()
    runs = []
    for i,start in enumerate(range(0,n,args.chunk)):
        end = min(n,start+args.chunk)
        with open(folder/'data','wb') as out:
            for j in range(start,end,4096):
                normalize(data[j:min(j+4096,end),:d].astype('f4')).tofile(out)
        subprocess.run([args.binary,'partition',folder,str(start),str(bits),str(i)],check=True)
        runs.append(folder/f'run-{i}')
        print('indexed',end,flush=True)
    return runs


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('binary',type=Path)
    p.add_argument('input',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--rows',type=int,default=10000000)
    p.add_argument('--chunk',type=int,default=500000)
    p.add_argument('--dims',type=int,choices=[256,384,512],default=256)
    p.add_argument('--groups',type=int,default=64)
    p.add_argument('--leaves',type=int,default=64)
    p.add_argument('--probes',nargs='+',type=int,default=[1,4,16,64,256])
    a = p.parse_args()
    if a.input.resolve()==a.output.resolve() or not 0<a.chunk<=1200000:
        p.error('Choose a separate output directory and a chunk size between 1 and 1200000')
    main(a)
