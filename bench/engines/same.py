#!/usr/bin/env python3
"""Elasticsearch and sic on the records that race.py loaded: each as it's usually asked, and each doing the other's work.

    same.py FOLDER [NEWER]   after `race.py load plain` and `race.py load sic`. FOLDER is for a copy of what sic stored, since
                             its settings are changed. NEWER is another sic to ask the same. Results go to WORK/same.json, see race.py

usual     what people get who change nothing. sic wants all words and drops some from the end until it has enough records, which
          its total counts. Elasticsearch takes records with any of the words
typos     sic's work: all words, with typos from 5 and 9 letters on, and the last one unfinished
exact     Elasticsearch's work: all words as they are, also with a filter
quoted    `words: total` of race.py, with the same requests: sic gets each word in quotes, and only the count is wanted

sic counts what it found up to 1,000 by itself, so Elasticsearch does the same in the rows without another word on it. It counts
up to 10,000 when nobody says otherwise, which is its `usual`. sic can't leave the count out.
"""
import json, os, statistics, shutil, sys
import machine, race
from engines import Http
from race import Ours, Plain, WORK


def row(name, total=1000, **what):
    return {"name": name, "any": name.startswith("usual"), "typos": name.startswith("typos"), "total": total, **what}


FILTER = {"filter": True}
ROWS = {r["name"]: r for r in (
    row("usual", None), row("usual, all counted", True), row("typos"), row("typos, all counted", True), row("exact"), row("exact, all counted", True),
    row("exact, not counted", False), row("quoted", True), row("exact, filter", **FILTER), row("exact, filter, all counted", True, **FILTER))}
CUT = WORK + "/cut"  # the name of a row for each answer sic gave before it was done, because its time was up
# Everything goes back to what sic has by itself, but for the fields that can be searched, filtered and sorted by.
USUAL = {"rankingRules": None, "pagination": None, "faceting": None, "typoTolerance": None, "prefixSearch": None}
ALL, EXACT = {"pagination": {"maxTotalHits": 1 << 30}}, {"typoTolerance": {"enabled": False}, "prefixSearch": "disabled"}
COUNT = race.ROWS["words: total"]
SIC = [("as in race.py", {"rankingRules": ["sort"], **ALL}, ["quoted"]), ("defaults", {}, ["usual", "typos"]), ("all counted", ALL, ["typos, all counted"]),
       ("exact", EXACT, ["exact", "exact, filter"]), ("exact, all counted", {**EXACT, **ALL}, ["exact, all counted", "exact, filter, all counted"])]


class Theirs(Plain):
    def request(self, row, q, limit=10):
        if row["name"] == "quoted":
            return super().request(COUNT, q)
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
    def __init__(self, folder, program):
        self.program = program
        super(Ours, self).__init__("openalex", folder)

    def prepare(self):
        pass

    def asker(self):
        http = Http(self.port)

        def ask(row, q):
            request = self.request(row, q)
            began = machine.now()
            status, data = http.raw(*request)
            took = (machine.now() - began) * 1000
            if status != 200:
                raise race.Refused(data[:500])
            if b'"degraded":true' in data:
                with open(CUT, "a") as f:
                    f.write(row["name"] + "\n")
            return took
        return ask

    def request(self, row, q, limit=10):
        if row["name"] == "quoted":
            return super().request(COUNT, q)
        body = {"q": " ".join(q["words"]), "limit": limit, "attributesToRetrieve": ["title"]}
        if not row["any"]:
            body["matchingStrategy"] = "all"
        if "filter" in row:
            body["filter"] = self.filter(q)
        return "POST", "/indexes/docs/search", json.dumps(body)

    def found(self, row, q, limit):
        method, path, body = self.request(row, q, limit)
        a = json.loads(self.http.raw(method, path, json.dumps({**json.loads(body), "attributesToRetrieve": ["id"]}))[1])
        if a.get("degraded"):
            with open(CUT, "a") as f:
                f.write(row["name"] + "\n")
        return a["estimatedTotalHits"], {h["id"] for h in a["hits"]}

    def arrange(self, name, settings):
        self.start()
        began = machine.now()
        self.wait(self.http.ask("PATCH", "/indexes/docs/settings", {**USUAL, **settings}))
        self.quiet()
        keep("settings", name, {"seconds": machine.now() - began, "all": self.http.ask("GET", "/indexes/docs/settings")})
        self.stop()


def cut():
    """How many answers of each row were cut off since the last time."""
    names = open(CUT).read().split("\n")[:-1] if os.path.exists(CUT) else []
    open(CUT, "w").close()
    return {name: names.count(name) for name in set(names)}


def keep(side, how, out):
    path = WORK + "/same.json"
    all = json.load(open(path)) if os.path.exists(path) else {}
    all.setdefault(side, {}).setdefault(how, {}).update(out)
    json.dump(all, open(path, "w"), indent=1)


def measured(side, called, rows, asked, hows=("warm", "cold", "many")):
    race.ROWS = {name: ROWS[name] for name in rows}
    for how in hows:
        print("==", called, how, flush=True)
        cut()
        try:
            keep(called, how, getattr(race, how)(side, asked[:200]))
        finally:
            side.stop()
        if times := cut():
            print("cut off:", times)
            keep(called, how, {"cut off": times})


def totals(ours, theirs, name, asked):
    """How many questions find the same number of records, and for some that don't, the records only one side finds."""
    row, all, apart = ROWS[name], [], []
    ours.start(), theirs.start()
    for q in asked:
        (a, mine), (b, other) = ours.found(row, q, 1000), theirs.found(row, q, 1000)
        all.append((a, b))
        if a != b and max(a, b) <= 1000 and len(apart) < 40:
            apart.append({"words": q["words"], "sic": a, "elastic": b, "only sic": sorted(mine - other)[:3], "only elastic": sorted(other - mine)[:3]})
    ours.stop(), theirs.stop()
    times = cut()
    off = sorted(abs(a - b) / max(a, b, 1) for a, b in all)
    out = {"asked": len(all), "same": sum(a == b for a, b in all), "sic finds more": sum(a > b for a, b in all), "elastic finds more": sum(a < b for a, b in all),
           "apart_p50": statistics.median(off), "apart_p95": off[len(off) * 95 // 100], "sic": sum(a for a, _ in all), "elastic": sum(b for _, b in all)}
    out["cut off"] = times.get(name, 0)
    print(name, out, flush=True)
    keep("totals", name, {**out, "apart": apart})


class Times(list):
    """The time of each question, in their order. Printed as how many there are."""
    def __format__(self, how):
        return str(len(self))


def summary(times):
    return {**plain_summary(times), "worst": max(times), **({"times": Times(times)} if len(times) <= 200 else {})}


plain_summary, race.summary = race.summary, summary


def main(folder, newer=None):
    asked = json.load(open(WORK + "/questions.json"))
    theirs = Theirs()
    measured(theirs, "elasticsearch", ROWS, asked)
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(f"{WORK}/sic", folder + "/sic", ignore=shutil.ignore_patterns("side"))
    for program, called, hows in ((Ours.program, "sic", ("warm", "cold", "many")), (newer, "newer sic", ("warm",))):
        for name, settings, rows in SIC if program else ():
            ours = Copy(folder + "/sic", program)
            ours.arrange(called + ", " + name, settings)
            measured(ours, called, rows, asked, hows)
            for row in rows if called == "sic" and name != "as in race.py" else ():
                totals(ours, theirs, row, asked)


if __name__ == "__main__":
    main(*sys.argv[1:]) if len(sys.argv) in (2, 3) else sys.exit(__doc__)
