"""Compare the flags for a materialized vector after each real HTTP transition."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import subprocess
import sys
from threading import Thread
from reference import server


class Local(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        result = b'{"vec":[1,0]}'
        self.send_response(401 if 'reject' in data['text'] else 200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(result)))
        self.end_headers()
        self.wfile.write(result)


names = ['userProvided', 'regenerate', 'documentTemplate', 'renderingError', 'embeddingError']
route = '/indexes/items'


cases, expected = [], []
manual_labels = {'manual', 'manual again', 'opt out', 'opt out change', 'manual third'}


def check(label):
    found = []
    for name in names:
        result = call(route+'/documents/fetch', {'filter': '_vectors.m.'+name+' EXISTS'})
        assert 'results' in result, result
        if any(x['id'] == 1 for x in result['results']):
            found.append(name)
    doc = call(route+'/documents/1?retrieveVectors=true')
    public = doc['_vectors']['m']
    private = public.copy()
    if label not in manual_labels:
        private['generated'] = True
    if label in ('error', 'manual error'):
        private['embeddingError'] = True
    if label == 'missing title':
        private['renderingError'] = True
    cases.append({'materialized': {'_vectors': {'m': private}}})
    expected.append((label, dict(flags=found, vectors=public)))


def settings(**patch):
    result = task(route+'/settings', {'embedders': {'m': patch}}, 'PATCH')
    assert result['status'] == 'succeeded', result


def add(label, **fields):
    result = task(route+'/documents', [dict(id=1, **fields)])
    assert result['status'] == 'succeeded', result
    check(label)


def run():
    call('/experimental-features', {'ignoreEmbedderFailure': True}, 'PATCH')
    settings(source='rest', url=f'http://127.0.0.1:{service.server_port}', dimensions=2,
             request={'text': '{{text}}'}, response={'vec': '{{embedding}}'},
             documentTemplate='{{doc.title}}')
    manual = dict(embeddings=[[0,1]], regenerate=True)
    for field in ['generated','renderingError','embeddingError']:
        bad = dict(id=2, _vectors={'m': dict(manual, **{field: True})})
        result = task(route+'/documents', [bad])
        assert result['error']['code'] == 'invalid_vectors_type', result
    add('manual', title='one', _vectors={'m':manual})
    add('new prompt', title='two')
    add('manual again', title='three', _vectors={'m':manual})
    settings(documentTemplate='Title {{doc.title}}')
    check('template change')
    add('opt out', title='four', _vectors={'m':dict(manual,regenerate=False)})
    settings(documentTemplate='Another {{doc.title}}')
    check('opt out change')
    add('generated', title='five', _vectors={'m':dict(regenerate=True)})
    add('error', title='reject')
    add('recovered', title='valid')
    add('missing title')
    add('reset', title='reset')
    add('manual third', title='six', _vectors={'m':manual})
    add('manual error', title='reject')


with HTTPServer(('127.0.0.1',0), Local) as service:
    thread = Thread(target=service.serve_forever)
    thread.start()
    try:
        with server(sys.argv[2], sys.argv[3], allow_loopback=True) as (call, task, db):
            run()
    finally:
        service.shutdown()
        thread.join()

out = subprocess.check_output([sys.argv[1], 'compare'], input=json.dumps(cases), text=True)
assert len(out.splitlines()) == len(cases)
for line, (label, wanted) in zip(out.splitlines(), expected):
    actual = json.loads(line)
    assert actual == wanted, (label, actual, wanted)
print(len(cases), 'transitions passed, including retrieval and all five filters')
