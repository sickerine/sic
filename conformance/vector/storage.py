"""Compare exact and binary retrieval across an update and both dump formats."""
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tasks'))
from both import Server

INDEX = '/indexes/papers'
ROW = [0.0, -0.0, 1.65, -1.765432187, 1e-12, -2.34e23]


def task(server, method, route, body=None, expected='succeeded'):
    status, result = server.ask(method, route, body)
    assert status == 202, (route, result)
    server.settle()
    reply = server.ask('GET', '/tasks/%d' % result['taskUid'])[1]
    assert reply['status'] == expected, reply
    return reply


def inspect(server):
    status, doc = server.ask('GET', INDEX + '/documents/1?retrieveVectors=true')
    assert status == 200, doc
    rows = doc['_vectors']
    # Compare even the sign of zero and the digits that survive JSON parsing.
    bits = {name: [struct.pack('<6d', *v).hex() for v in field['embeddings']]
            for name, field in rows.items()}
    return doc, bits


def write(server):
    config = dict(source='userProvided', dimensions=len(ROW))
    task(server, 'PATCH', INDEX + '/settings', dict(embedders=dict(e=config, b=config)))
    values = [ROW, list(reversed(ROW))]
    task(server, 'POST', INDEX + '/documents', [dict(id=1, _vectors=dict(e=values, b=ROW))])
    before = inspect(server)
    task(server, 'PATCH', INDEX + '/settings', dict(embedders=dict(b=dict(binaryQuantized=True))))
    after = inspect(server)
    result = task(server, 'PATCH', INDEX + '/settings',
                  dict(embedders=dict(b=dict(binaryQuantized=False))), 'failed')
    task(server, 'PUT', INDEX + '/documents', [dict(id=1, title='new')])
    edited = inspect(server)
    assert edited[1] == after[1]
    dump = task(server, 'POST', '/dumps')['details']['dumpUid']
    return (before, after, result['error']['code'], edited), server.folder / 'dumps' / (dump + '.dump')


def run(reference, sic, work):
    with TemporaryDirectory(dir=work) as folder:
        folder = Path(folder)
        expected = None
        binaries = [reference, sic]
        for i, binary in enumerate(binaries):
            source = Server(binary, folder / str(i))
            try:
                result, dump = write(source)
            finally:
                source.stop()
            if expected is None:
                expected = result
            assert result == expected, (result, expected)
            for j, reader in enumerate(binaries):
                restored = Server(reader, folder / f'{i}-{j}', '--import-dump', str(dump))
                try:
                    restored.settle()
                    got = inspect(restored)
                    assert got == expected[-1], (i, j, got, expected[-1])
                finally:
                    restored.stop()
        print('Exact and binary vectors agree across updates and all four dump imports.')


if __name__ == '__main__':
    run(*(Path(arg).resolve() for arg in sys.argv[1:]))
