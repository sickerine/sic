import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from compare import Endings, known


class Replay(unittest.TestCase):
    def test_incomplete_character(self):
        raw = b'["\xf0\x9f"]'
        steps = [{"method": "PUT", "path": "/indexes/a/documents", "text": raw.decode(errors="surrogateescape")}]
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            Endings(Path(folder)).tell("life", steps, "stopped", "")
            saved = json.loads(next(Path(folder).glob("*.json")).read_text())
            self.assertEqual(saved[0]["text"].encode(errors="surrogateescape"), raw)


class KnownDifferences(unittest.TestCase):
    def test_sort_after_edit(self):
        fetch = {"method": "POST", "path": "/indexes/a/documents/fetch", "body": {"sort": ["rank:desc"]}}
        missing = [("body.results[0]", "<missing>", {"id": 1})]
        for field, value, dropped in [("rank", "[]", True), ("rank", "()", True), ("rank", "#{a: 1}", True),
                                      ("rank", "1", False), ("year", "[]", False)]:
            edit = {"method": "POST", "path": "/indexes/a/documents/edit", "body": {"function": f"doc.{field} = {value}"}}
            self.assertEqual(bool(known([edit, fetch], missing)), dropped)
            self.assertIsNone(known([edit, fetch], [("body.total", 0, 1)]))
