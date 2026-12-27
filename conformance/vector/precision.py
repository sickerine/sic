"""Isolate quantization and routing on the same rows as a Blood list build."""
import argparse
from pathlib import Path
import numpy as np
from scale import vectors, recall


def units(x):
    return np.sqrt(np.maximum(1e-30, np.einsum('ij,ij->i',x,x)))


def rotation(d, seed):
    q,r = np.linalg.qr(np.random.default_rng(seed).normal(size=(d,d)))
    return (q * np.sign(np.diag(r))).astype('f4')


def two(x):
    # For a two-bit symmetric code the only event is the transition from
    # magnitude 1 to magnitude 3. Test every prefix of descending magnitudes.
    a = np.abs(x)
    levels = np.sort(a,axis=1)[:,::-1]
    cross = a.sum(axis=1,keepdims=True) + 2*np.cumsum(levels,axis=1)
    norm = x.shape[1] + 8*np.arange(1,x.shape[1]+1,dtype='f4')
    k = np.argmax(cross**2/norm,axis=1)[:,None]
    cutoff = np.take_along_axis(levels,k,axis=1)
    return np.copysign(1+2*(a>=cutoff).astype('f4'),x)


def encode(x, budget):
    d = x.shape[1]
    bits, extra = divmod(8*budget,d)
    if bits == 2 and not extra:
        return two(x)
    if bits == 1 and not extra:
        return np.copysign(np.ones_like(x),x)
    magnitudes = levels(d,budget)
    step = magnitudes.max()/magnitudes
    # Higher bit counts use a bounded line search followed by Lloyd updates.
    a = np.abs(x)
    best = np.full((len(x),1),-1,dtype='f4')
    scale = np.zeros_like(best)
    std = units(x)[:,None]/np.sqrt(np.float32(d))
    def codes(t):
        return step*(2*np.minimum(np.floor(a*t/step),magnitudes/2-1)+1)
    for clip in (1.35,1.6,1.9,2.2,2.5,2.8,3.1,3.5,4.0):
        t = (magnitudes.max()/np.float32(2*clip))/std
        z = codes(t)
        score = (a*z).sum(axis=1,keepdims=True)/units(z)[:,None]
        scale = np.where(score>best,t,scale)
        best = np.maximum(score,best)
    z = codes(scale)
    for _ in range(3):
        scale = .5*(z*z).sum(axis=1,keepdims=True)/np.maximum((a*z).sum(axis=1,keepdims=True),1e-30)
        z = codes(scale)
    return np.copysign(z,x)


def estimate(q, c, x, z, mode, base):
    # Reconstruct the residual with either its original norm or a scale
    # that preserves its projection onto its true direction.
    norm = units(x)
    if mode=='norm':
        scale = norm/units(z)
    else:
        scale = norm**2/np.maximum(np.einsum('ij,ij->i',x,z),1e-30)
    scale = scale.astype('f2').astype('f4')
    scores = base + (q@z.T)*scale
    if mode=='l2':
        offset = .5*(1-units(c)**2-norm**2)-scale*np.einsum('ij,ij->i',c,z)
        scores += offset.astype('f2').astype('f4')
    return scores


def winners(scores,k=10):
    return np.argpartition(-scores,k-1,axis=1)[:,:k]


def routing(x,q,centers,labels,truth):
    # A second assignment penalizes residuals parallel to the primary one.
    scores = q@(centers/units(centers)[:,None]).T
    ranks = np.argsort(np.argsort(-scores,axis=1),axis=1)
    primary = centers[labels]
    r = x-primary
    alignment = (r*x).sum(axis=1,keepdims=True)-r@centers.T
    penalty = alignment**2/np.maximum(units(r)[:,None]**2,1e-12)
    dist = units(centers)**2-2*x@centers.T
    dist[np.arange(len(x)),labels] = np.inf
    for weight in (0,1.5):
        cost = dist + weight*penalty
        alt = cost.argmin(axis=1)
        gap = dist[np.arange(len(x)),alt] + 1-units(r)**2
        for share in (0,.1,.25,1):
            extra = gap < np.quantile(gap,share) if share<1 else np.ones(len(x),bool)
            for probes in (1,4,8,16):
                seen = ranks[:,labels] < probes
                seen |= extra & (ranks[:,alt]<probes)
                coverage = np.take_along_axis(seen,truth,1).mean()
                print('routing',weight,share,probes,round(coverage,4),int(np.median(seen.sum(axis=1))),flush=True)


def levels(d,size):
    lo,more = divmod(8*size,d)
    return 2**(lo+(np.arange(d)<more).astype('f4'))


def curve(x,q,centers,labels,truth,rot,budgets,positions):
    """Keep only the best 100 prefix scores and corresponding full scores."""
    d = x.shape[1]
    v = q@rot
    turned = centers@rot
    center_scores = v@turned.T
    for budget in budgets:
        if 8*budget<d:
            continue
        best = {}
        for start in range(0,len(x),4096):
            chunk = x[start:start+4096]
            lists = labels[start:start+len(chunk)]
            r = (chunk-centers[lists])@rot
            y = turned[lists]
            base = center_scores[:,lists]
            z = encode(r,budget)
            full = estimate(v,y,r,z,'l2',base)
            for prefix in dict.fromkeys((budget,48,64)):
                if prefix>budget or 8*prefix<d:
                    continue
                if prefix==budget:
                    scores = full
                else:
                    # Only the high bits are scanned. A separate scale and
                    # offset are needed for this shorter code.
                    step = levels(d,budget).max()/levels(d,prefix)
                    partial = np.copysign((2*np.floor(np.abs(z)/(2*step))+1)*step,z)
                    scores = estimate(v,y,r,partial,'l2',base)
                ids = np.broadcast_to(np.arange(start,start+len(chunk)),scores.shape)
                fields = (scores,ids,full)
                if prefix in best:
                    fields = tuple(np.hstack(pair) for pair in zip(best[prefix],fields))
                keep = winners(fields[0],min(100,fields[0].shape[1]))
                best[prefix] = tuple(np.take_along_axis(f,keep,1) for f in fields)
        for prefix,(_,ids,fine) in best.items():
            chosen = np.take_along_axis(ids,winners(fine),1)
            # Low bits and two half-precision factors occupy a parallel
            # file in list order. Count the distinct pages of these 100 rows.
            pages = 0
            if prefix < budget:
                width = budget-prefix+4
                first = positions[ids]*width
                last = first+width-1
                pages = np.median([len(np.unique(row)) for row in np.hstack((first//4096,last//4096))])
            print('bytes',budget,'scan',prefix,round(recall(chosen,truth),4),
                  'pages',pages,'oracle100',round(recall(ids,truth),4),flush=True)


def main(folder,budgets):
    data = np.memmap(folder/'lists',mode='r',dtype='u1')
    _,d,_,count = map(int,data[:16].view('<u4'))
    offsets = data[16:16+8*(count+1)].view('<u8')
    q = np.asarray(vectors(folder/'queries',d))
    x = np.asarray(vectors(folder/'data',d))
    truth = np.load(folder/'truth.npz')['all']
    width = (len(data)-int(offsets[0]))//len(x)
    ids = data[int(offsets[0]):].reshape(-1,width)[:,:4].copy().view('<u4').ravel()
    labels = np.empty(len(ids),dtype='i4')
    sizes = (np.diff(offsets)//width).astype('i4')
    labels[ids] = np.repeat(np.arange(count),sizes)
    centers = np.zeros((count,d),dtype='f4')
    for start in range(0,len(x),4096):
        np.add.at(centers,labels[start:start+4096],x[start:start+4096])
    centers /= np.maximum(1,sizes)[:,None]
    rot = rotation(d,2026)
    if len(x)<=50000:
        ablate(x,q,centers,labels,truth,rot)
    positions = np.empty(len(x),dtype=np.int64)
    positions[ids] = np.arange(len(x))
    curve(x,q,centers,labels,truth,rot,budgets,positions)


def ablate(x,q,centers,labels,truth,rot):
    d = x.shape[1]
    base = centers[labels]
    def show(name,scores):
        print(name,round(recall(winners(scores),truth),4),flush=True)
    for residual in (False,True):
        c = base if residual else np.zeros_like(x)
        for turn in (False,True):
            v,r,y = (q@rot,(x-c)@rot,c@rot) if turn else (q,x-c,c)
            scores = (v@(centers@rot if turn else centers).T)[:,labels] if residual else 0
            fixed = np.copysign(1+2*(np.abs(r)>units(r)[:,None]/np.sqrt(d)).astype('f4'),r)
            for kind,code in [('fixed',fixed),('sweep',two(r))]:
                for mode in ('norm','corrected','l2'):
                    name = f'residual={residual} rotation={turn} {kind} {mode}'
                    show(name,estimate(v,y,r,code,mode,scores))
    routing(x,q,centers,labels,truth)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--bytes',type=int,nargs='+',default=[48,64,96,128,160])
    args = parser.parse_args()
    main(args.folder,args.bytes)
