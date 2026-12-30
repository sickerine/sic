"""Compare search errors and their order with Meilisearch, including custom limits."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from ask import Client
from engine import Engine


def cases(crop, tag):
    path = "/indexes/i/search"
    over = {"cropMarker": "é" * (crop // 2) + "x" * (1 + crop % 2),
            "highlightPreTag": "a" * (tag + 1), "highlightPostTag": "b" * (tag + 1)}
    yield "POST", "/indexes/missing/search", over, 404
    yield "POST", path, over, 400
    yield "POST", path, dict(over, cropMarker=""), 400
    yield "POST", path, dict(over, sort=["bad"]), 400
    yield "POST", path, dict(over, filter="id ="), 400
    yield "POST", path, dict(over, vector=[1]), 400
    yield "POST", path, dict(over, attributesToCrop=["*"], attributesToHighlight=["*"]), 400
    yield "POST", path, {name: value[:-1] for name, value in over.items()}, 200
    for name, value in over.items():
        bad = {name: value}
        yield "POST", path, bad, 400
        yield "GET", path + "?" + urlencode(bad), None, 400
        many = {"queries": [{"indexUid": "i"}, {"indexUid": "i", **bad}]}
        yield "POST", "/multi-search", many, 400
        yield "POST", "/multi-search", dict(many, federation={}), 400
    if tag < 5 or crop < 3:
        yield "POST", path, {}, 400
        yield "POST", "/indexes/i/facet-search", {"facetName": "id"}, 400


def answers(binary, questions):
    with tempfile.TemporaryDirectory() as folder:
        engine = Engine(Path(binary).resolve(), folder)
        try:
            c = Client(engine)
            assert c.call("GET", "/version")["pkgVersion"] == "1.60.2"
            c.write("POST", "/indexes/i/documents", [{"id": 1}])
            replies = []
            for legacy in [False, True]:
                if legacy:
                    c.call("PATCH", "/experimental-features", {"legacySearch": True})
                for question in questions:
                    reply = c.call(*question)
                    replies.append(reply if question[-1] != 200 else reply["hits"])
            return replies
        finally:
            engine.stop()


def compare(real, sic):
    for crop, tag in [(100, 100), (103, 107), (2, 4)]:
        env = {} if crop == 100 else {"MEILI_EXPERIMENTAL_MAX_CROP_MARKER_LEN": str(crop),
                                      "MEILI_EXPERIMENTAL_MAX_HIGHLIGHT_TAG_LEN": str(tag)}
        questions = list(cases(crop, tag))
        with patch.dict(os.environ, env):
            expected = answers(real, questions)
            actual = answers(sic, questions)
        for i, (a, b) in enumerate(zip(expected, actual)):
            assert a == b, (i >= len(questions), questions[i % len(questions)], a, b)
        print(f"{len(actual)} matching answers with limits {crop} and {tag}")


if __name__ == "__main__":
    compare(*sys.argv[1:])
