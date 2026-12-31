"""Exercise the optional question endpoint over HTTP with a disposable store."""
import argparse
import http.client
import json
import random
import sys
import tempfile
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


def pages(c):
    # Cross the depth boundary repeatedly. Every document has a vector, but
    # only half have the word. Equal scores in either list are intentional.
    path = "/indexes/pages"
    c.write("POST", "/indexes", {"uid": "pages", "primaryKey": "id"})
    c.write("PATCH", path + "/settings", {"searchableAttributes": ["text"],
                                         "embedders": {"v": {"source": "userProvided", "dimensions": 2}}})
    c.write("POST", path + "/documents", [
        {"id": i, "text": "plant " * (1 + i % 7) if i % 2 else "tree", "_vectors": {"v": [1, i % 19]}}
        for i in range(260)
    ])
    query = {"q": "plants", "limit": 260, "attributesToRetrieve": ["id"], "showRankingScore": True}
    words = c.call("POST", path + "/ask", query)["hits"]
    vector = {"vector": [1, 0], "hybrid": {"embedder": "v", "semanticRatio": 1}}
    near = c.call("POST", path + "/search", dict(query, **vector))["hits"]
    assert near == c.call("POST", path + "/ask", dict(query, **vector))["hits"]
    vector["hybrid"]["semanticRatio"] = 0
    assert words == c.call("POST", path + "/ask", dict(query, **vector))["hits"]
    for ratio in [0.25, 0.5, 0.75]:
        vector["hybrid"]["semanticRatio"] = ratio
        full = c.call("POST", path + "/ask", dict(query, **vector))["hits"]
        assert len(full) == 260
        joined = []
        for start in range(0, 260, 17):
            joined.extend(c.call("POST", path + "/ask", dict(query, **vector, offset=start, limit=17))["hits"])
        assert joined == full
        scores = {}
        for source, weight in [(words, 1 - ratio), (near, ratio)]:
            for rank, hit in enumerate(source, 1):
                scores.setdefault(hit["id"], []).append((rank, weight / (60 + rank)))
        def score(doc):
            parts = scores[doc]
            return (sum if all(i <= 100 for i, _ in parts) else max)(s for _, s in parts)
        assert [h["id"] for h in full] == sorted(scores, key=lambda d: (-score(d), d))
        assert all(abs(h["_rankingScore"] - score(h["id"])) < 1e-7 for h in full)


FORMS = {"plant": ["plant", "plants", "planted"], "drought": ["drought", "droughts"], "soil": ["soil", "soils"], "root": ["root", "roots", "rooted"]}


def orders(c):
    """Sorts and counts what questions find, against a look at every record."""
    r, path, spellings = random.Random(7), "/indexes/orders", [w for some in FORMS.values() for w in some] + ["leaf", "water"]
    records = [{"id": i, "text": " ".join(r.choices(spellings, k=r.randint(0, 4))), "year": r.randint(2000, 2009), "kind": r.choice("abc")} for i in range(900)]
    c.write("POST", "/indexes", {"uid": "orders", "primaryKey": "id"})
    c.write("PATCH", path + "/settings", {"searchableAttributes": ["text"], "filterableAttributes": ["year", "kind"], "sortableAttributes": ["year", "id"],
                                         "pagination": {"maxTotalHits": 300}, "distinctAttribute": "kind", "embedders": {"v": {"source": "userProvided", "dimensions": 2}}})
    c.write("POST", path + "/documents", [dict(d, _vectors={"v": [1, d["id"] % 19]}) for d in records])
    for words in [["plants"], ["drought", "soil"], ["planted", "roots", "droughts"], ["leaf", "soils"], ["water", "leaf", "root", "zebra"], ["zebra"], []]:
        for strategy in "last", "all":
            for forms, share in (True, None), (False, None), (True, 0.67), (False, 0.5), (True, 0), (True, 1):
                for least in None, 2004:
                    groups = [next((v for v in FORMS.values() if forms and w in v), [w]) for w in words]
                    need = len(groups) if strategy == "all" else max(1, int(len(groups) * (share or 0) + 1e-6))
                    some = [d for d in records if words and sum(bool(set(g) & set(d["text"].split())) for g in groups) >= need and (not least or d["year"] >= least)]
                    question = {"q": " ".join(words), "wordForms": forms, "matchingStrategy": strategy, "limit": 300, "attributesToRetrieve": ["id"], **({} if share is None else {"matchingShare": share}), **({"filter": f"year >= {least}"} if least else {})}
                    about = question, len(some)
                    plain = c.call("POST", path + "/ask", {**question, "showRankingScore": True})
                    counted = c.call("POST", path + "/ask", {**question, "showRankingScore": True, "facets": ["year", "kind"]})
                    assert counted["hits"] == plain["hits"] and counted["estimatedTotalHits"] == plain["estimatedTotalHits"] == min(300, len(some)), about
                    if share is not None and strategy == "last" and len(some) <= 300:
                        every = c.call("POST", path + "/ask", {k: v for k, v in question.items() if k != "matchingShare"} | {"showRankingScore": True})
                        scores = {h["id"]: h["_rankingScore"] for h in every["hits"]}
                        assert all(scores.get(h["id"], h["_rankingScore"]) == h["_rankingScore"] for h in plain["hits"]), about
                    truth = {f: {str(v): n for v in sorted({d[f] for d in records}) if (n := sum(d[f] == v for d in some))} for f in ("year", "kind")}
                    assert counted["facetDistribution"] == truth, (about, counted["facetDistribution"], truth)
                    truth = [d["id"] for d in sorted(some, key=lambda d: (-d["year"], d["id"]))]
                    ordered = {**question, "sort": ["year:desc", "id:asc"]}
                    a = c.call("POST", path + "/ask", {**ordered, "facets": ["year"]})
                    assert [h["id"] for h in a["hits"]] == truth[:300] and a["estimatedTotalHits"] == min(300, len(some)), about
                    assert sum(a["facetDistribution"].get("year", {}).values()) == len(some), about
                    a = c.call("POST", path + "/ask", {**ordered, "page": 3, "hitsPerPage": 7})
                    assert [h["id"] for h in a["hits"]] == truth[14:21] and a["totalHits"] == min(300, len(some)), about
                    a = c.call("POST", path + "/ask", {**question, "page": 2, "hitsPerPage": 9})
                    assert [h["id"] for h in a["hits"]] == [h["id"] for h in plain["hits"]][9:18], about
    near = {"q": "plants", "vector": [1, 0], "limit": 0, "facets": ["kind"], "filter": "year >= 2004"}
    # By meaning everything is found that passes the filter.
    truth = {k: sum(d["kind"] == k and d["year"] >= 2004 for d in records) for k in "abc"}
    for ratio in 0.5, 1:
        a = c.call("POST", path + "/ask", {**near, "limit": 5, "hybrid": {"embedder": "v", "semanticRatio": ratio}})
        assert a["facetDistribution"]["kind"] == truth, (ratio, a["facetDistribution"], truth)
    for code, wrong in [("invalid_search_sort", {"sort": ["year:asc"], "vector": [1, 0], "hybrid": {"embedder": "v", "semanticRatio": 0.5}}),
                        ("invalid_search_distinct", {"distinct": "kind"}), ("invalid_search_attributes_to_search_on", {"attributesToSearchOn": ["text"]}),
                        ("invalid_search_sort", {"sort": ["kind:asc"]}), ("invalid_search_facets", {"facets": ["text"]}), ("invalid_search_matching_share", {"matchingShare": 1.5})]:
        assert c.call("POST", path + "/ask", {"q": "plants", **wrong}, 400)["code"] == code, wrong
    return records


BOOLEANS = [("plant* AND NOT soil", lambda w: bool(w & {"plant", "plants", "planted"}) and "soil" not in w), ("drought OR roots", lambda w: bool(w & {"drought", "roots"})),
            ("\"leaf\" water", lambda w: {"leaf", "water"} <= w), ("text:soils", lambda w: "soils" in w), ("zebra", lambda w: False), ("NOT leaf", lambda w: "leaf" not in w)]


def together(c, records):
    """A question with a Boolean search for it, against the two asked alone and a look at every record. Goes after `orders`."""
    r, path = random.Random(3), "/indexes/orders"

    def ask(**body):
        return c.call("POST", path + "/ask", body)

    def filtered(least):
        return {"filter": f"year >= {least}"} if least else {}

    # Some more segments, and records that are gone.
    for start in 900, 960, 1020:
        c.write("POST", path + "/documents", [dict(d, id=start + i, _vectors={"v": [1, 1]}) for i, d in enumerate(r.sample(records, 60))])
        c.write("POST", path + "/documents/delete-batch", list(range(start, start + 60)))
        c.write("POST", path + "/documents", [dict(d, _vectors={"v": [1, d["id"] % 19]}) for d in r.sample(records, 40)])
    # The index's own distinct values count for a Boolean search alone, but not beside a question.
    c.write("PATCH", path + "/settings", {"distinctAttribute": None})
    alone = {(text, least): [h["id"] for h in ask(boolean=text, limit=300, **filtered(least))["hits"]] for text, _ in BOOLEANS for least in (None, 2004)}
    c.write("PATCH", path + "/settings", {"distinctAttribute": "kind"})
    for text, fits in BOOLEANS:
        for words in [["plants"], ["drought", "soil"], ["leaf", "water", "root", "zebra"], ["zebra"]]:
            strategy, least = r.choice(["last", "all"]), r.choice([None, 2004])
            share = r.choice([None, 0.5, 1]) if strategy == "last" else None
            groups = [next((v for v in FORMS.values() if w in v), [w]) for w in words]
            need = len(groups) if strategy == "all" else max(1, int(len(groups) * (share or 0) + 1e-6))
            half = {"q": " ".join(words), "matchingStrategy": strategy, **({} if share is None else {"matchingShare": share})}
            more = {"limit": 300, "attributesToRetrieve": ["id"], "showRankingScore": True, **filtered(least)}
            some = [d for d in records if (fits(set(d["text"].split())) or sum(bool(set(g) & set(d["text"].split())) for g in groups) >= need) and (not least or d["year"] >= least)]
            about = text, half, least, len(some)
            lists = [h["id"] for h in ask(**half, **more)["hits"]], alone[text, least]
            places = {d: [some.index(d) + 1 for some in lists if d in some] for d in {*lists[0], *lists[1]}}
            scores = {d: (sum if max(p) <= 100 else max)(0.5 / (60 + n) for n in p) for d, p in places.items()}
            a = ask(**half, boolean=text, **more)
            got = [h["id"] for h in a["hits"]]
            assert a["estimatedTotalHits"] == len(some) and len(got) == min(300, len(some)) and set(got) <= {d["id"] for d in some}, (about, a["estimatedTotalHits"])
            # Equal scores may come in either order.
            assert len(set(got)) == len(got) and all(abs(h["_rankingScore"] - best) < 1e-9 and abs(scores[h["id"]] - best) < 1e-9 for h, best in zip(a["hits"], sorted(scores.values(), reverse=True))), about
            for size, start in (0, 0), (10, 0), (7, 95), (150, 120), (20, 290), (5, 400):
                b = ask(**half, boolean=text, **{**more, "limit": size, "offset": start}, facets=["year", "kind"])
                assert b["hits"] == a["hits"][start:start + size] and b["estimatedTotalHits"] == len(some), (about, size, start)
                assert b["facetDistribution"] == {f: {str(v): n for v in {d[f] for d in records} if (n := sum(d[f] == v for d in some))} for f in ("year", "kind")}, (about, size)
            b = ask(**half, boolean=text, **{**more, "page": 2, "hitsPerPage": 9})
            assert b["hits"] == a["hits"][9:18] and b["totalHits"] == len(some) and b["totalPages"] == -(-min(300, len(some)) // 9), about
            b = ask(**half, boolean=text, **more, sort=["year:desc", "id:asc"], facets=["year"])
            assert [h["id"] for h in b["hits"]] == [d["id"] for d in sorted(some, key=lambda d: (-d["year"], d["id"]))][:300] and b["estimatedTotalHits"] == len(some), about
            assert sum(b["facetDistribution"].get("year", {}).values()) == len(some), about
    # Words of one alone keep their own rule for word forms, and all are marked.
    a = ask(q="planted", boolean="roots", limit=300, attributesToHighlight=["text"])
    for h in a["hits"]:
        words = h["text"].split()
        assert h["_formatted"]["text"].split() == [f"<em>{w}</em>" if w in FORMS["plant"] + ["roots"] else w for w in words], h
    # What's blank says nothing beside the other.
    for blank in "", "  ":
        a, b = ask(q="plants", boolean=blank, showRankingScore=True), ask(q="plants", showRankingScore=True)
        assert a["hits"] == b["hits"] and a["estimatedTotalHits"] == b["estimatedTotalHits"]
        assert ask(q=blank, boolean="roots", showRankingScore=True)["hits"] == ask(boolean="roots", showRankingScore=True)["hits"]
    a = ask(q="plants", boolean="1. plant*.mp.\n2. root$.mp.\n3. 1 or 2")
    assert a["booleanRead"]["from"] == "Ovid" and a["hits"], a
    for body, code, message in [
        ({"boolean": "(plant"}, "boolean", "Index `orders`: Invalid `boolean`: The bracket at character 1 is never closed."),
        ({"vector": [1, 0], "hybrid": {"embedder": "v", "semanticRatio": 0.5}}, "boolean", "`boolean` can't be used together with `hybrid`."),
        ({"distinct": "kind"}, "distinct", "On this route `distinct` can only be used together with `boolean` and without `q`."),
        ({"attributesToSearchOn": ["text"]}, "attributes_to_search_on", "On this route `attributesToSearchOn` can only be used together with `boolean` and without `q`."),
    ]:
        x = c.call("POST", path + "/ask", {"q": "plants", "boolean": "roots", **body}, 400)
        assert (x["code"], x["message"]) == ("invalid_search_" + code, message), x
    assert "boolean" in c.call("POST", path + "/search", {"q": "plants", "boolean": "roots"}, 400)["message"]


def check(binary, folder):
    path = "/indexes/books"
    engine = Engine(binary, folder)
    try:
        c = Client(engine)
        c.call("POST", path + "/ask", {"q": "running"}, 404)
        c.write("POST", "/indexes", {"uid": "books", "primaryKey": "id"})
        c.write("PATCH", path + "/settings", {"searchableAttributes": ["text"], "filterableAttributes": ["owner"],
                                                 "embedders": {"sample": {"source": "userProvided", "dimensions": 2}}})
        c.write("POST", path + "/documents", [
            {"id": 1, "owner": 1, "_vectors": {"sample": [1, 0]}, "text": "Running running"},
            {"id": 2, "owner": 1, "_vectors": {"sample": [-1, 0]}, "text": "Run quickly"},
            {"id": 3, "owner": 2, "_vectors": {"sample": [-1, 0]}, "text": "The runner runs uphill"},
        ])
        before = c.call("POST", path + "/search", {"q": "run"})
    finally:
        engine.stop()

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
        question = {"q": "running quickly", "showRankingScore": True}
        any_word = c.call("POST", ask, question)
        for strategy in ("last", "frequency"):
            assert c.call("POST", ask, dict(question, matchingStrategy=strategy))["hits"] == any_word["hits"]
        required = dict(question, matchingStrategy="all")
        all_words = c.call("POST", ask, required)
        assert all_words["estimatedTotalHits"] == 1
        assert all_words["hits"] == [hit for hit in any_word["hits"] if hit["id"] == 2]
        assert c.call("POST", ask, dict(required, wordForms=False))["hits"] == []
        assert c.call("POST", ask, dict(required, q="running unobtainium"))["estimatedTotalHits"] == 0
        assert c.call("POST", ask, dict(required, limit=0))["estimatedTotalHits"] == 1
        assert tenant.call("POST", ask, required)["hits"] == []
        c.call("POST", ask, {"matchingStrategy": "some"}, 400)
        for bad in [{"facets": ["text"]}, {"wordForms": "false"}, {"q": 3}, {"filter": "wrong = 3"}]:
            c.call("POST", ask, bad, 400)
        after = c.call("POST", path + "/search", {"q": "run"})
        for result in before, after:
            result.pop("processingTimeMs")
            result.pop("requestUid", None)
        assert after == before, (before, after)
        c.write("POST", path + "/documents", [{"id": 1, "_vectors": {"sample": [1, 0]}, "text": "walking"}, {"id": 4, "_vectors": {"sample": [-1, 0]}, "text": "runs " * 100}])
        a = c.call("POST", ask, {"q": "running"})
        assert {h["id"] for h in a["hits"]} == {2, 3, 4}, a
        hybrid = {"q": "running", "vector": [1, 0], "hybrid": {"embedder": "sample", "semanticRatio": 0.7},
                  "limit": 3, "attributesToRetrieve": ["id"], "showRankingScore": True}
        mixed = c.call("POST", ask, hybrid)
        assert [h["id"] for h in mixed["hits"]] == [2, 3, 4], mixed
        assert mixed["semanticHitCount"] == 3, mixed
        for ratio, first in [(0, 4), (1, 1)]:
            edge = dict(hybrid, hybrid=dict(hybrid["hybrid"], semanticRatio=ratio))
            assert c.call("POST", ask, edge)["hits"][0]["id"] == first
        second = c.call("POST", ask, dict(hybrid, limit=1, offset=1))
        assert second["hits"] == mixed["hits"][1:2], second
        assert [h["id"] for h in tenant.call("POST", ask, hybrid)["hits"]] == [3]
        c.call("POST", ask, dict(hybrid, vector=[1]), 400)
        pages(c)
        together(c, orders(c))
        c.write("POST", path + "/compact", {})
        c.call("POST", ask, {"q": "running"})
        c.write("POST", "/snapshots", {})
    finally:
        engine.stop()

    engine = Engine(binary, folder, "--experimental-ask")
    try:
        a = Client(engine).call("POST", ask, {"q": "running"})
        assert {h["id"] for h in a["hits"]} == {2, 3, 4}, a
    finally:
        engine.stop()

    snapshot = next((Path(folder) / "snapshots").glob("*.snapshot"))
    engine = Engine(binary, str(Path(folder) / "recovered"), "--import-snapshot", str(snapshot))
    try:
        assert Client(engine).call("GET", path + "/stats")["numberOfDocuments"] == 4
    finally:
        engine.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    with tempfile.TemporaryDirectory() as db:
        check(parser.parse_args().binary, db)
