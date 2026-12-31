"""Visibility at pool swap and end of batch. Report all changes, including those in a shared batch."""
import collections,csv,json,math,re,statistics,sys
from pathlib import Path
folder=Path(sys.argv[1]); data=json.loads((folder/'shop.whole-100.json').read_text())
(r0,m0,_),(r1,m1,_)=data['clocks']
def wall(raw):return round(1e9*(m0+(raw-r0)*(m1-m0)/(r1-r0)))
start={uid:wall(data['origin']+a) for i,d,a,end,uid in data['sent']}
reply={uid:wall(data['origin']+end) for i,d,a,end,uid in data['sent']}
hand={};shown={};serial_shown={}
for line in (folder/'marks').read_text().splitlines():
    mark=line.split('TRIAL ')[-1].split()
    if not mark: continue
    if mark[0]=='hand':
        u=int(mark[1])
        if u in start:
            assert u not in hand
            hand[u]=(int(mark[2]),int(mark[3]),mark[4])
    if mark[0]=='shown':
        for u in map(int,re.findall(r'\d+',' '.join(mark[3:]))):
            serial_shown[u]=int(mark[1])
            if u in start:
                assert u not in shown
                shown[u]=(int(mark[1]),mark[2])
assert len(start)==len(data['sent'])==len(hand)==len(shown),(len(start),len(hand),len(shown))
assert all('seen' in p for p in data['probes'])
rows=[]
for u in sorted(start):
    h,a,own=hand[u];s,by=shown[u]
    assert h<=a and h<=s and by in {'true','false'}
    assert by!='true' or own=='true' and a<=s
    rows.append((u,by,own,(h-start[u])/1e3,(a-h)/1e3,(s-a)/1e3,(s-h)/1e3,(s-start[u])/1e3,(reply[u]-start[u])/1e3))
with (folder/'all.csv').open('w') as f:
    w=csv.writer(f); w.writerow('uid receiver offered arrive_us propose_us ready_to_view_us hand_to_view_us send_to_view_us reply_us'.split());w.writerows(rows)
def show(k,x):
    if not x:return
    x=sorted(x)
    print(k,'n',len(x),'p50 p99 us',round(statistics.median(x),1),round(x[math.ceil(.99*len(x))-1],1),'over5ms',sum(y>5000 for y in x))
print('Timing',folder.name)
for k in ('all',):
    subset=[r for r in rows if k=='all' or k==r[1]]
    for label,i in zip(['wire','propose','ready-view','hand-view','send-view','reply'],range(3,9)):show(k+' '+label,[r[i] for r in subset])
show('ordinary searches',[(b-a)*1e6 for _,a,b in data['looked']])
send={i:a for i,d,a,b,u in data['sent']}
show('observed search after send',[(p['seen']-send[p['file']])*1e6 for p in data['probes']])
finish={};series=[]
for l in (folder/'marks').read_text().splitlines():
    x=l.split('TRIAL ')[-1].split()
    if x[0]!='finish':continue
    at,syncs,ends,joint,waits,slept=map(int,x[1:7]);ids=list(map(int,re.findall(r'\d+',' '.join(x[7:]))))
    for u in ids:finish[u]=at
    if ids[0] in start:series.append((at,syncs,ends,joint,waits,slept))
assert all(u in finish and finish[u]>=shown[u][0] for u in start)
assert len(series)>1
print('changes',len(start),'batches',len(series),'flusher calls, end-bearing, joint, pauses, slept_ms',*series[-1][1:5],round(series[-1][-1]/1e6,2))
print('deltas from first complete batch',*[a-b for a,b in zip(series[-1][1:5],series[0][1:5])])
show('send-finished',[(finish[u]-t)/1e3 for u,t in start.items()])
ss=json.loads((folder/'shop.serial').read_text());assert len(ss)==40
show('serial send-finished',[(finish[u]-a)/1e3 for u,a,b in ss])
show('serial send-polled',[(b-a)/1e3 for u,a,b in ss])
show('serial send-view',[(serial_shown[u]-a)/1e3 for u,a,b in ss])
from beat_windows import report
report(folder,[(u,wall(data['origin']+d),start[u],hand[u][0],shown[u][0]) for i,d,a,b,u in data['sent']])
