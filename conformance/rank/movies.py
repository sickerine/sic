"""Compare the public plain-search entry point against Meilisearch on movies.json."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from compare import difference, reference
from oracle import Oracle

QUERIES = ["", "star wars", "star wars ", "spider man", "batman", "batmn ",
           "the matrix", "lord of the rings", '"harry potter"', "harry -potter",
           "inception", "avengers", "back to the future", "ironman ", "casablanca",
           "spirited away", "Amélie", "science fiction", "wizard of oz", "nightmare ",
           "star trek", "harr", "spide", "godfat", "interstel", "neverexists"]


def run(args):
    records = json.loads(args.corpus.read_text())
    queries = [dict(q=q, strategy="last") for q in QUERIES]
    fields = args.fields.split(",")
    with tempfile.TemporaryDirectory(dir=args.binary.resolve().parent) as tmp:
        data = Path(tmp) / "movies.ndjson"
        with data.open("w") as stream:
            for record in records:
                print(json.dumps(record, ensure_ascii=False), file=stream)
        job = dict(directory=str(Path(tmp) / "index"), fields=fields, file=str(data), queries=queries)
        output = subprocess.check_output([args.binary], input=json.dumps(job), text=True)
        answers = [json.loads(line) for line in output.splitlines()]
    assert len(answers) == len(queries)
    failures = 0
    with Oracle(args.port) as server, args.failures.open("w") as log:
        server.write("PATCH", "/settings", {"searchableAttributes": fields})
        server.write("POST", "/documents", records)
        for q, actual in zip(queries, answers):
            expected = reference(server, q)
            if expected != actual:
                failures += 1
                kind = difference(expected, actual)
                print(q["q"], kind, actual["total"], expected["total"])
                print(json.dumps(dict(kind=kind, mode="movies", settings={"rules": []},
                                      q=q, actual=actual, expected=expected)), file=log)
    print(f"{len(queries)-failures}/{len(queries)} identical on {len(records)} documents, {fields}")
    return bool(failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("port", type=int)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("failures", type=Path)
    parser.add_argument("--fields", default="*")
    raise SystemExit(run(parser.parse_args()))
