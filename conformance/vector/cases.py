"""Compare the vector package's JSON answers to Meilisearch over HTTP."""
import json
import subprocess
import sys
from reference import server

sic, binary, work = sys.argv[1:]
manual = dict(source='userProvided', dimensions=3)
rest = dict(source='rest', dimensions=3, url='http://127.0.0.1:1/embed',
            request={'input': '{{text}}'}, response={'data': '{{embedding}}'})
settings = [
    dict(bad=True), dict(source='invalid'), dict(source=42), dict(model=3), dict(apiKey=3),
    dict(dimensions='2'), dict(dimensions=-1), dict(binaryQuantized=1),
    dict(documentTemplateMaxBytes=-2), dict(documentTemplate=2), dict(url=2),
    dict(distribution={}), dict(distribution=dict(mean=0.2)),
    dict(distribution=dict(mean=.2, sigma='x')), dict(distribution=dict(mean=.2,sigma=.5,extra=1)),
    dict(model='text-embedding-ada-002',dimensions=1536), dict(source='userProvided',dimensions=1.1),
    dict(source='composite'), dict(indexingFragments={}), dict(pooling='x'),
    dict(rest, headers={'X-Test':3}), dict(source='openAi',documentTemplate='{{doc.title: {{doc.overview}}'),
    dict(rest, request={'input': ['{{text}}', '{{..}}', '{{..}}']}),
    dict(rest, request={'input': ['42','{{..}}']}),
    dict(rest, request={'input': {'repeat':'{{..}}'}}),
    dict(rest, request={'input': ['{{text}}','42','{{..}}']}),
    dict(rest, request={'input': [{'input':['{{text}}','{{..}}']},'{{..}}']}),
    dict(rest, request={'input':['{{text}}','{{..}}'],'data':['42','{{..}}']}),
    dict(rest, response={'output':['{{embedding}}','{{..}}'],'data':'{{embedding}}'}),
    {}, manual, dict(manual, binaryQuantized=False), dict(manual, binaryQuantized=True),
    dict(manual, documentTemplate='{{doc.name}}'), dict(source='userProvided'),
    dict(manual, dimensions=0), dict(manual, distribution=dict(mean=2, sigma=1)),
    dict(manual, distribution=dict(mean=.5, sigma=0)), dict(source='ollama'),
    dict(source='openAi', model='bad'), dict(source='openAi', revision='42'),
    dict(model='text-embedding-ada-002', dimensions=128),
    dict(model='text-embedding-3-small', dimensions=1600),
    dict(source='openAi', documentTemplateMaxBytes=0), dict(source='rest'), rest,
    dict(rest, url='kefir'), dict(rest, request={}), dict(rest, response={}),
    dict(rest, request=['{{text}}', '{{..}}']),
    dict(rest, response=['{{embedding}}', '{{..}}']),
    dict(rest, request={'a': '{{text}}', 'b': '{{text}}'}),
    dict(rest, request={'a': ['{{..}}', '{{text}}']}),
    dict(rest, request=['{{text}}', '{{..}}'], response=['{{embedding}}', '{{..}}']),
]
cases = [dict(settings=c) for c in settings]
movies = [[.8,.4,-.5],[.6,.8,-.2],[.1,.6,.8],[.7,.7,-.4],[-.5,.3,.85]]
vectors = [[1,0,0],[0,0,0],[-1,0,0],[0,-1,0],[1,1,-1],[[0,1,-1],[1,0,0]],None]
for binary_mode in (False, True):
    config = dict(manual, binaryQuantized=binary_mode)
    for query in ([1,0,0], [0,0,0], 5):
        cases.append(dict(settings=config, vectors=vectors, query=query))
cases.append(dict(settings=manual, vectors=movies, query=4))
for dist in (None, dict(mean=.998, sigma=.01)):
    c = dict(manual, dimensions=2)
    if dist:
        c.update(distribution=dist)
    cases.append(dict(settings=c, vectors=[[1,3],[1,2],[2,3]], query=[1,1]))
for ratio in (.2, .5, .8):
    cases.append(dict(settings=dict(manual, dimensions=2), vectors=[[-1,0],[-1,-1],[1,1],[1,0]],
                      query=[1,1], ratio=ratio))
cases.append(dict(settings=manual, vectors=[[1,2]], query=[1,1,1]))
cases.append(dict(settings=manual, vectors=[{'embeddings': [1,2,3]}], query=[1,1,1]))


def error(result, name):
    obj = result.get('error') or result
    return dict(code=obj['code'], message=obj['message'].removeprefix('Index `%s`: ' % name))


def reference(case, name):
    route = '/indexes/'+name
    result = task(route+'/settings', {'embedders': {'m': case['settings']}}, 'PATCH')
    if result.get('status') != 'succeeded':
        return error(result, name)
    if 'vectors' not in case:
        return call(route+'/settings')['embedders']['m']
    docs = [{'id': i, '_vectors': {'m': v}} for i,v in enumerate(case['vectors'])]
    if 'ratio' in case:
        names = ['Captain Planet', 'Captain Marvel', 'Some Captain at least', 'Irrelevant Capitaine']
        for doc, title in zip(docs, names):
            doc['title'] = title
    result = task(route+'/documents', docs)
    if result.get('status') != 'succeeded':
        return error(result, name)
    query = case['query']
    options = dict(retrieveVectors=True, showRankingScore=True)
    if 'ratio' in case:
        options['q'] = 'Captain Marvel'
        keyword = call(route+'/search', options)
        case['words'] = [dict(id=h['id'], score=h['_rankingScore']) for h in keyword['hits']]
    if isinstance(query, int):
        result = call(route+'/similar', dict(options, id=query, embedder='m'))
    else:
        result = call(route+'/search', dict(options, vector=query, hybrid=dict(embedder='m', semanticRatio=case.get("ratio", 1))))
    hits = [dict(id=h['id'], score=h['_rankingScore'], vectors=h['_vectors']['m']) for h in result['hits']]
    if 'ratio' in case:
        return dict(hits=hits, count=result['semanticHitCount'])
    return hits


def same(a,b):
    if isinstance(a, dict) and 'hits' in a:
        return a['count'] == b['count'] and same(a['hits'], b['hits'])
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(x['id'] == y['id'] and x['vectors'] == y['vectors']
            and abs(x['score']-y['score']) < 1e-7 for x,y in zip(a,b))
    return a == b


with server(binary, work) as (call, task, db):
    expected = [reference(case, 'case%d' % i) for i,case in enumerate(cases)]
lines = subprocess.check_output([sic, 'compare'], input=json.dumps(cases), text=True).splitlines()
assert len(lines) == len(cases)
failed = 0
for i, line in enumerate(lines):
    actual = json.loads(line)
    if not same(actual, expected[i]):
        print(i, 'expected', expected[i], 'got', actual)
        failed += 1
print(len(cases)-failed, 'passed of', len(cases))
sys.exit(bool(failed))
