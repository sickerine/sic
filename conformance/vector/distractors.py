"""Refit keyword search with additional unjudged documents in vector row order."""
import argparse
from collections import Counter
from itertools import chain, islice
import json
from pathlib import Path
import sys
import numpy as np
from reference import server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'embed'))
from sets import load, texts


def batches(args,dataset,size=8192):
    with open(args.input) as f:
        extra = (json.loads(line) for line in islice(f,args.limit))
        stream = chain(texts(dataset), extra)
        n = 0
        while batch := list(islice(stream,size)):
            yield n,batch
            n += len(batch)
    assert n == len(dataset['title']) + args.limit


def keyword(args,dataset):
    import orjson
    with server(args.meili,args.output.parent) as (call,task,_):
        route = '/indexes/records'
        for start,batch in batches(args,dataset,49152):
            data = [{'id':start+i,'text':text} for i,text in enumerate(batch)]
            result = task(route+'/documents?primaryKey=id',orjson.dumps(data))
            assert result['status']=='succeeded',result
            print(start+len(data),flush=True)
        return search(call,dataset,args.limit)


def search(call,dataset,extra):
    route = '/indexes/records'
    assert call(route+'/stats')['numberOfDocuments']==len(dataset['title'])+extra
    ids = np.full((len(dataset['query']),100),-1,dtype='i4')
    scores = np.full(ids.shape,-1e9,dtype='f8')
    for i,text in enumerate(dataset['query']):
        result = call(route+'/search',dict(q=text,limit=101,showRankingScore=True,attributesToRetrieve=['id']))
        hits = [h for h in result['hits'] if h['id']!=dataset['skip'][i]]
        for j,hit in enumerate(hits[:100]):
            ids[i,j],scores[i,j] = hit['id'],hit['_rankingScore']
    return ids,scores


def bm25(args,dataset):
    # Only query terms need postings. Keep every token in the length statistics.
    import bm25s
    import Stemmer
    from scipy.sparse import csr_matrix, vstack
    from bm25s.selection import topk
    from bm25s.scoring import _score_tfc_lucene, _score_idf_lucene
    def tokens(batch):
        return bm25s.tokenize(batch,stopwords='en',stemmer=Stemmer.Stemmer('english'),
                              show_progress=False,return_ids=False)
    questions = tokens(dataset['query'])
    vocabulary = sorted(set(chain.from_iterable(questions)))
    vocab = {word:i for i,word in enumerate(vocabulary)}
    lengths = []
    blocks = []
    for start,batch in batches(args,dataset):
        indices, counts, pointers = [],[],[0]
        for row in tokens(batch):
            lengths.append(len(row))
            entries = Counter(vocab[w] for w in row if w in vocab)
            indices.extend(entries)
            counts.extend(entries.values())
            pointers.append(len(indices))
        blocks.append(csr_matrix((np.asarray(counts,'f4'),indices,pointers),shape=(len(batch),len(vocab))))
        if start%81920 == 0:
            print(start,flush=True)
    postings = vstack(blocks).tocsc()
    lengths = np.array(lengths)
    weights = np.array([_score_idf_lucene(int(df),len(lengths)) for df in np.diff(postings.indptr)],dtype="f4")
    postings.data[:] = _score_tfc_lucene(postings.data,lengths[postings.indices],lengths.mean(),
                                         1.2,.75)*np.repeat(weights,np.diff(postings.indptr))
    ids,values = [],[]
    for i,question in enumerate(questions):
        scores = np.zeros(len(lengths),'f4')
        for word in question:
            j = vocab[word]
            section = slice(*postings.indptr[j:j+2])
            scores[postings.indices[section]] += postings.data[section]
        _,top = topk(scores,1000,backend="numpy")
        if dataset['skip'][i] is not None:
            scores[dataset['skip'][i]] = -1e9
        best = top[np.argsort(-scores[top],kind='stable')]
        ids.append(best)
        values.append(np.where(scores[best]>0,scores[best],-1e9))
    return np.asarray(ids),np.asarray(values)


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('output',type=Path)
    p.add_argument('--limit',type=int,default=1000000)
    p.add_argument('--meili',type=Path)
    p.add_argument('dataset')
    p.add_argument('input',type=Path)
    a = p.parse_args()
    i,s = (keyword if a.meili else bm25)(a,load(a.dataset))
    np.savez(a.output,i=i,s=s,count=a.limit)
