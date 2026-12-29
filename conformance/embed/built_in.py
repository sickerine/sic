"""What the built-in models cost, and what they find, asked of the server as a client would.

    built_in.py SIC MODELS [--model english|multilingual] [--threads N] [--bytes N] [--documents N] [--questions N]
                [--cold N] SET...

MODELS is a folder with the prepared models. Every judged set becomes an index with titles and abstracts, once
without and once with vectors. Prints per set how long both took, how many bytes the index has, how long a question
takes, and nDCG@10 by words alone and for several `semanticRatio`s. --bytes is `documentTemplateMaxBytes`, and
--threads how many texts are encoded at a time. --cold asks N more questions, each the first of a server on copies of
the index and the model that nobody has read yet. That needs the copies of macOS, which share their blocks on the
disk but not in memory.
"""
import argparse
import glob
import http.client
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time

import numpy as np

import sets
from score import each

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from engine import Engine

RATIOS = 0.3, 0.5, 0.7, 1.0


class Client:
    def __init__(self, engine):
        self.line = http.client.HTTPConnection('127.0.0.1', engine.port, timeout=600)

    def ask(self, method, path, body=None):
        self.line.request(method, path, None if body is None else json.dumps(body).encode(), {'Content-Type': 'application/json'})
        reply = self.line.getresponse()
        return json.loads(reply.read())

    def run(self, *request):
        """How long a task took, in seconds."""
        uid = self.ask(*request)['taskUid']
        while (task := self.ask('GET', f'/tasks/{uid}'))['status'] in ('enqueued', 'processing'):
            time.sleep(.02)
        if task['status'] != 'succeeded':
            sys.exit(json.dumps(task['error']))
        return float(task['duration'][2:-1].split('M')[-1]) + 60 * float(task['duration'][2:-1].split('M')[0] if 'M' in task['duration'] else 0)

    def search(self, index, question, **more):
        began = time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
        reply = self.ask('POST', f'/indexes/{index}/search', dict(q=question, limit=20, attributesToRetrieve=['id'], **more))
        return [int(h['id']) for h in reply['hits']], 1000 * (time.clock_gettime(time.CLOCK_MONOTONIC_RAW) - began)


def size(folder):
    """The bytes of all indexes, once nothing is joined any more."""
    last = None
    while True:
        now = sum(os.path.getsize(f) for f in glob.glob(folder + '/data/indexes/*/*') if os.path.isfile(f))
        if now == last:
            return now
        last = now
        time.sleep(2)


def cold(sic, folder, questions, **more):
    """The median time of the first question to a server whose files aren't in memory, in milliseconds."""
    times = []
    for question in questions:
        with tempfile.TemporaryDirectory() as copy:
            subprocess.run(['cp', '-cRL', folder + '/data', copy + '/data'], check=True)
            engine = Engine(sic, copy)
            times.append(Client(engine).search('a', question, **more)[1])
            engine.stop()
    return statistics.median(times)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('sic')
    p.add_argument('models')
    p.add_argument('sets', nargs='+')
    p.add_argument('--model', default='english')
    p.add_argument('--threads', default='8')
    p.add_argument('--bytes', type=int, default=2000)
    p.add_argument('--documents', type=int)
    p.add_argument('--questions', type=int)
    p.add_argument('--cold', type=int)
    o = p.parse_args()
    os.environ['BLOOD_THREADS'] = o.threads
    searches = {'words': {}, **{f'{x:g}': dict(hybrid=dict(embedder='m', semanticRatio=x)) for x in RATIOS}}
    means = {name: [] for name in searches}
    for name in o.sets:
        loaded = sets.load(name)
        n = min(o.documents or 1 << 40, len(loaded['title']))
        documents = [dict(id=i, title=loaded['title'][i], abstract=loaded['text'][i]) for i in range(n)]
        with tempfile.TemporaryDirectory() as folder:
            took, bytes_ = {}, {}
            for index in ('plain', 'both'):
                os.makedirs(f'{folder}/{index}/data')
                # Not before: sic takes only an empty folder or its own.
                engine = Engine(o.sic, f'{folder}/{index}', '--max-indexing-threads', o.threads)
                os.symlink(os.path.abspath(o.models), f'{folder}/{index}/data/models')
                client = Client(engine)
                settings = dict(searchableAttributes=['title', 'abstract'], searchCutoffMs=60000)
                if index == 'both':
                    settings['embedders'] = dict(m=dict(source='builtIn', model=o.model, documentTemplate='{{doc.title}} {{doc.abstract}}', documentTemplateMaxBytes=o.bytes))
                client.run('PATCH', '/indexes/a/settings', settings)
                took[index] = sum(client.run('POST', '/indexes/a/documents?primaryKey=id', documents[i:i + 10000]) for i in range(0, n, 10000))
                bytes_[index] = size(f'{folder}/{index}')
                if index == 'plain':
                    engine.stop()
            asked = loaded['query'][:o.questions]
            line = {}
            for way, more in searches.items():
                client.search('a', asked[0], **more)
                got = [client.search('a', q, **more) for q in asked]
                found = [[d for d in ids if d != skip][:10] for (ids, _), skip in zip(got, loaded['skip'])]
                points = each(found, loaded['judged'])[:, 0].mean()
                means[way].append(points)
                line[way] = f'{points:.1f} in {statistics.median(t for _, t in got):.1f} ms'
            engine.stop()
            if o.cold:
                for way in 'words', '0.5':
                    line[way] += f", cold {cold(o.sic, folder + '/both', asked[:o.cold], **searches[way]):.1f} ms"
        print(f'{name}: {n} documents, per 1,000 {1000 * took["plain"] / n:.2f} s without vectors and {1000 * took["both"] / n:.2f} s with; per document '
              f'{bytes_["plain"] / n:.0f} and {bytes_["both"] / n:.0f} bytes; nDCG@10 and median time', line, flush=True)
    print('mean nDCG@10', {way: round(float(np.mean(x)), 1) for way, x in means.items()})


if __name__ == '__main__':
    main()
