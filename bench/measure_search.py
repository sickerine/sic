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
    finally:
        stop(p)

    import gzip, signal, subprocess, time, re
    perf = os.environ["PERF"]
    if name == "buyers":
        batches = [(name, [dict(q=x['text']) for x in rows[:5000]])]
    else:
        typed = json.load(open(root/'ordinary/typed.json'))
        batches = [('usual', [b for _, b in json.load(open(root/'ordinary/usual.json'))]),
                   ('typed', [dict(q=typed[i]) for i in json.load(open(root/'ordinary/events.json'))])]

    def sample(p, c, label, batch):
        target = ','.join(processes(p))
        f = str(out/label)
        cmd = [perf, 'record', '-o', '/tmp/s.data', '-F', '997', '-e', 'cpu-clock:u',
               '--call-graph', 'dwarf,4096', '-p', target]
        batch = batch[:]
        random.Random(36).shuffle(batch)
        for b in batch[:100]:
            query(c, b)
        t0 = time.monotonic()
        proc = subprocess.Popen(cmd)
        time.sleep(.2)
        repeats = 0
        try:
            while time.monotonic()-t0 < 14 or repeats < 1:
                assert proc.poll() is None
                for b in batch:
                    query(c, b)
                repeats += 1
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
            rc = proc.wait()
        print(label, len(batch), repeats, rc, flush=True)
        assert os.stat('/tmp/s.data').st_size > 4096
        for how in ('--children', '--no-children'):
            with open(f+how+'.txt', 'w') as g:
                subprocess.run([perf, 'report', '--stdio', '-i', '/tmp/s.data', '--sort', 'symbol', how,
                                '--percent-limit', '0.01', '-g', 'none', '-n'], stdout=g, check=True)
        with gzip.open(f+'.txt.gz', 'wb', compresslevel=2) as g:
            with subprocess.Popen([perf, 'script', '-i', '/tmp/s.data', '-F', 'comm,tid,period,ip,sym,dso'],
                                  stdout=subprocess.PIPE) as script:
                for line in script.stdout:
                    g.write(line)
                assert script.wait() == 0

    groups = {}
    for build in ['base', 'new']:
        p, c, _ = launch(build)
        try:
            settle(p, c)
            for kind, batch in batches:
                bodies = [{**b, 'attributesToRetrieve':['id','title']} for b in batch]
                if build == 'base':
                    first, fill = [], []
                    for b in bodies:
                        if not b.get('q') or set(b)&{'boolean','matchingStrategy','sort','distinct','hybrid','vector','offset','page','limit'}:
                            continue
                        if not 2 <= len(re.findall(r'[^\W_]+', b['q'])) <= 4:
                            continue
                        full = query(c, {**b,'matchingStrategy':'all'})[0]
                        (first if len(full) == 20 else fill).append(b)
                    groups[kind] = [('all', bodies), ('full', first), ('fill', fill)]
                for case, queries in groups[kind]:
                    if queries:
                        sample(p, c, f'{kind}-{build}-{case}', queries)
        finally:
            stop(p)
