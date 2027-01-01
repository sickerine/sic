"""Compare two builds on one index and collect the rankings from ordinary /search."""
from contextlib import ExitStack
import glob, json, os, random, struct, sys, tempfile
from pathlib import Path
import numpy as np
from bench import create, processes, settle, start, stop
from count import opened
import ordinary_inputs as o
import retrieval as r
import unseen, buyers, judged

out = Path("found")
out.mkdir(exist_ok=True)
root = Path(__file__).resolve().parent
name = sys.argv[1]
versions = json.loads(Path("programs/versions.json").read_text())


def corpus():
    if name == "papers":
        o.papers("papers")
        return sorted(Path("papers").glob("*.ndjson")), o.SETTINGS, o.WANT, None
    if name == "buyers":
        people = json.load(open("shop/questions-100000.json"))
        assert len(people) >= 5000
        return ["shop/products-100000.ndjson"], o.PLAN["settings"], 100000, people
    if name == "us":
        sys.argv[1:] = ["shop", "100000"]
        buyers.prepare.main(buyers.make)
        rows = [(key, q, {int(k): {"E": 1, "S": .1, "C": .01, "I": 0}[v] for k, v in g.items()}, [])
                for key, q, g, _ in json.load(open(out / "us.json"))]
        return ["shop.ndjson"], {"searchableAttributes": buyers.FIELDS}, buyers.SIZE, rows
    settings = {"searchableAttributes": ["title", "text"]}
    if name in unseen.SOURCES:
        file, size, rows = unseen.inputs(name)
        settings["pagination"] = {"maxTotalHits": size}
    else:
        if name in ("touche2020", "antique"):
            print("fingerprint", name, judged.fingerprint(name), flush=True)
        else:
            assert f"{name} {judged.fingerprint(name)}" in (root / "judged.sha256").read_text().splitlines()
        s = r.load(name)
        size, file = len(s["ids"]), "feed.ndjson"
        r.feed(r.Sic("words", "."), name, file)
        rows = [(k, q, grades, [] if skip is None else [skip]) for k, q, grades, skip in
                zip(s["qid"], s["query"], s["judged"], s["skip"])]
    return [file], settings, size, rows


def query(c, body, sample=lambda: []):
    sent = json.dumps(body)
    before = sample()
    a = c.ask("POST", "/indexes/docs/search", sent)
    work = [x-y for x, y in zip(sample(), before)]
    assert a["processingTimeMs"] < 60000, body
    ids = [str(h["id"]) for h in a["hits"]]
    assert len(ids) == len(set(ids))
    return ids, a.get("estimatedTotalHits", a.get("totalHits")), work


def relevance(c, rows, build):
    results = []
    for key, text, grades, skip in rows:
        requested = 100 + len(skip)
        ids, total, _ = query(c, {"q": text, "limit": requested, "attributesToRetrieve": ["id"]})
        assert len(ids) == min(requested, total), (key, len(ids), total)
        found = [int(i) for i in ids if int(i) not in skip][:100]
        def dcg(values):
            import math
            return sum(x/math.log2(i+2) for i, x in enumerate(values[:10]))
        ideal = dcg(sorted(grades.values(), reverse=True))
        score = 100*dcg([grades.get(i, 0) for i in found])/ideal if ideal else 0
        results.append([str(key), found, total, score])
    print(name, len(rows), np.mean([a[-1] for a in results]), flush=True)
    json.dump(dict(versions=versions, rows=results), open(out / (("base-" if build=="base" else "") + f"score-{name}.json"), "w"))


def ordinary(c, p, data, build, turn):
    if name == "papers":
        typed = [dict(q=t) for t in json.load(open(root/"ordinary/typed.json"))]
        usual = [b for _, b in json.load(open(root/"ordinary/usual.json"))]
        batches = [("typed", typed), ("usual", usual)]
    else:
        batches = [(name, [{"q": x["text"]} for x in data[:5000]])]
    tasks = [int(os.path.basename(t)) for pid in processes(p) for t in glob.glob(f"/proc/{pid}/task/*")]
    with ExitStack() as stack:
        def counter(event, tid):
            fd = opened(event, True, tid)
            stack.callback(os.close, fd)
            return fd
        fds = [[counter(e, tid) for tid in tasks] for e in (1, 0)]
        def sample():
            return [sum(struct.unpack("Q", os.read(fd, 8))[0] for fd in group) for group in fds]
        for kind, batch in batches:
            data = [None]*len(batch)
            order = list(range(len(batch)))
            random.Random(turn).shuffle(order)
            for i in order:
                body = {**batch[i], "attributesToRetrieve": ["id", "title"]}
                data[i] = query(c, body, sample)
            counts = np.array([r[-1] for r in data])
            assert (counts[:, :2].sum(axis=0)>0).all()
            print(build, turn, kind, len(batch), counts.sum(axis=0), flush=True)
            json.dump(dict(versions=versions, rows=data), open(out/f"{kind}-{build}-{turn}.json", "w"))
            if turn == 0 and build == "base":
                strict = [query(c, {**b, "attributesToRetrieve":["id"], "matchingStrategy":"all"})[:2]
                          if b.get("q") and not set(b)&{"boolean","matchingStrategy","sort","distinct","hybrid","vector"} else None for b in batch]
                json.dump(strict, open(out/f"{kind}-all.json", "w"))


files, settings, size, rows = corpus()
with tempfile.TemporaryDirectory() as folder:
    def launch(build):
        return start(str(Path("programs", build).resolve()), folder)
    p, c, _ = launch("new")
    try:
        create(c, {**settings, "searchCutoffMs":60000})
        for file in files:
            with open(file, "rb") as f:
                while chunk := f.read(32<<20):
                    c.wait(c.ask("POST", "/indexes/docs/documents", chunk+f.readline(), "application/x-ndjson")["taskUid"])
        settle(p, c)
        assert c.ask("GET","/indexes/docs/stats")["numberOfDocuments"] == size
        if name not in ("buyers", "papers"):
            relevance(c, rows, "new")
    finally:
        stop(p)
    if name not in ("buyers","papers"):
        p,c,_ = launch("base")
        try:
            settle(p,c)
            relevance(c, rows, "base")
        finally:
            stop(p)
    if name in ("buyers","papers"):
        for turn in range(3):
            for build in (["base","new"] if turn%2==0 else ["new","base"]):
                p, c, _ = launch(build)
                try:
                    settle(p, c)
                    ordinary(c, p, rows, build, turn)
                finally:
                    stop(p)
        # Evict only this runner's idle segments. Open the store with one empty query, then measure the search.
        from cold_words import io, faults, evict
        segments = [str(p) for p in Path(folder,"data").rglob("*") if p.suffix in (".seg",".part") and p.is_file()]
        assert segments
        batches = [("buyers", [{"q": x["text"]} for x in rows[:5000]])] if name=="buyers" else [
            ("typed", [{"q":t} for t in json.load(open(root/"ordinary/typed.json"))]),
            ("usual", [b for _,b in json.load(open(root/"ordinary/usual.json"))])]
        for kind, batch in batches:
            got = []
            for j, i in enumerate(random.Random(36).sample(range(len(batch)), 32)):
                for build in (["base","new"] if j%2==0 else ["new","base"]):
                    if not evict(segments):
                        print("segments still resident", kind, i, build)
                        continue
                    p,c,_ = launch(build)
                    try:
                        query(c, {"q":"", "limit":1,"attributesToRetrieve":["id"]})
                        pids = processes(p)
                        _,_,delta = query(c,{**batch[i],"attributesToRetrieve":["id","title"]},lambda:[io(pids),faults(pids)])
                        got.append([i,build,*delta])
                    finally:
                        stop(p)
            json.dump(got, open(out/f"{kind}-cold.json","w"))
    if name == "buyers":
        # Distinct and multi-search are not in the bare buyer list. Exercise them separately on the same snapshot.
        sample = random.Random(36).sample(range(5000), 200)
        for build in ["base", "new"]:
            p,c,_ = launch(build)
            try:
                collected = []
                details = []
                for i in sample:
                    b = {"q":rows[i]["text"], "attributesToRetrieve":["id","brand"], "distinct":"brand", "showRankingScore":True}
                    def ask(extra):
                        return c.ask("POST","/indexes/docs/search",json.dumps({**b,**extra}))
                    full = ask({"limit":20})
                    with_facets = {"indexUid":"docs",**b, "facets":["brand","rating"], "limit":20}
                    m = c.ask("POST","/multi-search",json.dumps({"queries":[with_facets,{**with_facets,"limit":0}]}))["results"]
                    parts = [ask({"page":n,"hitsPerPage":10}) for n in (1,2)]
                    def ids(l): return [r["id"] for r in l]
                    scores = [r["_rankingScore"] for r in full["hits"]]
                    details.append(dict(i=i,q=b["q"],full=full,pages=parts,facets=m))
                    collected.append([i,ids(full["hits"]),full["estimatedTotalHits"],
                                      ids(full["hits"]) == ids(m[0]["hits"]),
                                      ids(full["hits"]) == ids(parts[0]["hits"]+parts[1]["hits"]),
                                      parts[0]["totalHits"] == parts[1]["totalHits"],
                                      m[0]["facetDistribution"] == m[1]["facetDistribution"],
                                      scores == sorted(scores,reverse=True)])
                json.dump(collected,open(out/f"distinct-{build}.json","w"))
                json.dump(details,open(out/f"brand-{build}.json","w"))
            finally:
                stop(p)
    if name == "papers":
        # A fixed addition in word five of each of 300 different titles. The old keyboard set has 36 such events.
        import re
        randomizer = random.Random(36)
        titles = []
        known = set()
        for file in files:
            with open(file) as stream:
                for line in stream:
                    words = re.findall(r"[a-z]+", (json.loads(line).get("title") or "").casefold())
                    if len(words)<5 or len(words[4])<4 or len(words[4])>20: continue
                    whole = " ".join(words[:5])
                    if whole in known: continue
                    known.add(whole)
                    titles.append(whole)
                    if len(titles)==10000:break
            if len(titles)==10000:break
        assert len(titles)==10000
        events = []
        for title in randomizer.sample(titles,300):
            place = randomizer.randrange(title.rindex(" ")+1,len(title))
            events.append([title[:place], title[:place+1]])
        for build in ["base", "new"]:
            p,c,_ = launch(build)
            try:
                data = [[pair,[query(c, {"q":t,"attributesToRetrieve":["id"]})[0] for t in pair]] for pair in events]
                json.dump(data,open(out/f"fifth-{build}.json","w"))
            finally:
                stop(p)
