"""Compares filters on `_vectors`, with embeddings of users and of a small service that this starts.

    python3 conformance/filter/vectors.py FILTER_TOOL MEILISEARCH [ROUNDS] [DOCUMENTS] [FILTERS] [SEED]
"""
import http.server
import json
import random
import sys
import tempfile
import threading

import both
from reference import Reference


class Service(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        body = b'{"v":[1.0,0.5]}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads, request_queue_size = True, 256

    def handle_error(self, *_):
        """Meilisearch closes connections early."""


def main():
    tool, binary = sys.argv[1:3]
    rounds, count, filters, seed = [int(x) for x in sys.argv[3:]] + [4, 300, 500, 1][len(sys.argv) - 3:]
    service = Server(("127.0.0.1", 0), Service)
    threading.Thread(target=service.serve_forever, daemon=True).start()
    rest = {"source": "rest", "url": f"http://127.0.0.1:{service.server_port}", "dimensions": 2, "response": {"v": "{{embedding}}"}}
    known = {
        "hand": {"source": "userProvided", "dimensions": 2},
        "bits": {"source": "userProvided", "dimensions": 3, "binaryQuantized": True},
        "text": {**rest, "request": {"text": "{{text}}"}, "documentTemplate": "{{doc.s}}"},
        "parts": {**rest, "request": "{{fragment}}", "indexingFragments": {k: {"value": {"text": "{{doc.%s}}" % k}} for k in ("first", "second")}, "searchFragments": {"q": {"value": {"text": "{{q}}"}}}},
    }
    checked = refused = wrong = 0
    for n in range(rounds):
        r = random.Random(seed * 1000 + n)
        settings = {"filterableAttributes": r.choice([["n"], ["*"], ["n", "_vectors"], ["n", "s"]]), "embedders": {k: known[k] for k in r.sample(list(known), r.choice([0, 1, 2, 4]))}}
        batches = [[document(r, k, settings["embedders"], i > 0) for k in r.sample(range(count), size)] for i, size in enumerate([count] if n % 2 else [count, count // 5, count // 5])]
        with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
            b = both.Both(tool, m, dir, settings, batches, ours=lambda d: stored(d, settings["embedders"]))
            questions = [{"filter": tree(r, list(settings["embedders"]))} for _ in range(filters)]
            for q, a in zip(questions, b.ask(questions)):
                ours = json.loads(a)
                status, theirs = m.call("POST", "/indexes/i/documents/fetch", {"fields": ["id"], "limit": 1000000, **q})
                checked += 1
                if status != 200:
                    refused += 1
                    same = ours.get("message") == theirs["message"].replace("Index `i`: ", "", 1)
                else:
                    theirs = sorted(str(d["id"]) for d in theirs["results"])
                    same = "keys" in ours and sorted(ours["keys"]) == theirs
                if not same:
                    wrong += 1
                    if wrong <= 5:
                        print("round", n, q, list(settings["embedders"]), "\n  ours  ", json.dumps(ours)[:400], "\n  theirs", json.dumps(theirs)[:400])
                        if status == 200 and "keys" in ours:
                            for k in list(set(ours["keys"]) ^ set(theirs))[:3]:
                                print("  ", "only ours" if k in ours["keys"] else "only theirs", b.newest[k])
    print(f"{checked} filters on {rounds} indexes of {count} documents, {refused} refused, {wrong} differ")
    sys.exit(wrong > 0)


def document(r, key, embedders, again):
    """What a later version leaves out may stay as it was, which is not what's compared here."""
    d = {"id": key, "n": r.randrange(10), "s": r.choice(["one", "two", "three"])}
    if r.random() < .7:
        # Which fragments a document has must show in the stored vectors, which isn't settled yet.
        d.update(first="x", second="y")
    v = {}
    for name in embedders:
        size = 3 if name == "bits" else 2
        vector = [round(r.uniform(-1, 1), 2) for _ in range(size)]
        made = r.choice([None, [], vector, [vector], [vector, vector[::-1]], {"regenerate": True, "embeddings": vector}, {"regenerate": False, "embeddings": [vector]}, {"regenerate": False, "embeddings": [] if again else None}])
        if name in ("text", "parts") and r.random() < .5:
            made = {"regenerate": True} if again else r.choice([{"regenerate": True}, "leave out"])
        if made != "leave out":
            v[name] = made
    if v or r.random() < .5:
        d["_vectors"] = v
    return d


def stored(d, embedders):
    """The document with what the embedders make of it."""
    v = dict(d.get("_vectors", {}))
    for name in embedders:
        if name in ("text", "parts") and (name not in v or v[name] == {"regenerate": True}):
            v[name] = {"embeddings": [[1.0, 0.5]] if name == "text" else [[1.0, 0.5]] * 2 if "first" in d else [], "regenerate": True, "generated": True}
    return {**d, "_vectors": v}


def tree(r, names):
    out = ""
    for i in range(r.choice([1, 1, 2, 3])):
        out += r.choice([" AND ", " OR "]) if i else ""
        if r.random() < .3:
            out += r.choice(["n < 5", "n = 3", "s = one", "NOT n > 7"])
            continue
        e = "." + r.choice(names) if names and r.random() < .8 else r.choice(["", ".hand", ".hand", ".bits", ".bits", ".text", ".text", ".text", ".parts", ".parts", ".parts", ".tekst", '."hand"', ".zzzzz", ".'pa rts'"])
        if e:
            e += r.choice(["", "", ".userProvided", ".userProvided", ".documentTemplate", ".documentTemplate", ".regenerate", ".regenerate", ".renderingError", ".embeddingError",
                           ".fragments.first", ".fragments.second", ".fragments.thrid", ".fragments.\"first\"", ".fragments", ".wrong"])
        out += f"{'NOT ' if r.random() < .1 else ''}_vectors{e} {r.choice(['EXISTS', 'EXISTS', 'EXISTS', 'NOT EXISTS'])}"
    return out


main()
