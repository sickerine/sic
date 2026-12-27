"""Kill a server that runs the built-in model, or fill its disk, while it makes vectors and joins segments.

    broken.py SIC MODEL FILE [--rounds N] [--seed N] [--disk FOLDER]

MODEL is the prepared file of the model. FILE has a document with an `id` and a `title` per line. FOLDER is a
small file system with nothing else on it. Every round adds, changes and deletes documents. Without a disk the
server is killed at random moments of that and started again. With one, all but a few bytes are taken first,
and what then fails is sent again once there's room. In the end every document has to be as it was sent last,
have a vector, and that has to be nearly the one that the model makes of it again.
"""
import argparse
import json
from pathlib import Path
import random
import shutil
import signal
import sys
from tempfile import TemporaryDirectory
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tasks'))
from both import Server
from full import Disk

INDEX = '/indexes/a'


def look(server, want, r):
    wrong = []
    got = {d['id']: d for d in server.ask('GET', INDEX + '/documents?limit=1000000')[1]['results']}
    if got != want:
        odd = [i for i in got.keys() | want.keys() if got.get(i) != want.get(i)]
        wrong.append(f'{len(odd)} documents are missing or different, such as {odd[:3]}')
    stats = server.ask('GET', INDEX + '/stats')[1]
    if stats['numberOfEmbeddedDocuments'] != len(want) or stats['numberOfEmbeddings'] != len(want):
        wrong.append(f'{len(want)} documents, but {stats}')
    lost = 0
    for i in r.sample(sorted(want), min(40, len(want))):
        vector = server.ask('GET', f'{INDEX}/documents/{i}?retrieveVectors=true')[1]['_vectors']['m']['embeddings'][0]
        q = dict(vector=vector, limit=1, hybrid=dict(embedder='m', semanticRatio=1), showRankingScore=True)
        # Many titles are almost the same, so another may come first without the filter.
        for only in ({}, dict(filter=f'id = "{i}"')):
            hits = server.ask('POST', INDEX + '/search', dict(q, **only))[1].get('hits', [])
            lost += not hits or hits[0]['_rankingScore'] < .98
    if lost:
        wrong.append(f'{lost} of 80 searches by the vector of a document fail')
    return wrong


def requests(r, docs, want):
    """Changes for one round, and what the documents are afterwards."""
    now = dict(want)
    for _ in range(r.randrange(1, 4)):
        kind = r.random()
        if kind < .2 and now:
            ids = r.sample(sorted(now), len(now) // 10)
            for i in ids:
                del now[i]
            yield 'POST', INDEX + '/documents/delete-batch', ids, dict(now)
        else:
            some = r.sample(docs, r.choice([1, 5, 200, 800]))
            if kind < .5:
                # Other titles for documents that may be there.
                some = [dict(a, title=b['title']) for a, b in zip(some, r.sample(docs, len(some)))]
            now.update((d['id'], d) for d in some)
            yield 'POST', INDEX + '/documents', some, dict(now)


def run(a):
    r = random.Random(a.seed)
    with open(a.file) as f:
        docs = [{k: d[k] for k in ('id', 'title')} for d in (json.loads(x) for x, _ in zip(f, range(4000))) if d.get('title')]
    disk = Disk(a.disk) if a.disk else None
    more = ['--max-indexing-threads', '4']
    with TemporaryDirectory(dir=a.disk) as folder:
        folder = Path(folder)
        (folder / 'data/models').mkdir(parents=True)
        shutil.copy(a.model, folder / 'data/models')
        server = Server(a.sic, folder, *more)
        server.ask('PATCH', INDEX + '/settings', dict(filterableAttributes=['id'], embedders=dict(m=dict(source='builtIn', documentTemplate='{{doc.title}}'))))
        server.settle()
        want, bad, kills, refused, full = {}, 0, 0, 0, 0
        for n in range(a.rounds):
            wrong = []
            for method, route, body, after in list(requests(r, docs, want)):
                free = None
                if disk:
                    free = r.choice([0, 1 << 16, 1 << 17, 3 << 16, 1 << 18, 3 << 17, 1 << 19, 1 << 20])
                    disk.leave(free)
                status, reply = server.ask(method, route, body)
                if not disk:
                    if status != 202:
                        wrong.append(f'{status} {reply}')
                    want = after
                    if r.random() < .6:
                        time.sleep(r.random() * r.choice([.05, .5, 3]))
                        server.stop(signal.SIGKILL)
                        kills += 1
                        server.start()
                    continue
                if status == 202:
                    uid, until = reply['taskUid'], time.monotonic() + 4
                    while time.monotonic() < until and server.busy():
                        time.sleep(.02)
                    # Joining goes on without room, or waits for it.
                    time.sleep(r.random())
                    disk.empty()
                    server.settle()
                    t = server.ask('GET', f'/tasks/{uid}')[1]
                    code = (t['error'] or {}).get('code')
                    status = t['status']
                else:
                    disk.empty()
                    refused += 1
                    # The disk is full for uploads too, and Meilisearch calls that so.
                    code = 'no_space_left_on_device' if 'No space left' in reply['message'] else f"{reply['code']}: {reply['message']}"
                if status != 'succeeded':
                    full += isinstance(status, str)
                    if code != 'no_space_left_on_device':
                        wrong.append(f'with {free} bytes free it is {status} {code}')
                    wrong += look(server, want, r)
                    server.ask(method, route, body)
                    server.settle()
                want = after
            server.settle()
            time.sleep(r.random() * 2)
            wrong += look(server, want, r)
            server.stop(signal.SIGKILL)
            server.start()
            wrong += [f'after a kill: {x}' for x in look(server, want, r)]
            failed = server.ask('GET', '/tasks?statuses=failed')[1]['total']
            if failed and not disk:
                wrong.append(f'{failed} tasks failed')
            print(n, len(want), 'documents', f'{refused} refused and {full} failed without room' if disk else f'{kills} kills', *wrong, flush=True)
            bad += bool(wrong)
        server.stop()
    print(f'{a.rounds} rounds, {bad} wrong')
    sys.exit(bad > 0)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('sic', type=Path)
    p.add_argument('model', type=Path)
    p.add_argument('file', type=Path)
    p.add_argument('--rounds', type=int, default=10)
    p.add_argument('--seed', type=int, default=1)
    p.add_argument('--disk')
    a = p.parse_args()
    a.sic = a.sic.resolve()
    run(a)
