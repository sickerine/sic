#!/usr/bin/env python3
"""Compare what the client, the export destination and a slow webhook see.

    answers.py MEILISEARCH SIC [--seed N] [--large]

Each starts with empty folders. --large checks the default upload limit too.
"""

import argparse
import gzip
import http.client
import json
import random
import tempfile
import threading
import time
import zlib
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode

from both import Gate, KEY, Server
from everything import Outside


def wire(s, path, data=None, accept=(), coding=None, chunked=False, kind="application/json"):
    """Keep duplicate headers and the effects of writes even when the answer was an error."""
    def total():
        return s.ask("GET", "/tasks?limit=1")[1]["total"]

    before = total()
    with closing(http.client.HTTPConnection("127.0.0.1", s.port, timeout=30)) as c:
        c.putrequest("GET" if data is None else "POST", path, skip_accept_encoding=True)
        c.putheader("Authorization", f"Bearer {KEY}")
        for offer in accept:
            c.putheader("Accept-Encoding", offer)
        if coding:
            c.putheader("Content-Encoding", coding)
        if data is not None:
            c.putheader("Content-Type", kind)
            if chunked:
                c.putheader("Transfer-Encoding", "chunked")
                data = [data[:2], data[2:]]
            else:
                c.putheader("Content-Length", str(len(data)))
        c.endheaders(data, encode_chunked=chunked)
        a = c.getresponse()
        body = a.read()
        encoding = a.getheader("Content-Encoding")
        vary = sorted(x.strip().lower() for x in a.getheader("Vary", "").split(",") if x)
        error = None
        if a.status >= 400:
            try:
                error = json.loads(body)
            except ValueError:
                error = body.decode(errors="replace")
    s.settle()
    return a.status, encoding, vary, a.getheader("Content-Type"), error, total() - before


def uploads(s, r):
    for offers in [(), ("gzip, br",), ("gzip;q=0.1, deflate",), ("deflate", "GZIP"), ("br;q=0", "gzip"),
                   ("*;q=0",), ("identity;q=0",), ("gzip;q=0.1234",), ("*;q=0.9, identity;q=1",)]:
        yield f"health {offers}", wire(s, "/health", accept=offers)
    for path, data in [("/indexes", b'{"uid":"refused"}'), ("/indexes/i/documents", b'[{"id":1}]')]:
        for chunked in (False, True):
            yield f"refused {path} chunked={chunked}", wire(s, path, data, ("identity;q=0",), chunked=chunked)
    for kind in ["application/json+foo", "application/vnd.api+json", "application/json; charset", 'application/json; charset="broken']:
        yield kind, wire(s, "/indexes/i/documents", b'[{"id":1}]', kind=kind)
    for n in (63, 64, 65):
        data = b'[{"id":1}]'.ljust(n)
        # One uncompressed Brotli block. Its four bytes of framing don't count towards the limit.
        br = ((n - 1) << 4 | 1 << 20).to_bytes(3, "little") + data + b"\x03"
        forms = [(None, data), ("gzip", gzip.compress(data)), ("deflate", zlib.compress(data)), ("br", br)]
        r.shuffle(forms)
        for coding, body in forms:
            for chunked in (False, True):
                yield f"{coding} {n} chunked={chunked}", wire(s, "/indexes/i/documents", body, coding=coding, chunked=chunked)


def task(s, method, path, body=None):
    status, answer = s.ask(method, path, body)
    if status != (200 if path == "/export" else 202):
        raise ValueError((method, path, status, answer))
    s.settle()
    return s.ask("GET", f"/tasks/{answer['taskUid']}")[1]


def page(s, path, **params):
    status, body = s.ask("GET", path + "?" + urlencode(params))
    if status != 200:
        return status, body
    return body["total"], body.get("from"), body.get("next"), [x["uid"] for x in body["results"]]


def middle(s, path, release=None):
    with closing(http.client.HTTPConnection("127.0.0.1", s.port, timeout=5)) as c:
        c.request("GET", path + "/stream?indexUids=blocker", headers={"Authorization": f"Bearer {KEY}"})
        a = c.getresponse()
        if a.status != 200:
            return a.status, a.read()
        # Batches refresh while processing. Tasks report changes only.
        if release:
            release.set()
        try:
            while line := a.readline():
                if line.startswith(b"data:"):
                    item = json.loads(line[5:])
                    return item["uid"], item.get("status"), item.get("stats", {}).get("statuses")
        except TimeoutError:
            return "no event"


def dates(s):
    gate = Gate()
    try:
        task(s, "PATCH", "/indexes/blocker/settings", {"embedders": {"gate": gate.embedder}})
        s.ask("PATCH", "/experimental-features", {"tasksStreamingRoute": True})
        s.ask("POST", "/indexes/blocker/documents", [{"id": 1}])
        if not gate.asked.wait(10):
            raise TimeoutError("no processing task")
        active = s.ask("GET", "/tasks?statuses=processing")[1]["results"][0]
        for path in ("/tasks", "/batches"):
            yield path + " live", page(s, path, statuses="processing", afterEnqueuedAt="2000-01-01", limit=1)
        yield "batches subscribed midway", middle(s, "/batches")
        waiting = s.ask("POST", "/indexes", {"uid": "later"})[1]["taskUid"]
        filters = urlencode(dict(uids=waiting, statuses="enqueued", afterEnqueuedAt=active["enqueuedAt"]))
        cancel = s.ask("POST", "/tasks/cancel?" + filters)[1]["taskUid"]
        yield "tasks subscribed midway", middle(s, "/tasks", gate.open)
        s.settle()
    finally:
        gate.open.set()
        gate.server.shutdown()
        gate.server.server_close()
    finished = s.ask("GET", f"/tasks/{active['uid']}")[1]
    for path in ("/tasks", "/batches"):
        for key in ("enqueuedAt", "startedAt", "finishedAt"):
            for side in ("after", "before"):
                bound = side + key[0].upper() + key[1:]
                yield path + " " + bound, page(s, path, limit=1, reverse="true", **{bound: finished[key]})
    canceled = s.ask("GET", f"/tasks/{waiting}")[1]
    filters = dict(canceledBy=cancel, batchUids=canceled["batchUid"], afterEnqueuedAt=active["enqueuedAt"])
    yield "canceled", page(s, "/tasks", **filters)
    deletion = task(s, "DELETE", "/tasks?" + urlencode(filters))
    yield "deleted", (deletion["status"], deletion["details"].get("deletedTasks"), page(s, "/tasks", uids=waiting))


def stats(s):
    for fmt in ("human", "raw"):
        for path in ("/stats", "/indexes/i/stats"):
            data = s.ask("GET", path + "?sizeFormat=" + fmt)[1]
            if path == "/stats":
                data = data["indexes"]["i"]
            n = data["numberOfDocuments"]
            raw, avg = data["rawDocumentDbSize"], data["avgDocumentSize"]
            # Only tiny documents. Physical sizes can differ, the contribution of the keys can't.
            if fmt == "human":
                raw, avg = int(raw.removesuffix(" B")), int(avg.removesuffix(" B"))
            yield path + " " + fmt, (n, data["fieldDistribution"], raw // (n or 1) - avg)


def exports(s, outside):
    task(s, "POST", "/indexes/i/documents", [{"id": 1}, {"id": 2}])
    for size in (16, 15, "800b", "9b", None):
        body = {"url": outside.url, "indexes": {"i": {}}}
        if size is not None:
            body["payloadSize"] = size
        done = task(s, "POST", "/export", body)
        calls = []
        for path, _, data in outside.told():
            if not path.endswith("/documents"):
                continue
            length, docs = len(data.encode()), []
            while data.strip():
                data = data.lstrip()
                doc, end = json.JSONDecoder().raw_decode(data)
                docs.append(json.dumps(doc, sort_keys=True))
                data = data[end:]
            calls.append((length, docs))
        yield f"export {size}", (done["status"], done["details"].get("payloadSize"), sorted(calls))
    for label, method, path, body in [
        ("settings", "PATCH", "/indexes/i/settings", {"filterableAttributes": ["id"], "rankingRules": ["_geoPoint(foo:asc"]}),
        ("reset", "PATCH", "/indexes/i/settings", {"rankingRules": None}),
        ("delete one", "DELETE", "/indexes/i/documents/1", None),
        ("clear", "DELETE", "/indexes/i/documents", None),
    ]:
        status, reply = s.ask(method, path, body)
        s.settle()
        yield label, status if status == 202 else (status, reply)
        for name, result in stats(s):
            yield label + " " + name, result


def hooks(s, outside, release, count):
    def hook(name):
        return {"url": outside.url + "/" + name, "headers": {"X-Mine": name}}

    def received(paths, uids):
        until = time.monotonic() + 4
        while time.monotonic() < until:
            with outside.lock:
                if uids <= {json.loads(line)["uid"] for path, _, text in outside.asked if path in paths for line in text.splitlines()}:
                    return True
            time.sleep(0.01)
        return False

    uid = s.ask("POST", "/webhooks", hook("a"))[1]["uuid"]
    # A second, fast webhook confirms the scheduler took a snapshot before the edit.
    s.ask("POST", "/webhooks", hook("witness"))
    expected = set()
    try:
        for i in range(count):
            if i == count - 1:
                yield "hook edit", s.ask("PATCH", f"/webhooks/{uid}", hook("b"))[0]
            done = task(s, "POST", "/indexes", {"uid": f"i{i}"})
            expected.add(done["uid"])
            if not received(("/a",) if i == 0 else ("/witness",), {done["uid"]}):
                raise TimeoutError(f"no receipt for i{i}")
    finally:
        release.set()
    yield "all hook tasks arrived", received(("/a", "/b"), expected)
    yield "hook calls", sorted((path, headers, [json.loads(line)["uid"] for line in text.splitlines()])
                               for path, headers, text in outside.told() if path in ("/a", "/b"))


def answers(program, root, options):
    r = random.Random(options.seed)
    s = Server(program, root / "small", "--http-payload-size-limit", "64")
    try:
        yield from uploads(s, r)
    finally:
        s.stop()
    release, refused = threading.Event(), threading.Event()

    def reply(path):
        if path == "/a":
            release.wait(20)
        if path.endswith("/documents") and not refused.is_set():
            refused.set()
            return 503
        return 200

    s = Server(program, root / "ordinary")
    outside = Outside(reply)
    try:
        yield from dates(s)
        yield from exports(s, outside)
        if options.large:
            data = gzip.compress(b'[{"id":1}]'.ljust(100_000_001), compresslevel=1)
            yield "default limit", wire(s, "/indexes/i/documents", data, coding="gzip")
        yield from hooks(s, outside, release, r.randint(3, 7))
    finally:
        release.set()
        s.stop()
        outside.server.shutdown()
        outside.server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("meilisearch", type=Path)
    parser.add_argument("sic", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--large", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        real, ours = [dict(answers(program.resolve(), Path(folder) / name, options))
                      for name, program in (("real", options.meilisearch), ("ours", options.sic))]
    different = [k for k in dict.fromkeys([*real, *ours]) if real.get(k) != ours.get(k)]
    for k in different:
        print(f"{k}\n  Meilisearch {real.get(k)}\n  sic         {ours.get(k)}")
    print(f"seed {options.seed}: {len(real)} answers, {len(different)} differ")
    raise SystemExit(bool(different))


if __name__ == "__main__":
    main()
