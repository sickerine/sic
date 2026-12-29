#!/usr/bin/env python3
"""What people really asked: 1,000 questions to Paper Finder, each engine asked as it is out of the box.

    real.py questions FILE                      fetches them, always the same 1,000. Needs the package `datasets`
    real.py ask FILE RESULTS NAME=ADDRESS...    asks servers that run already, wherever they are

NAME is sic, meilisearch or elasticsearch, with anything behind it to tell two of a kind apart, and ADDRESS that of the index:

    real.py ask real.json results.json sic=http://a:7700/indexes/docs meilisearch=http://b:7700/indexes/docs elasticsearch=http://c:9200/docs

Every server holds the same records. Only they are asked, nothing of theirs is changed. In Elasticsearch the words are looked for in
the field FIELD, `text` if the environment doesn't say otherwise. SIC_KEY, MEILISEARCH_KEY and ELASTICSEARCH_KEY are keys, if one is
needed. The servers take turns: once each to warm up, then five rounds of all questions, one question at a time, of which each
question's middle time counts, and then five seconds of 16 clients at once. The way there and back is in all times. `way` is how
long a request takes that does nothing.

    real.py elasticsearch FILE                  on the records of race.py, also with nothing in memory: after `race.py load plain`
    real.py sic FILE FOLDER                     and `merge plain`, and after `race.py load sic`. Results go to WORK/same.json

The questions are from the ScholarQA and Paper Finder User Interaction Dataset by Ai2, allenai/asta-user-interactions on Hugging
Face, under ODC-BY 1.0. The people who asked had agreed to that. Many ask in whole sentences, and in any language. sic and
Meilisearch take the first ten words of each, Elasticsearch takes all: a third of the questions are longer than that. Paper Finder
also searches by meaning, which none of the three does here. See same.py for what `usual` asks of each.
"""
import http.client, json, multiprocessing, os, random, re, shutil, socket, statistics, sys, time, urllib.parse
import machine, race, same
from engines import Elasticsearch, Meilisearch

SET, REVISION, COUNT = "allenai/asta-user-interactions", "cc6aba06bd3543dcb84c14cc7939d41b93a2b2b3", 1000
ROUNDS, CLIENTS, SECONDS = 5, 16, 5
KINDS = ("sic", "meilisearch", "elasticsearch")
USUAL, FIELD = same.ROWS["usual"], os.environ.get("FIELD", "text")


def questions(file):
    from datasets import load_dataset
    rows = load_dataset(SET, "optin_queries", split="train", revision=REVISION)
    texts = sorted({" ".join(q.split()) for q, tool in zip(rows["query"], rows["tool"]) if tool == "pf" and q and q.strip()})
    with open(file, "w") as f:
        json.dump([{"words": q.split(" ")} for q in random.Random(1).sample(texts, COUNT)], f, indent=1)
    print(COUNT, "of", len(texts), "different questions")


class Server:
    def __init__(self, name, address):
        self.name, self.url = name, urllib.parse.urlsplit(address.rstrip("/"))
        self.kind = next((k for k in KINDS if name.startswith(k)), None)
        if not self.kind or self.url.scheme not in ("http", "https") or not self.url.hostname or not self.url.path:
            raise SystemExit(f"{name}={address}: begin the name with one of {', '.join(KINDS)}, and end the address with the index")
        self.elastic, self.connection, self.limit = self.kind == "elasticsearch", None, None
        key = os.environ.get(self.kind.upper() + "_KEY")
        self.headers = {"Content-Type": "application/json", **({"Authorization": f"{'ApiKey' if self.elastic else 'Bearer'} {key}"} if key else {})}

    def send(self, method, path, body=None):
        if not self.connection:
            kind = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
            self.connection = kind(self.url.hostname, self.url.port, timeout=120)
            try:
                self.connection.connect()
            except OSError as e:
                raise SystemExit(f"{self.name}: nothing answers at {self.url.netloc}: {e}")
            self.connection.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.connection.request(method, path, body, self.headers)
        answer = self.connection.getresponse()
        data = answer.read()
        if answer.status != 200:
            raise SystemExit(f"{self.name}: {method} {path}: {answer.status} {data[:500]!r}")
        return data

    def look(self):
        """What it is, how many records it has, and how long it may search."""
        path, how = (Elasticsearch if self.elastic else Meilisearch).tells
        said = self.send("GET", path).decode()
        # sic tells Meilisearch's version to those who ask for it, and its own beside it.
        own = re.search(r'"sicVersion"\s*:\s*"([^"]+)"', said)
        found = own if self.kind == "sic" else None if own else re.search(how, said)
        if not found:
            raise SystemExit(f"{self.name}: {self.url.netloc} isn't {self.kind}")
        version = found[1]
        if self.elastic:
            # Without this field it would find nothing, very quickly.
            if not any(i["mappings"] for i in json.loads(self.send("GET", f"{self.url.path}/_mapping/field/{FIELD}")).values()):
                raise SystemExit(f"{self.name}: no field {FIELD} in {self.url.path}")
            if not same.splits(lambda *what: json.loads(self.send(*what)), self.url.path, FIELD):
                raise SystemExit(f"{self.name}: the field {FIELD} doesn't split a question into words")
            return {"version": version, "records": json.loads(self.send("GET", self.url.path + "/_count"))["count"]}
        self.limit = json.loads(self.send("GET", self.url.path + "/settings/search-cutoff-ms")) or 1500
        return {"version": version, "records": json.loads(self.send("GET", self.url.path + "/stats"))["numberOfDocuments"], "limit": self.limit}

    def request(self, q):
        """The same as in same.py, for this index and field."""
        if self.elastic:
            body = json.loads(same.Theirs.request(None, USUAL, q)[2])
            body["query"]["match"] = {FIELD: body["query"]["match"]["text"]}
            return self.url.path + "/_search?request_cache=false", json.dumps(body)
        return self.url.path + "/search", same.Copy.request(None, USUAL, q)[2]

    def ask(self, q):
        """How many milliseconds it took, and whether time may have run out."""
        path, body = self.request(q)
        began = machine.now()
        data = self.send("POST", path, body)
        took = (machine.now() - began) * 1000
        if self.elastic:
            return took, b'"timed_out":true' in data
        return took, int(re.search(rb'"processingTimeMs":(\d+)', data)[1]) >= self.limit

    def way(self):
        times = []
        for _ in range(200):
            began = machine.now()
            self.send("GET", "/" if self.elastic else "/health")
            times.append((machine.now() - began) * 1000)
        return statistics.median(times)

    def client(self, asked, seed, results):
        try:
            self.connection, chance, times = None, random.Random(seed), []
            for q in chance.sample(asked, min(20, len(asked))):
                self.ask(q)
            began = machine.now()
            while machine.now() - began < SECONDS:
                times.append(self.ask(chance.choice(asked))[0])
            results.put((times, machine.now() - began))
        except BaseException as e:
            results.put((repr(e), 0))

    def many(self, asked):
        results = multiprocessing.Queue()
        clients = [multiprocessing.Process(target=self.client, args=(asked, i, results)) for i in range(CLIENTS)]
        [c.start() for c in clients]
        found = [results.get() for _ in clients]
        [c.join() for c in clients]
        if failed := [what for what, seconds in found if not seconds]:
            raise SystemExit(f"{self.name}: {failed[0]}")
        return {**race.summary([t for times, _ in found for t in times]), "a_second": sum(len(times) / s for times, s in found)}


def ask(file, results, *servers):
    asked = json.load(open(file))
    servers = [Server(*s.split("=", 1)) for s in servers]
    if len({s.name for s in servers}) < len(servers):
        raise SystemExit("give each server a name of its own")
    out = {s.name: {**s.look(), "way": s.way()} for s in servers}
    if len({o["records"] for o in out.values()}) > 1:
        raise SystemExit(f"not the same records: { {name: o['records'] for name, o in out.items()} }")
    times, cut = {s.name: [[] for _ in asked] for s in servers}, {s.name: set() for s in servers}
    for n in range(ROUNDS + 1):
        for s in servers[n % len(servers):] + servers[:n % len(servers)]:
            for i, q in enumerate(asked):
                took, short = s.ask(q)
                if n:
                    times[s.name][i].append(took)
                if short:
                    cut[s.name].add(i)
    for s in servers:
        out[s.name] |= {"questions": len(asked), "one": race.summary([statistics.median(t) for t in times[s.name]]), "cut off": len(cut[s.name]), "many": s.many(asked)}
        o = out[s.name]
        print(f"{s.name} {o['version']}, {o['records']:,} records: typical {o['one']['p50']:.2f} ms, slow {o['one']['p95']:.2f} ms, {o['many']['a_second']:,.0f} answers a second "
              f"for {CLIENTS} at once, {o['cut off']} questions cut off, way {o['way']:.2f} ms", flush=True)
    with open(results, "w") as f:
        json.dump({"when": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "servers": out}, f, indent=1)


def on_race(name, file, folder=None):
    same.ROWS["real"] = {**USUAL, "name": "real"}
    if folder:
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(f"{race.WORK}/sic", folder + "/sic", ignore=shutil.ignore_patterns("side"))
        side = same.Copy(folder + "/sic")
        side.arrange(name, "real", {})
    else:
        side = same.Theirs()
    same.measured(side, name, ["real"], json.load(open(file)))


def main(step="", *rest):
    if step == "questions" and len(rest) == 1:
        return questions(*rest)
    if step == "ask" and len(rest) > 2 and all("=" in s for s in rest[2:]):
        return ask(*rest)
    if step == "elasticsearch" and len(rest) == 1 or step == "sic" and len(rest) == 2:
        return on_race(step, *rest)
    sys.exit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:])
