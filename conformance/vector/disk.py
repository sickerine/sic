"""Alternate two release readers on Linux and count I/O charged to their processes."""
import argparse
import os
from pathlib import Path
import resource
import tempfile
import numpy as np
from scale import query, vectors


def compare(args):
    with tempfile.TemporaryDirectory(dir=args.folder) as tmp:
        target = Path(tmp)
        for name in ['centers','lists']:
            (target/name).symlink_to((args.folder/name).resolve())
        with open(target/'lists','rb') as f:
            d = int.from_bytes(f.read(8)[4:],'little')
        rows = vectors(args.folder/'queries',d)[:args.queries]
        rows.tofile(target/'queries')
        for count in args.probes:
            ids,scores,_ = query(args.after,target,count,rounds=1)
            pairs = [(reader,workers) for reader in (args.before,args.after) for workers in args.workers]
            results = {pair:[] for pair in pairs}
            for r in range(5):
                for reader,workers in (pairs if r%2==0 else reversed(pairs)):
                    os.environ['BLOOD_THREADS'] = str(workers)
                    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_inblock
                    got,values,stats = query(reader,target,count,rounds=1,cold=True)
                    blocks = resource.getrusage(resource.RUSAGE_CHILDREN).ru_inblock-before
                    assert got==ids and values==scores
                    results[reader,workers].append((stats,blocks*512/len(rows)))
            for (reader,workers),measurements in results.items():
                data,io = zip(*measurements)
                ms = np.array(data)[:,:,0]
                print(count,reader.name,workers,'ms',round(np.median(np.median(ms,axis=1)),3),
                      'p95',round(np.percentile(ms,95),3),'requested',round(data[0][:,2].mean()),
                      'input',round(np.median(io)),flush=True)


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('before',type=Path)
    p.add_argument('after',type=Path)
    p.add_argument('--probes',nargs='+',type=int,default=[0,1,4,16])
    p.add_argument('--workers',nargs='+',type=int,default=[2,16])
    p.add_argument('--queries',type=int,default=20)
    compare(p.parse_args())
