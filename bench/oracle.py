import re
from collections import Counter
from gone import *
clean=work.parent/'clean'
def prepare():
    clean.mkdir();dst=clean/'papers';dst.mkdir()
    n=0;queries=[];seen={tuple(q['words'][:2]) for q in Q}
    for src in sorted((work/'papers').glob('*.ndjson.gz')):
        with gzip.open(src,'rb') as f,gzip.open(dst/src.name,'wb',compresslevel=1) as g:
            for line in f:
                n+=1
                if n%60==0: continue
                g.write(line)
                if n%5053==0 and len(queries)<1000:
                    title=json.loads(line).get('title') or ''
                    words=re.findall('[a-z]{3,}',title.lower())[:5]
                    if len(words)>=3 and tuple(words[:2]) not in seen:
                        queries.append(words);seen.add(tuple(words[:2]))
    print('fresh',n,len(queries))
    assert n==totals[0] and len(queries)==1000
    (out/'questions.json').write_text(json.dumps(queries))
@contextlib.contextmanager
def running(folder):
    p,c,_=bench.start(exe,str(folder),'--experimental-ask','--log-level','ERROR')
    try:
        c.wait(c.ask("PATCH","/indexes/docs/settings",json.dumps({"rankingRules":None,"typoTolerance":None,"prefixSearch":None,"pagination":{"maxTotalHits":11000000},"faceting":None}))["taskUid"])
        assert size(c)==totals[1]
        yield c
    finally:bench.stop(p)
def compare():
    q=json.loads((out/'questions.json').read_text())
    counts=Counter()
    with (out/'oracle.ndjson').open('w') as log:
        for turn in (0,1):
            with running(stores[1]) as masked,running(clean/'store') as bare:
                clients=[masked,bare]
                for i in (range(len(q)) if not turn else reversed(range(len(q)))):
                    words=q[i];w=words[0]
                    for kind,door,body in [('frequency','ask',dict(q=w,limit=0,wordForms=False)),('phrase','search',dict(q='"'+' '.join(words[:2])+'"',limit=20)),('score','ask',dict(q=' '.join(words),limit=10,wordForms=False))]:
                        body.update(attributesToRetrieve=['id'],showRankingScore=True)
                        found=[None,None]
                        for j in ((i+turn)%2,1-(i+turn)%2):
                            r=clients[j].ask('POST','/indexes/docs/'+door,json.dumps(body))
                            assert 'hits' in r and 'estimatedTotalHits' in r,(body,str(r)[:350])
                            for k in ('processingTimeMs','requestUid'):r.pop(k,None)
                            found[j]=r
                        a,b=found;counts[kind]+=1
                        if a!=b:
                            counts['different '+kind]+=1
                            if a['estimatedTotalHits']!=b['estimatedTotalHits']:counts['totals '+kind]+=1
                        print(json.dumps([turn,i,kind,a['estimatedTotalHits'],b['estimatedTotalHits'],hashlib.sha256(json.dumps(a,sort_keys=True).encode()).hexdigest(),found if a!=b else None]),file=log)
                    if i%100==0:print(turn,i,counts,flush=True)
    print('complete',counts)
if sys.argv[1]=='prepare':prepare()
else:prep(); compare()
