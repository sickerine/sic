#!/usr/bin/env python3
"""Trace just four searches on a private copy, before and after warming the cut choices. No times."""
import argparse, collections, json, signal, sys, tempfile, time
from pathlib import Path
from bench import start, stop
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'conformance/versions'))
from common import copy

def summarize(lines):
    words=collections.defaultdict(set)
    for line in lines:
        if line.startswith('D35 W '):
            _,_,off,n,piece,w=line.strip().split()
            words[off,n].add((piece,w))
    def word(off,n):
        return '/'.join('%s.%s.%s'%(w,piece,n) for piece,w in sorted(words[off,n])) or '?'+off+'.'+n
    stage='settled'
    calls=collections.defaultdict(collections.Counter)
    seen=set()
    for line in lines:
        if not line.startswith('D35 '):continue
        _,op,*args=line.strip().split()
        if op=='S':
            stage=args[0]
            continue
        key=word(*args[:2])
        if op=='P':key+=' + '+word(*args[2:4])
        row=calls[stage+' '+key]
        label={'B':'block','W':'open','P':'check_pair','M':'bitmap','I':'ids','L':'lookups'}[op]
        row[label]+=1
        if op=='L':row['tested_ids']+=int(args[2])
        if op in ('B','P'):
            tag=(op,*args)
            if tag in seen:row['repeat_'+label]+=1
            seen.add(tag)
    assert calls and any('block' in row for row in calls.values())
    return dict(calls)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for arg in ('server','store','questions','out'):ap.add_argument(arg,type=Path)
    args=ap.parse_args()
    store=args.store.resolve()
    if (store/'data').is_dir() and not (store/'VERSION').exists():store/='data'
    questions=json.loads(args.questions.read_text())
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(1))
    signal.signal(signal.SIGALRM,lambda *_:sys.exit('trace took over 4 minutes'))
    signal.alarm(240)
    result=[]
    with tempfile.TemporaryDirectory(dir=store.parent) as folder:
        copy(store,folder+'/data')
        process,client,_=start(str(args.server.resolve()),folder,'--log-level','ERROR')
        try:
            settings=dict(searchCutoffMs=60000,rankingRules=None,pagination=None,prefixSearch='disabled',typoTolerance={'enabled':False})
            client.wait(client.ask('PATCH','/indexes/docs/settings',json.dumps(settings))['taskUid'])
            if questions:
                for q in questions:
                    b=json.dumps(dict(q=q,limit=10,attributesToRetrieve=['id'],showRankingScore=True))
                    row={'q':q}
                    for part in ['first','warm']:
                        trace=Path(folder)/'walk.txt'
                        trace.unlink(missing_ok=True)
                        r=client.ask('POST','/indexes/docs/search',b)
                        for _ in range(100):
                            if trace.exists():break
                            time.sleep(.02)
                        row[part]=summarize(trace.read_text().splitlines())
                        answer=[r['estimatedTotalHits'],r['hits']]
                        if part=='first':row['answer']=answer
                        else:assert answer==row['answer']
                    result.append(row)
                    args.out.write_text(json.dumps(result))
                    print(q,row['answer'][0],flush=True)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGTERM,signal.SIG_IGN)
            stop(process)
if __name__=='__main__':main()
