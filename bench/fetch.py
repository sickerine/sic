#!/usr/bin/env python3
"""Compares how fast sic and Meilisearch return stored documents over HTTP: one by its ID, and many at once.

    fetch.py SIC MEILISEARCH DATA NAME [--rounds N] [--keep DIR]        writes fetch.json; NAME is sic's commit

DATA is the folder that bench.py takes, of which the first file of papers is loaded, once for each. In a round both servers are
started, one after the other, and asked the same over one connection, which is timed until the reply's last byte is there. The next
round begins with the other one. With DIR the databases are kept there, and those that are there already are only read.
"""
import argparse, datetime, json, os, random, statistics, tempfile
from bench import SETS, clock, create, settle, start, stop, summary

HERE = os.path.dirname(os.path.abspath(__file__))
FIELDS = ["id", "title", "publication_year"]
MANY = 1000


def load(server, folder, file):
    os.makedirs(folder)
    process, client, _ = start(server, folder)
    create(client, SETS["openalex"]["settings"])
    with open(file, "rb") as body:
        task = client.ask("POST", "/indexes/docs/documents", body, "application/x-ndjson")["taskUid"]
    client.wait(task)
    settle(process, client)
    stop(process)


def requests(ids):
    """What's asked, the same in each round: 200 papers and 40 times many of them, from all over."""
    chance = random.Random(1)
    places = [chance.randrange(len(ids) - MANY) for _ in range(40)]
    many = [f"/indexes/docs/documents?limit={MANY}&offset={at}" for at in places]
    return {"one": [f"/indexes/docs/documents/{id}" for id in chance.sample(ids, 200)], "many": many,
            "fields": [f"{path}&fields={','.join(FIELDS)}" for path in many]}


def same(one, other):
    """Whether two replies have the same documents. Meilisearch changes the last digit of some long numbers when it reads a document."""
    a, b = (json.loads(reply, parse_float=lambda x: f"{float(x):.14g}") for reply in (one, other))
    return a == b


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for x in ("sic", "meilisearch", "data", "name"):
        p.add_argument(x)
    p.add_argument("--rounds", type=int, default=5), p.add_argument("--keep")
    a = p.parse_args()
    temporary = tempfile.TemporaryDirectory()
    servers = {name: (os.path.abspath(path), os.path.join(os.path.abspath(a.keep or temporary.name), name)) for name, path in (("meilisearch", a.meilisearch), ("sic", a.sic))}
    file = os.path.join(a.data, "openalex", "0000.ndjson")
    with open(file, "rb") as f:
        ids = [json.loads(line)["id"] for line in f]
    for server, folder in servers.values():
        if not os.path.exists(folder):
            load(server, folder, file)
    asked, took, replies = requests(ids), {name: {} for name in servers}, {name: {} for name in servers}
    version = None
    for i in range(a.rounds):
        for name in sorted(servers, reverse=i % 2 == 1):
            process, client, _ = start(*servers[name])
            if name == "meilisearch" and i == 0:
                version = client.ask("GET", "/version")["pkgVersion"]
            for kind, paths in asked.items():
                # All of it once before, so that everything is in memory.
                replies[name][kind] = [client.send("GET", path) for path in paths]
                times = []
                for path in paths:
                    began = clock()
                    client.send("GET", path)
                    times.append((clock() - began) * 1000)
                took[name].setdefault(kind, []).append(summary(times))
            stop(process)
    kinds = {}
    for kind, paths in asked.items():
        pairs = list(zip(*(replies[name][kind] for name in servers)))
        other, rounded = sum(not same(x, y) for x, y in pairs), sum(x != y for x, y in pairs)
        kinds[kind] = {"asked": len(paths), "other_replies": other, "other_digits": rounded - other, "reply_bytes": {name: round(statistics.mean(map(len, replies[name][kind]))) for name in servers},
                       **{name: [round(statistics.median(r[p] for r in took[name][kind]), 3) for p in ("p50", "p95")] for name in servers}}
        print(kind, kinds[kind], {name: [r["p50"] for r in took[name][kind]] for name in servers}, flush=True)
    found = {"sic": a.name, "meilisearch": version, "date": datetime.date.today().isoformat(), "rounds": a.rounds, "documents": len(ids), "input_bytes": os.path.getsize(file), "kinds": kinds}
    json.dump(found, open(os.path.join(HERE, "fetch.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
