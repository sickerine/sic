#!/usr/bin/env python3
"""Asks Meilisearch and another program the same random things and reports where they differ.

    compare.py PATH_TO_BINARY [--seconds 60 | --cases N] [--seed TEXT] [--documents FILE [--whole]]
    compare.py PATH_TO_BINARY --replay FAILURE.json

$MEILISEARCH_BINARY (or --real) is the Meilisearch 1.60.2 to compare with. Each case makes an index
or two with random settings and documents, asks random questions, changes something and asks again.
A case that differs is made as small as it gets and written to a file that --replay runs again.
With --documents, a JSON or NDJSON file such as movies.json, cases use a few hundred of its
documents, or with --whole all of them. Differences that known.txt describes are only counted.
"""

import argparse
import http.client
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cases
import changes
import nested
from engine import Engine
from score import WORK, program

# What can't be the same twice, by where it is. The rest of an answer has to agree.
TIMES = {"processingTimeMs", "enqueuedAt", "startedAt", "finishedAt", "duration", "createdAt", "updatedAt", "lastUpdate"}
# Numbers of tasks differ from the first request on that only one of the two accepts.
NUMBERS = {"taskUid", "batchUid", "uid", "from", "next", "total"}
# How much room something takes is up to the program.
SIZES = {"databaseSize", "usedDatabaseSize", "rawDocumentDbSize", "avgDocumentSize", "indexSize", "usedIndexSize"}
# Which of the documents without vectors is named depends on which is looked at first.
UNNAMED = re.compile(r"(no vectors provided for document) `.*?`( and at least \d+ other document\(s\))?")
# Meilisearch lists these without values once a document had them, even one that was refused.
GHOST = re.compile(r"facetDistribution\._geo\.(lat|lng)$")
# Of documents at the same distance, Meilisearch shows the place of one, and not always of the same.
PLACE = re.compile(r"\._geoPoint\([^)]*\):(?:asc|desc)\.value\.(?:lat|lng)$")
# With several embedders, chance decides which one's bad or missing vectors are complained about.
EMBEDDER = re.compile(r".*?(?:While embedding documents for embedder `|in `\._vectors\.)(\w+)", re.S)
# Meilisearch 1.60.1 does this for some crops of a few words.
PANIC = " panicked with message "
# Seconds to wait for an answer, and for a task.
SLOW, SLOW_TASK = 60, 1800
# An answer that takes this many seconds, and this many times as long as Meilisearch's, is a difference too.
LONG_WAIT, TIMES_LONGER = 3, 50
# With --large searches have Meilisearch's usual time, 1.5 seconds. Once it needs about that itself, its answer isn't the full one.
ALMOST_CUT_OFF = 1.4


def hide(value, names):
    """Replaces the values of some names by their type."""
    if isinstance(value, dict):
        value = {k: f"<{type(v).__name__}>" if k in names else v for k, v in value.items()}
        # Meilisearch has none when the clock was set back meanwhile.
        if "duration" in names and "duration" in value:
            value["duration"] = "<time>"
    return value


def search_ids(body):
    """Number IDs by first use in this answer. Reuse and distinctness survive comparison."""
    ids = {}
    for part in [body, *(body.get("results") or [])]:
        if not isinstance(part, dict):
            continue
        if isinstance(part.get("requestUid"), str):
            part["requestUid"] = ids.setdefault(part["requestUid"], len(ids))
        meta = part.get("metadata")
        for item in meta if isinstance(meta, list) else [meta]:
            if isinstance(item, dict) and isinstance(item.get("queryUid"), str):
                item["queryUid"] = ids.setdefault(item["queryUid"], len(ids))


def normal(path, body):
    """An answer without what may differ."""
    if not isinstance(body, dict):
        return body
    body = hide(body, TIMES)
    if path == "/multi-search" or path.endswith("/search"):
        if isinstance(body.get("results"), list):
            body["results"] = [hide(part, TIMES) for part in body["results"]]
        search_ids(body)
        for part in [body, *(body.get("results") or [])]:
            if isinstance(part, dict) and "performanceDetails" in part:
                part["performanceDetails"] = "<timings>"
    elif path.endswith("/similar"):
        body = hide(body, {"performanceDetails"})
    elif path.startswith("/tasks"):
        body = hide(body, NUMBERS)
        if isinstance(body.get("results"), list):
            body["results"] = [hide(task, TIMES | NUMBERS) for task in body["results"]]
    elif path == "/indexes" and isinstance(body.get("results"), list):
        body["results"] = [hide(index, TIMES) for index in body["results"]]
    elif path.endswith("/stats"):
        body = hide(body, SIZES)
        if isinstance(body.get("indexes"), dict):
            body["indexes"] = {name: hide(index, SIZES) for name, index in body["indexes"].items()}
    elif path == "/version":
        body = {k: v for k, v in hide(body, {"commitSha", "commitDate"}).items() if k != "sicVersion"}
    if "taskUid" in body:
        body = hide(body, NUMBERS)
    return body


def calls_out(step):
    """Whether a request has an embedder that may send documents to a service such as OpenAI, which
    is what one without a source does. Nothing here may leave the machine."""
    body = step.get("body")
    if "text" in step:
        try:
            body = json.loads(step["text"])
        except ValueError:
            return False
    embedders = body if step["path"].endswith("/embedders") else body.get("embedders") if isinstance(body, dict) else None
    if not isinstance(embedders, dict):
        return False
    return any(isinstance(one, dict) and one.get("source") != "userProvided" for one in embedders.values())


class Side:
    """One of the two programs, and how to talk to it."""

    def __init__(self, binary, folder, far=None):
        self.binary, self.folder, self.times = binary, folder, 0
        self.engine = None
        # Another server of the same network, if there is to be one.
        self.far = Side(far, f"{folder}/far") if far else None
        self.start()

    def start(self):
        self.stop()
        if self.far:
            self.far.start()
        self.times += 1
        self.engine = Engine(self.binary, f"{self.folder}/{self.times}", "--experimental-allowed-ip-networks", "any")
        self.connection = http.client.HTTPConnection("127.0.0.1", self.engine.port, timeout=SLOW)
        self.connection.connect()
        self.send("PATCH", "/experimental-features", b'{"containsFilter":true}')
        if self.far:
            both = {"near": self, "far": self.far}
            network = {name: {"url": f"http://127.0.0.1:{side.engine.port}"} for name, side in both.items()}
            for name, side in both.items():
                side.send("PATCH", "/experimental-features", b'{"network":true}')
                side.send("PATCH", "/network", json.dumps({"self": name, "remotes": network}).encode())

    def stop(self):
        if self.engine:
            self.connection.close()
            self.engine.stop()
            shutil.rmtree(self.engine.folder, ignore_errors=True)
            self.engine = None
        if self.far:
            self.far.stop()

    def send(self, method, path, body=None, kind="application/json", metadata=False):
        try:
            headers = {"Content-Type": kind} if body is not None and kind else {}
            if metadata:
                headers["Meili-Include-Metadata"] = "true"
            self.connection.request(method, path, body, headers)
            response = self.connection.getresponse()
            answer = response.read()
        except (OSError, http.client.HTTPException) as error:
            # The connection opens again by itself with the next request.
            self.connection.close()
            return {"status": f"no answer: {type(error).__name__}"}
        kind = response.getheader("content-type")
        try:
            answer = json.loads(answer)
        except ValueError:
            answer = answer.decode(errors="replace")
        if self.far:
            for name, side in {"near": self, "far": self.far}.items():
                answer = json.loads(json.dumps(answer).replace(f"127.0.0.1:{side.engine.port}", name))
        return {"status": response.status, "type": kind, "body": answer}

    def ask(self, step):
        """The answer to a request, together with its task when that's done."""
        if step.get("to") == "far":
            return self.far.ask({**step, "to": "near"})
        path = urllib.parse.quote(step["path"], safe="/%,")
        if step.get("query"):
            path += "?" + urllib.parse.urlencode(step["query"])
        body = None
        if "body" in step:
            body = json.dumps(step["body"], ensure_ascii=False).encode("utf-8", "surrogatepass")
        elif "text" in step:
            body = step["text"].encode("utf-8", "surrogatepass")
        started = time.monotonic()
        answer = self.send(step["method"], path, body, step.get("type", "application/json"), step.get("metadata"))
        self.took = time.monotonic() - started
        task = answer["body"].get("taskUid") if isinstance(answer.get("body"), dict) and answer["status"] == 202 else None
        answer["body"] = normal(step["path"], answer.get("body"))
        if isinstance(task, int):
            answer["task"] = self.wait(task)
        return answer

    def wait(self, task):
        until, pause = time.monotonic() + SLOW_TASK, 0.001
        while time.monotonic() < until:
            answer = self.send("GET", f"/tasks/{task}")
            if answer["status"] != 200 or not isinstance(answer["body"], dict):
                return {"unreadable": answer}
            if answer["body"].get("status") in ("succeeded", "failed", "canceled"):
                return hide(answer["body"], TIMES | NUMBERS)
            time.sleep(pause)
            pause = min(pause * 1.5, 0.05)
        return "never finished"


    def renew(self):
        """Goes on with a new server that gets the settings and documents of now at once. False if that can't be."""
        steps = []
        for side, to in ((self, {}), (self.far, {"to": "far"})):
            listed = side and side.send("GET", "/indexes?limit=100").get("body")
            for index in listed["results"] if listed else ():
                path, key = f"/indexes/{index['uid']}", index["primaryKey"]
                settings = side.send("GET", f"{path}/settings")["body"]
                documents = side.send("POST", f"{path}/documents/fetch", b'{"limit": 1000000, "retrieveVectors": true}')["body"]["results"]
                steps += [{"method": "PATCH", "path": f"{path}/settings", "body": settings, **to}]
                steps += [{"method": "POST", "path": f"{path}/documents", "query": {"primaryKey": key}, "body": documents, **to}] if key and documents else []
        self.start()
        return all(isinstance(task := self.ask(step).get("task"), dict) and task["status"] == "succeeded" for step in steps)


def differences(real, other, tolerance=0, at="", found=None):
    """Where two values differ, as (path, expected, got)."""
    found = [] if found is None else found
    if isinstance(real, dict) and isinstance(other, dict):
        for name in [*real, *(name for name in other if name not in real)]:
            inner = f"{at}.{name}" if at else name
            if GHOST.search(inner) and {str(real.get(name)), str(other.get(name))} == {"{}", "None"}:
                continue
            if name not in other:
                found.append((inner, real[name], "<missing>"))
            elif name not in real:
                found.append((inner, "<missing>", other[name]))
            else:
                differences(real[name], other[name], tolerance, inner, found)
    elif isinstance(real, list) and isinstance(other, list):
        for place, (one, two) in enumerate(zip(real, other)):
            differences(one, two, tolerance, f"{at}[{place}]", found)
        if len(real) != len(other):
            place = min(len(real), len(other))
            longer = (real[place], "<missing>") if len(real) > place else ("<missing>", other[place])
            found.append((f"{at}[{place}]", *longer))
    elif type(real) is not type(other) or real != other or str(real) != str(other):
        if isinstance(real, float) and isinstance(other, float) and abs(real - other) <= tolerance:
            return found
        if isinstance(real, float) and isinstance(other, float) and PLACE.search(at):
            return found
        if isinstance(real, str) and isinstance(other, str):
            one, two = EMBEDDER.match(real), EMBEDDER.match(other)
            if one and two and one[1] != two[1] or UNNAMED.sub(r"\1", real) == UNNAMED.sub(r"\1", other):
                return found
        found.append((at, real, other))
    return found


def untie(real, other):
    """`other` with the facet values of `real` wherever the two only chose others among equally frequent ones."""
    if isinstance(real, list) and isinstance(other, list):
        return [untie(one, two) for one, two in zip(real, other)] + other[len(real):]
    if not isinstance(real, dict) or not isinstance(other, dict):
        return other
    result = {name: untie(real[name], value) if name in real else value for name, value in other.items()}
    for name in {"facetDistribution", "distribution"} & real.keys() & other.keys():
        if isinstance(real[name], dict) and isinstance(other[name], dict):
            result[name] = {field: real[name][field] if tied(real[name].get(field), values) else values
                            for field, values in other[name].items()}
    return result


def tied(real, other):
    if not isinstance(real, dict) or not real or not isinstance(other, dict) or sorted(real.values()) != sorted(other.values()):
        return False
    least = min(real.values())
    return all(count == least for value, count in [*real.items(), *other.items()] if real.get(value) != other.get(value))


def with_order(value):
    """The same value, but with the order of names in objects as something to compare."""
    if isinstance(value, dict):
        return {"order": list(value), **{name: with_order(inner) for name, inner in value.items()}}
    return [with_order(inner) for inner in value] if isinstance(value, list) else value


class Pair:
    """Meilisearch and the other program, side by side."""

    def __init__(self, options, folder):
        self.changed_features = False
        self.order, self.panics, self.missed, self.made, self.ties, self.large, self.any_time = options.order, 0, 0, [], False, options.large, options.any_time
        # The steps before the one that's asked, and what ended a server: these steps, how, and what it wrote.
        self.before, self.endings = [], []
        # Meilisearch reads the last digit of some scores wrong when they come from another server.
        self.tolerance = max(options.tolerance, 1e-14 if options.network else 0)
        self.pool = ThreadPoolExecutor(2)
        real, other, network = options.real, options.binary, options.network
        sides = [(real, f"{folder}/real", real if network else None),
                 (real if network == "far" else other, f"{folder}/other", network and (real if network == "near" else other))]
        self.sides = list(self.pool.map(lambda side: Side(*side), sides))

    def both(self, act):
        return list(self.pool.map(act, self.sides))

    def fresh(self):
        self.made = []
        self.both(Side.start)

    def stop(self):
        self.both(Side.stop)
        self.pool.shutdown()

    def alive(self):
        return all(one.engine.process.poll() is None for side in self.sides for one in (side, side.far) if one)

    def note_ending(self, step, answers):
        """Keeps what's known of a server that gave no answer. sic starts itself again, so it has to be asked for."""
        until = time.monotonic() + 20
        for side, answer in zip(self.sides, answers):
            if "no answer" not in str(answer["status"]):
                continue
            engine = side.engine
            while engine.process.poll() is None and not engine.healthy() and time.monotonic() < until:
                time.sleep(0.05)
            code = engine.process.poll()
            how = f"{side.binary}: {answer['status']}, " + ("runs again" if code is None else f"exit code {code}")
            self.endings.append(([*self.before, step], how, engine.breakdown()))

    def ask(self, step):
        """The answers to one request, and where they differ."""
        if calls_out(step):
            return None, None, []
        real, other = self.both(lambda side: side.ask(step))
        if any("no answer" in str(answer["status"]) for answer in (real, other)):
            self.note_ending(step, (real, other))
        if PANIC in str(real.get("body")):
            # There's no right answer then.
            self.panics += 1
            return real, other, []
        view = with_order if self.order else lambda value: value
        found = differences(view(real), view(untie(real, other) if self.ties else other), self.tolerance)
        if found and (more := self.ask_for_more(step, real)) and not differences(view(more), view(untie(more, other) if self.ties else other), self.tolerance):
            self.missed += 1
            return real, other, []
        fast, slow = (side.took for side in self.sides)
        if self.large and is_question(step) and fast > ALMOST_CUT_OFF:
            found = []
        if not found and not self.any_time and slow > max(LONG_WAIT, fast * TIMES_LONGER):
            found = [("seconds", round(fast, 3), round(slow, 3))]
        if any("no answer" in str(answer["status"]) for answer in (real, other)) and not self.alive():
            # Both may have ended, and then nothing differs.
            raise Ended(differences(real, other) or [("ended", real["status"], other["status"])], real, other)
        return real, other, found

    def outlived(self, step, ours):
        """Whether only what Meilisearch kept from before makes the difference: a new index with the same settings and documents answers
        in both as the old one does in ours."""
        try:
            if not is_question(step) or not all(self.both(Side.renew)):
                return False
            real, other = self.both(lambda side: side.ask(step))
        except (KeyError, TypeError):
            # One of them doesn't tell what it has.
            return False
        return real.get("status") == 200 and not differences(real, untie(real, ours) if self.ties else ours, self.tolerance) and not differences(ours, other, self.tolerance)

    def ask_for_more(self, step, real):
        """Meilisearch's search for the nearest vectors may miss one that it finds with a larger `limit`: its answer
        with the hits it has then."""
        body = step.get("body")
        if not step["path"].endswith("/search") or not isinstance(body, dict) or not body.get("hybrid") or not isinstance(limit := body.get("limit", 20), int):
            return None
        more = self.sides[0].ask({**step, "body": {**body, "limit": limit + 100}})
        if real["status"] != 200 or more["status"] != 200 or "hits" not in real["body"]:
            return None
        return {**real, "body": {**real["body"], "hits": more["body"]["hits"][:limit]}}

    def empty(self, steps):
        """Deletes what the last case made, and notes what this one will."""
        # Shrinking can drop the switch to legacy search. Each replay must start in the default mode.
        if self.changed_features:
            self.both(lambda side: side.ask({"method": "PATCH", "path": "/experimental-features", "body": {"legacySearch": False}}))
        self.changed_features = any(step["path"] == "/experimental-features" for step in steps)
        for name in self.made:
            for to in ["near", "far"][: 1 + bool(self.sides[0].far)]:
                self.both(lambda side: side.ask({"method": "DELETE", "path": f"/indexes/{name}", "to": to}))
        text = json.dumps([step if is_question(step) else step["path"] for step in steps])
        self.made = [name for name in "ab" if f"/indexes/{name}/" in text or f'"{name}"' in text]

    def run(self, steps):
        """Yields the place and differences of each step that has any."""
        self.empty(steps)
        # Which of equally frequent facet values Meilisearch gives depends on how documents came in, and on settings after them.
        writes = [step for step in steps if step["method"] != "GET" and not is_question(step)]
        documents = [step for step in writes if "/documents" in step["path"]]
        self.ties = bool(documents) and writes[-1] is not documents[0] and '": "count"' in json.dumps([step for step in steps if step not in documents])
        for place, step in enumerate(steps):
            self.before = steps[:place]
            try:
                real, other, found = self.ask(step)
            except Ended as ended:
                yield place, ended.found, ended.real, ended.other
                self.fresh()
                return
            if found:
                yield place, found, real, other


class Ended(Exception):
    """One of the servers did."""

    def __init__(self, found, real, other):
        self.found, self.real, self.other = found, real, other


def signature(step, found, real):
    """What two failures share if they're likely to be the same."""
    path = "/".join("*" if len(part) == 1 else part for part in step["path"].split("/")[:5])
    where = found[0][0]
    parts = [part.split("[")[0] for part in where.split(".")]
    if "hits" in parts:
        parts = parts[: parts.index("hits") + 2]
        if len(parts) > 1 and not parts[-1].startswith("_"):
            parts.pop()
    code = real["body"].get("code") if isinstance(real.get("body"), dict) else None
    return f"{step['method']} {path}: {'.'.join(parts[:4])}" + (f" ({code})" if code else "")


# Differences that are known


def read_known(path=Path(__file__).resolve().parent / "known.txt"):
    """The entries of known.txt, including those that need a second answer."""
    entries = []
    for line in path.read_text().splitlines():
        if line.startswith("  "):
            what, pattern = line.split(maxsplit=1)
            entries[-1][1].setdefault(what, []).append(re.compile(pattern))
        elif line.strip() and not line.startswith("#"):
            entries.append((line.split(":")[0], {}))
    for name, lines in entries:
        if not {"where", "asks"} <= set(lines) <= {"where", "asks", "before", "then", "one", "again"} or len(lines["where"]) + len(lines["asks"]) != 2 or "then" in lines and "before" not in lines:
            sys.exit(f"{path}: `{name}` needs one line with where, one with asks, and has no others than before, then (only with before), one and again")
    return [(name, lines["where"][0], lines["asks"][0], lines.get("before", []), lines.get("then", []),
             lines.get("one", []) + lines.get("again", []), "again" in lines) for name, lines in entries]


KNOWN = read_known()


OUTLIVED = "what it kept from before, Meilisearch's: a new index with the same settings and documents answers as sic does. not-tested.md, part 3."


def came_before(earlier, before, then):
    """Whether some of the requests fit each line of `before`, and one after these each line of `then`."""
    first = [next(((at, fits) for at, step in enumerate(earlier) if (fits := one.search(step))), None) for one in before]
    if None in first:
        return False
    word = next((fits["word"] for _, fits in first if fits.groupdict().get("word")), "")
    then = [one.pattern.replace("{word}", re.escape(word)) for one in then]
    return all(any(re.search(one, step) for step in earlier[max((at for at, _ in first), default=-1) + 1 :]) for one in then)


def known(steps, found=(), once=False, retry=None):
    """The name of the known difference that fits the last of some requests, if one does. Only what's left of a case
    that was made small tells for sure. Without `found` it tells whether the case may turn out to be a known one. What was
    seen only `once` can't be made small, so only entries that say what the difference looks like fit it."""
    *earlier, last = [json.dumps(step, ensure_ascii=False) for step in steps]
    told = [f"{place}: {json.dumps(real)} -> {json.dumps(ours)}" for place, real, ours in found]
    for name, where, asks, before, then, ones, again in KNOWN:
        if again != (retry is not None):
            continue
        if once and not ones or found and not all(any(one.search(line) for line in told) for one in ones):
            continue
        if not (asked := asks.search(last)) or not all(where.search(place) for place, *_ in found):
            continue
        if word := asked.groupdict().get("word"):
            before = [re.compile(line.pattern.replace("{word}", re.escape(word))) for line in before]
        if came_before(earlier, before, then) and (not again or found and retry()):
            return name
    return None


def changed(pair, step, found, ours):
    """Only excuse a change to the whole answer sic gave both times, before shrinking the question."""
    if step["method"] != "POST" or not step["path"].endswith("/search") or ours.get("status") != 200:
        return None

    def retry():
        try:
            real, other, differences_now = pair.ask(step)
        except Ended:
            return False
        return not differences_now and not differences(real, ours) and not differences(other, ours)

    return known([step], found, retry=retry)


# Making a case small


def smaller(value):
    """Yields variants of a value with something left out, the boldest first."""
    if isinstance(value, list):
        size = len(value) // 2
        while size:
            for at in range(0, len(value), size):
                yield value[:at] + value[at + size :]
            size //= 2
        if len(value) == 1:
            yield []
        if len(value) <= 40:
            for at, inner in enumerate(value):
                for less in smaller(inner):
                    yield [*value[:at], less, *value[at + 1 :]]
    elif isinstance(value, dict):
        for name in value:
            yield {k: v for k, v in value.items() if k != name}
        for name, inner in value.items():
            for less in smaller(inner):
                yield {**value, name: less}
    elif isinstance(value, str) and value:
        words = value.split(" ")
        if len(words) > 1:
            for less in smaller(words):
                yield " ".join(less)
        elif len(value) > 1:
            yield value[: len(value) // 2]
            yield value[len(value) // 2 :]
            if len(value) <= 24:
                for at in range(len(value)):
                    yield value[:at] + value[at + 1 :]


def shrink(pair, steps, place, wanted, seconds):
    """The smallest case that still differs in the same way."""
    until = time.monotonic() + seconds

    def differs(candidate):
        # Only the first difference counts: what comes after may follow from it.
        for at, found, real, _ in pair.run(candidate):
            return signature(candidate[at], found, real) == wanted and at == len(candidate) - 1
        return False

    # Only what was written before usually matters. If not, it takes the other questions, or what
    # earlier cases left behind.
    steps = steps[: place + 1]
    writes = [as_json(step) for step in steps[:-1] if not is_question(step)] + steps[-1:]
    if differs(writes):
        steps = writes
    elif not differs(steps):
        return steps, False
    skipped, better = 0, False
    while time.monotonic() < until:
        for tried, candidate in enumerate(candidates(steps)):
            if time.monotonic() > until:
                break
            if tried >= skipped and differs(candidate):
                # What was tried before this is unlikely to work now. The next round makes sure.
                steps, skipped, better = candidate, tried, True
                break
        else:
            if not better:
                break
            skipped, better = 0, False
    return steps, True


def ask_less(pair, step, wanted, seconds):
    """The smallest question that still differs in the same way, asked of what's there now."""
    until, tried = time.monotonic() + seconds, True
    while tried:
        tried = False
        for name in ("body", "query", "text"):
            for less in smaller(step.get(name)):
                if time.monotonic() > until:
                    return step
                real, _, found = pair.ask({**step, name: less})
                if found and signature(step, found, real) == wanted:
                    step, tried = {**step, name: less}, True
                    break
    return step


def as_json(step):
    """Documents sent as lines, as a list, which can be made smaller."""
    if step.get("type") != "application/x-ndjson":
        return step
    try:
        documents = [json.loads(line) for line in step["text"].splitlines()]
    except ValueError:
        return step
    return {name: value for name, value in step.items() if name not in ("text", "type")} | {"body": documents}


def without(value, wanted):
    """A value without the names and words that aren't wanted."""
    if isinstance(value, dict):
        return {name: without(inner, wanted) for name, inner in value.items() if wanted(name)}
    if isinstance(value, list):
        return [without(inner, wanted) for inner in value]
    return " ".join(word for word in value.split(" ") if wanted(word)) if isinstance(value, str) else value


def everywhere(steps):
    """Leaves names of fields, and then words, out of all documents at once."""
    documents = [at for at, step in enumerate(steps) if step["path"].endswith("/documents") and isinstance(step.get("body"), list)]
    names, words = {}, {}

    def collect(value):
        if isinstance(value, dict):
            for name, inner in value.items():
                names[name] = None
                collect(inner)
        elif isinstance(value, list):
            for inner in value:
                collect(inner)
        elif isinstance(value, str):
            words.update(dict.fromkeys(value.split(" ")))

    for at in documents:
        collect(steps[at]["body"])
    names.pop("id", None)
    for group in (list(names), [word for word in words if word]):
        size = len(group)
        while size:
            for start in range(0, len(group), size):
                gone = set(group[start : start + size])
                yield [{**step, "body": without(step["body"], lambda name: name not in gone)} if at in documents else step
                       for at, step in enumerate(steps)]
            size //= 2


def is_question(step):
    last = step["path"].rstrip("/").split("/")[-1]
    return step["method"] == "GET" or step["method"] == "POST" and last in ("search", "multi-search", "facet-search", "similar", "fetch", "fields")


def candidates(steps):
    last = steps[-1]
    size = len(steps) // 2
    while size:
        for at in range(0, len(steps) - 1, size):
            yield [*steps[:at], *steps[at + size : -1], last]
        size //= 2
    for name in ("body", "query"):
        if isinstance(last.get(name), dict):
            for key in last[name]:
                yield [*steps[:-1], {**last, name: {k: v for k, v in last[name].items() if k != key}}]
    yield from everywhere(steps)
    for less in smaller(steps[:-1]):
        if all(isinstance(step, dict) and {"method", "path"} <= set(step) for step in less):
            # The path and the method aren't for making smaller.
            if all(any(step["path"] == old["path"] and step["method"] == old["method"] for old in steps) for step in less):
                yield [*less, steps[-1]]
    for name in ("body", "query", "text"):
        if name in last:
            for less in smaller(last[name]):
                yield [*steps[:-1], {**last, name: less}]


# Reporting


def short(value, most=300):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= most else text[:most] + "…"


def describe(steps, found, real, other, most=2000):
    lines = []
    for step in steps:
        query = "?" + urllib.parse.urlencode(step["query"]) if step.get("query") else ""
        body = short(step["body"], most) if "body" in step else short(step.get("text", ""), most)
        more = "".join(f" {name}={short(value)}" for name, value in step.items() if name not in ("method", "path", "query", "body", "text", "type", "to"))
        lines.append(f"  {'far: ' if step.get('to') == 'far' else ''}{step['method']} {step['path']}{query} {body}{more}")
    for path, expected, got in found[:8]:
        lines += [f"    {path}", f"      expected {short(expected)}", f"      got      {short(got)}"]
    if len(found) > 8:
        lines.append(f"    and {len(found) - 8} more")
    return "\n".join(lines).encode("utf-8", "backslashreplace").decode()


class Endings:
    """How often a server broke down, by where."""

    def __init__(self, out):
        self.out, self.places, self.lock = out, {}, threading.Lock()

    def tell(self, name, steps, how, wrote):
        """Reports the first one in each place."""
        traps = re.findall(r"blood trap: .*|thread .* panicked at .*", wrote)
        place = traps[-1] if traps else how
        with self.lock:
            self.places[place] = self.places.get(place, 0) + 1
            if self.places[place] > 1:
                return
            path = self.out / f"ended-{len(self.places)}.json"
            # A life can carry a broken UTF-8 sequence as lone surrogates.
            # Escape them in JSON so replay can read the file as UTF-8.
            path.write_text(json.dumps([step for step in steps[:-1] if not is_question(step)] + steps[-1:], indent=1))
            path.with_suffix(".log").write_text(wrote, errors="surrogateescape")
            print(f"\nended: {how}  [{name}, {path}, what it wrote beside it]")
            print(describe(steps[-1:], [], None, None) + f"\n    {place}", flush=True)

    def sum_up(self):
        if self.places:
            print(f"a server broke down {sum(self.places.values())} times:")
        for place, times in self.places.items():
            print(f"{times:6}  {place}")


class Search:
    """Goes through cases until time, cases or patience run out."""

    def __init__(self, options, documents, folder):
        self.options, self.documents, self.folder = options, documents, folder
        self.lock = threading.Lock()
        self.until = time.monotonic() + options.seconds
        self.next = self.asked = self.differing = self.taken = 0
        # How many differences of each kind are new, and how many of each entry of known.txt there were.
        self.seen, self.known, self.failures, self.panics, self.missed = {}, {}, 0, 0, 0
        self.ended = Endings(options.out)
        # Too many documents to load them again and again.
        self.big = options.large > 20000

    def claim(self):
        with self.lock:
            done = self.next >= self.options.cases if self.options.cases else time.monotonic() > self.until
            if done or self.taken >= self.options.failures:
                return None
            self.next += 1
            return self.next - 1 if self.options.case is None else self.options.case

    def work(self, number):
        pair = Pair(self.options, f"{self.folder}/{number}")
        try:
            while (case := self.claim()) is not None:
                self.one(pair, case)
        finally:
            pair.stop()
            with self.lock:
                self.panics += pair.panics
                self.missed += pair.missed

    def one(self, pair, case):
        skip = set(filter(None, self.options.skip.split(",")))
        seed = f"{self.options.seed}:{case}"
        if self.options.nested:
            steps = nested.make(seed)
        elif self.options.changes:
            steps = changes.make(seed)
        else:
            steps = cases.make(seed, self.documents, self.options.whole, skip, self.options.large, bool(self.options.network), self.options.often.split(","))
        if skip and not self.big:
            paths = {cases.kebab(name) for name in skip}
            steps = [
                {name: value if isinstance(value, str) else drop(value, skip) for name, value in step.items()}
                for step in map(as_json, steps) if step["path"].split("/")[-1] not in paths]
        new, differed = [], 0
        for place, found, real, other in pair.run(steps):
            differed += 1
            step = steps[place]
            if name := changed(pair, step, found, other):
                with self.lock:
                    self.known[name] = self.known.get(name, 0) + 1
                continue
            kind = signature(step, found, real)
            maybe = known(steps[: place + 1])
            taken = not maybe and self.wants(kind)
            if maybe or taken:
                if is_question(step) and pair.alive():
                    try:
                        step = ask_less(pair, step, kind, self.options.shrink / 3)
                        again = pair.ask(step)
                        # What was seen only once is told as it was seen.
                        real, other, found = again if again[2] else (real, other, found)
                    except Ended:
                        new.append((kind, taken, [*steps[:place], step], found, real, other))
                        break
                new.append((kind, taken, [*steps[:place], step], found, real, other))
            if not is_question(step):
                # From here on they may hold different things.
                break
        with self.lock:
            self.asked += len(steps)
            self.differing += bool(differed)
        for kind, taken, asked, *first in new:
            if self.big:
                if not self.excused(asked, first[0], kind, taken) and (taken or self.wants(kind)):
                    self.report(case, kind, [step for step in asked[:-1] if "/settings" in step["path"]] + asked[-1:], first, first)
                continue
            pair.fresh()
            small, sure = shrink(pair, asked, len(asked) - 1, kind, self.options.shrink)
            pair.fresh()
            last = None
            for _, *last in pair.run(small):
                pass
            told = last[0] if sure and last else first[0]
            if not (told and self.excused(small, told, kind, taken, not sure, lambda: sure and last and pair.outlived(small[-1], last[2]))) and (taken or self.wants(kind)):
                self.report(case, kind, small, first, last if sure else None)
        for ending in pair.endings:
            self.ended.tell(f"case {self.options.seed}:{case}", *ending)
        pair.endings = []
        if differed:
            pair.fresh()

    def wants(self, kind):
        """Counts a new difference, and says whether to report it."""
        with self.lock:
            self.seen[kind] = self.seen.get(kind, 0) + 1
            wanted = self.seen[kind] <= self.options.each and self.taken < self.options.failures
            self.taken += wanted
            return wanted

    def excused(self, steps, found, kind, taken, once=False, outlived=lambda: False):
        """Counts a known difference, if it is one, and no longer as a new one that was taken for reporting."""
        name = known(steps, found, once) or outlived() and OUTLIVED
        if name:
            with self.lock:
                self.known[name] = self.known.get(name, 0) + 1
                if taken:
                    self.taken -= 1
                    self.seen[kind] -= 1
                    if not self.seen[kind]:
                        del self.seen[kind]
        return name

    def report(self, case, kind, steps, first, last):
        with self.lock:
            self.failures += 1
            path = self.options.out / f"{self.failures}.json"
            path.write_text(json.dumps(steps, indent=1))
            print(f"\n{self.failures}. {kind}  [case {self.options.seed}:{case}, {path}]")
            if last:
                print(describe(steps, *last))
            else:
                print(f"  after {len(steps) - 1} other requests, but not when they were asked again:")
                print(describe(steps[-1:], *first))
            sys.stdout.flush()


def drop(value, names):
    if isinstance(value, dict):
        return {name: drop(inner, names) for name, inner in value.items() if name not in names}
    return [drop(inner, names) for inner in value] if isinstance(value, list) else value


def read_documents(path):
    text = path.read_text()
    if text.lstrip().startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--real", type=Path, default=os.environ.get("MEILISEARCH_BINARY"))
    parser.add_argument("--replay", type=Path, help="run a file with a failure again, and nothing else")
    parser.add_argument("--seed", default=str(int(time.time())), help="the same seed gives the same cases")
    parser.add_argument("--seconds", type=float, default=60, help="when to stop starting new cases")
    parser.add_argument("--cases", type=int, help="how many cases, instead of a time")
    parser.add_argument("--documents", type=Path, help="take documents from this file")
    parser.add_argument("--whole", action="store_true", help="load all of --documents and ask a lot")
    parser.add_argument("--large", type=int, nargs="?", const=10000, default=0,
                        help="about so many documents, in several parts, 10000 if no number is given; above 20000, only questions are made small")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--nested", action="store_true", help="fields inside other fields wherever one can be named, among some thousand documents (see nested.py)")
    kind.add_argument("--changes", action="store_true", help="repeat sorted searches and facet searches across settings and small updates")
    parser.add_argument("--network", choices=["both", "near", "far"],
                        help="two servers that search each other, both of them the program, or only the one that's asked, or only the other")
    parser.add_argument("--case", type=int, help="only the case of this number")
    parser.add_argument("--skip", default="", help="settings, parameters and kinds of words (see cases.py) to leave out, such as embedders,hybrid,chinese")
    parser.add_argument("--often", default="", help="parameters and settings that most cases should have, such as rankingScoreThreshold,page,stopWords, and languages, beginnings, far, federation or settings (see cases.py)")
    parser.add_argument("--failures", type=int, default=10, help="stop after reporting so many")
    parser.add_argument("--each", type=int, default=2, help="report at most so many that look the same")
    parser.add_argument("--shrink", type=float, help="seconds for making a case small, 30 or with --large 300")
    parser.add_argument("--jobs", type=int, default=2, help="pairs of programs at a time")
    parser.add_argument("--tolerance", type=float, default=0, help="how far numbers with a fraction may be apart")
    parser.add_argument("--order", action="store_true", help="also compare the order of names in objects")
    parser.add_argument("--any-time", action="store_true", help="a much slower answer isn't a difference, for a machine that does other things too")
    parser.add_argument("--out", type=Path, help="where to write failures")
    options = parser.parse_args()
    if not options.real:
        sys.exit("say where Meilisearch 1.60.2 is with --real or $MEILISEARCH_BINARY")
    options.binary, options.real = program(options.binary), program(options.real)
    options.shrink = options.shrink or (300 if options.large else 30)
    if options.case is not None:
        options.cases = 1
    options.out = options.out or WORK / "runs" / f"{time.strftime('%m%d-%H%M%S')}-compare-{os.getpid()}"
    (WORK / "tmp").mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=WORK / "tmp") as folder:
        if options.replay:
            steps = json.loads(options.replay.read_text())
            pair = Pair(options, folder)
            differed = 0
            try:
                for place, found, real, other in pair.run(steps):
                    differed += 1
                    name = changed(pair, steps[place], found, other) or known(steps[: place + 1], found)
                    if not name and place == len(steps) - 1 and pair.outlived(steps[place], other):
                        name = OUTLIVED
                    print(describe([steps[place]], found, real, other) + (f"\n  known: {name}" if name else ""))
                    print(f"  all expected {json.dumps(real, ensure_ascii=False)}\n  all got      {json.dumps(other, ensure_ascii=False)}")
            finally:
                pair.stop()
            print(f"{differed} of {len(steps)} answers differ")
            sys.exit(1 if differed else 0)

        documents = read_documents(options.documents) if options.documents else None
        options.out.mkdir(parents=True, exist_ok=True)
        search = Search(options, documents, folder)
        started = time.monotonic()
        with ThreadPoolExecutor(options.jobs) as pool:
            for job in [pool.submit(search.work, number) for number in range(options.jobs)]:
                job.result()
        seconds = time.monotonic() - started
    print(f"\nseed {options.seed}: {search.next} cases with {search.asked} requests in {seconds:.0f} seconds, {search.differing} differ")
    if search.panics:
        print(f"{search.panics} requests made Meilisearch panic, and don't count")
    if search.missed:
        print(f"{search.missed} searches for the nearest vectors had the same hits only once Meilisearch was asked for more, and don't count")
    search.ended.sum_up()
    for name, times in sorted(search.known.items(), key=lambda item: -item[1]):
        print(f"{times:6}  known: {name}")
    print(f"{sum(search.seen.values()):6}  new")
    for kind, times in sorted(search.seen.items(), key=lambda item: -item[1])[:30]:
        print(f"{times:6}  {kind}")
    sys.exit(1 if search.seen or search.ended.places else 0)


if __name__ == "__main__":
    main()
