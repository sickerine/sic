#!/usr/bin/env python3
"""Gives Meilisearch and sic the same random tasks and compares everything that comes of them.

    both.py MEILISEARCH SIC [--rounds N] [--seed N] [--kill] [--dumps] [--memory BYTES] [--keep FOLDER]
    both.py MEILISEARCH SIC --from DUMP...

Every round has a task first that waits for an embedder of ours, so that both have the rest of the round
in their queue before they look at it and have to group it alike. Then the tasks, batches, indexes, settings and documents of
both are compared, and the answers to random questions about tasks. With --kill, sic is killed and
started again at random moments. It then groups what's left anew, as Meilisearch does, so that batches
aren't compared, and there are no requests that depend on what was done when they came. With --dumps, each round ends with a dump of each that a new server
of the other kind starts from. With --memory, both may only use that much, and a batch
ends when its documents have half as many bytes: a few thousand make many batches. With --from, only servers started from those dumps are compared.
"""

import argparse
import contextlib
import http.client
import http.server
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from engine import free_port  # noqa: E402

KEY = "masterkeymasterkey"
NETWORK = "--experimental-allowed-ip-networks", "127.0.0.1/32"


def named_files(manifest):
    """File numbers that a committed index still needs."""
    named = {part["id"] for kind in ("pieces", "assets") for part in manifest[kind]}
    if bits := manifest.get("bits"):
        named.add(bits["id"])
    return named


class Gate:
    """An embedder that answers nobody while it's shut."""

    def __init__(self):
        self.open, self.asked, self.lock, self.times = threading.Event(), threading.Event(), threading.Lock(), 0
        gate = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                texts = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["texts"]
                with gate.lock:
                    gate.times += 1
                gate.asked.set()
                gate.open.wait()
                body = json.dumps({"rows": [[1] for _ in texts]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                with contextlib.suppress(OSError):
                    self.wfile.write(body)

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *_: None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.embedder = {"source": "rest", "url": f"http://127.0.0.1:{self.server.server_port}", "dimensions": 1, "documentTemplate": "{{doc.id}}",
                         "request": {"texts": ["{{text}}", "{{..}}"]}, "response": {"rows": ["{{embedding}}", "{{..}}"]}}


class Server:
    # How long a start may take, in seconds.
    PATIENCE = 120

    def __init__(self, program, folder, *more):
        self.program, self.folder, self.more = program, Path(folder), more
        self.port = free_port()
        self.connection = None
        self.start()

    def start(self, *more):
        self.folder.mkdir(parents=True, exist_ok=True)
        command = [str(self.program), "--db-path", "data", "--dump-dir", "dumps", "--snapshot-dir", "snapshots", "--http-addr",
                   f"127.0.0.1:{self.port}", "--no-analytics", "--master-key", KEY, "--experimental-contains-filter", "--log-level", "ERROR"]
        if "--max-indexing-threads" not in self.more:
            command += ["--max-indexing-threads", "1"]
        self.log = open(self.folder / "output", "ab")
        self.process = subprocess.Popen([*command, *NETWORK, *self.more, *more], cwd=self.folder, stdout=self.log, stderr=self.log, start_new_session=True)
        self.took = self.wait()

    def wait(self):
        """Waits until it answers and returns how long that took."""
        began = time.monotonic()
        while True:
            try:
                if self.ask("GET", "/health")[0] == 200:
                    break
            except (OSError, http.client.HTTPException):
                pass
            if self.process.poll() is not None or time.monotonic() - began > self.PATIENCE:
                sys.exit(f"{self.program} didn't start: {(self.folder / 'output').read_text()[-2000:]}")
            time.sleep(0.005)
        return time.monotonic() - began

    def ask(self, method, path, body=None, kind="application/json"):
        data = body if body is None or isinstance(body, (bytes, str)) else json.dumps(body)
        headers = {"Authorization": f"Bearer {KEY}"}
        if data is not None:
            headers["Content-Type"] = kind
        if not self.connection:
            self.connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
        try:
            self.connection.request(method, path, data, headers)
            r = self.connection.getresponse()
            text = r.read()
        except (OSError, http.client.HTTPException):
            self.connection.close()
            self.connection = None
            raise
        return r.status, json.loads(text) if text else None

    def busy(self):
        return self.ask("GET", "/tasks?statuses=enqueued,processing&limit=1")[1]["total"]

    def settle(self):
        while self.busy():
            time.sleep(0.005)

    def stop(self, how=signal.SIGTERM):
        if self.connection:
            self.connection.close()
            self.connection = None
        # sic is two processes, of which the first starts the second again. One that didn't start is gone already.
        with contextlib.suppress(ProcessLookupError):
            (os.killpg if how == signal.SIGKILL else os.kill)(self.process.pid, how)
        self.process.wait()
        with contextlib.suppress(ProcessLookupError):
            while how == signal.SIGKILL:
                # macOS denies it for those that have ended and are still listed.
                with contextlib.suppress(PermissionError):
                    os.killpg(self.process.pid, 0)
                time.sleep(0.001)
        self.log.close()


WORDS = "red blue green old new big small cat dog fish house tree river stone fire water light dark".split()


# Whether there are vectors, which --vectors asks for.
VECTORS = False


def vectors(r):
    """What a document says about its vectors, most often two numbers for the embedder `v`."""
    pair = lambda: [r.randrange(-3, 4), r.choice([0.5, 1, 2])]
    v = r.choice([pair, pair, pair, pair, lambda: [pair(), pair()], lambda: None, list, lambda: {"embeddings": pair(), "regenerate": False}, lambda: {"embeddings": [pair()], "regenerate": True},
                  lambda: {"regenerate": False}, lambda: [1], lambda: "x", lambda: {"embeddings": pair()}])()
    return r.choice([{"v": v}, {"v": v}, {"v": v, "w": pair()}, {"w": pair()}])


def document(r, side, bad=0.0):
    """A document whose id is even or odd."""
    d = {}
    if r.random() < bad:
        d["id"] = r.choice(["a b", "ä", {"x": 1}, None, 1.5, "x" * 600, True, []])
    elif r.random() < 0.03:
        d["other"] = 1
    else:
        d["id"] = r.randrange(20) * 2 + side
    for name in r.sample(["title", "text", "n", "tags", "extra"], r.randrange(5)):
        d[name] = {"title": lambda: " ".join(r.sample(WORDS, 3)), "text": lambda: " ".join(r.choices(WORDS, k=8)), "n": lambda: r.randrange(10),
                   "tags": lambda: r.sample(WORDS, 2), "extra": lambda: {"deep": r.choice([None, 1, "x"])}}[name]()
    if VECTORS and r.random() < 0.9:
        d["_vectors"] = vectors(r) if r.random() < 0.3 else {"v": [r.randrange(-3, 4), 1]}
    return d


# Words that settings keep in one way or another: capitals, accents, repeats, other scripts, several words in one.
ODD = ["Red", "red", "RED", "réd", "re\u0301d", "Été", "ete", "straße", "STRASSE", "ﬁn", "naïve", "ｆｕｌｌ", "a b", "J. R. R.", "l'eau", "don't", "日本", "語", "한국", "мир", "Мир", "ё", "ї", "", " ", "-", "_", "a_b", "C++", "½", "İ", "ß", "2", "10", "ʼ", "מים", "الماء", "ไทย", "x\u200by", "#", "ά", "ς", "ك", "ي", "ى", "ۀ", "۳", "٣", "،", "é\u200cb", "أ"]


def odd(r):
    return r.choices(ODD, k=r.choice([1, 2, 5, 9]))


def setting(r):
    some = {
        "searchableAttributes": lambda: r.choice([["*"], ["title"], ["title", "text"], [], None]),
        "displayedAttributes": lambda: r.choice([["*"], ["id", "title"], None]),
        "filterableAttributes": lambda: r.choice([["n"], ["n", "tags"], ["tags", "n", "B", "b", "tags"], [], None, [{"attributePatterns": ["t*"], "features": {"facetSearch": True, "filter": {"equality": True, "comparison": False}}}]]),
        "sortableAttributes": lambda: r.choice([["n"], ["title", "n", "n"], ["n", "id", "B", "b", "n", "é"], None]),
        "rankingRules": lambda: r.choice([["words", "typo"], ["n:asc", "words"], ["_geoPoint(foo:asc"], None]),
        "stopWords": lambda: r.choice([["red", "blue"], [], None, odd(r), odd(r)]),
        "synonyms": lambda: r.choice([{"cat": ["dog"]}, {"b": ["x"], "a": ["y", "z"]}, None, {w: odd(r) for w in odd(r)}, {w: odd(r) for w in odd(r)}]),
        "distinctAttribute": lambda: r.choice(["n", None]),
        "typoTolerance": lambda: r.choice([{"enabled": False}, {"minWordSizeForTypos": {"oneTypo": 3}}, {"minWordSizeForTypos": {"oneTypo": 12}}, {"disableOnWords": ["cat"]}, None, {"disableOnWords": odd(r)}, {"disableOnWords": odd(r)}, {"disableOnAttributes": ["title", "n", "title", "id"]}, {"disableOnAttributes": ["b", "B", "a.c", "a"], "disableOnNumbers": True}]),
        "faceting": lambda: r.choice([{"maxValuesPerFacet": 3}, {"sortFacetValuesBy": {"n": "count"}}, None]),
        "pagination": lambda: r.choice([{"maxTotalHits": 7}, None]),
        "proximityPrecision": lambda: r.choice(["byAttribute", "byWord", None]),
        "searchCutoffMs": lambda: r.choice([150, None]),
        "separatorTokens": lambda: r.choice([["|", "&"], None, odd(r), odd(r)]),
        "nonSeparatorTokens": lambda: r.choice([["#"], None, odd(r), odd(r)]),
        "dictionary": lambda: r.choice([["J. R. R."], None, odd(r), odd(r)]),
        "facetSearch": lambda: r.choice([True, False, None]),
        "prefixSearch": lambda: r.choice(["disabled", "indexingTime", None]),
        "localizedAttributes": lambda: r.choice([[{"attributePatterns": ["t*"], "locales": ["eng"]}], [{"attributePatterns": ["t*", "a", "t*"], "locales": ["fra", "eng", "fr", "fra"]}, {"attributePatterns": ["a"], "locales": []}], None]),
    }
    if VECTORS and r.random() < 0.4:
        own = {"source": "userProvided", "dimensions": 2}
        return {"embedders": r.choice([{"v": own}, {"v": own}, {"v": own, "w": own}, {"v": {**own, "binaryQuantized": True}}, {"v": {"binaryQuantized": True}}, {"v": {"distribution": {"mean": 0.5, "sigma": 0.2}}},
                                       {"v": None}, None, {"w": None}, {"v": {"dimensions": 3}}, {"v": {**own, "binaryQuantized": False}}, {"v": {**own, "model": "x"}}, {"v": {"source": "userProvided"}}])}
    return {name: some[name]() for name in r.sample(sorted(some), r.choice([1, 1, 2, 4]))}


FILTERS = ["n = 1", "n > 5", "n IN [1, 2, 3]", "tags = red", ["n = 1", "tags = cat"], [["n = 1", "n = 2"]], "n EXISTS", "nope = 1", "n = ", "n != 3 AND tags = blue"]
FUNCTIONS = ["doc.n = 1", "doc.title = `new ${doc.title}`", "doc = ()", "doc.id = 7", "doc.remove(\"text\")", "doc.n += context.by", "doc.n = ", "nope()", "if doc.n > 3 { doc = () }"]


def query(r, uids, batches=True):
    some = {
        "uids": lambda: ",".join(str(r.randrange(max(uids, 1))) for _ in range(r.choice([1, 3, 10]))),
        "statuses": lambda: ",".join(r.sample(["enqueued", "processing", "succeeded", "failed", "canceled"], r.choice([1, 2]))),
        "types": lambda: ",".join(r.sample(["documentAdditionOrUpdate", "documentDeletion", "settingsUpdate", "indexCreation", "indexUpdate", "indexDeletion", "indexSwap", "taskCancelation", "taskDeletion", "documentEdition"], r.choice([1, 2, 4]))),
        "indexUids": lambda: ",".join(r.sample("abcd", r.choice([1, 2]))),
        "canceledBy": lambda: str(r.randrange(max(uids, 1))),
    }
    if batches:
        some["batchUids"] = some["uids"]
    for bound in ("before", "after"):
        for field in ("EnqueuedAt", "StartedAt", "FinishedAt"):
            some[bound + field] = lambda: r.choice(["2000-01-01", "2000-01-01X00:00:00Z", "2100-01-01T00:00:00.123456789Z", "*"])
    names = r.sample(sorted(some), r.choice([1, 1, 2, 3]))
    return "&".join(f"{name}={some[name]()}" for name in names)


def request(r, uids, edits, side, stable=False):
    """A random request that makes a task. Whether Meilisearch skips a document that an earlier task of
    the same batch creates depends on how the two were sent, so those of a round are either even or odd."""
    index = r.choice("aaabbcd")
    kind = r.choices(["add", "delete", "deletes", "filter", "clear", "settings", "reset", "create", "update", "drop", "swap", "cancel", "forget", "edit", "compact"],
                     [40, 6, 6, 5, 3, 10, 2, 5, 4, 4, 4, 0 if stable else 3, 0 if stable else 2, 5 if edits else 0, 1])[0]
    if kind == "add":
        more = r.choice([""] * 6 + ["?primaryKey=id", "?primaryKey=id", "?primaryKey=n", "?skipCreation=true", "?customMetadata=note"])
        bad = r.choice([0, 0, 0, 0.2])
        documents = [document(r, 1 - side if "skip" in more else side, bad) for _ in range(r.choice([0, 1, 1, 2, 5, 20]))]
        return r.choice(["POST", "PUT"]), f"/indexes/{index}/documents{more}", documents
    if kind == "delete":
        return "DELETE", f"/indexes/{index}/documents/{r.randrange(40)}", None
    if kind == "deletes":
        return "POST", f"/indexes/{index}/documents/delete-batch", [r.randrange(40) for _ in range(r.randrange(8))]
    if kind == "filter":
        return "POST", f"/indexes/{index}/documents/delete", {"filter": r.choice(FILTERS)}
    if kind == "clear":
        return "DELETE", f"/indexes/{index}/documents", None
    if kind == "settings":
        return "PATCH", f"/indexes/{index}/settings", setting(r)
    if kind == "reset":
        return "DELETE", f"/indexes/{index}/settings", None
    if kind == "create":
        return "POST", "/indexes", {"uid": index, **r.choice([{}, {"primaryKey": "id"}, {"primaryKey": "n"}])}
    if kind == "update":
        return "PATCH", f"/indexes/{index}", r.choice([{"primaryKey": "id"}, {"primaryKey": "n"}, {"primaryKey": None}, {"uid": r.choice("abcde")}])
    if kind == "drop":
        return "DELETE", f"/indexes/{index}", None
    if kind == "swap":
        pairs = r.choice([1, 1, 2])
        names = r.sample("abcde", pairs * 2)
        return "POST", "/swap-indexes", [{"indexes": names[i * 2:i * 2 + 2], **r.choice([{}, {}, {"rename": True}])} for i in range(pairs)]
    if kind == "cancel":
        return "POST", f"/tasks/cancel?{query(r, uids)}", None
    if kind == "forget":
        return "DELETE", f"/tasks?{query(r, uids)}", None
    if kind == "compact":
        return "POST", f"/indexes/{index}/compact", None
    return "POST", f"/indexes/{index}/documents/edit", {"function": r.choice(FUNCTIONS), "context": r.choice([None, {"by": 2}]), **r.choice([{}, {"filter": r.choice(FILTERS)}])}


MOMENT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z")
DUMP = re.compile(r"\d{8}-\d{9}")


def plain(x, since=""):
    """What has to be the same: all but durations, moments later than `since` and what's about LMDB."""
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            if k in ("progressTrace", "writeChannelCongestion", "internalDatabaseSizes"):
                continue
            if k in ("preCompactionSize", "postCompactionSize") or k == "duration" and (x.get("startedAt") or "") >= since:
                # Meilisearch gives none if the clock was set back meanwhile.
                v = (v or k == "duration" and x.get("finishedAt")) and "some"
            out[k] = plain(v, since)
        return out
    if isinstance(x, list):
        return [plain(v, since) for v in x]
    if isinstance(x, str):
        x = re.sub(r"^http://127\.0\.0\.1:\d+$", "gate", x)
        # Which of several documents with wrong vectors is named, and how many others the hint counts, is chance.
        x = re.sub(r"(vector\w* .*?document\w* )(with id )?`[^`]*`|- Hint: .*", r"\1one", x) if "_vectors" in x else x
        x = DUMP.sub(lambda m: "dump" if m[0] >= re.sub("[:-]", "", since).replace("T", "-") else m[0], x)
        return MOMENT.sub(lambda m: "moment" if m[0] >= since else m[0], x)
    return x


def differences(a, b, path=""):
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        yield path, a, b
    elif isinstance(a, dict):
        if a.keys() == b.keys() and list(a) != list(b) and path.count("/") < 4 and "fieldDistribution" not in path:
            yield path + " (order)", list(a), list(b)
        for k in [*a, *(k for k in b if k not in a)]:
            if k not in a or k not in b:
                yield f"{path}/{k}", a.get(k, "missing"), b.get(k, "missing")
            else:
                yield from differences(a[k], b[k], f"{path}/{k}")
    elif isinstance(a, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            name = x.get("uid", i) if isinstance(x, dict) else i
            yield from differences(x, y, f"{path}[{name}]")
    elif isinstance(a, list) and all(isinstance(x, dict) and "uid" in x for x in a + b):
        yield path + " (uids)", [x["uid"] for x in a], [x["uid"] for x in b]
    elif a != b:
        yield path, a, b


class Both:
    def __init__(self, options, folder):
        self.options, self.folder = options, Path(folder)
        self.compared = self.failed = self.rounds = 0
        self.since = ""
        self.servers = []

    def start(self):
        more = ["--max-indexing-memory", self.options.memory] if self.options.memory else []
        self.real = Server(self.options.meilisearch, self.folder / "real", *more)
        self.ours = Server(self.options.sic, self.folder / "ours", *more)
        self.servers = [self.real, self.ours]
        for s in self.servers:
            s.gate = Gate()
            s.ask("PATCH", "/experimental-features", {"editDocumentsByFunction": True})
            s.ask("PATCH", "/indexes/blocker/settings", {"embedders": {"gate": s.gate.embedder}})
            s.settle()

    def compare(self, real, ours, method, path, body=None):
        a, b = real.ask(method, path, body), ours.ask(method, path, body)
        title = f"{method} {path} {json.dumps(body)[:300] if body is not None else ''}"
        return self.same(title, a[1], b[1]) if a[0] == b[0] else self.same(title, a, b)

    def same(self, title, a, b):
        self.compared += 1
        found = list(differences(plain(a, self.since), plain(b, self.since)))
        if found:
            self.failed += 1
            print(title)
            for where, x, y in found[:6]:
                print(f"    {where}\n      real {json.dumps(x)[:700]}\n      ours {json.dumps(y)[:700]}")
        return not found

    def outcomes(self, real, ours, r, imported=False):
        """Compares what's there now."""
        if self.options.kill:
            a, b = ([{**x, "batchUid": None} for x in s.ask("GET", "/tasks?limit=1000")[1]["results"]] for s in (real, ours))
            good = self.same("/tasks", a, b)
        else:
            good = self.compare(real, ours, "GET", "/tasks?limit=1000")
        # Of the batches in a dump Meilisearch leaves out those of which no count happens to be a task's uid.
        a, b = ({x["uid"]: x for x in s.ask("GET", "/batches?limit=1000")[1]["results"]} for s in (real, ours))
        shared = {"indexSwap", "taskCancelation", "taskDeletion", "dumpCreation", "snapshotCreation"}
        several = {x["uid"] for x in real.ask("GET", "/tasks?limit=1000")[1]["results"] if x["type"] in shared}
        # Meilisearch doesn't list these for an index, because a task about several indexes has their uid.
        lost = {u for u, x in a.items() if u in several and not shared & set(x["stats"]["types"])}
        good &= self.options.kill or self.same("/batches", list(a.values()), [x for x in b.values() if x["uid"] in a or not imported])
        good &= self.compare(real, ours, "GET", "/indexes?limit=100")
        a, b = (s.ask("GET", "/stats")[1]["indexes"] for s in (real, ours))
        self.compared += 1
        for name in sorted({*a, *b} - {"blocker"}):
            x, y = ({k: s.get(name, {}).get(k) for k in ("numberOfDocuments", "isIndexing", "fieldDistribution", "numberOfEmbeddings", "numberOfEmbeddedDocuments")} for s in (a, b))
            if x != y:
                good = False
                self.failed += 1
                print(f"stats of {name}\n      real {x}\n      ours {y}")
            good &= self.compare(real, ours, "GET", f"/indexes/{name}/settings")
            p, q = (s.ask("GET", f"/indexes/{name}/documents?limit=1000{'&retrieveVectors=true' if VECTORS else ''}")[1].get("results", []) for s in (real, ours))
            self.compared += 1
            key = lambda d: json.dumps(d, sort_keys=True)
            if sorted(map(key, p)) != sorted(map(key, q)):
                good = False
                self.failed += 1
                print(f"documents of {name}\n      real {sorted(set(map(key, p)) - set(map(key, q)))[:5]}\n      ours {sorted(set(map(key, q)) - set(map(key, p)))[:5]}")
        uids = real.ask("GET", "/tasks?limit=1")[1]["from"] or 0
        for _ in range(0 if self.options.kill else 20):
            more = r.choice(["", "&limit=3", f"&from={r.randrange(uids + 1)}&limit=5", "&reverse=true&limit=4", f"&reverse=true&from={r.randrange(uids + 1)}"])
            what, asked = "tasks" if imported else r.choice(["tasks", "batches"]), query(r, uids, not imported)
            if what == "batches" and lost and "indexUids" in asked:
                continue
            good &= self.compare(real, ours, "GET", f"/{what}?{asked}{more}")
        return good

    def round(self, r):
        for s in (self.real, self.ours):
            s.gate.open.clear()
            s.gate.asked.clear()
            s.ask("POST", "/indexes/blocker/documents", [{"id": self.rounds}])
            s.gate.asked.wait(60)
        self.rounds += 1
        self.once = False
        uids = self.real.ask("GET", "/tasks?limit=1")[1]["results"][0]["uid"]
        side = r.randrange(2)
        plan = [request(r, uids + 30, not self.options.no_edits, side, self.options.kill) for _ in range(r.choice([3, 10, 30]))]
        # Of the embedders that the tasks of one batch set, Meilisearch only does those of the last task.
        named = set()
        for p in list(plan) if VECTORS else []:
            if p[1].endswith("/settings") and (p[0] == "DELETE" or "embedders" in p[2]):
                plan.remove(p) if p[1] in named else named.add(p[1])
        answers = []
        for s in (self.real, self.ours):
            killed = s is self.ours and self.options.kill
            answers.append([])
            for p in plan:
                if killed and r.random() < 0.1:
                    self.kill(r)
                answers[-1].append(s.ask(*p))
            s.gate.open.set()
            for i in range(8):
                if killed and s.busy():
                    time.sleep(r.random() * r.choice([0.01, 0.1, i]))
                    self.kill(r)
        self.compared += len(plan)
        for p, a, b in zip(plan, *answers):
            found = list(differences(plain(a[1]), plain(b[1]))) if a[0] == b[0] else [("", a, b)]
            if found:
                self.failed += 1
                print(f"{p[0]} {p[1]} {json.dumps(p[2])[:300]}\n      real {json.dumps(a)[:500]}\n      ours {json.dumps(b)[:500]}")
        for s in (self.real, self.ours):
            s.settle()
        good = self.outcomes(self.real, self.ours, r)
        if not good:
            print("after")
            for (method, path, body), (_, a) in zip(plan, answers[0]):
                print(f"  {a and a.get('taskUid')} {method} {path} {json.dumps(body)[:200] if body is not None else ''}")
        return good

    def kill(self, r):
        """Kills sic, or once a round only the process that does the work, which the other one then starts
        again. A task that's killed that way twice is to blame."""
        once, self.once = self.once, True
        if once or r.random() < 0.7:
            self.ours.stop(signal.SIGKILL)
            self.ours.start()
            return
        child = subprocess.run(["pgrep", "-P", str(self.ours.process.pid)], capture_output=True, text=True).stdout.split()
        for pid in child:
            os.kill(int(pid), signal.SIGKILL)
        self.ours.wait()

    def dumps(self, r):
        """Starts a server of each kind from the dump of each. Tasks that aren't done go along."""
        for name, source in (("sic", self.ours), ("Meilisearch", self.real)):
            task = source.ask("POST", "/dumps")[1]["taskUid"]
            for _ in range(10):
                source.ask(*request(r, task, not self.options.no_edits, 0))
            source.settle()
            uid = source.ask("GET", f"/tasks/{task}")[1]["details"]["dumpUid"]
            if not uid:
                self.failed += 1
                print(f"no dump of {name}: {source.ask('GET', f'/tasks/{task}')}")
                continue
            self.started_from(source.folder / "dumps" / f"{uid}.dump", name, r)

    def started_from(self, path, name, r):
        """Compares a server of each kind that starts from a dump."""
        print(f"from the dump {name}")
        # Some machines' clocks are set back by a second or two now and then.
        self.since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 5))
        self.servers += [Server(program, self.folder / f"{kind}-from-{name}", "--import-dump", str(path))
                         for kind, program in (("real", self.options.meilisearch), ("ours", self.options.sic))]
        pair = self.servers[-2:]
        for s in pair:
            s.settle()
        self.outcomes(*pair, r, imported=True)
        # Keys from before they had names and uids get new uids.
        keys = [[{k: v for k, v in x.items() if x["name"] or k not in ("uid", "key")} for x in s.ask("GET", "/keys?limit=100")[1]["results"]] for s in pair]
        self.same("/keys", *keys)
        for what in ("/experimental-features", "/webhooks", "/dynamic-search-rules"):
            self.compare(*pair, "GET", what)
        for s in pair:
            s.stop()
        del self.servers[-2:]
        self.since = ""

    def stop(self):
        for s in self.servers:
            with contextlib.suppress(OSError):
                s.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("meilisearch", type=lambda p: Path(p).expanduser().resolve())
    parser.add_argument("sic", type=lambda p: Path(p).expanduser().resolve())
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    parser.add_argument("--kill", action="store_true")
    parser.add_argument("--dumps", action="store_true")
    parser.add_argument("--memory")
    parser.add_argument("--from", dest="files", nargs="+", type=lambda p: Path(p).expanduser().resolve(), default=[])
    parser.add_argument("--no-edits", action="store_true")
    parser.add_argument("--vectors", action="store_true")
    parser.add_argument("--keep", help="a folder for the servers' files")
    options = parser.parse_args()
    global VECTORS
    VECTORS = options.vectors
    folder = options.keep or tempfile.mkdtemp()
    both = Both(options, folder)
    bad = 0
    try:
        for path in options.files:
            both.started_from(path, path.name, random.Random(options.seed))
        if not options.files:
            both.start()
        for i in range(0 if options.files else options.rounds):
            r = random.Random(options.seed * 1000 + i)
            if not both.round(r):
                bad += 1
                print(f"round {i} of seed {options.seed} differs\n")
                if bad == 3:
                    break
        if options.dumps and not options.files:
            both.dumps(random.Random(options.seed))
    finally:
        both.stop()
        if not options.keep:
            shutil.rmtree(folder, ignore_errors=True)
    print(f"seed {options.seed}: {both.compared} comparisons, {both.failed} differ")
    sys.exit(both.failed > 0)


if __name__ == "__main__":
    main()
