import unittest

from compare import known


class KnownDifferences(unittest.TestCase):
    def test_sort_after_edit(self):
        fetch = {"method": "POST", "path": "/indexes/a/documents/fetch", "body": {"sort": ["rank:desc"]}}
        missing = [("body.results[0]", "<missing>", {"id": 1})]
        for field, value, dropped in [("rank", "[]", True), ("rank", "()", True), ("rank", "#{a: 1}", True),
                                      ("rank", "1", False), ("year", "[]", False)]:
            edit = {"method": "POST", "path": "/indexes/a/documents/edit", "body": {"function": f"doc.{field} = {value}"}}
            self.assertEqual(bool(known([edit, fetch], missing)), dropped)
            self.assertIsNone(known([edit, fetch], [("body.total", 0, 1)]))
