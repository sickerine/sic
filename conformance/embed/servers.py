"""Compares the vectors of two servers for `huggingFace` embedders, and the answers to searches with them.

    servers.py SIC MEILISEARCH [COUNT] [MODEL[@REVISION[#POOLING]]]...

The first two are the programs. The texts are abstracts of a judged set, long ones included. Each server fetches
the models itself. Prints for each model the largest difference in any number, in vectors made 1 long, the
largest difference in a score, and the seconds each server took to store the documents.
"""
import http.client
import json
import os
import re
import sys
import tempfile
import time

import numpy as np

from sets import load, texts

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from engine import Engine


def ask(engine, method, path, body=None):
    engine.line.request(method, path, None if body is None else json.dumps(body).encode(), {'Content-Type': 'application/json'})
    return json.load(engine.line.getresponse())


def finish(engine, task):
    while True:
        now = ask(engine, 'GET', f"/tasks/{task['taskUid']}")
        if now['status'] in ('succeeded', 'failed'):
            return now
        time.sleep(0.05)


def run(binary, folder, embedder, documents, questions):
    engine = Engine(binary, folder)
    engine.line = http.client.HTTPConnection('127.0.0.1', engine.port)
    try:
        done = finish(engine, ask(engine, 'PATCH', '/indexes/a/settings', {'embedders': {'m': embedder}}))
        if done['error']:
            return done['error']['message']
        began = time.monotonic()
        done = finish(engine, ask(engine, 'POST', '/indexes/a/documents', documents))
        took = time.monotonic() - began
        if done['error']:
            return done['error']['message']
        rows = ask(engine, 'POST', '/indexes/a/documents/fetch', {'retrieveVectors': True, 'limit': len(documents), 'fields': ['id', '_vectors']})['results']
        found = [ask(engine, 'POST', '/indexes/a/search', {'q': q, 'hybrid': {'embedder': 'm', 'semanticRatio': 1}, 'limit': 10, 'showRankingScore': True, 'attributesToRetrieve': ['id']})['hits'] for q in questions]
        return {row['id']: np.array(row['_vectors']['m']['embeddings'], 'f8') for row in rows}, found, took
    finally:
        engine.stop()


def main():
    programs, rest = sys.argv[1:3], sys.argv[3:]
    count = int(rest.pop(0)) if rest and rest[0].isdigit() else 200
    judged = load('scifact')
    documents = [{'id': i, 'text': text} for i, text in enumerate(sorted(texts(judged), key=len)[::-max(1, len(texts(judged)) // count)][:count])]
    questions = judged['query'][:20]
    for name in rest or ['']:
        model, revision, pooling = re.fullmatch(r'([^@#]*)(?:@([^#]*))?(?:#(.*))?', name).groups()
        embedder = {'source': 'huggingFace', 'documentTemplate': '{{doc.text}}', 'documentTemplateMaxBytes': 100000}
        embedder |= {k: v for k, v in (('model', model), ('revision', revision), ('pooling', pooling)) if v}
        got = []
        for program in programs:
            with tempfile.TemporaryDirectory() as folder:
                got.append(run(program, folder, embedder, documents, questions))
        if any(isinstance(g, str) for g in got):
            print(name or 'default', *(g if isinstance(g, str) else 'worked' for g in got), sep='\n  ', flush=True)
            continue
        (a, hits, ours), (b, others, theirs) = got
        unit = lambda v: v / np.linalg.norm(v)
        apart = max(np.abs(unit(a[i]) - unit(b[i])).max() for i in a)
        longer = max(abs(np.linalg.norm(a[i]) / np.linalg.norm(b[i]) - 1) for i in a)
        scores = max(abs(x['_rankingScore'] - y['_rankingScore']) for h, o in zip(hits, others) for x, y in zip(h, o))
        same = sum([x['id'] for x in h] == [y['id'] for y in o] for h, o in zip(hits, others))
        print(f'{name or "default"}: {len(a)} vectors, {apart:.2e} apart, lengths {longer:.2e}, scores {scores:.2e}, {same} of {len(hits)} answers in the same order, {ours:.1f} s and {theirs:.1f} s', flush=True)


if __name__ == '__main__':
    main()
