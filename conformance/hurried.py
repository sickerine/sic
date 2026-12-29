#!/usr/bin/env python3
"""Asks a server many kinds of searches in a hurry, in indexes that are gone through in several parts: with a time limit of a few
milliseconds and many clients at once, and right after a start with none of its files in memory. Meilisearch isn't needed, since what's found
by then is up to the machine. What counts is that the server stays there and never fails, and that it answers from the disk as it does right after.

    conformance/hurried.py BINARY [--seed 1] [--indexes 1] [--seconds 60] [--documents 70000] [--clients 6] [--cold 0.5] [--jobs 1] [--out FOLDER]

The databases are in $TMPDIR, which has to be on a disk for the second half. `--cold` says which share of the time that gets.
"""

import argparse
import collections
import concurrent.futures
import http.client
import json
import os
import random
import sys
import tempfile
import threading
import time

from engine import Engine

WORDS = "red map redmap reds mad re sun day sunday suns dry su green blue greenblue small smaller large old new quick warm cold river rivers stone".split()
RULES = ["words", "typo", "proximity", "attributeRank", "sort", "wordPosition", "exactness"]


class Case:
    """An index and the searches for it, all from one number."""

    def __init__(self, seed):
        r = self.random = random.Random(f"hurried {seed}")
        self.words = r.sample(WORDS, r.choice([5, 8, 15, len(WORDS)])) + ["red", "map", "redmap"][: r.choice([0, 3])]
        # Some words are everywhere, others in one document of thousands.
        self.weights = [r.choice([1, 1, 0.1, 0.003]) for _ in self.words]
        self.weights[0] = 1
        self.rules = RULES if r.random() < 0.25 else r.sample(RULES, len(RULES)) if r.random() < 0.5 else ["words"] + r.sample([x for x in RULES if x != "words"], r.randint(2, 6))
        self.settings = {
            "searchableAttributes": r.choice([["title", "body"], ["title", "body"], ["body", "title"], ["title", "body", "note"], ["*"]]),
            "filterableAttributes": ["g", "n", "tags"], "sortableAttributes": ["n"], "rankingRules": self.rules,
            "distinctAttribute": r.choice([None, None, "g"]), "proximityPrecision": r.choice(["byWord", "byWord", "byWord", "byAttribute"]),
            "typoTolerance": {"minWordSizeForTypos": r.choice([{"oneTypo": 3, "twoTypos": 5}, {"oneTypo": 5, "twoTypos": 9}])},
            "synonyms": r.choice([{}, {"mad": ["old river"], "quick": ["red", "small stone"], "sunday": ["sun day"]}]),
            "stopWords": r.choice([[], [], ["re"]]), "pagination": {"maxTotalHits": r.choice([1000, 1000, 40, 100000])},
        }
        self.count = r.choice([70_000, 140_000, 200_000])
        self.values, self.several, self.length = r.choice([3, 60, 5000, 100_000]), r.choice([0, 0.3, 1]), r.choice([5, 5, 30])

    def text(self, most):
        return " ".join(self.random.choices(self.words, self.weights, k=self.random.randint(0, most)))

    def documents(self):
        r, value = self.random, lambda: self.random.randrange(self.values)
        for i in range(self.count):
            x = {"id": i, "title": self.text(4), "body": self.text(self.length), "n": r.randrange(1000), "tags": r.choice("abcde")}
            if i % 7 == 0:
                x["note"] = self.text(3)
            if r.random() < 0.9:
                x["g"] = [value() for _ in range(r.randint(0, 3))] if r.random() < self.several else value()
            yield json.dumps(x)

    def query(self, least=1, most=5):
        r = self.random
        words = r.choices(self.words, k=r.randint(least, most))
        if words and r.random() < 0.25:
            at = r.randrange(len(words))
            words[at] = words[at][:-1] + r.choice(["", "x", words[at][-1] * 2]) if len(words[at]) > 2 else words[at]
        return " ".join(words) + r.choice(["", " "])

    def search(self, kind):
        r = self.random
        q = {"q": self.query(), "limit": r.choice([1, 3, 5, 12, 40]), "offset": r.choice([0, 0, 0, 3, 30]), "matchingStrategy": r.choice(["last", "all", "all", "frequency"])}
        also = lambda name, share: kind == name or r.random() < share
        if also("distinct", 0.1):
            q["distinct"] = r.choice(["g", "g", "tags"])
        if also("fields", 0.1):
            q["attributesToSearchOn"] = r.choice([["body"], ["title"], ["title", "body"]])
        if also("threshold", 0.05):
            q["rankingScoreThreshold"] = r.choice([0.2, 0.5, 0.8, 0.95])
        if also("filter", 0.1):
            q["filter"] = r.choice(["n < 5", "n < 500", "tags = a", "tags != a AND n > 10", "g = 1", "g EXISTS"])
        if also("sort", 0.05) and "sort" in self.rules:
            q["sort"] = [r.choice(["n:asc", "n:desc"])]
        if also("facets", 0.05):
            q["facets"] = r.choice([["g"], ["n", "tags"], ["*"]])
        if kind == "phrase":
            q["q"] = f'{self.query(0, 2)} "{self.query(2, 3).strip()}" {self.query(0, 1)}'
        if kind == "without":
            q["q"] += f" -{r.choice(self.words)}"
        if kind == "word":
            q["q"] = self.query(1, 1)
        if kind == "none":
            q["q"] = ""
        if r.random() < 0.1:
            q |= {"page": r.choice([1, 2, 9]), "hitsPerPage": r.choice([1, 12])}
        return q

    def question(self, kind):
        """The address and the body. Those of `federated` and `values` have addresses of their own."""
        r = self.random
        if kind == "values":
            return "/indexes/a/facet-search", {"facetName": r.choice(["tags"]), "facetQuery": r.choice(["", "a"]), "q": self.query()}
        some = {"showRankingScoreDetails": True, "attributesToRetrieve": r.choice([["id"], ["*"]])}
        if kind == "federated":
            queries = [{"indexUid": "a", **{k: v for k, v in self.search("").items() if k not in ("limit", "offset", "page", "hitsPerPage", "facets", "distinct", "sort")}} for _ in range(2)]
            return "/multi-search", {"federation": {"limit": r.choice([3, 20])}, "queries": [{**q, **some} for q in queries]}
        return "/indexes/a/search", self.search(kind) | some | r.choice([{}, {}, {"attributesToHighlight": ["*"], "attributesToCrop": ["body"]}])


KINDS = ["words", "words", "distinct", "distinct", "fields", "threshold", "filter", "sort", "facets", "phrase", "without", "word", "none", "federated", "values"]


class Client:
    def __init__(self, engine):
        self.connection = http.client.HTTPConnection("127.0.0.1", engine.port, timeout=120)

    def ask(self, method, path, body=None):
        lines = isinstance(body, bytes)
        self.connection.request(method, path, body if lines or body is None else json.dumps(body), {"Content-Type": "application/x-ndjson" if lines else "application/json"})
        answer = self.connection.getresponse()
        return answer.status, json.loads(answer.read() or b"null")

    def wait(self, reply):
        status, task = reply
        assert status == 202, task
        path = f"/tasks/{task['taskUid']}"
        while (task := self.ask("GET", path)[1])["status"] in ("enqueued", "processing"):
            time.sleep(0.01)
        assert task["status"] == "succeeded", task


def forget(folder):
    """Puts the files of a server that has ended out of memory."""
    for at, _, names in os.walk(folder):
        for name in names:
            file = os.open(f"{at}/{name}", os.O_RDONLY)
            os.fsync(file)
            os.posix_fadvise(file, 0, 0, os.POSIX_FADV_DONTNEED)
            os.close(file)


def same(answer):
    return {k: v for k, v in answer.items() if k not in ("processingTimeMs", "requestUid")}


class Round:
    """One index, for so many seconds."""

    def __init__(self, options, seed):
        self.options, self.case, self.seed = options, Case(seed), seed
        self.case.count = options.documents or self.case.count
        self.asked, self.wrong, self.cut, self.lock = collections.Counter(), [], 0, threading.Lock()

    def failed(self, what, question, more=""):
        with self.lock:
            self.wrong.append(what)
            count = len(self.wrong)
        if count <= 3:
            print(f"seed {self.seed}: {what}: {json.dumps(question)}\n  settings {json.dumps(self.case.settings)}, {self.case.count} documents\n{more}", flush=True)
            if self.options.out:
                os.makedirs(self.options.out, exist_ok=True)
                with open(f"{self.options.out}/hurried-{self.seed}-{count}.txt", "w") as file:
                    file.write(f"{what}\n{json.dumps(question)}\n{json.dumps(self.case.settings)}\n{more}")

    def one(self, engine, client, how, kind, question):
        """The answer, or nothing if there was none or it's an error of the server."""
        path, body = question
        try:
            status, answer = client.ask("POST", path, body)
        except (OSError, http.client.HTTPException) as error:
            client.connection.close()
            time.sleep(0.5)
            self.failed(f"{how}, {kind}: the server gave no answer ({error!r})", question, "\n".join(line for line in engine.breakdown().splitlines() if "INFO" not in line and "time.busy" not in line))
            return None
        with self.lock:
            self.asked[f"{how} {kind}"] += 1
            self.cut += '"skipped"' in json.dumps(answer)
        if status != 200:
            self.failed(f"{how}, {kind}: {status} {json.dumps(answer)[:300]}", question)
            return None
        return answer

    def hurry(self, engine, until):
        """Many clients at once, while the time limit changes."""
        main, before = Client(engine), len(self.wrong)
        on = lambda: time.monotonic() < until and len(self.wrong) == before

        def ask():
            client = Client(engine)
            while on():
                with self.lock:
                    kind = self.case.random.choice(KINDS)
                    question = self.case.question(kind)
                self.one(engine, client, "cut", kind, question)

        limits = random.Random(self.seed)
        pool = concurrent.futures.ThreadPoolExecutor(self.options.clients)
        clients = [pool.submit(ask) for _ in range(self.options.clients)]
        while on() and not any(client.done() for client in clients):
            try:
                main.wait(main.ask("PATCH", "/indexes/a/settings", {"searchCutoffMs": limits.randint(1, limits.choice([10, 60]))}))
            except (OSError, http.client.HTTPException):
                break
            time.sleep(0.2)
        for client in clients:
            client.result()

    def cold(self, start, until):
        """Each search after a start of its own, with nothing in memory, and then the same again."""
        kinds, turn = random.Random(self.seed).sample(KINDS, len(KINDS)), 0
        while time.monotonic() < until and len(self.wrong) < 3:
            kind = kinds[turn % len(kinds)]
            turn += 1
            question = self.case.question(kind)
            engine = start(True)
            try:
                client = Client(engine)
                first = self.one(engine, client, "cold", kind, question)
                if first is not None and (again := self.one(engine, client, "warm", kind, question)) is not None and same(first) != same(again):
                    self.failed(f"cold, {kind}: it answers otherwise once its files are in memory", question, f"  first {json.dumps(same(first))[:1500]}\n  then  {json.dumps(same(again))[:1500]}")
            finally:
                engine.stop()

    def run(self):
        with tempfile.TemporaryDirectory(prefix="hurried-") as folder:
            def start(empty=False):
                if empty:
                    forget(f"{folder}/data")
                return Engine(os.path.abspath(self.options.binary), folder)

            engine = start()
            try:
                client = Client(engine)
                client.wait(client.ask("PATCH", "/indexes/a/settings", {**self.case.settings, "searchCutoffMs": 60000}))
                lines, cut = list(self.case.documents()), self.case.random.choice([1, 3])
                for part in range(cut):
                    client.wait(client.ask("POST", "/indexes/a/documents?primaryKey=id", "\n".join(lines[len(lines) * part // cut : len(lines) * (part + 1) // cut]).encode()))
                del lines
                began = time.monotonic()
                self.hurry(engine, began + self.options.seconds * (1 - self.options.cold))
                if self.wrong:
                    engine.stop()
                    engine = start()
                    client = Client(engine)
                client.wait(client.ask("PATCH", "/indexes/a/settings", {"searchCutoffMs": 60000}))
            finally:
                engine.stop()
            self.cold(start, time.monotonic() + self.options.seconds * self.options.cold)
        return self


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("binary")
    parser.add_argument("--seed", type=int, default=1, help="the first one; each index has the next number")
    parser.add_argument("--indexes", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=60, help="for each index, after loading it")
    parser.add_argument("--documents", type=int, help="how many each index has, otherwise 70,000 to 200,000")
    parser.add_argument("--clients", type=int, default=6)
    parser.add_argument("--cold", type=float, default=0.5)
    parser.add_argument("--jobs", type=int, default=1, help="how many indexes at once, each with a server of its own")
    parser.add_argument("--out", help="where to write what went wrong")
    options = parser.parse_args()
    asked, wrong, cut = collections.Counter(), 0, 0
    with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
        for done in pool.map(lambda seed: Round(options, seed).run(), range(options.seed, options.seed + options.indexes)):
            asked, wrong, cut = asked + done.asked, wrong + len(done.wrong), cut + done.cut
    print(", ".join(f"{kind} {count}" for kind, count in sorted(asked.items())))
    print(f"{cut} answers were cut off")
    print(f"{sum(asked.values())} questions on {options.indexes} indexes from seed {options.seed}, {wrong} differ")
    sys.exit(wrong > 0)


if __name__ == "__main__":
    main()
