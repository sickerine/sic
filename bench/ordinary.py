"""Capture the default, all-word and question orders on the same store."""
import glob, json, os, re, struct, sys, tempfile
from pathlib import Path
from bench import create, named, processes, settle, start, stop
from count import opened
from ordinary_inputs import PLAN, SETTINGS, WANT, asked, papers

ROOT = Path(__file__).resolve().parent / "ordinary"


def eligible(b):
    q = b.get("q", "")
    return bool(q.strip()) and '"' not in q and not re.search(r"(?:^|\s)-\w", q) and not b.keys() & {
        "boolean", "matchingStrategy", "sort", "distinct", "facets", "attributesToSearchOn",
        "showRankingScoreDetails", "rankingScoreThreshold", "hybrid", "vector"}


def request(client, b, route, sample):
    body = {**b, "attributesToRetrieve": ["id", "title"]}
    for key in ("attributesToHighlight", "attributesToCrop", "showRankingScore"):
        body.pop(key, None)
    if route == "all":
        body["matchingStrategy"] = "all"
    end = body.pop("offset", 0) + body.get("limit", 20)
    body["limit"] = end
    path = "/indexes/docs/" + ("ask" if route == "ask" else "search")
    before = sample()
    answer = client.ask("POST", path, json.dumps(body))
    work = [x - y for x, y in zip(sample(), before)]
    assert answer["processingTimeMs"] < 60000
    hits = answer["hits"]
    return [answer["estimatedTotalHits"], [h["id"] for h in hits], [h.get("title") for h in hits[:3]], work]


def union(client, b, answers):
    a, q = answers["all"], answers["ask"]
    if max(a[0], q[0]) >= 1000 or min(a[0], q[0]) == 0:
        return min(1000, max(a[0], q[0]))
    members = set()
    for route, result in (("all", a), ("ask", q)):
        if result[0] == len(result[1]):
            members.update(result[1])
        else:
            body = {**b, "limit": result[0], "offset": 0}
            ids = request(client, body, route, lambda: [])[1]
            assert len(ids) == result[0]
            members.update(ids)
    return min(1000, len(members))


def collect(client, name, questions, sample):
    seen = {}
    with open(f"found/{name}.jsonl", "w") as f:
        for i, (kind, b) in enumerate(questions):
            answers = {}
            if eligible(b):
                key = json.dumps(b, sort_keys=True)
                if key not in seen:
                    ways = ["search", "all", "ask"]
                    shift = len(seen) % 3
                    seen[key] = {way: request(client, b, way, sample) for way in ways[shift:] + ways[:shift]}
                    seen[key]["union"] = union(client, b, seen[key])
                answers = seen[key]
            print(json.dumps([kind, b, answers], ensure_ascii=False), file=f)
            if i % 500 == 0:
                print(name, i, flush=True)
    print(name, i + 1, len(seen), "different requests", flush=True)


def run(program, files, settings, n, batches):
    with tempfile.TemporaryDirectory() as folder:
        p, c, _ = start(str(Path(program).resolve()), folder, "--experimental-ask")
        try:
            create(c, {**settings, "searchCutoffMs": 60000})
            for file in files:
                with open(file, "rb") as lines:
                    c.wait(c.ask("POST", "/indexes/docs/documents", lines, "application/x-ndjson")["taskUid"])
            settle(p, c)
            total = c.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]
            print("loaded", total, "expected", n, flush=True)
            assert total == n
            tasks = [int(os.path.basename(t)) for pid in processes(p) for t in glob.glob(f"/proc/{pid}/task/*")]
            counters = [[opened(e, True, t) for t in tasks] for e in (1, 0, 5, 3)]

            def sample():
                return [sum(struct.unpack("Q", os.read(fd, 8))[0] for fd in group) for group in counters]

            try:
                for name, rows in batches:
                    collect(c, name, rows, sample)
            finally:
                for group in counters:
                    for fd in group:
                        os.close(fd)
        finally:
            stop(p)


if __name__ == "__main__":
    program, kind = sys.argv[1:]
    Path("found").mkdir(exist_ok=True)
    print(named(program), flush=True)
    if kind == "papers":
        papers("papers")
        typed = [("key", {"q": t}) for t in json.load(open(ROOT / "typed.json"))]
        run(program, sorted(Path("papers").glob("*.ndjson")), SETTINGS, WANT,
            [("usual", json.load(open(ROOT / "usual.json"))), ("typed", typed)])
    else:
        file = f"shop/products-{kind}.ndjson"
        people = json.load(open(f"shop/questions-{kind}.json"))
        queries = asked(file, people)
        rows = [(key, b) for key, some in queries.items() for b in some]
        run(program, [file], PLAN["settings"], int(kind),
            [("shop-" + kind, rows), ("buyers-" + kind, [("buyer", {"q": b["text"]}) for b in people[:5000]])])
