"""Document counts for the last word and its extensions, using the released server."""
import json, re, sys, tempfile
from pathlib import Path
from unseen import OUT, buyers, inputs, judged, r, route


def words(name):
    if name == "typed":
        import ordinary_inputs as typed
        typed.papers("papers")
        return sorted(Path("papers").glob("*.ndjson")), typed.WANT, typed.SETTINGS["searchableAttributes"], json.loads(
            Path(__file__).with_name("open-words.json").read_text())
    fields = ["title", "text"]
    if name == "us":
        sys.argv[1:] = ["shop", "100000"]
        buyers.prepare.main(buyers.make)
        texts = [q for _, q, _, _ in json.loads((OUT / "us.json").read_text())]
        file, size, fields = "shop.ndjson", 150000, buyers.FIELDS
    elif name == "wands":
        file, size, records = inputs(name)
        texts = [q for _, q, _, _ in records]
    else:
        s = r.load(name)
        assert f"{name} {judged.fingerprint(name)}" in Path(judged.__file__).with_suffix(".sha256").read_text().splitlines()
        file, size, texts = "feed.ndjson", len(s["ids"]), s["query"]
    endings = {re.findall(r"[^\W_]+", q.casefold())[-1] for q in texts if route(q)[2] is not None}
    return [file], size, fields, sorted(endings)


def measure(e, files, size, fields, endings):
    e.start()
    assert e.version == "0.1.0-nightly.34"
    e.wait(e.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
    settings = {"searchableAttributes": fields, "rankingRules": ["words", "typo"],
                "pagination": {"maxTotalHits": size}, "searchCutoffMs": r.LIMIT}
    e.wait(e.http.ask("PATCH", "/indexes/docs/settings", settings))
    for f in files:
        e.load(f)
    e.settle()
    assert e.http.ask("GET", "/indexes/docs/stats")["numberOfDocuments"] == size

    def count(**body):
        answer = e.http.ask("POST", "/indexes/docs/search", {"page": 1, "hitsPerPage": 1, **body})
        assert answer["processingTimeMs"] < r.LIMIT
        return answer["totalHits"]

    counts = {}
    for word in endings:
        exact = count(boolean=f'"{word}"')
        # Numbered pages count only the hits that pass the threshold, excluding even a two-letter split.
        prefix = (count(boolean=f'"{word}*"') if len(word) >= 3 else
                  count(q=word, matchingStrategy="all", rankingScoreThreshold=1.0))
        assert 0 <= exact <= prefix <= size, (word, exact, prefix)
        counts[word] = [exact, prefix]
    return counts


def main(name):
    OUT.mkdir(exist_ok=True)
    files, size, fields, endings = words(name)
    with tempfile.TemporaryDirectory() as folder:
        engine = r.Sic("words", folder)
        try:
            if name not in ("typed", "us", "wands"):
                r.feed(engine, name, files[0])
            counts = measure(engine, files, size, fields, endings)
            print(name, size, len(counts), "last words", flush=True)
            (OUT / f"counts-{name}.json").write_text(json.dumps(dict(version=engine.version, size=size, counts=counts)))
        finally:
            engine.stop()


if __name__ == "__main__":
    main(sys.argv[1])
