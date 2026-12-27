"""Score Meilisearch keyword results and the measured vector hits through sic.vector.hybrid."""
import argparse
from pathlib import Path
import subprocess
import sys
import numpy as np
import orjson

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'embed'))
from score import each, gap
from sets import load


def read(file):
    with np.load(file) as data:
        return [[dict(id=int(i),score=float(s)) for i,s in zip(ids,scores) if i>=0]
                for ids,scores in zip(data['i'],data['s'],strict=True)]


def blend(binary,words,vectors,ratio):
    batch = [dict(words=w,semanticHits=v,ratio=ratio) for w,v in zip(words,vectors,strict=True)]
    result = []
    for i in range(0,len(batch),100):
        data = orjson.dumps(batch[i:i+100])
        rows = subprocess.check_output([binary,'compare'],input=data)
        result.extend(map(orjson.loads,rows.splitlines()))
    assert len(result)==len(batch) and all(isinstance(ids,list) for ids in result)
    return result


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('binary',type=Path)
    p.add_argument('dataset')
    p.add_argument('words',type=Path)
    p.add_argument('runs',type=Path)
    p.add_argument('--ratios',type=float,nargs='+',default=[.5,.6,.7,.8])
    a = p.parse_args()
    judged = load(a.dataset)['judged']
    words = read(a.words)
    ids = [[hit['id'] for hit in row] for row in words]
    print('keyword',*each(ids,judged).mean(axis=0))
    exact = read(a.runs/f'{a.dataset}.exact.npz')
    dense = [[hit['id'] for hit in row] for row in exact]
    scores = each(dense,judged)
    for ratio in a.ratios:
        merged = blend(a.binary,words,exact,ratio)
        baseline = each(merged,judged)
        same = [sum(x[:k]==y[:k] for x,y in zip(merged,dense,strict=True)) for k in (10,100)]
        print(ratio,'same as dense at 10 and 100',*same,'delta',*gap(baseline[:,0],scores[:,0]))
        print(ratio,'exact',*baseline.mean(axis=0),flush=True)
        for file in sorted(a.runs.glob(f'{a.dataset}.[0-9]*.npz')):
            result = each(blend(a.binary,words,read(file),ratio),judged)
            print(ratio,file.stem,*result.mean(axis=0),*gap(result[:,0],baseline[:,0]),flush=True)
