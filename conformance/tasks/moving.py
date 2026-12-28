#!/usr/bin/env python3
"""Moves a large Meilisearch over to sic with a dump, and compares everything with what it was before.

    moving.py MEILISEARCH SIC FILE... [--dump FILE] [--seed N] [--folder FOLDER] [-- OPTIONS OF BOTH]

The files have a document with a unique `id` per line. Meilisearch gets them with settings of all kinds, two
small indexes, keys, webhooks, rules and tasks of every outcome, and makes a dump. Then sic and another Meilisearch
start from it, one after the other. All three are asked the same: every document by its id and all of them in
their order, the settings, keys, tasks and batches, and random searches. What sic answers otherwise than the
Meilisearch that made the dump is printed, with what the other Meilisearch says. With --dump the dump is kept.
"""

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from both import Server, differences, plain

Server.PATIENCE = 3600
AT_ONCE = 10_000
SETTINGS = {
    "searchableAttributes": ["title", "text", "by"],
    "filterableAttributes": ["type", "by", "score", "time", {"attributePatterns": ["desc*"], "features": {"facetSearch": False, "filter": {"equality": True, "comparison": True}}}],
    "sortableAttributes": ["time", "score"],
    "displayedAttributes": ["*"],
    "rankingRules": ["words", "typo", "proximity", "attributeRank", "sort", "wordPosition", "exactness", "score:desc"],
    "stopWords": ["the", "of", "a"],
    "synonyms": {"js": ["javascript"], "ycombinator": ["yc", "hacker news"]},
    "separatorTokens": ["&"],
    "dictionary": ["C++"],
    "typoTolerance": {"minWordSizeForTypos": {"oneTypo": 4, "twoTypos": 9}, "disableOnWords": ["rust"], "disableOnAttributes": ["by"]},
    "faceting": {"maxValuesPerFacet": 30, "sortFacetValuesBy": {"by": "count"}},
    "pagination": {"maxTotalHits": 5000},
    "searchCutoffMs": 60_000,
    "localizedAttributes": [{"attributePatterns": ["title"], "locales": ["eng"]}],
}
WORDS = "google apple startup javascript python rust database search privacy linux compiler javscript goverment yc money why how the best show ask open source web app".split()


def digest(document):
    """What's in a document, without and with the order of its fields."""
    return tuple(hashlib.blake2b(json.dumps(document, sort_keys=s).encode(), digest_size=8).digest() for s in (True, False))


class Watch:
    """The largest memory of the server that starts from a dump, looked at ten times a second."""

    def __init__(self, dump):
        self.dump, self.own, self.resident, self.over = str(dump), 0, 0, False
        self.thread = threading.Thread(target=self.look, daemon=True)
        self.thread.start()

    def look(self):
        while not self.over:
            own = resident = 0
            for line in subprocess.run(["ps", "-Awwo", "pid=,rss=,args="], capture_output=True, text=True).stdout.splitlines():
                pid, size, command = line.split(None, 2)
                if f"--import-dump {self.dump}" not in command:
                    continue
                resident += int(size)
                # Only Linux tells what of it isn't files.
                with contextlib.suppress(OSError):
                    own += int(Path(f"/proc/{pid}/status").read_text().split("RssAnon:")[1].split()[0])
            self.own, self.resident = max(self.own, own), max(self.resident, resident)
            time.sleep(0.1)

    def end(self):
        self.over = True
        self.thread.join()
        return f"{self.resident // 1024} MB resident at most{f', {self.own // 1024} MB of its own' if self.own else ''}"


def size(folder):
    return sum(p.stat().st_blocks * 512 for p in Path(folder).rglob("*") if p.is_file()) // 1_000_000


def make(s, files):
    """Gives Meilisearch everything that a dump has."""
    def ask(*request):
        status, answer = s.ask(*request)
        if status >= 400:
            sys.exit(f"{request[:2]} gave {answer}")
        return answer

    ask("PATCH", "/experimental-features", {"containsFilter": True, "editDocumentsByFunction": True})
    ask("PATCH", "/indexes/large/settings", SETTINGS)
    for path in files:
        ask("POST", "/indexes/large/documents", Path(path).read_bytes(), "application/x-ndjson")
    ask("POST", "/indexes", {"uid": "small", "primaryKey": "key"})
    ask("PATCH", "/indexes/small/settings", {"filterableAttributes": ["n"], "distinctAttribute": "n", "embedders": {"mine": {"source": "userProvided", "dimensions": 3}}})
    ask("POST", "/indexes/small/documents", [{"key": f"k{i}", "n": i % 50, "text": WORDS[i % len(WORDS)], "_vectors": {"mine": [i, 1, i % 7]}} for i in range(2000)])
    ask("POST", "/indexes", {"uid": "empty"})
    # Tasks that fail, that are canceled, and others that say something about themselves.
    ask("POST", "/indexes/small/documents", [{"n": "no key"}])
    ask("PATCH", "/indexes/nowhere", {"primaryKey": "x"})
    ask("POST", "/indexes/small/documents/delete", {"filter": "n = 3"})
    ask("POST", "/indexes/small/documents/edit", {"filter": "n = 4", "function": "doc.text = `${doc.text} edited`"})
    ask("DELETE", "/indexes/small/documents/k5")
    ask("PUT", "/indexes/small/documents?customMetadata=mine", [{"key": "k6", "more": {"nested": [1, 2.5, None]}}])
    ask("POST", "/indexes", {"uid": "other"})
    ask("POST", "/swap-indexes", [{"indexes": ["empty", "other"]}])
    ask("DELETE", "/indexes/other")
    s.settle()
    # This keeps the queue busy, so that there's something to cancel.
    ask("PUT", "/indexes/large/documents", Path(files[0]).read_bytes(), "application/x-ndjson")
    ask("POST", "/indexes/small/documents", [{"key": "canceled"}])
    ask("POST", "/tasks/cancel?indexUids=small&statuses=enqueued")
    s.settle()
    later = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for n, key in enumerate([{"actions": ["search"], "indexes": ["large"], "expiresAt": later}, {"actions": ["*"], "indexes": ["*"], "expiresAt": None},
                             {"actions": ["documents.*", "tasks.get"], "indexes": ["sm*"], "expiresAt": None}]):
        ask("POST", "/keys", {"name": f"key {n}", "description": "one of mine", **key})
    ask("POST", "/webhooks", {"url": "http://127.0.0.1:9/hook", "headers": {"x-mine": "yes"}})
    s.settle()


class Seen:
    """Everything that a server answers."""

    def __init__(self, s, ids, seed):
        r = random.Random(seed)
        self.answers = {}
        self.tasks = {}
        for what in ("tasks", "batches"):
            rows, at = [], ""
            while at is not None:
                page = s.ask("GET", f"/{what}?limit=500{at}")[1]
                rows += page["results"]
                at = f"&from={page['next']}" if page["next"] is not None else None
            for x in rows:
                self.answers[f"{what} {x['uid']}"] = x
        for path in ("/keys?limit=100", "/webhooks", "/experimental-features", "/dynamic-search-rules", "/indexes?limit=100", "/network", "/version"):
            self.answers[path] = s.ask("GET", path)
        self.answers.pop("/version")
        stats = s.ask("GET", "/stats")[1]["indexes"]
        for uid in stats:
            self.answers[f"stats of {uid}"] = {k: stats[uid][k] for k in ("numberOfDocuments", "isIndexing", "fieldDistribution", "numberOfEmbeddings", "numberOfEmbeddedDocuments")}
            self.answers[f"settings of {uid}"] = s.ask("GET", f"/indexes/{uid}/settings")
        self.answers["small documents"] = s.ask("GET", "/indexes/small/documents?limit=3000&retrieveVectors=true")
        self.documents = {}
        for at in range(0, len(ids), AT_ONCE):
            some = ids[at : at + AT_ONCE]
            for d in s.ask("POST", "/indexes/large/documents/fetch", {"ids": some, "limit": AT_ONCE})[1]["results"]:
                self.documents[d["id"]] = digest(d)
        self.order, total = hashlib.blake2b(), 0
        for at in range(0, len(ids) + 1, 100_000):
            page = s.ask("GET", f"/indexes/large/documents?fields=id&limit=100000&offset={at}")[1]
            self.order.update(json.dumps([d["id"] for d in page["results"]]).encode())
            total = page["total"]
        self.answers["how many, and their order"] = total, self.order.hexdigest()
        keys = s.ask("GET", "/keys?limit=100")[1]["results"]
        for n in range(400):
            q = {"q": " ".join(r.choice(WORDS) for _ in range(r.randrange(4))), "limit": r.choice([5, 20]), "showRankingScore": r.random() < 0.5}
            if r.random() < 0.4:
                q["filter"] = r.choice(["type = story", "score > 50", "time > 1400000000 AND type = comment", "by = pg", "descendants > 20", "title CONTAINS rust", "by NOT EXISTS", "id > 3"])
            if r.random() < 0.3:
                q["sort"] = [r.choice(["time:desc", "score:asc", "score:desc"])]
            if r.random() < 0.3:
                q["facets"] = [r.choice(["type", "by", "score"])]
            if r.random() < 0.3:
                q |= {"attributesToHighlight": ["title", "text"], "attributesToCrop": ["text"], "showMatchesPosition": True}
            if r.random() < 0.2:
                q |= {"page": r.randrange(1, 4), "hitsPerPage": 7}
                q.pop("limit")
            answer = s.ask("POST", "/indexes/large/search", q)
            for k in ("processingTimeMs", "requestUid"):
                answer[1].pop(k, None)
            self.answers[f"search {json.dumps(q)}"] = answer
        for i in range(20):
            q = {"vector": [i, 1, i % 5], "hybrid": {"embedder": "mine", "semanticRatio": 1}, "limit": 10, "showRankingScore": True}
            answer = s.ask("POST", "/indexes/small/search", q)
            for k in ("processingTimeMs", "requestUid"):
                answer[1].pop(k, None)
            self.answers[f"small search {json.dumps(q)}"] = answer
        # What each key may do.
        for key in keys:
            for method, path in (("POST", "/indexes/large/search"), ("POST", "/indexes/small/search"), ("GET", "/indexes/small/documents?limit=1"), ("GET", "/tasks?limit=1"), ("GET", "/keys")):
                self.answers[f"{method} {path} with {key['name']} {key['description']}"] = as_key(s, method, path, key["key"])


def as_key(s, method, path, key):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", s.port)
    c.request(method, path, "{}" if method == "POST" else None, {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    r = c.getresponse()
    r.read()
    c.close()
    return r.status


def report(first, ours, again, since, name="sic"):
    """Prints what's answered otherwise than before the move, and whether a Meilisearch that moved as well does the same."""
    count = shared = 0
    for what in dict.fromkeys([*first, *ours]):
        a, b, c = (plain(json.loads(json.dumps(x.get(what))), since) for x in (first, ours, again))
        found = list(differences(a, b))
        if not found:
            continue
        count += 1
        if not list(differences(c, b)):
            shared += 1
            print(f"{what}: as a Meilisearch that starts from the dump")
            found = found[:2]
        else:
            print(f"{what}: only {name}")
        again_there = {where: y for where, _, y in differences(a, c)}
        for where, x, y in found[:5]:
            texts = [json.dumps(v) for v in (x, y, again_there.get(where, x))]
            # Of long ones, from shortly before they part.
            start = max(0, len(os.path.commonprefix(texts[:2])) - 100) if max(map(len, texts)) > 300 else 0
            print(f"    {where}\n      before {texts[0][start:][:300]}\n      {name:6} {texts[1][start:][:300]}\n      again  {texts[2][start:][:300]}")
    print(f"{len(first)} answers compared, {count} differ, {shared} of them the same way in Meilisearch")
    return count - shared


def main():
    more = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("meilisearch", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("sic", type=lambda x: Path(x).expanduser().resolve())
    p.add_argument("files", nargs="+")
    p.add_argument("--dump")
    p.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    p.add_argument("--folder")
    o = p.parse_args(sys.argv[1 : sys.argv.index("--")] if more else sys.argv[1:])
    root, ids = Path(tempfile.mkdtemp(dir=o.folder)), []
    for path in o.files:
        with open(path, "rb") as f:
            ids += [json.loads(line)["id"] for line in f]
    print(f"seed {o.seed}: {len(ids)} documents", flush=True)
    server = None
    try:
        began = time.monotonic()
        server = Server(o.meilisearch, root / "first", *more)
        make(server, o.files)
        print(f"Meilisearch has taken them after {time.monotonic() - began:.0f} s, {size(root / 'first/data')} MB on the disk", flush=True)
        # A dump has its own task as one that isn't done, and is all that's in the queue by then.
        first = Seen(server, ids, o.seed)
        began = time.monotonic()
        task = server.ask("POST", "/dumps")[1]["taskUid"]
        server.settle()
        told = server.ask("GET", f"/tasks/{task}")[1]
        if told["status"] != "succeeded":
            sys.exit(f"no dump: {told}")
        made = root / "first/dumps" / f"{told['details']['dumpUid']}.dump"
        path = Path(shutil.move(made, o.dump or root / "it.dump")).resolve()
        print(f"dump: {time.monotonic() - began:.1f} s, {path.stat().st_size / 1e6:.0f} MB", flush=True)
        server.stop(signal.SIGKILL)
        shutil.rmtree(root / "first")
        seen = {}
        for name, program in (("sic", o.sic), ("Meilisearch", o.meilisearch)):
            folder = root / name
            folder.mkdir()
            watch, since = Watch(path), time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 5))
            server = Server(program, folder, "--import-dump", str(path), *more)
            server.settle()
            print(f"{name} started from it in {server.took:.1f} s with {watch.end()}, {size(folder / 'data')} MB on the disk", flush=True)
            seen[name] = Seen(server, ids, o.seed), since
            uid = server.ask("POST", "/indexes/small/documents", [{"key": "new", "_vectors": {"mine": None}}])[1].get("taskUid")
            server.settle()
            print(f"    its next task has uid {uid} and {server.ask('GET', f'/tasks/{uid}')[1]['status']}", flush=True)
            server.stop()
            shutil.rmtree(folder)
        (ours, since), (again, _) = seen["sic"], seen["Meilisearch"]
        for name, x in (("sic", ours), ("Meilisearch", again)):
            wrong, moved = (sum(x.documents.get(i, (0, 0))[n] != first.documents[i][n] for i in ids) for n in (0, 1))
            print(f"{name}: {wrong} of {len(ids)} documents are missing or different, {moved} if the order of their fields counts")
        print(f"{sum(ours.documents[i][1] != again.documents[i][1] for i in ids)} documents have their fields in another order in sic than in the other Meilisearch")
        report(first.answers, ours.answers, again.answers, since)
    finally:
        if server and server.process.poll() is None:
            server.stop(signal.SIGKILL)
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
