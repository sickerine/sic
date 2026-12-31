"""Steal is sampled on the guest. Attribute a tick to the 10 ms bin where first observed."""
import csv,json,math,statistics
from pathlib import Path
def report(folder,records):
    first,last=json.loads((folder/'shop.usage').read_text())
    for group,start in first['server'].items():
        end=last['server'][group]
        print("CPU group",group,{k:end[k]-start[k] for k in ('nr_periods','nr_throttled','throttled_usec') if k in start})
    cores=first['cores']
    ticks=[sum(last['ticks'][cpu][i]-first['ticks'][cpu][i] for cpu in cores) for i in range(8)]
    print('CPUs',cores,'steal',ticks[-1],'ticks of',sum(ticks),'Hz',first['hz'])
    trace=[list(map(int,row.split())) for row in (folder/'shop.steal').read_text().splitlines()]
    assert len(trace)>2 and all(len(row)==2+len(cores) for row in trace)
    bins={v[0]//10_000_000 for u,v in zip(trace,trace[1:]) if sum(v[2:])>sum(u[2:])}
    print('10 ms bins with observed steal',len(bins),'tick total',sum(trace[-1][2:])-sum(trace[0][2:]))
    with (folder/'clock.csv').open('w') as f:
        w=csv.writer(f)
        w.writerow(['uid','due_ns','send_ns','hand_ns','view_ns','stolen_when_due','stolen_during'])
        rows=[]
        for u,d,s,h,p in records:
            late=d//10_000_000 in bins
            during=any(j in bins for j in range(s//10_000_000,p//10_000_000+1))
            rows.append((u,d,s,h,p,late,during))
        w.writerows(rows)
    for name,subset in [('all',rows),('no steal when due',[r for r in rows if not r[5]]),('no steal send through swap',[r for r in rows if not r[6]])]:
        for k,what in [(2,'send'),(3,'body read')]:
            xs=sorted((r[4]-r[k])/1000 for r in subset)
            if not xs:continue
            print(what,name,len(xs),'p50 p99 us',round(statistics.median(xs),1),round(xs[math.ceil(.99*len(xs))-1],1),'over5ms',sum(v>5000 for v in xs))
    for p in range(10):
        times=[r[4]-r[2] for r in rows if r[1]//10_000_000%10==p]
        print('phase',p*10,'ms',len(times),'over5ms',sum(v>5000000 for v in times),'bins with steal',sum(j%10==p for j in bins))
