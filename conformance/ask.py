"""Exercise the optional question endpoint over HTTP with a disposable store."""
import argparse
import http.client
import json
import tempfile
import sys
import time
from pathlib import Path

from engine import Engine

sys.path.insert(0, str(Path(__file__).parent / "tasks"))
from keys import token


class Client:
    def __init__(self, engine, key=None):
        self.http = http.client.HTTPConnection("127.0.0.1", engine.port, timeout=180)
        self.key = key

    def call(self, method, path, body=None, status=200):
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        self.http.request(method, path, None if body is None else json.dumps(body), headers)
        reply = self.http.getresponse()
        raw = reply.read()
        assert reply.status == status, (path, reply.status, raw[:500])
        return json.loads(raw) if raw else None

    def write(self, method, path, body):
        task = self.call(method, path, body, 202)["taskUid"]
        while True:
            reply = self.call("GET", f"/tasks/{task}")
            if reply["status"] == "succeeded":
                return
            assert reply["status"] in ("processing", "enqueued"), reply
            time.sleep(0.01)


def check(binary, folder):
    path = "/indexes/books"
    engine = Engine(binary, folder)
    try:
        c = Client(engine)
        c.call("POST", path + "/ask", {"q": "running"}, 404)
        c.write("POST", "/indexes", {"uid": "books", "primaryKey": "id"})
        c.write("PATCH", path + "/settings", {"searchableAttributes": ["text"], "filterableAttributes": ["owner"]})
        c.write("POST", path + "/documents", [
            {"id": 1, "owner": 1, "text": "Running running"},
            {"id": 2, "owner": 1, "text": "Run quickly"},
            {"id": 3, "owner": 2, "text": "The runner runs uphill"},
        ])
        before = c.call("POST", path + "/search", {"q": "run"})
    finally:
        engine.stop()

    indexes = Path(folder) / "data" / "indexes"
    assert not list(indexes.rglob("*.seg.ask"))
    master = "test-key-for-questions"
    engine = Engine(binary, folder, "--experimental-ask", "--master-key", master)
    try:
        c = Client(engine, master)
        ask = path + "/ask"
        Client(engine).call("POST", ask, {"q": "run"}, 401)
        key = c.call("POST", "/keys", {"actions": ["search"], "indexes": ["books"], "expiresAt": None}, 201)
        tenant = Client(engine, token(key["key"], {"apiKeyUid": key["uid"], "searchRules": {"books": {"filter": "owner = 2"}}}))
        assert [h["id"] for h in tenant.call("POST", ask, {"q": "run"})["hits"]] == [3]
        assert tenant.call("POST", ask, {"q": "run", "filter": "owner = 1"})["hits"] == []
        a = c.call("POST", ask, {"q": "Who is running?", "filter": "owner = 1",
                                  "attributesToRetrieve": ["id", "text"], "attributesToHighlight": ["text"],
                                  "showRankingScore": True})
        assert a["estimatedTotalHits"] == 2, a
        assert {h["id"] for h in a["hits"]} == {1, 2}, a
        assert all("<em>" in h["_formatted"]["text"] and "owner" not in h and h["_rankingScore"] > 0 for h in a["hits"]), a
        a = c.call("POST", ask, {"q": "running", "wordForms": False})
        assert [h["id"] for h in a["hits"]] == [1], a
        a = c.call("POST", ask, {"q": "run", "locales": ["fra"]})
        assert [h["id"] for h in a["hits"]] == [2], a
        a = c.call("POST", ask, {"q": "run", "limit": 1, "offset": 1})
        assert a["estimatedTotalHits"] == 3 and len(a["hits"]) == 1, a
        for bad in [{"facets": ["owner"]}, {"wordForms": "false"}, {"q": 3}, {"filter": "wrong = 3"}]:
            c.call("POST", ask, bad, 400)
        after = c.call("POST", path + "/search", {"q": "run"})
        for result in before, after:
            result.pop("processingTimeMs")
            result.pop("requestUid", None)
        assert after == before, (before, after)
        c.write("POST", path + "/documents", [{"id": 1, "text": "walking"}, {"id": 4, "text": "runs " * 100}])
        a = c.call("POST", ask, {"q": "running"})
        assert {h["id"] for h in a["hits"]} == {2, 3, 4}, a
        c.write("POST", path + "/compact", {})
        c.call("POST", ask, {"q": "running"})
        c.write("POST", "/snapshots", {})
    finally:
        engine.stop()

    files = list(indexes.rglob("*.seg.ask"))
    assert files and all(f.with_suffix("").exists() for f in files), files
    intact = {f: f.read_bytes() for f in files}
    for f in files:
        data = bytearray(intact[f])
        data[0] ^= 1
        f.write_bytes(data)
    for damage in ("corrupt", "missing"):
        engine = Engine(binary, folder, "--experimental-ask")
        try:
            c = Client(engine)
            a = c.call("POST", ask, {"q": "running"})
            assert {h["id"] for h in a["hits"]} == {2, 3, 4}, (damage, a)
            # Small merges retain the previous generation for log replay.
            # Only files for the live generation need to be rebuilt.
            assert any(f.exists() and f.read_bytes() == intact[f] for f in files), damage
        finally:
            engine.stop()
        for f in files:
            f.unlink(missing_ok=True)

    snapshot = next((Path(folder) / "snapshots").glob("*.snapshot"))
    engine = Engine(binary, str(Path(folder) / "recovered"), "--import-snapshot", str(snapshot))
    try:
        assert not list((Path(folder) / "recovered").rglob("*.seg.ask"))
        assert Client(engine).call("GET", path + "/stats")["numberOfDocuments"] == 4
    finally:
        engine.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    with tempfile.TemporaryDirectory() as db:
        check(parser.parse_args().binary, db)
