#!/usr/bin/env python3
"""Leads Meilisearch and sic through the same random life and compares every answer and everything there is.

    lives.py MEILISEARCH SIC [--lives N | --seconds N] [--seed TEXT] [--jobs N] [--long DOCUMENTS]
    lives.py MEILISEARCH SIC --life NUMBER --seed TEXT
    lives.py MEILISEARCH SIC --replay FAILURE.json
    lives.py MEILISEARCH SIC --guides [PART OF A NAME ...]

A life starts with two empty folders. Up to four indexes come and go, change names and places; documents
come as JSON, lines and CSV, some of it broken, and are updated, edited by functions and deleted;
settings change before, between and after them; keys and tenant tokens ask for things; tasks wait in a queue
and are done together; both servers start again, sic is killed while it works, and both go on from a dump or
a snapshot. After every write everything there is has to be the same, and in between all kinds of searches.

With --long a life has one index with about so many documents, which 300 changes come to, one after the other. After
each the servers get some of the questions they had before, and some new ones.

A difference is made small and written to a file that --replay runs again. Then both servers start from a
dump of their own and are asked once more, to see whether one of them contradicts itself. If only Meilisearch does, and then
answers a question as sic did all along, that's counted by itself and not as new. The first one is kept in a file.

guides.json has lives that aren't random: what Meilisearch's documentation tells people to do, with each value it
names, and also twice, halfway, in another order or as an older client would.

A life is a list of requests as in cases.py, with a few more things in it:

    "bearer"             the key or token that asks, instead of the master key
    "packed"             how the body is compressed
    "kill": SECONDS      kills sic so long after the request, and starts it again
    HOLD, GO             tasks between these wait for each other, and nobody waits for them
    RESTART              ends both servers and starts them again, or with "kill" only kills sic
    LOAD                 makes a dump or a snapshot and goes on from it: each from its "own", or with a
                         dump both from Meilisearch's ("real") or both from sic's ("ours")
"""

import argparse
import contextlib
import csv
import gzip
import hashlib
import hmac
import http.client
import io
import json
import random
import re
import shutil
import signal
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent / "tasks"))

import both
import cases
import keys
from compare import PANIC, Endings, ask_less, changed, describe, differences, is_question, known, search_ids, shrink, signature, untie
from engine import breakdown
from score import WORK, program

# What can't be the same twice, wherever it is. Everything else has to be. Of times only the form is
# compared, and of an index's whether they changed since the last look.
TIMES = {"enqueuedAt", "startedAt", "finishedAt", "createdAt", "updatedAt", "lastUpdate", "duration"}
MOMENT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,9})?Z|PT[\d.HMS]+S")
HIDDEN = {"processingTimeMs", "requestUid", "dumpUid", "performanceDetails", "commitSha", "commitDate",
          # The room something takes, and how a batch went about its work.
          "databaseSize", "usedDatabaseSize", "rawDocumentDbSize", "avgDocumentSize", "indexSize", "usedIndexSize",
          "preCompactionSize", "postCompactionSize", "progress", "progressTrace"}
# These aren't there in both, or not in the same batches, see not-tested.md.
ABSENT = {"writeChannelCongestion", "internalDatabaseSizes", "sicVersion"}
# Seconds to wait for an answer, and for a task.
SLOW, SLOW_TASK = 60, 120
UIDS = "abcd"
STEPS = ("HOLD", "GO", "RESTART", "LOAD")
# Its embedder answers nobody while the tasks after it have to wait.
BLOCKER = "blocker"
FAR = 4102444800


# Making a life


class Home(cases.Maker):
    """What an index is likely to hold by now. For cases.py every index is called `a`."""

    def __init__(self, seed, large=0):
        super().__init__(seed, skip=("_geojson",), large=large)
        # sic doesn't have the words that Meilisearch splits German ones with.
        self.locales = [name for name in self.locales if name != "deu"]
        self.prepare()

    def text(self, length, sloppy=0.05):
        text = super().text(length, sloppy)
        if self.chance(0.02):
            text += " " + self.pick("x" * 251, "é" * 130, cases.LONG * 7, "a\u0000b", "\u202eabc\u202c", "👩‍👩‍👧‍👦" * 9, "e" + "\u0301" * 40, "\ufeffbom", "\r\n\r\n", "𝒳𝓎 𝟙𝟚", "ﷺ", "Ⅷ ㈱ ㌔")
        return text

    def table(self, documents):
        """The same documents as CSV, as far as that can say it."""
        names = list(dict.fromkeys(name for document in documents for name, value in document.items() if not isinstance(value, (dict, list))))
        kinds = {}
        for name in names:
            values = [document[name] for document in documents if document.get(name) is not None]
            if all(isinstance(value, bool) for value in values):
                kinds[name] = ":boolean"
            elif all(isinstance(value, (int, float)) for value in values):
                kinds[name] = ":number"
            else:
                kinds[name] = self.pick(*[""] * 9, ":string", ":number", ":boolean")
            if self.chance(0.1):
                kinds[name] = ""
        out, mark = io.StringIO(), self.pick(",", ",", ",", ";", "\t", "|")
        write = csv.writer(out, delimiter=mark, lineterminator=self.pick("\n", "\n", "\r\n"), quoting=self.pick(csv.QUOTE_MINIMAL, csv.QUOTE_ALL))
        write.writerow([name + kinds[name] for name in names])
        for document in documents:
            values = [document.get(name) for name in names]
            write.writerow(["" if value is None else str(value).lower() if isinstance(value, bool) else value for value in values])
        text = out.getvalue()
        if self.chance(0.05):
            text = self.pick(text.rstrip("\n"), "\ufeff" + text, text + "\n\n", text + "1,2,3,4,5,6,7\n", text.replace('"', "", 1), "")
        return {"text": text, "type": "text/csv", **({} if mark == "," and self.chance(0.9) else {"query": {"csvDelimiter": mark}})}

    def reform(self, step):
        """Sends documents in another form."""
        documents = step.get("body")
        if not isinstance(documents, list) or not documents or not all(isinstance(one, dict) for one in documents):
            return step
        if self.chance(0.12):
            # A document twice, the same or another version.
            step = {**step, "body": list(documents)}
            documents, one = step["body"], self.random.choice(documents)
            again = self.document(one["id"]) if "id" in one and self.chance(0.6) else one
            documents.insert(self.random.randint(0, len(documents)), again)
        kind = self.random.random()
        if kind < 0.55:
            return step
        rest = {name: value for name, value in step.items() if name != "body"}
        if kind < 0.65:
            return {**step, "body": documents[0]}
        if kind < 0.75:
            return {**rest, "text": "\n".join(json.dumps(document, ensure_ascii=False) for document in documents) + self.pick("", "\n"), "type": "application/x-ndjson"}
        if kind < 0.95:
            table = self.table(documents)
            return {**rest, **table, "query": {**step.get("query", {}), **table.get("query", {})}}
        text = json.dumps(documents, ensure_ascii=False)
        at = self.random.randrange(len(text))
        broken = self.pick("\udcff", "\udcc3", "\udced\udca0\udc80", "\udcf0\udc9f", "\\u0000", "\u0000", "\n", "\\x", "NaN", "1e999", ",")
        return {**rest, "text": text[:at] + broken + text[at:], "type": "application/json"}

    def edit(self):
        """Changes documents with a function."""
        field = self.pick(*[name for name in self.names if "." not in name])
        function = self.pick(
            f"doc.{field} = {self.pick('1', '2.5', 'true', '()', '[]', '`x ${doc.id}`', '#{a: 1}')}", f'doc.remove("{field}")', f"doc.{field} += {self.pick('1', '` sun`', 'context.by')}",
            "if doc.id % 2 == 0 { doc = () }", f"doc.edited = doc.{field}", f"doc.{field} = doc.{field}.to_upper()", f"doc.{field}.push(1)",
            "doc = ()", "doc.id = 1", f"doc.{field} = ", "nope()", "doc.edited = context.words", "for word in context.words { doc.title += ` ${word}` }")
        body = {"function": function}
        if self.chance(0.6):
            body["filter"] = self.filter()
        if self.chance(0.6):
            body["context"] = {"by": self.random.randint(-2, 2), "words": [self.word() for _ in range(self.random.randint(0, 3))]}
        if "edited" not in self.names:
            self.names.append("edited")
        return {"method": "POST", "path": "/indexes/a/documents/edit", "body": body}

    def change(self):
        kind = self.random.random()
        if kind < 0.08:
            return self.edit()
        if kind < 0.2:
            return self.reform(self.add(self.pick(1, 3, 10, 40)))
        while True:
            step = super().change()
            if not step["path"].startswith("/indexes/a/"):
                continue
            if self.large and step["method"] == "DELETE" and step["path"] in ("/indexes/a/documents", "/indexes/a/settings") and self.chance(0.9):
                continue
            if self.large and step["path"].endswith("/documents/delete") and "filter" in (step.get("body") or {}) and self.chance(0.7):
                # Else there'd soon be next to nothing left.
                step["body"] = {"filter": [self.expression(1) for _ in range(3)]}
            if step["method"] == "DELETE" and step["path"].endswith("/settings"):
                self.current, self.dimensions = {}, {}
            return self.reform(step) if step["path"].endswith("/documents") else step

    def begin(self):
        """The first settings and documents, in either order."""
        settings = {"method": "PATCH", "path": "/indexes/a/settings", "body": self.settings()}
        adds = [self.reform(self.add(self.large // 3 or self.pick(1, 5, 20, 60, 300))) for _ in range(3 if self.large else self.pick(1, 1, 2))]
        if self.large:
            settings["body"]["searchCutoffMs"] = self.set("searchCutoffMs")
        self.begun = True
        if self.chance(0.3):
            settings["body"].get("typoTolerance", {}).pop("disableOnNumbers", None)
            return [*adds, settings]
        return [settings, *adds]


def called(step, uid):
    """A request about index `a`, about another one."""
    step = json.loads(json.dumps(step))
    path = step["path"]
    if path == "/indexes/a" or path.startswith("/indexes/a/"):
        step["path"] = f"/indexes/{uid}" + path[len("/indexes/a") :]
    if isinstance(step.get("query"), dict) and step["query"].get("indexUids") == "a":
        step["query"]["indexUids"] = uid
    if path == "/multi-search" and isinstance(step.get("body"), dict):
        queries = step["body"].get("queries")
        for query in queries if isinstance(queries, list) else []:
            if isinstance(query, dict) and query.get("indexUid") == "a":
                query["indexUid"] = uid
        federation = step["body"].get("federation")
        if isinstance(federation, dict) and isinstance(federation.get("facetsByIndex"), dict):
            federation["facetsByIndex"] = {uid if name == "a" else name: value for name, value in federation["facetsByIndex"].items()}
    return step


class Life:
    """Makes the requests of one life."""

    def __init__(self, seed, events, documents=0):
        self.random, self.documents = random.Random(seed), documents
        self.homes, self.keys, self.steps = {}, [], []
        self.events, self.held, self.loaded = events, False, False

    def chance(self, share):
        return self.random.random() < share

    def pick(self, *items):
        return self.random.choice(items)

    def say(self, method, path, body=None, **more):
        self.steps.append({"method": method, "path": path, **({} if body is None else {"body": body}), **more})

    def home(self, uid):
        self.homes[uid] = Home(self.random.getrandbits(64), self.documents)
        return self.homes[uid]

    def make(self):
        self.say("PATCH", "/experimental-features", {"containsFilter": True, "editDocumentsByFunction": True})
        if self.documents:
            return self.long()
        for uid in UIDS[: self.pick(1, 1, 2, 3)]:
            self.begin(uid)
        self.questions(12)
        for _ in range(self.events):
            self.event()
            self.questions(self.pick(0, 2, 6, 12))
        return self.steps

    def long(self):
        """One index that changes again and again."""
        self.begin("a")
        asked = []
        for _ in range(self.events):
            if self.chance(0.03):
                self.say("RESTART", "/", **self.pick({}, {"kill": 0}))
            elif self.chance(0.02):
                self.say("POST", "/indexes/a/compact")
            else:
                self.write()
                if "/settings" in self.steps[-1]["path"] and self.homes["a"].current.get("prefixSearch") != "disabled":
                    # See Maker.renew_prefixes.
                    for value in ("disabled", "indexingTime"):
                        self.say("PUT", "/indexes/a/settings/prefix-search", value)
            self.steps += self.random.sample(asked, min(len(asked), 5))
            before = len(self.steps)
            self.questions(5)
            asked = (asked + [step for step in self.steps[before:] if is_question(step)])[-60:]
        return self.steps

    def begin(self, uid):
        for step in self.home(uid).begin():
            self.steps.append(called(step, uid))

    def event(self):
        kind = self.random.random()
        if kind < 0.68:
            self.write()
        elif kind < 0.79:
            self.arrange()
        elif kind < 0.84:
            self.guard()
        elif kind < 0.90:
            self.together()
        elif kind < 0.94:
            self.say("RESTART", "/", **self.pick({}, {"kill": 0}))
        elif kind < 0.97:
            path = self.pick("/dumps", "/dumps", "/snapshots")
            self.say("LOAD", path, self.pick("own", "real", "ours") if path == "/dumps" else "own")
            self.loaded = True
            for home in self.homes.values():
                # A start from a dump puts right what Meilisearch forgets otherwise.
                if path == "/dumps":
                    home.unfindable = set()
        else:
            free = [uid for uid in UIDS if uid not in self.homes]
            self.begin(self.random.choice(free)) if free else self.write()

    def write(self):
        uid = self.random.choice(list(self.homes) or ["a"])
        home = self.homes.get(uid) or self.home(uid)
        step = called(home.change(), uid)
        if step["path"].endswith("/documents") and isinstance(step.get("query", {}), dict) and self.chance(0.05):
            step["query"] = {**step.get("query", {}), "customMetadata": self.pick("a note", "é", "")}
        if ("body" in step or "text" in step) and self.chance(0.05):
            step["packed"] = self.pick("gzip", "deflate")
        if not self.held and self.chance(0.08):
            step["kill"] = round(self.random.random() * self.pick(0.002, 0.02, 0.1), 4)
        elif self.keys and self.chance(0.04):
            step["bearer"] = self.bearer()
        self.steps.append(step)

    def arrange(self):
        """Makes, deletes and moves whole indexes."""
        uid, other = self.random.sample(UIDS, 2)
        kind = self.random.randrange(9)
        if kind < 2:
            self.say("POST", "/indexes", {"uid": uid, **self.pick({}, {"primaryKey": "id"}, {"primaryKey": "sku"})})
            uid in self.homes or self.home(uid)
        elif kind == 2:
            self.say("DELETE", f"/indexes/{uid}")
            self.homes.pop(uid, None)
        elif kind < 6:
            rename = uid in self.homes and other not in self.homes and self.chance(0.9) or self.chance(0.05)
            self.say("POST", "/swap-indexes", [{"indexes": [uid, other], **({"rename": True} if rename else {})}])
            if rename and uid in self.homes and other not in self.homes:
                self.homes[other] = self.homes.pop(uid)
            elif uid in self.homes and other in self.homes:
                self.homes[uid], self.homes[other] = self.homes[other], self.homes[uid]
        elif kind == 6:
            self.say("PATCH", f"/indexes/{uid}", {"uid": other})
            if uid in self.homes and other not in self.homes:
                self.homes[other] = self.homes.pop(uid)
        elif kind == 7:
            self.say("PATCH", f"/indexes/{uid}", {"primaryKey": self.pick("id", "sku", None)})
        else:
            self.say("POST", f"/indexes/{uid}/compact")

    def guard(self):
        """Makes, changes and deletes keys."""
        if self.keys and self.chance(0.4):
            key = self.random.choice(self.keys)
            if self.chance(0.3):
                self.keys.remove(key)
                self.say("DELETE", f"/keys/{key['uid']}")
            else:
                self.say("PATCH", f"/keys/{key['uid']}", self.pick({"name": "new"}, {"description": None}, {"name": "x", "description": "y"}, {"actions": ["*"]}, {}))
            return
        patterns = ["*", "a", "b", "a*", "c", "d"]
        body = {"uid": str(uuid.UUID(int=self.random.getrandbits(128), version=4)), "actions": self.random.sample(keys.ACTIONS, self.pick(1, 2, 4)) if self.chance(0.4) else self.pick(["*"], ["search"], ["search", "documents.*"]),
                "indexes": self.pick(["*"], self.random.sample(patterns, self.pick(1, 2))), "expiresAt": self.pick(None, None, "2099-01-01T00:00:00Z", "2099-01-01")}
        if self.chance(0.5):
            body["name"] = self.pick("a name", "ключ", "")
        self.keys.append(body)
        self.say("POST", "/keys", body)

    def bearer(self):
        key = self.random.choice(self.keys)
        code = hmac.new(both.KEY.encode(), key["uid"].encode(), hashlib.sha256).hexdigest()
        if self.chance(0.3):
            return code
        home = lambda: self.homes[self.random.choice(list(self.homes))] if self.homes else self.home("a")
        rule = lambda: self.pick(None, {}, {"filter": home().filter()}, {"filter": home().filter()})
        rules = self.pick(["*"], [self.random.choice(UIDS)], {"*": rule()}, {uid: rule() for uid in UIDS if self.chance(0.6)}, {"a*": rule(), "b": rule()})
        return keys.token(code, {"searchRules": rules, "apiKeyUid": key["uid"], "exp": FAR})

    def together(self):
        """Several tasks that wait in the queue together."""
        self.say("HOLD", "/")
        self.held = True
        for _ in range(self.pick(2, 4, 8)):
            kind = self.random.random()
            if kind < 0.08:
                self.say(*self.pick(("POST", "/tasks/cancel"), ("DELETE", "/tasks")), query=self.about(self.pick("tasks", "batches")))
            else:
                self.arrange() if kind < 0.25 else self.write()
        for _ in range(self.pick(0, 1, 3)):
            self.steps.append(self.watch())
        self.questions(self.pick(0, 0, 3))
        self.say("GO", "/")
        self.held = False

    def about(self, what):
        """What a question about tasks or batches asks."""
        query = dict(part.split("=") for part in both.query(self.random, 40, not self.loaded).split("&"))
        # Meilisearch forgets who canceled a task in a dump, and leaves batches out by the number of a task.
        if self.loaded:
            query.pop("canceledBy", None)
        if what == "batches":
            query.pop("indexUids", None)
        return query

    def watch(self):
        """A question about tasks or batches."""
        what = self.pick("tasks", "batches")
        return {"method": "GET", "path": f"/{what}", "query": {**self.about(what), **self.pick({}, {"limit": 3}, {"reverse": "true", "limit": 4}, {"from": 5})}}

    def questions(self, count):
        for _ in range(count if self.homes else 0):
            uid = self.random.choice(list(self.homes))
            home = self.homes[uid]
            kind = self.random.random()
            if kind < 0.04:
                step = self.watch()
            elif kind < 0.06:
                step = {"method": "GET", "path": self.pick("/keys", "/indexes", "/stats", "/health", "/webhooks", "/network", *(f"/keys/{key['uid']}" for key in self.keys[:3]))}
            else:
                step = home.question()
                step = called(home.spoil(step) if self.chance(0.05) else step, uid)
                if step["path"] == "/multi-search" and isinstance(step.get("body"), dict) and isinstance(step["body"].get("queries"), list) and self.chance(0.7):
                    other = self.random.choice(list(self.homes))
                    more = {"indexUid": other, **self.homes[other].search(isinstance(step["body"].get("federation"), dict))}
                    step["body"]["queries"].insert(self.random.randint(0, len(step["body"]["queries"])), more)
            if self.keys and self.chance(0.1):
                step["bearer"] = self.bearer()
            self.steps.append(step)


# Leading it


class Side(both.Server):
    """One of the two servers, over all its starts."""

    PATIENCE = 60

    def __init__(self, program, folder, ours):
        self.root, self.ours, self.starts, self.asking, self.held = Path(folder), ours, 0, None, False
        # How it ended without being told to, and what it wrote.
        self.endings = []
        self.fresh(program)

    def fresh(self, program, *more):
        """Starts in an empty folder."""
        self.starts += 1
        self.seen = {}
        try:
            super().__init__(program, self.root / str(self.starts), *more)
        except BaseException:
            self.stop(signal.SIGKILL)
            raise
        # Options for the first start would be wrong for the next.
        self.more = ()

    def stop(self, how=signal.SIGTERM):
        if self.asking:
            self.asking.close()
            self.asking = None
        super().stop(how)

    def again(self, how=signal.SIGTERM):
        self.stop(how)
        self.start()

    def send(self, step):
        path = urllib.parse.quote(step["path"], safe="/%,")
        if step.get("query"):
            path += "?" + urllib.parse.urlencode(step["query"])
        body = None
        if "body" in step:
            body = json.dumps(step["body"], ensure_ascii=False).encode("utf-8", "surrogatepass")
        elif "text" in step:
            # Lone surrogates stand for single bytes.
            body = step["text"].encode("utf-8", "surrogateescape")
        headers = {"Authorization": f"Bearer {step.get('bearer', both.KEY)}"}
        if step.get("metadata"):
            headers["Meili-Include-Metadata"] = "true"
        if body is not None and step.get("type", "json"):
            headers["Content-Type"] = step.get("type", "application/json")
        if "packed" in step and body is not None:
            headers["Content-Encoding"] = step["packed"]
            body = gzip.compress(body) if step["packed"] == "gzip" else zlib.compress(body)
        if not self.asking:
            self.asking = http.client.HTTPConnection("127.0.0.1", self.port, timeout=SLOW)
        try:
            self.asking.request(step["method"], path, body, headers)
            response = self.asking.getresponse()
            text = response.read()
        except (OSError, http.client.HTTPException) as error:
            self.asking.close()
            self.asking = None
            self.note_ending(type(error).__name__)
            return {"status": f"no answer: {type(error).__name__}"}
        try:
            answer = json.loads(text)
        except ValueError:
            answer = text.decode(errors="replace")
        return {"status": response.status, "type": response.getheader("content-type"), "body": answer}

    def note_ending(self, error):
        """sic starts itself again, and what it wrote is complete then."""
        until, up = time.monotonic() + 20, False
        while self.process.poll() is None and not up and time.monotonic() < until:
            with contextlib.suppress(OSError, http.client.HTTPException):
                up = self.ask("GET", "/health")[0] == 200
            time.sleep(0.02)
        code = self.process.poll()
        how = f"{self.program}: no answer: {error}, " + (f"exit code {code}" if code is not None else "runs again" if up else "doesn't answer")
        self.endings.append((how, breakdown((self.folder / "output").read_text(errors="replace"))))

    def get(self, path, **query):
        return self.send({"method": "GET", "path": path, "query": query})

    def view(self, value, place=""):
        """An answer without what can't be the same twice."""
        if isinstance(value, list):
            return [self.view(inner, place) for inner in value]
        if not isinstance(value, dict):
            return value
        out = {}
        uid = value.get("uid")
        for name, inner in value.items():
            if name in ABSENT:
                continue
            if name in HIDDEN and not (name == "requestUid" and isinstance(inner, int)):
                inner = inner if inner is None and name != "progress" else "<hidden>"
            elif name in TIMES:
                # Meilisearch gives no duration if the clock was set back meanwhile.
                if name == "duration" and value.get("finishedAt"):
                    inner = "<time>"
                elif isinstance(inner, str) and MOMENT.fullmatch(inner):
                    known = (place, uid, name)
                    inner = "<time>" if place != "/indexes" else "<same time>" if self.seen.get(known) == inner else "<new time>"
                    self.seen[known] = value[name]
            else:
                inner = self.view(inner, place)
            out[name] = inner
        if str(value.get("name")).startswith("Default ") and "actions" in value:
            out["uid"] = out["key"] = "<random>"
        return out

    def settle(self):
        """Waits until nothing is left to do, and asks meanwhile for what's being done."""
        until, pause = time.monotonic() + SLOW_TASK, 0.001
        while time.monotonic() < until:
            left = self.get("/tasks", statuses="enqueued,processing", limit=1)
            if left["status"] == 200 and left["body"]["total"]:
                left = next((answer for path in ("/batches", "/stats") if (answer := self.get(path))["status"] != 200), left)
            if left["status"] != 200:
                return left
            if not left["body"]["total"]:
                return None
            time.sleep(pause)
            pause = min(pause * 1.5, 0.05)
        return "tasks never finished"

    def look(self, everything=False):
        """All there is."""
        much = 1000 if everything else 2
        out = {"/tasks": self.get("/tasks", limit=much), "/batches": self.get("/batches", limit=much), "/indexes": self.get("/indexes", limit=100), "/stats": self.get("/stats")}
        if everything:
            out.update({path: self.get(path) for path in ("/keys", "/experimental-features", "/webhooks", "/version")})
        indexes = out["/indexes"].get("body")
        for uid in [index["uid"] for index in indexes["results"]] if isinstance(indexes, dict) and "results" in indexes else []:
            out[f"/indexes/{uid}/settings"] = self.get(f"/indexes/{uid}/settings")
            out[f"/indexes/{uid}/documents"] = self.get(f"/indexes/{uid}/documents", limit=100000, retrieveVectors="true")
        return {path: self.view(answer, path) for path, answer in out.items()}

    def act(self, step, looks=True):
        """The answer to a step, with what there is afterwards if it wrote something."""
        if "kill" in step and self.ours:
            # The answer comes first: whoever has none doesn't know whether there's a task.
            answer = self.send(step)
            time.sleep(step["kill"])
            self.again(signal.SIGKILL)
        else:
            answer = self.send(step)
        body = answer.get("body")
        if step["path"] == "/multi-search" and isinstance(body, dict):
            search_ids(body)
        task = body.get("taskUid") if isinstance(body, dict) and answer["status"] in (200, 202) else None
        answer = self.view(answer)
        if is_question(step) or self.held:
            return answer
        if task is not None:
            answer["left"] = self.settle()
            answer["task"] = self.view(self.get(f"/tasks/{task}"))
        if looks and (task is not None or "/keys" in step["path"]):
            answer["after"] = self.look("/keys" in step["path"])
        return answer

    def restart(self, step):
        if "kill" not in step or self.ours:
            self.again(signal.SIGKILL if "kill" in step else signal.SIGTERM)

    def rest(self):
        """All there is once nothing is left to do."""
        return {"status": 0, "left": self.settle(), "after": self.look(True)}

    def make(self, path):
        """Makes a dump or a snapshot and returns the task and the file."""
        task = self.send({"method": "POST", "path": path})
        left = self.settle()
        if left or task["status"] != 202:
            return {"left": left, "made": task}, None
        task = self.get(f"/tasks/{task['body']['taskUid']}")
        folder = self.folder / path[1:]
        files = [file for file in folder.iterdir() if file.is_file()] if folder.exists() else []
        return {"task": self.view(task)}, max(files, key=lambda file: file.stat().st_mtime) if files else None

    def load(self, path, file):
        """Goes on from a file that was made before. Tells whether that worked."""
        self.stop()
        try:
            self.fresh(self.program, "--import-dump" if path == "/dumps" else "--import-snapshot", str(file))
        except SystemExit:
            return False
        return True


class Pair:
    """Both servers, side by side."""

    def __init__(self, options, folder):
        self.options, self.folder, self.lives, self.panics = options, Path(folder), 0, 0
        self.pool = ThreadPoolExecutor(2)
        self.sides = []
        # What ended a server: the steps up to there, how, and what it wrote.
        self.endings = []

    def fresh(self):
        self.stop()
        self.lives += 1
        self.gate, self.turn, self.trimmed = both.Gate(), 0, False
        self.gate.open.set()
        folder = self.folder / str(self.lives)
        starts = [self.pool.submit(Side, self.options.meilisearch, folder / "real", False), self.pool.submit(Side, self.options.sic, folder / "ours", True)]
        self.sides = [start.result() for start in starts if not start.exception()]
        for start in starts:
            if start.exception():
                self.stop()
                raise start.exception()

    def stop(self):
        for side in self.sides:
            self.gate.open.set()
            with contextlib.suppress(OSError):
                side.stop(signal.SIGKILL)
        if self.sides:
            self.gate.server.shutdown()
            self.gate.server.server_close()
        self.sides = []
        shutil.rmtree(self.folder / str(self.lives), ignore_errors=True)

    def both(self, act):
        return list(self.pool.map(act, self.sides))

    def ask(self, step):
        """The answers to one step, and where they differ."""
        try:
            real, ours = getattr(self, step["method"].lower())(step) if step["method"] in STEPS else self.both(lambda side: side.act(step))
        except SystemExit as error:
            return {"status": "started"}, {"status": str(error)}, [("start", "", str(error))]
        if PANIC in str(real.get("body")):
            self.panics += 1
            return real, ours, []
        if self.trimmed:
            self.trim(step, real, ours)
        return real, ours, differences(real, untie(real, ours))

    def hold(self, _):
        """Gives both a task that isn't done before the gate opens."""
        if self.sides[0].held:
            return {"status": 0}, {"status": 0}
        # The first time, its index has to be made.
        self.both(lambda side: side.send({"method": "PATCH", "path": f"/indexes/{BLOCKER}/settings", "body": {"embedders": {"gate": self.gate.embedder}}}))
        self.both(Side.settle)
        self.gate.open.clear()
        self.gate.times = 0
        self.turn += 1
        self.both(lambda side: side.send({"method": "POST", "path": f"/indexes/{BLOCKER}/documents", "body": [{"id": self.turn}]}))
        for side in self.sides:
            side.held = True
        until = time.monotonic() + SLOW
        while self.gate.times < 2 and time.monotonic() < until:
            time.sleep(0.001)
        return {"status": 2}, {"status": self.gate.times}

    def go(self, _):
        self.release()
        return self.both(Side.rest)

    def release(self):
        self.gate.open.set()
        for side in self.sides:
            side.held = False
        self.both(Side.settle)

    def restart(self, step):
        self.release()
        self.both(lambda side: side.restart(step))
        return self.both(Side.rest)

    def load(self, step):
        self.release()
        (real, first), (ours, second) = self.both(lambda side: side.make(step["path"]))
        if not first or not second:
            return {"file": bool(first), **real}, {"file": bool(second), **ours}
        files = {"real": (first, first), "ours": (second, second)}.get(step.get("body"), (first, second))
        started = list(self.pool.map(lambda side, file: side.load(step["path"], file), self.sides, files))
        if not all(started):
            # Both go on with nothing.
            for side, up in zip(self.sides, started):
                if up:
                    side.stop()
                side.fresh(side.program)
            return tuple({**made, "starts": up} for made, up in zip((real, ours), started))
        real, ours = ({**made, **rest} for made, rest in zip((real, ours), self.both(Side.rest)))
        self.trimmed = self.trimmed or step["path"] == "/dumps"
        return real, ours

    def trim(self, step, real, ours):
        """Of the batches in a dump Meilisearch leaves out those of which no count happens to be a task's uid."""
        if step["path"] != "/batches":
            real, ours = (answer.get("after", {}).get("/batches", {}) for answer in (real, ours))
        real, ours = real.get("body"), ours.get("body")
        if all(isinstance(body, dict) and "results" in body for body in (real, ours)):
            there, oldest = {batch["uid"] for batch in real["results"]}, min((batch["uid"] for batch in ours["results"]), default=0)
            ours["results"] = [batch for batch in ours["results"] if batch["uid"] in there]
            # Those on Meilisearch's page that are too old for sic's.
            real["results"] = [batch for batch in real["results"] if batch["uid"] >= oldest]
            for body in (real, ours):
                body["total"] = body["next"] = body["from"] = "<not counted>"

    def note_endings(self, steps):
        for side in self.sides:
            self.endings += [(steps, *ending) for ending in side.endings]
            side.endings = []

    def run(self, steps, last=False):
        """Yields the place and differences of each step that has any, or looks only at the last one, which is quicker."""
        self.fresh()
        for place, step in enumerate(steps):
            if last and place < len(steps) - 1 and step["method"] not in STEPS:
                self.both(lambda side: side.act(step, looks=False))
                self.note_endings(steps[: place + 1])
                continue
            real, ours, found = self.ask(step)
            self.note_endings(steps[: place + 1])
            if found:
                yield place, found, real, ours
                if not is_question(step) or "no answer" in str((real.get("status"), ours.get("status"))):
                    # From here on they may hold different things.
                    return


# How differences count that come from something old which Meilisearch keeps until it starts from a dump.
KEPT = "answers that Meilisearch changes to sic's after a start from a dump, Meilisearch's"


def contradicts(pair, steps):
    """Whether one of the two answers otherwise after a start from its own dump: what to say, and whether only Meilisearch does, and then as sic did."""
    pair.fresh()
    for step in steps[:-1]:
        pair.ask(step)
    last = steps[-1]
    question = last if is_question(last) else None
    look = (lambda side: side.act(question)) if question else (lambda side: {path: answer for path, answer in side.look().items() if path.count("/") == 3})
    if not question:
        pair.ask(last)
    before = pair.both(look)
    pair.ask({"method": "LOAD", "path": "/dumps", "body": "own"})
    after = pair.both(look)
    changed = [name for name, one, two in zip(("Meilisearch", "sic"), before, after) if differences(one, two)]
    agree = not differences(after[0], untie(*after))
    note = f"after a start from a dump both {'agree' if agree else 'still differ'}; " + (f"{' and '.join(changed)} changed its answer" if changed else "neither changed its answer")
    # After something written, all there is was compared, and what changed may not be what differed.
    return note, bool(question) and agree and changed == ["Meilisearch"] and not any("no answer" in str(answer["status"]) for answer in (*before, *after))


class Search:
    """Goes through lives until time, lives or patience run out."""

    def __init__(self, options, folder):
        self.options, self.folder, self.lock = options, folder, threading.Lock()
        self.until = time.monotonic() + options.seconds
        self.next = self.steps = self.differing = self.failures = self.panics = 0
        # How many differences of each kind are new, and how many of each entry of known.txt there were.
        self.seen, self.known = {}, {}
        self.ended = Endings(options.out)

    def claim(self):
        with self.lock:
            if self.options.life is not None:
                self.next += 1
                return self.options.life if self.next == 1 else None
            if self.next >= self.options.lives if self.options.lives else time.monotonic() > self.until:
                return None
            if self.failures >= self.options.failures:
                return None
            self.next += 1
            return self.next - 1

    def work(self, number):
        pair = Pair(self.options, f"{self.folder}/{number}")
        try:
            while (life := self.claim()) is not None:
                try:
                    self.one(pair, life)
                except Exception:
                    print(f"\nlife {self.options.seed}:{life} broke this program:\n{traceback.format_exc()}", flush=True)
                    self.wants("this program broke")
                for ending in pair.endings:
                    self.ended.tell(f"life {self.options.seed}:{life}", *ending)
                pair.endings = []
        finally:
            pair.stop()
            with self.lock:
                self.panics += pair.panics

    def one(self, pair, life):
        seed = f"{self.options.seed}:{life}"
        steps = Life(seed, 300 if self.options.long else random.Random(seed).choice([8, 20, 50]), self.options.long).make()
        new, differed = [], False
        for place, found, real, ours in pair.run(steps):
            differed = True
            if name := changed(pair, steps[place], found, ours):
                with self.lock:
                    self.known[name] = self.known.get(name, 0) + 1
                continue
            kind = signature(steps[place], found, real)
            maybe = known(steps[: place + 1])
            if maybe or self.wants(kind):
                step = steps[place]
                if is_question(step) and "no answer" not in str(ours.get("status")):
                    step = ask_less(pair, step, kind, self.options.shrink / 3)
                    real, ours, found = pair.ask(step)
                new.append((kind, maybe, [*steps[:place], step], (found, real, ours)))
        with self.lock:
            self.steps += len(steps)
            self.differing += differed
        for kind, maybe, asked, first in new:
            quick = SimpleNamespace(run=lambda steps: pair.run(steps, last=True))
            small, sure = shrink(quick, asked, len(asked) - 1, kind, self.options.shrink)
            last, note = first, ""
            if sure:
                # An earlier step may differ now, which then says more.
                place, *again = next(pair.run(small), (len(small) - 1, *first))
                small, last = small[: place + 1], again
                if name := known(small, last[0]):
                    with self.lock:
                        self.known[name] = self.known.get(name, 0) + 1
                        if not maybe:
                            self.forget(kind)
                    continue
                note, kept = contradicts(pair, small)
                if kept:
                    self.keep(seed, kind, small, maybe)
                    continue
            if maybe and not self.wants(kind):
                continue
            self.report(seed, kind, small, last, sure, note)

    def wants(self, kind):
        """Counts a new difference, and says whether to report it."""
        with self.lock:
            self.seen[kind] = self.seen.get(kind, 0) + 1
            return self.seen[kind] <= self.options.each

    def forget(self, kind):
        """Takes back what `wants` counted, for it's a known difference after all."""
        self.seen[kind] -= 1
        if not self.seen[kind]:
            del self.seen[kind]

    def keep(self, seed, kind, steps, counted):
        """Counts a difference as Meilisearch's, and writes the first one to a file."""
        with self.lock:
            if not counted:
                self.forget(kind)
            self.known[KEPT] = self.known.get(KEPT, 0) + 1
            if self.known[KEPT] == 1:
                path = self.options.out / f"kept-{seed.replace(':', '-')}.json"
                path.write_text(json.dumps(steps, indent=1))
                print(f"\nthe first of the {KEPT}: {kind}  [life {seed}, {path}]", flush=True)

    def report(self, seed, kind, steps, last, sure, note):
        with self.lock:
            self.failures += 1
            path = self.options.out / f"{self.failures}.json"
            path.write_text(json.dumps(steps, indent=1))
            print(f"\n{self.failures}. {kind}  [life {seed}, {path}]")
            if not sure:
                print(f"  after {len(steps) - 1} other requests, but not when they were asked again:")
            print(describe(steps if sure else steps[-1:], *last))
            if note:
                print(f"  {note}")
            sys.stdout.flush()


def replay(options, folder, steps):
    """Goes through steps and tells where the servers differ, and how many differences are known and how many aren't."""
    pair, told, counts = Pair(options, folder), [], [0, 0]
    try:
        for place, found, real, ours in pair.run(steps):
            name = changed(pair, steps[place], found, ours) or known(steps[: place + 1], found)
            counts[name is None] += 1
            told.append(describe([steps[place]], found, real, ours) + (f"\n  known: {name}" if name else ""))
    finally:
        pair.stop()
    return told, *counts


def play(options, folder):
    """Goes through the guides and returns how many steps differ in a way that isn't known."""
    guides = json.loads((Path(__file__).parent / "guides.json").read_text())
    names = [name for name in guides if not options.guides or any(part in name for part in options.guides)]
    new = 0
    with ThreadPoolExecutor(options.jobs) as pool:
        answers = pool.map(lambda number: replay(options, Path(folder) / str(number), guides[names[number]]), range(len(names)))
        for name, (told, old, more) in zip(names, answers):
            new += more
            print("\n".join([f"{name}: {len(guides[name])} steps, {more} differ" + (f", {old} known" if old else ""), *told]), flush=True)
    return new


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("meilisearch", type=Path)
    parser.add_argument("sic", type=Path)
    parser.add_argument("--replay", type=Path, help="run a file with a failure again, and nothing else")
    parser.add_argument("--guides", nargs="*", metavar="PART", help="go through guides.json, or the guides whose names have one of these in them")
    parser.add_argument("--seed", default=str(int(time.time())), help="the same seed gives the same lives")
    parser.add_argument("--seconds", type=float, default=300, help="when to stop starting new lives")
    parser.add_argument("--lives", type=int, help="how many lives, instead of a time")
    parser.add_argument("--long", type=int, default=0, metavar="DOCUMENTS", help="one index with about so many documents, and 300 changes")
    parser.add_argument("--life", type=int, help="only the life of this number")
    parser.add_argument("--failures", type=int, default=20, help="stop after reporting so many")
    parser.add_argument("--each", type=int, default=1, help="report at most so many that look the same")
    parser.add_argument("--shrink", type=float, default=120, help="seconds for making a life small")
    parser.add_argument("--jobs", type=int, default=2, help="pairs of servers at a time")
    parser.add_argument("--out", type=Path, help="where to write failures")
    options = parser.parse_args()
    options.meilisearch, options.sic = program(options.meilisearch), program(options.sic)
    options.out = options.out or WORK / "runs" / f"{time.strftime('%m%d-%H%M%S')}-lives"
    sys.stdout.reconfigure(errors="backslashreplace")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    (WORK / "tmp").mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=WORK / "tmp") as folder:
        if options.replay:
            steps = json.loads(options.replay.read_text())
            told, old, new = replay(options, folder, steps)
            print("\n".join([*told, f"{old + new} of {len(steps)} steps differ"]))
            sys.exit(1 if old + new else 0)
        if options.guides is not None:
            sys.exit(1 if play(options, folder) else 0)
        options.out.mkdir(parents=True, exist_ok=True)
        search, started = Search(options, folder), time.monotonic()
        with ThreadPoolExecutor(options.jobs) as pool:
            for job in [pool.submit(search.work, number) for number in range(options.jobs)]:
                job.result()
    print(f"\nseed {options.seed}: {search.next} lives with {search.steps} steps in {time.monotonic() - started:.0f} seconds, {search.differing} differ")
    if search.panics:
        print(f"{search.panics} requests made Meilisearch panic, and don't count")
    for name, times in sorted(search.known.items(), key=lambda item: -item[1]):
        print(f"{times:6}  known: {name}")
    print(f"{sum(search.seen.values()):6}  new")
    for kind, times in sorted(search.seen.items(), key=lambda item: -item[1]):
        print(f"{times:6}  {kind}")
    search.ended.sum_up()
    sys.exit(1 if search.seen or search.ended.places else 0)


if __name__ == "__main__":
    main()
