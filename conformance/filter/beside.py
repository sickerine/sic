"""Searches with `distinct` while the index changes, to see that each one goes by the state it began with.

    python3 conformance/filter/beside.py BINARY [--seconds N] [--seed N] [--clients N]

Every change only moves values between documents, removes documents whose values others have too, or adds more of the same. So each
value has to come exactly once, whatever state a search sees, and nothing else has to be known about it. Two indexes with values of their own
change places, and one of them is deleted and made again, so that numbers of segments begin anew. It ends with 1 if a value was
missing, came twice or belongs to neither index, or if the server broke down.
"""
import argparse
import collections
import http.client
import json
import random
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import Engine

VALUES, DOCUMENTS = 1000, 60_000
SETTINGS = {"filterableAttributes": ["text", "number", "few", "half"], "sortableAttributes": ["at"], "pagination": {"maxTotalHits": 5000}}


class Client:
    def __init__(self, port):
        self.connection = http.client.HTTPConnection("127.0.0.1", port, timeout=120)

    def ask(self, method, path, body=None):
        lines = isinstance(body, bytes)
        self.connection.request(method, path, body if lines or body is None else json.dumps(body), {"Content-Type": "application/x-ndjson" if lines else "application/json"})
        reply = self.connection.getresponse()
        return reply.status, json.loads(reply.read())

    def do(self, *request):
        """Sends a write and waits until it's done."""
        status, task = self.ask(*request)
        while status < 300 and task.get("status") not in ("succeeded", "failed", "canceled"):
            time.sleep(0.002)
            status, task = self.ask("GET", f"/tasks/{task.get('taskUid', task.get('uid'))}")
        if task.get("status") != "succeeded":
            raise SystemExit(f"{request[:2]} gave {json.dumps(task)[:500]}")


def kept(name, value):
    """What a document with this value has. Those of the second index have none in common with the first."""
    return {"text": f"{name}{value:04}", "number": value if name == "a" else -value - 1, "few": f"{name}{value % 7}"}


def wanted(name, field, half):
    return {kept(name, v)[field] for v in range(0, VALUES, 2 if half else 1)}


class Index:
    """One of the two indexes, and which value each of its documents has."""

    def __init__(self, r, client, uid, name, documents):
        self.r, self.client, self.name, self.fresh = r, client, name, documents
        self.values = {i: i % VALUES for i in range(documents)}
        client.do("POST", "/indexes", {"uid": uid, "primaryKey": "id"})
        client.do("PATCH", f"/indexes/{uid}/settings", SETTINGS)
        order = list(self.values)
        r.shuffle(order)
        for start in range(0, documents, documents // 5):
            self.send(uid, order[start:start + documents // 5])

    def send(self, uid, ids):
        lines = [json.dumps({"id": i, "words": self.r.choice(["red blue", "red", "red green blue"]), "half": self.values[i] % 2, "at": self.r.randrange(1000), **kept(self.name, self.values[i])}) for i in ids]
        self.client.do("POST", f"/indexes/{uid}/documents", "\n".join(lines).encode())

    def move(self, uid):
        ids = self.r.sample(list(self.values), self.r.choice([3, 50, 600, 6000]))
        values = [self.values[i] for i in ids]
        self.r.shuffle(values)
        self.values.update(zip(ids, values))
        self.send(uid, ids)

    def remove(self, uid):
        have, ids = collections.Counter(self.values.values()), []
        for i in self.r.sample(list(self.values), self.r.choice([5, 500, len(self.values) // 12])):
            if have[self.values[i]] > 1:
                have[self.values.pop(i)] -= 1
                ids.append(i)
        self.client.do("POST", f"/indexes/{uid}/documents/delete-batch", ids)

    def add(self, uid):
        ids = [self.fresh + n for n in range(self.r.choice([5, 500, 5000]))]
        self.fresh += len(ids)
        self.values.update((i, self.r.randrange(VALUES)) for i in ids)
        self.send(uid, ids)


def search(port, r, over, counts, faults):
    client = Client(port)
    while not over.is_set():
        field = r.choice(["text", "text", "number", "few"])
        q = {"q": r.choice(["", "", "red", "re", "red blue"]), "distinct": field, "limit": 5000, "attributesToRetrieve": [field]}
        if r.random() < .5:
            q["sort"] = [r.choice(["at:asc", "at:desc"])]
        if r.random() < .4:
            q["filter"] = "half = 0"
        try:
            status, reply = client.ask("POST", "/indexes/first/search", q)
        except (OSError, http.client.HTTPException) as error:
            faults.append(f"{json.dumps(q)}: {error!r}")
            client = Client(port)
            time.sleep(.1)
            continue
        counts["searches"] += 1
        got = [hit[field] for hit in reply["hits"]] if status == 200 else []
        near = min((wanted(name, field, "filter" in q) for name in "ab"), key=lambda all: len(all ^ set(got)))
        if sorted(got) != sorted(near):
            faults.append(f"{json.dumps(q)}: {len(got) - len(set(got))} came twice, {len(near - set(got))} are missing, {len(set(got) - near)} belong to neither" if status == 200 else f"{json.dumps(q)}: {reply}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("binary"), parser.add_argument("--seconds", type=int, default=60), parser.add_argument("--seed", type=int, default=1), parser.add_argument("--clients", type=int, default=6)
    args = parser.parse_args()
    r, over, counts, faults = random.Random(args.seed), threading.Event(), collections.Counter(), []
    with tempfile.TemporaryDirectory() as folder:
        engine = Engine(args.binary, folder)
        client = Client(engine.port)
        # Nothing is asked before both have all values.
        first, second = (Index(r, client, uid, name, DOCUMENTS) for uid, name in (("first", "a"), ("second", "b")))
        threads = [threading.Thread(target=search, args=(engine.port, random.Random(f"{args.seed} {i}"), over, counts, faults), daemon=True) for i in range(args.clients)]
        for thread in threads:
            thread.start()
        until = time.monotonic() + args.seconds
        try:
            while time.monotonic() < until and len(faults) < 100:
                what = r.choices(["move", "remove", "add", "swap", "make again"], [60, 15, 15, 7, 3])[0]
                counts[what] += 1
                if what in ("move", "remove", "add"):
                    uid, index = r.choices([("first", first), ("second", second)], [6, 1])[0]
                    getattr(index, what)(uid)
                    continue
                if what == "make again":
                    client.do("DELETE", "/indexes/second")
                    second = Index(r, client, "second", second.name, DOCUMENTS // 3)
                client.do("POST", "/swap-indexes", [{"indexes": ["first", "second"]}])
                first, second = second, first
        except (OSError, http.client.HTTPException) as error:
            faults.append(f"a change had no answer: {error!r}")
        over.set()
        for thread in threads:
            thread.join(30)
        faults += [line for line in engine.log().splitlines() if "blood trap" in line]
        engine.stop()
    print(f"seed {args.seed}: {counts.pop('searches', 0)} searches beside {sum(counts.values())} changes ({', '.join(f'{n} {what}' for what, n in sorted(counts.items()))}), {len(faults)} faults")
    for fault in faults[:10]:
        print("  " + fault[:400])
    return int(bool(faults))


if __name__ == "__main__":
    sys.exit(main())
