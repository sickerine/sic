"""Exercise actual POSTs from the release fixture, without any external services."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import subprocess
import sys
from threading import Thread

calls = []


class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert self.headers['Authorization'] == 'Bearer test-only'
        assert self.headers['Content-Type'].startswith('application/json')
        if self.path == '/rest':
            assert self.headers['X-Test'] == 'yes'
            prompts = [item['text'] for item in body['inputs']]
        elif self.path == '/api/embeddings':
            assert body['model'] == 'fake'
            prompts = [body['prompt']]
        else:
            assert self.path in ['/openAi', '/api/embed']
            assert body['model'] == ('fake' if self.path == '/api/embed' else 'text-embedding-3-small')
            if self.path == '/openAi':
                assert body['dimensions'] == 2
            prompts = body['input']
        calls.append((self.path, prompts))
        if prompts in (['limited'], ['unauthorized']):
            self.send_response(429 if prompts == ['limited'] else 401)
            self.send_header('Content-Length', '0')
            self.send_header('Retry-After', '0')
            self.end_headers()
            return
        rows = [[0 if p == 'test' else int(p.split('"')[1]), -1] for p in prompts]
        result = {'/rest': {'results': [{'vec': v} for v in rows]},
                  '/openAi': {'data': [{'embedding': v} for v in rows]},
                  '/api/embed': {'embeddings': rows}, '/api/embeddings': {'embedding': rows[0]}}
        code = {1: 429, 2: 503}.get(len(calls), 200)
        data = json.dumps(result[self.path] if code == 200 else {}).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        if code != 200:
            self.send_header('Retry-After', '0')
        self.end_headers()
        self.wfile.write(data)


HTTPServer.request_queue_size = 64
with HTTPServer(('127.0.0.1', 0), Fake) as service:
    thread = Thread(target=service.serve_forever)
    thread.start()
    try:
        result = subprocess.check_output([sys.argv[1], 'loopback', str(service.server_port)],
                                         timeout=20, text=True)
    finally:
        service.shutdown()
        thread.join()
    assert [json.loads(line) for line in result.splitlines()] == [[[i, -1] for i in range(12)]] * 4
    assert calls[:3] == [('/rest', ['test'])]*3
    assert calls[3:6] == [('/rest', ['limited'])]*2 + [('/rest', ['unauthorized'])]
    for path in ['/rest', '/openAi', '/api/embed']:
        assert sorted(len(p) for route,p in calls[6:] if route == path) == [2,10]
    assert [len(p) for route,p in calls if route == '/api/embeddings'] == [1]*12
    print('Four endpoint variants, discovery, 429 and 503 retries, headers, order and batches passed')
