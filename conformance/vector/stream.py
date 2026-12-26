"""Train on one sample, build bounded runs and merge them using the Blood fixture."""
import argparse
from pathlib import Path
import subprocess
import time
import numpy as np
from scale import build, normalize, sweep, truth, vectors


def main(args):
    src,folder,d,n = args.input,args.output,args.dims,args.rows
    folder.mkdir(exist_ok=True)
    data = np.memmap(src/'data.f16',dtype='<f2',mode='r',shape=(n,512))
    normalize(vectors(src/'queries',512)[:,:d]).tofile(folder/'queries')
    truth(folder,d,data)
    sample = min(n,24*args.groups*args.leaves)
    ids = np.arange(sample)*n//sample
    started = time.monotonic()
    with open(folder/'data','wb') as out:
        for i in range(0,sample,4096):
            normalize(data[ids[i:i+4096],:d].astype('f4')).tofile(out)
    bits = 512//d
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
    (folder/'data').unlink()
    subprocess.run([args.binary,'combine',folder,str(len(runs))],check=True)
    elapsed = time.monotonic()-started
    size = sum((folder/f).stat().st_size for f in ['centers','lists'])
    for path in runs:
        path.unlink()
    print('merged',n,'dimensions',d,'seconds',elapsed,'bytes/row',size/n,flush=True)
    sweep(args.binary,folder,args.probes,False)


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('binary',type=Path)
    p.add_argument('input',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--rows',type=int,default=10000000)
    p.add_argument('--chunk',type=int,default=500000)
    p.add_argument('--dims',type=int,choices=[256,512],default=256)
    p.add_argument('--groups',type=int,default=64)
    p.add_argument('--leaves',type=int,default=64)
    p.add_argument('--probes',nargs='+',type=int,default=[1,4,16,64,256])
    a = p.parse_args()
    if a.input.resolve()==a.output.resolve() or not 0<a.chunk<=1200000:
        p.error('Choose a separate output directory and a chunk size between 1 and 1200000')
    main(a)
