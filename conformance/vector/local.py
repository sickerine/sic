"""Exercise builtIn search, regeneration, updates and portability on a real model."""
import json
from pathlib import Path
import shutil
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

from storage import INDEX, Server, task

QUERY = dict(hybrid=dict(embedder='local', semanticRatio=1), limit=4)
TITLE = 'The moon orbits the Earth'
GIVEN = [1.0, -0.0] + [0.0] * 382


def get(server, url, body=None):
    status, reply = server.ask('GET' if body is None else 'POST', INDEX + url, body)
    assert status == 200, (url, reply)
    return reply


def read(server, number):
    doc = get(server, f'/documents/{number}?retrieveVectors=true')
    return doc['_vectors']['local']


def check(server):
    assert get(server, '/settings')['embedders']['local']['source'] == 'builtIn'
    assert '_vectors' not in get(server, '/documents/1')
    assert read(server, 3) == dict(regenerate=False, embeddings=[GIVEN])
    first = read(server, 1)
    assert first['regenerate'] and len(first['embeddings'][0]) == 384
    assert read(server, 2) == first
    hits = get(server, '/similar', dict(id='1', embedder='local', limit=1))['hits']
    assert [x['id'] for x in hits] == [2], hits
    hits = get(server, '/search', dict(**QUERY, vector=first['embeddings'][0],
                                       retrieveVectors=True, filter='id != 1'))['hits']
    assert hits[0]['id'] == 2 and all(x['id'] != 1 for x in hits)
    assert hits[0]['_vectors']['local'] == first
    return first


def run(binary, folder, model=None):
    with TemporaryDirectory(dir=folder) as work:
        work = Path(work)
        original = work / 'original'
        cache = original / 'data/models'
        if model:
            cache.mkdir(parents=True)
            shutil.copy(model, cache)
        server = Server(binary, original)
        try:
            config = dict(source='builtIn', documentTemplate='{{ doc.title }}')
            task(server, 'PATCH', INDEX + '/settings',
                 dict(embedders=dict(local=config), filterableAttributes=['id']))
            docs = [dict(id=1, title=TITLE), dict(id=2, title=TITLE),
                    dict(id=3, title='Manual', _vectors=dict(local=GIVEN))]
            docs += [dict(id=i, title=f'Recipe for apple pie number {i}') for i in range(4, 101)]
            task(server, 'POST', INDEX + '/documents', docs)
            before = check(server)
            for n in (1, 20, 100):
                start = perf_counter()
                rows = get(server, f'/documents?retrieveVectors=true&limit={n}')['results']
                assert len(rows) == n and rows[0]['_vectors']['local'] == before
                print(f'{n} documents with vectors in {(perf_counter() - start)*1000:.1f} ms')
            task(server, 'PUT', INDEX + '/documents', [dict(id=1, other=4)])
            assert check(server) == before
            task(server, 'PUT', INDEX + '/documents', [dict(id=1, title='A loaf of bread')])
            assert read(server, 1) != before
            task(server, 'PUT', INDEX + '/documents', [dict(id=1, title=TITLE)])
            assert check(server) == before
            uid = task(server, 'POST', '/dumps')['details']['dumpUid']
            dump = original / 'dumps' / (uid + '.dump')
            with tarfile.open(dump) as archive:
                part = next(p for p in archive if p.name.endswith('/documents.jsonl'))
                rows = {doc['id']: doc['_vectors']['local']
                        for doc in map(json.loads, archive.extractfile(part))}
                assert rows[1] == dict(regenerate=True)
                assert rows[3] == dict(regenerate=False, embeddings=[GIVEN])
            task(server, 'POST', '/snapshots')
            snap = next((original / 'snapshots').glob('*.snapshot'))
            with tarfile.open(snap) as archive:
                paths = archive.getnames()
                assert any(path.endswith('.part') for path in paths)
                assert not any(path.endswith('.model') for path in paths)
            clock = "{{ doc.title }} {{ 'now' | date: '%s' }}"
            task(server, 'PATCH', INDEX + '/settings',
                 dict(embedders=dict(local=dict(documentTemplate=clock))))
            stamped = read(server, 1)
            assert stamped != before
            sleep(1.05)
            assert read(server, 1) == stamped
            task(server, 'PATCH', INDEX + '/settings', dict(embedders=dict(local=None)))
            assert get(server, '/settings')['embedders'] == {}
        finally:
            server.stop()
        for kind, file in [('dump', dump), ('snapshot', snap)]:
            dest = work / kind
            shutil.copytree(cache, dest / 'data/models')
            restored = Server(binary, dest, '--import-' + kind, str(file))
            try:
                restored.settle()
                assert check(restored) == before
            finally:
                restored.stop()
        print('Local vectors survived updates, a dump and a snapshot.')


if __name__ == '__main__':
    run(*(Path(arg).resolve() for arg in sys.argv[1:]))
