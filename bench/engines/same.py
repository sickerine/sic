#!/usr/bin/env python3
"""Elasticsearch and sic on the records that race.py loaded: each as it's usually asked, and each doing the other's work.

    same.py elasticsearch    after `race.py load plain` and `merge plain`
    same.py NAME FOLDER      after `race.py load sic`. FOLDER is for a copy of what sic stored, since its settings are changed.
                             Compares the counts too if there is something of Elasticsearch's

Results go to WORK/same.json, those of sic under NAME. See race.py for what's in the environment.

usual     what people get who change nothing. sic wants all words and drops some from the end until it has enough records, which
          its total counts. Elasticsearch takes records with any of the words
typos     sic's work: all words, with typos from 5 and 9 letters on, and the last one unfinished
exact     Elasticsearch's work: all words as they are, also with a filter
ask       `any` and `all` of race.py, but over HTTP: any of the words or all, ranked by BM25 on both sides, 10 whole records
share     the same with any of the words, but a record needs 10% of them. For the long questions of `race.py long`.
          Elasticsearch is slower without the count from some length on, 9 times with 2,000 words, so it's asked both ways
the rest  what race.py asks over HTTP, with the same requests: sic gets each word in quotes

sic counts what it found up to 1,000 by itself, so Elasticsearch does the same in the rows without another word on it. It counts
up to 10,000 when nobody says otherwise, which is its `usual`. sic can't leave the count out.
"""
import json, os, re, statistics, shutil, sys
import machine, race
from engines import Http, marked
from race import Ours, Plain, WORK


def row(name, total=1000, **what):
    return {"name": name, "any": name.startswith("usual"), "typos": name.startswith("typos"), "total": total, **what}


FILTER = {"filter": True}
ROWS = {r["name"]: r for r in (
    row("usual", None), row("usual, all counted", True), row("typos"), row("typos, all counted", True), row("exact"), row("exact, all counted", True),
    row("exact, not counted", False), row("exact, filter", **FILTER), row("exact, filter, all counted", True, **FILTER),
    row("ask", False), row("ask, all counted", True), row("ask, filter", False, **FILTER),
    row("ask, share", False, share=10), row("ask, share, all counted", True, share=10),
    row("ask, all words", False), row("ask, all words, all counted", True), row("ask, all words, filter", False, **FILTER))}
CUT = WORK + "/cut"  # the name of a row for each answer of sic that took as long as a search may take
# Everything goes back to what sic has by itself, but for the fields that can be searched, filtered and sorted by.
USUAL = {"rankingRules": None, "pagination": None, "faceting": None, "typoTolerance": None, "prefixSearch": None}
ALL, EXACT = {"pagination": {"maxTotalHits": 1 << 30}}, {"typoTolerance": {"enabled": False}, "prefixSearch": "disabled"}
COUNTS = {name: {**r, "name": name} for name, r in race.ROWS.items() if "top" not in r}
ROWS |= COUNTS
# These are asked as in race.py.
RACE = {**COUNTS, "ask": race.ROWS["any"], "ask, all counted": race.ROWS["any, total"], "ask, filter": race.ROWS["any, filter"],
        "ask, share": {**race.ROWS["any"], "share": 10}, "ask, share, all counted": {**race.ROWS["any, total"], "share": 10},
        "ask, all words": race.ROWS["all"], "ask, all words, all counted": race.ROWS["all, total"], "ask, all words, filter": race.ROWS["all, filter"]}
FACETS = {"faceting": {"maxValuesPerFacet": 100, "sortFacetValuesBy": {"*": "count"}}}
SIC = [("as in race.py", {"rankingRules": ["sort"], **ALL, **FACETS}, list(COUNTS)), ("defaults", {}, ["usual", "typos"]), ("all counted", ALL, ["typos, all counted"]),
       ("exact", EXACT, ["exact", "exact, filter"]), ("exact, all counted", {**EXACT, **ALL}, ["exact, all counted", "exact, filter, all counted"]),
       ("ask", {}, ["ask", "ask, share", "ask, filter", "ask, all words", "ask, all words, filter"]),
       ("ask, all counted", ALL, ["ask, all counted", "ask, share, all counted", "ask, all words, all counted"])]


def splits(ask, index, field):
    """Whether a field splits what's asked into words. That of `race.py load elastic` gets them split already, so it would take a
    whole question for one word and find nothing, very quickly."""
    return len(ask("POST", f"{index}/_analyze", json.dumps({"field": field, "text": "two words"}))["tokens"]) > 1


class Theirs(Plain):
    def start(self):
        super().start()
        if not splits(self.http.ask, "/docs", "text"):
            self.stop()
            raise SystemExit(f"{self.folder} isn't from `race.py load plain`: its text doesn't split a question into words")

    def request(self, row, q, limit=10):
        if row["name"] in RACE:
            return super().request(RACE[row["name"]], q)
        words, body = q["words"], {"size": limit, "_source": ["title"]}
        if row["typos"]:
            fuzzy = [{"match": {"text": {"query": w, "fuzziness": "AUTO:5,9", "prefix_length": 1, "max_expansions": 150}}} for w in words]
            last = {"bool": {"should": [fuzzy[-1], {"prefix": {"text": {"value": words[-1]}}}]}}
            body["query"] = {"bool": {"must": fuzzy[:-1] + [last]}}
        else:
            body["query"] = {"match": {"text": {"query": " ".join(words), "operator": "or" if row["any"] else "and"}}}
        if "filter" in row:
            body["query"] = {"bool": {"must": body["query"], "filter": json.loads(super().request(FILTER, q)[2])["query"]["bool"]["filter"]}}
        if row["total"] is not None:
            body["track_total_hits"] = row["total"]
        return "POST", "/docs/_search?request_cache=false", json.dumps(body)

    def found(self, row, q, limit):
        a = json.loads(self.http.raw(*self.request(row, q, limit))[1])["hits"]
        return a["total"]["value"], {h["_id"] for h in a["hits"]}


class Copy(Ours):
    def __init__(self, folder, *options):
        super(Ours, self).__init__("openalex", folder)
        self.command += options

    def prepare(self):
        pass

    def send(self, http, row, method, path, body):
        """Remembers which answers may have been cut short. Neither sic nor Meilisearch says that a search ran out of time, but then
        it took at least as long as the index allows. A whole answer that took as long counts too. /ask has no limit for words."""
        began = machine.now()
        status, data = http.raw(method, path, body)
        took = (machine.now() - began) * 1000
        if status == 200 and path.endswith("/search") and int(re.search(rb'"processingTimeMs":(\d+)', data)[1]) >= self.limit:
            with open(CUT, "a") as f:
                f.write(row["name"] + "\n")
        return status, data, took

    def asker(self):
        http = Http(self.port)

        def ask(row, q):
            status, data, took = self.send(http, row, *self.request(row, q))
            if status != 200:
                raise race.Refused(data[:500])
            return took
        return ask

    def request(self, row, q, limit=10):
        if row["name"] in COUNTS:
            return super().request(row, q)
        if row["name"] in RACE:
            body = {"q": " ".join(q["words"]), "wordForms": False, "limit": limit, **({"filter": self.filter(q)} if "filter" in row else {}),
                    **({"matchingShare": row["share"] / 100} if "share" in row else {})}
            if not RACE[row["name"]]["any"]:
                body["matchingStrategy"] = "all"
            return "POST", "/indexes/docs/ask", json.dumps(body)
        body = {"q": " ".join(q["words"]), "limit": limit, "attributesToRetrieve": ["title"]}
        if not row["any"]:
            body["matchingStrategy"] = "all"
        if "filter" in row:
            body["filter"] = self.filter(q)
        return "POST", "/indexes/docs/search", json.dumps(body)

    def found(self, row, q, limit):
        method, path, body = self.request(row, q, limit)
        a = json.loads(self.send(self.http, row, method, path, json.dumps({**json.loads(body), "attributesToRetrieve": ["id"]}))[1])
        return a["estimatedTotalHits"], {h["id"] for h in a["hits"]}

    def arrange(self, called, name, settings):
        self.start()
        began = machine.now()
        self.wait(self.http.ask("PATCH", "/indexes/docs/settings", {**USUAL, **settings}))
        self.quiet()
        out = {"seconds": machine.now() - began, "all": self.http.ask("GET", "/indexes/docs/settings")}
        self.limit = out["all"]["searchCutoffMs"] or 1500
        if name.startswith("ask"):
            # The first question makes the lengths and block maxima, if they aren't there.
            began = machine.now()
            self.http.ask("POST", "/indexes/docs/ask", {"q": "a", "wordForms": False})
            out["first question"] = machine.now() - began
            out["its files"] = sum(size for path, size in machine.sizes(self.files()).items() if path.endswith(".ask"))
        keep(called, "settings", marked(self, {name: out}))
        self.stop()


def cut():
    """How many answers of each row may have been cut short since the last time."""
    names = open(CUT).read().split("\n")[:-1] if os.path.exists(CUT) else []
    open(CUT, "w").close()
    return {name: names.count(name) for name in set(names)}


def keep(side, how, out):
    path = WORK + "/same.json"
    all = json.load(open(path)) if os.path.exists(path) else {}
    all.setdefault(side, {}).setdefault(how, {}).update(out)
    json.dump(all, open(path, "w"), indent=1)


def measured(side, called, rows, asked):
    race.ROWS = {name: ROWS[name] for name in rows}
    for how in ("warm", "cold", "many"):
        print("==", called, how, flush=True)
        cut()
        try:
            keep(called, how, marked(side, getattr(race, how)(side, asked)))
        finally:
            side.stop()
        if times := cut():
            print("may be cut short:", times)
            keep(called, how, {"may be cut short": times})


def totals(ours, theirs, called, name, asked):
    """How many records each question finds, and for some of those that differ the ones only one side has."""
    row, all, apart = ROWS[name], [], []
    [side.start() for side in (ours, theirs) if side]
    for q in asked:
        a, mine = ours.found(row, q, 1000)
        b, other = theirs.found(row, q, 1000) if theirs else (None, set())
        all.append((a, b))
        if theirs and a != b and max(a, b) <= 1000 and len(apart) < 40:
            apart.append({"words": q["words"], "sic": a, "elastic": b, "only sic": sorted(mine - other)[:3], "only elastic": sorted(other - mine)[:3]})
    [side.stop() for side in (ours, theirs) if side]
    out = {"asked": len(all), "sic": sum(a for a, _ in all), "may be cut short": cut().get(name, 0)}
    if theirs:
        off = sorted(abs(a - b) / max(a, b, 1) for a, b in all)
        out |= {"same": sum(a == b for a, b in all), "sic finds more": sum(a > b for a, b in all), "elastic finds more": sum(a < b for a, b in all),
                "apart_p50": statistics.median(off), "apart_p95": off[len(off) * 95 // 100], "elastic": sum(b for _, b in all)}
    print(name, out, flush=True)
    keep(called, "totals", {name: {**out, "apart": apart, "counts": all}})


class Times(list):
    """The time of each question, in their order. Printed as how many there are."""
    def __format__(self, how):
        return str(len(self))


def summary(times):
    return {**plain_summary(times), "worst": max(times), **({"times": Times(times)} if len(times) <= 200 else {})}


plain_summary, race.summary = race.summary, summary


def main(called, folder=None):
    asked = json.load(open(WORK + "/questions.json"))
    theirs = Theirs() if os.path.exists(f"{WORK}/plain/data") else None
    if called == "elasticsearch":
        return measured(theirs, called, ROWS, asked[:200])
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(f"{WORK}/sic", folder + "/sic", ignore=shutil.ignore_patterns("side"))
    for name, settings, rows in SIC:
        ours = Copy(folder + "/sic", *(["--experimental-ask"] if name.startswith("ask") else []))
        ours.arrange(called, name, settings)
        measured(ours, called, rows, asked[:200])
        for row in rows:
            if row not in RACE or row.startswith("ask") and ROWS[row]["total"]:
                totals(ours, theirs, called, row, asked)


if __name__ == "__main__":
    main(*sys.argv[1:]) if sys.argv[1:] == ["elasticsearch"] or len(sys.argv) == 3 else sys.exit(__doc__)
