import languages, tempfile, concurrent.futures, traceback, os, sys, json, itertools,time,statistics
from bench import start,stop,create
from pathlib import Path
from count import EVENTS,opened
import struct
terms={'ja':['した','年に','れる'],}
def fetch(n):
    for i in range(3):
        try:
            print(languages.fetch(n,'texts',80000 if n=='ja' else 1000),flush=True)
            return
        except Exception:
            traceback.print_exc()
            if i==2: raise
def language(pair):
    n,cpu=pair
    os.sched_setaffinity(0,{cpu})
    lines=Path('texts/'+n+'.ndjson').read_bytes().splitlines(keepends=True)
    counters = [(opened(e, True), opened(e, False)) for e in EVENTS]
    def count():
        return [struct.unpack("Q", os.read(whole, 8))[0] - struct.unpack("Q", os.read(own, 8))[0] for whole, own in counters]
    def measure(k,server):
        t=time.monotonic()
        with tempfile.TemporaryDirectory() as folder:
            proc,c,_=start(os.path.join(sys.argv[1],server),folder)
            try:
                create(c,{'searchableAttributes':['title','text']})
                c.wait(c.ask('POST','/indexes/docs/documents',b''.join(lines[:k]),'application/x-ndjson')['taskUid'])
                last=count()
                quiet=0
                while quiet<5:
                    time.sleep(.1);now=count()
                    quiet=quiet+1 if now[0]-last[0]<1000000 else 0
                    last=now
                times={q:[]for q in terms[n]}
                rows={}
                for j in range(6 if server!='probe' else 1):
                    for q in terms[n]:
                        body=json.dumps({'q':q,'attributesToRetrieve':['id','title']})
                        a=count();x=c.ask('POST','/indexes/docs/search',body);b=count()
                        if j:times[q].append(b[0]-a[0])
                        rows[q]=[x['estimatedTotalHits'],[h['id']for h in x['hits']]]
                        if server=='probe':
                            events=list(zip(*[iter(x['spans'])]*4))
                            ids=[i for tag,tick,i,v in events if tag==7]
                            rows[q].extend([events,[(i,json.loads(lines[i]))for i in ids]])
                data={q:[statistics.median(v)if v else 0,*rows[q]] for q,v in times.items()}
                print(n,k,server,round(time.monotonic()-t,2),[(q,v[0])for q,v in data.items()],flush=True)
                Path(f'out/{n}-{k}-{server}.json').write_text(json.dumps(data))
            finally:stop(proc)
    sizes=[57000,57961,57962,58000] if n=='ja' else []
    for k in sizes:
        for server in ['source33','release42']:
            measure(k,server)
if __name__=='__main__':
    os.makedirs('texts',exist_ok=True)
    with concurrent.futures.ProcessPoolExecutor(4)as pool:
        if sys.argv[1]=='fetch':list(pool.map(fetch,terms))
        else:list(pool.map(language,zip(terms,itertools.cycle(sorted(os.sched_getaffinity(0))))))
