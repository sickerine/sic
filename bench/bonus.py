"""The best BM25 scores with and without a requirement that every family match."""
from pathlib import Path
import os, sys, tempfile
import numpy as np
import retrieval as r


def gather(engine, name):
    rows = r.load(name)
    assert engine.version == "0.1.0-nightly.34", engine.version
    assert engine.http.ask("GET", "/indexes/docs/stats")["numberOfDocuments"] == len(rows["title"])
    found = {}
    asked = r.questions(name, False)
    for strategy in ("any", "all"):
        ids = np.full((len(asked), r.FOUND), -1, "i4")
        scores = np.zeros(ids.shape, "f8")
        for i, q in enumerate(asked):
            options = {"matchingStrategy": "all"} if strategy == "all" else {}
            path, body = engine.request(q, "ask", showRankingScore=True, **options)
            answer = engine.http.ask("POST", path, body)
            got = engine.result(answer)
            pairs = [(d, h["_rankingScore"]) for d, h in zip(got, answer["hits"], strict=True)
                     if d != rows["skip"][i]][:r.FOUND]
            if pairs:
                ids[i, :len(pairs)], scores[i, :len(pairs)] = zip(*pairs)
        found[strategy + " ids"] = ids
        found[strategy + " scores"] = scores
        print(name, strategy, len(asked), r.score.measure(ids, rows["judged"]), scores.max(), flush=True)
    return found


def run(name):
    with tempfile.TemporaryDirectory() as folder:
        engine = r.Sic("words", folder)
        feed = folder + "/feed"
        r.feed(engine, name, feed)
        try:
            engine.start()
            engine.setup()
            engine.load(feed)
            engine.settle()
            found = gather(engine, name)
            np.savez_compressed(Path(os.environ["RESULTS"]) / f"bonus-{name}.npz", **found,
                                version=engine.version, commit=engine.http.ask("GET", "/version")["commitSha"])
        finally:
            engine.stop()


if __name__ == "__main__":
    for name in sys.argv[1:]:
        run(name)
