import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from compare import Ended, Endings, changed, differences, known


class Replay(unittest.TestCase):
    def test_incomplete_character(self):
        raw = b'["\xf0\x9f"]'
        steps = [{"method": "PUT", "path": "/indexes/a/documents", "text": raw.decode(errors="surrogateescape")}]
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            Endings(Path(folder)).tell("life", steps, "stopped", "")
            saved = json.loads(next(Path(folder).glob("*.json")).read_text())
            self.assertEqual(saved[0]["text"].encode(errors="surrogateescape"), raw)


class KnownDifferences(unittest.TestCase):
    def test_reused_null(self):
        steps = json.loads(Path(__file__).with_name("filter").joinpath("stale-null.json").read_text())
        missing = [("body.results[0]", {"id": 2}, "<missing>"), ("body.total", 1, 0)]
        self.assertIsNotNone(known(steps, missing))
        for i in range(len(steps)):
            self.assertIsNone(known(steps[:i] + steps[i + 1:], missing))
        self.assertIsNone(known(steps, [("body.results[0]", {"id": 2, "genre": None}, "<missing>"), missing[1]]))
        self.assertIsNone(known(steps, [("body.results[0]", "<missing>", {"id": 2}), ("body.total", 0, 1)]))

    def test_hybrid_retry(self):
        step = {"method": "POST", "path": "/indexes/a/search", "body": {"q": "moon", "hybrid": {"semanticRatio": 0.2}}}

        def answer(n, hit):
            return {"status": 200, "body": {"semanticHitCount": n, "hits": [{"id": hit}]}}

        first, ours, third = answer(0, 1), answer(1, 2), answer(1, 3)
        found = differences(first, ours)
        self.assertIsNone(known([step], found, once=True))

        def stopped(query):
            raise Ended(found, first, ours)

        self.assertIsNone(changed(SimpleNamespace(ask=stopped), step, found, ours))
        for real, other in [(first, ours), (third, ours), (third, third), (ours, ours)]:
            pair = SimpleNamespace(ask=lambda query: (real, other, differences(real, other)))
            self.assertEqual(bool(changed(pair, step, found, ours)), real == other == ours)
        for other in [answer(0, 2), answer(1, 2)]:
            pair = SimpleNamespace(ask=lambda query: (other, other, []))
            self.assertIsNone(changed(pair, {**step, "body": {"q": "moon"}}, differences(first, other), other))
            self.assertIsNone(changed(pair, step, differences(third, other), other))

    def test_sort_after_edit(self):
        fetch = {"method": "POST", "path": "/indexes/a/documents/fetch", "body": {"sort": ["rank:desc"]}}
        missing = [("body.results[0]", "<missing>", {"id": 1})]
        for field, value, dropped in [("rank", "[]", True), ("rank", "()", True), ("rank", "#{a: 1}", True),
                                      ("rank", "1", False), ("year", "[]", False)]:
            edit = {"method": "POST", "path": "/indexes/a/documents/edit", "body": {"function": f"doc.{field} = {value}"}}
            self.assertEqual(bool(known([edit, fetch], missing)), dropped)
            self.assertIsNone(known([edit, fetch], [("body.total", 0, 1)]))

    def test_documents_deleted_by_an_area(self):
        def put(field, shape):
            return {"method": "PUT", "path": "/indexes/a/documents", "body": [{"id": 1, field: shape}]}

        def delete(text):
            return {"method": "POST", "path": "/indexes/a/documents/delete", "body": {"filter": [[text]]}}

        shape, place = put("_geojson", {"type": "Point", "coordinates": [2, 3.75]}), put("_geo", {"lat": 3.75, "lng": 2})
        area, other = delete("_geoBoundingBox([4., .5], [.5, 5])"), delete("id = 1")
        ask = {"method": "POST", "path": "/indexes/a/search", "body": {}}
        missing = [("body.hits[0]", "<missing>", {"id": 1}), ("body.estimatedTotalHits", 0, 1)]
        self.assertIsNotNone(known([shape, area, ask], missing))
        for steps in ([shape, other, ask], [place, area, ask], [area, ask], [shape, ask]):
            self.assertIsNone(known(steps, missing))
        self.assertIsNone(known([shape, area, ask], [("status", 200, 500)]))

    def test_scores_are_compared_even_after_enabling_attribute_proximity(self):
        change = {"method": "PATCH", "path": "/indexes/a/settings", "body": {"proximityPrecision": "byAttribute"}}
        for q in ("red", "red reed red"):
            ask = {"method": "POST", "path": "/indexes/a/search", "body": {"q": q}}
            for field in ("_rankingScore", "_rankingScoreDetails.proximity.score"):
                self.assertIsNone(known([change, ask], [(f"body.hits[0].{field}", 1, 0.75)]))

    def test_index_time_is_compared_after_an_edit(self):
        edit = {"method": "POST", "path": "/indexes/a/documents/edit", "body": {"function": 'doc.remove("b")'}}
        self.assertIsNone(known([edit], [("after./indexes.body.results[0].updatedAt", 2, 1)]))
