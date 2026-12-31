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

    def test_mistake_after_an_empty_area_of_another_instance(self):
        shape = {"path": "/indexes/a/documents", "body": [{"id": 1, "_geojson": {}}], "to": "far"}
        ask = {"path": "/multi-search", "body": {"queries": [{"filter": "_geoBoundingBox([0, 1], [0, 0]) AND _geoBoundingBox([5, 935], [5, 5])"}]}}
        for message, fits in [("Bad longitude `935`.", True), ("Something else.", False)]:
            told = {"message": f'response from remote: {{"message":"{message}"}}'}
            for pair in [("<missing>", told), (told, "<missing>")]:
                self.assertEqual(bool(known([shape, ask], [("body.estimatedTotalHits", 7, 5), ("body.remoteErrors.far", *pair)])), fits)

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

    def test_scores_are_compared_even_after_enabling_attribute_proximity(self):
        change = {"method": "PATCH", "path": "/indexes/a/settings", "body": {"proximityPrecision": "byAttribute"}}
        for q in ("red", "red reed red"):
            ask = {"method": "POST", "path": "/indexes/a/search", "body": {"q": q}}
            for field in ("_rankingScore", "_rankingScoreDetails.proximity.score"):
                self.assertIsNone(known([change, ask], [(f"body.hits[0].{field}", 1, 0.75)]))

    def test_index_time_is_compared_after_an_edit(self):
        edit = {"method": "POST", "path": "/indexes/a/documents/edit", "body": {"function": 'doc.remove("b")'}}
        self.assertIsNone(known([edit], [("after./indexes.body.results[0].updatedAt", 2, 1)]))
