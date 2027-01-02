import ctypes,os,struct,mmap,signal,subprocess,json,gzip,random,time,contextlib,sys,shutil,itertools,hashlib
from pathlib import Path
import bench
from large import copy
work=Path(os.environ['RUNNER_TEMP'])/'work'
out=Path('out')
exe=os.environ['RUNNER_TEMP']+'/base'
Q=json.load(open('bench/gone.json')); random.Random(3).shuffle(Q)
stores=[work/'store',work/'gone',work/'one']
totals=[10300310,10128639,10300309]
def size(c):return c.ask('GET','/indexes/docs/stats')['numberOfDocuments']
def prep():
    ids=[]; n=0
    for f in sorted((work/'papers').glob('*.ndjson.gz')):
        with gzip.open(f,'rb') as rows:
            for l in rows:
                n+=1
                if n%60==0:ids.append(json.loads(l)['id'])
    print('papers',n,'removed',len(ids))
    assert n==totals[0] and len(ids)==171671
    for j in (1,):
        folder=stores[j]; folder.mkdir()
        copy(str(stores[0]/'data'),str(folder/'data'))
        p,c,_=bench.start(exe,str(folder))
        try:
            assert size(c)==totals[0]
            c.wait(c.ask("POST","/indexes/docs/documents/delete-batch",json.dumps(ids if j==1 else ids[:1]))["taskUid"])
            bench.settle(p,c)
            assert size(c)==totals[j]
            print(j,size(c),bench.disk(str(folder)))
        finally:bench.stop(p)
    for j,folder in enumerate(stores[:2]):
        for m in folder.glob('data/indexes/*/manifest'):
            s=json.loads(m.read_bytes()[:-8]);print('layout',j,[(p['id'],p['docs'],p['removed'],p['bytes']) for p in s['pieces']])
        print('files',j,[(p.name,p.stat().st_ino) for p in folder.glob('data/indexes/*/*.seg')])
class Meter:
    def __init__(self,pid,cpu,event,period):
        attr=struct.pack('IIQQQQQ',0,112,event,period,33,3,2|32|64|(1<<21))+bytes(64)
        libc=ctypes.CDLL(None,use_errno=True)
        self.fd=libc.syscall(241,ctypes.create_string_buffer(attr),pid,cpu,-1,8)
        if self.fd<0:raise OSError(ctypes.get_errno(),os.strerror(ctypes.get_errno()))
        self.buf=mmap.mmap(self.fd,mmap.PAGESIZE*2049,flags=mmap.MAP_SHARED,prot=mmap.PROT_READ|mmap.PROT_WRITE)
        self.offset,self.size=struct.unpack_from('QQ',self.buf,1040)
    def sample(self,dst=None):
        head,tail=struct.unpack_from('QQ',self.buf,1024)
        size=head-tail
        assert 0<=size<=self.size
        n=tail%self.size; first=min(size,self.size-n)
        if dst:
            dst.write(struct.pack('I',size))
            dst.write(self.buf[self.offset+n:self.offset+n+first])
            if size>first:dst.write(self.buf[self.offset:self.offset+size-first])
        struct.pack_into('Q',self.buf,1032,head)
    def read(self):return struct.unpack('QQQ',os.read(self.fd,24))
    def close(self):self.buf.close();os.close(self.fd)
popen=subprocess.Popen
core=min(os.sched_getaffinity(0))
@contextlib.contextmanager
def server(j,profile,program):
    meters=[]
    def spawn(args,**kw):
        p=popen(['/bin/sh','-c','kill -STOP $$; exec "$@"','run',*args],**kw)
        os.waitpid(p.pid,os.WUNTRACED)
        try:
            for event,period in ((1,167017),(0,97003)):
                meters.append(Meter(p.pid,core,event,period if profile else 0))
        finally:os.kill(p.pid,signal.SIGCONT)
        return p
    before=os.sched_getaffinity(0);os.sched_setaffinity(0,{core})
    subprocess.Popen=spawn
    try:p,c,_=bench.start(program,str(stores[j]),'--experimental-ask','--log-level','ERROR')
    finally:subprocess.Popen=popen;os.sched_setaffinity(0,before)
    try:
        c.wait(c.ask("PATCH","/indexes/docs/settings",json.dumps({"rankingRules":None,"typoTolerance":None,"prefixSearch":None,"pagination":None,"faceting":None}))["taskUid"])
        assert size(c)==totals[j]
        pid=max(map(int,bench.processes(p)))
        line=next(x for x in Path(f'/proc/{pid}/maps').read_text().splitlines() if 'r-xp' in x and x.endswith(program))
        def now():return [time.clock_gettime_ns((~pid<<3)|2),*meters[0].read(),*meters[1].read()]
        time.sleep(.16)
        yield c,now,meters,line
    finally:
        bench.stop(p)
        for m in meters:m.close()
def requests():
    R=random.Random(4)
    def text(q): return " ".join(q["words"])
    def rules(q): return [f"{a} {o} {json.dumps(v)}" for a, o, v in q["filter"]]
    T = {"attributesToRetrieve": ["id"], "showRankingScore": True}
    kinds = {
        "search": lambda q: ("search", {"q": text(q), "limit": 20, **T}),
        "one word": lambda q: ("search", {"q": max(q["words"], key=len) + " ", "limit": 20, **T}),
        "all words": lambda q: ("search", {"q": text(q), "limit": 20, "matchingStrategy": "all", **T}),
        "filter": lambda q: ("search", {"q": text(q), "limit": 20, "filter": rules(q), **T}),
        "ask": lambda q: ("ask", {"q": text(q), "limit": 10, "wordForms": False, **T}),
        "ask all": lambda q: ("ask", {"q": text(q), "limit": 10, "wordForms": False, "matchingStrategy": "all", **T}),
        "ask forms": lambda q: ("ask", {"q": text(q), "limit": 10, **T}),
        "ask filter": lambda q: ("ask", {"q": text(q), "limit": 10, "wordForms": False, "filter": rules(q), **T}),
        "exact": lambda q: ("search", {"q": '"' + " ".join(q["words"][:2]) + '"', "limit": 20, **T}),
        "highlight": lambda q: ("search", {"q": text(q), "limit": 20, "attributesToHighlight": ["title"], "attributesToRetrieve": ["title"]}),
        "facets": lambda q: ("search", {"q": text(q), "limit": 20, "facets": ["type", "publication_year"], **T}),
        "word facets": lambda q: ("search", {"q": max(q["words"], key=len) + " ", "limit": 20, "facets": ["type", "publication_year"], **T}),
        "short facets": lambda q: ("search", {"q": min(q["words"], key=len) + " ", "limit": 20, "facets": ["type", "publication_year"], **T}),
        "common facets": lambda q: ("search", {"q": R.choice(["the ", "of ", "and ", "in ", "for ", "analysis ", "study ", "effect ", "using ", "model "]), "limit": 20, "offset": R.randrange(30), "facets": ["type", "publication_year"], **T}),
        "letter": lambda q: ("search", {"q": q["words"][0][:1 + R.randrange(3)], "limit": 20, "offset": R.randrange(30), **T}),
        "word sort": lambda q: ("search", {"q": max(q["words"], key=len) + " ", "limit": 20, "sort": ["cited_by_count:desc"], **T}),
        "year sort": lambda q: ("search", {"q": max(q["words"], key=len) + " ", "limit": 20, "sort": ["publication_year:desc"], **T}),
        "threshold facets": lambda q: ("search", {"q": text(q), "limit": 20, "rankingScoreThreshold": 0.5, "facets": ["type"], **T}),
        "exact facets": lambda q: ("search", {"q": '"' + " ".join(q["words"][:2]) + '"', "limit": 20, "facets": ["type"], **T}),
        "only filter": lambda q: ("search", {"q": "", "limit": 20, "filter": rules(q), "facets": ["type"], **T}),
        "sort": lambda q: ("search", {"q": text(q), "limit": 20, "sort": ["cited_by_count:desc"], **T}),
        "group": lambda q: ("search", {"q": text(q), "limit": 20, "distinct": "publication_year", **T}),
    }
    return kinds
def duplicate():
    for j in (0,1):
        side=work/('twin'+str(j));side.mkdir()
        copy(str(stores[j]/'data'),str(side/'data'))
        if j==0:stores[2]=side;totals[2]=totals[0]
        else:stores.append(side);totals.append(totals[1])
def trial(kind,lot,turn,sides):
    make=kinds[kind]
    with contextlib.ExitStack() as stack:
        up={j:stack.enter_context(server(j,False,exe if j<2 else exe.replace('/base','/new'))) for j in order.sample(sides,len(sides))}
        log=stack.enter_context(open(out/f'{kind}-{lot}-{turn}.ndjson','w'))
        for i in range(lot*120,(lot+1)*120):
            door,body=make(Q[i]);b=json.dumps(body)
            for j in order.sample(sides,len(sides)):
                client,now,meters,_=up[j];a=now()
                reply=client.send('POST','/indexes/docs/'+door,b)
                z=now()
                r=json.loads(reply);assert 'hits' in r,(body,str(r)[:300])
                for k in ('processingTimeMs','requestUid'):r.pop(k,None)
                digest=hashlib.sha256(json.dumps(r,sort_keys=True).encode()).hexdigest()[:20]
                print(json.dumps([i,j,[v-u for u,v in zip(a,z)],digest]),file=log)
if __name__=='__main__':
    began=time.monotonic();order=random.Random(4)
    prep();duplicate()
    for turn in range(5):
        kinds=requests()
        for kind in ('ask','exact','search','filter','word facets','one word','all words','highlight','sort','letter','facets','ask filter'):
            if 'BORROW' in os.environ and kind not in ('ask','search'):continue
            lots=[0,4,1,2,3,5] if kind=='ask' else range(4)
            for lot in lots:trial(kind,lot,turn,(1,3) if 'BORROW' in os.environ else (0,1,2,3))
            print(turn,kind,round(time.monotonic()-began,1))
    print('complete')
