#!/usr/bin/env python3
"""Asks two versions of sic the same random searches, on stores of the same real papers, and writes down every difference.

    searches.py OLD NEW WORK [--seeds 1-16] [--jobs N] [--searches N] [--records N] [--limit SECONDS] [--prepare | --fetch]

The papers are a sample of OpenAlex's free snapshot. Each version writes three stores of them: one like that of a library, one with
stop words, and one where every field is searched. Each ends with a small new segment and has deletions. Both versions then
get a copy and the same searches, which mix typos, unfinished and very common words, phrases, Boolean searches, filters,
sort, distinct, facets, thresholds and deep pages, under twelve sets of ranking rules. IDs, their order, scores with
their details, totals and facets have to be the same. WORK/searches-OLD-NEW.json has what wasn't, which searches were slow and
how long each kind took, and the .jsonl beside it how many milliseconds each search took with both.
"""

import collections
import gzip
import json
import random
import re
import shutil
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import SIC, Server, copy, options, program, run, short, small, work_through

DOCS = "/indexes/docs"
USUAL = ["words", "typo", "proximity", "attributeRank", "sort", "wordPosition", "exactness"]
RULES = [
    USUAL,
    ["sort"] + [r for r in USUAL if r != "sort"],
    ["words", "typo", "proximity", "attributeRank", "wordPosition", "exactness", "sort"],
    ["words", "sort", "typo", "proximity", "exactness"],
    ["exactness", "words", "typo", "sort", "proximity"],
    ["typo", "words", "cited_by_count:desc", "sort"],
    ["words", "typo", "publication_year:desc", "proximity", "attributeRank", "sort", "wordPosition", "exactness"],
    ["proximity", "words", "sort", "typo"],
    ["sort"],
    ["words", "attributeRank", "sort", "typo"],
    ["words", "typo", "proximity", "attribute", "sort", "exactness"],
    ["typo", "exactness", "sort", "cited_by_count:asc"],
]
# Where a paper has them.
FIELDS = {
    "publication_year": ["publication_year"],
    "type": ["type"],
    "language": ["language"],
    "cited_by_count": ["cited_by_count"],
    "primary_topic.field.display_name": ["primary_topic", "field", "display_name"],
    "primary_location.source.display_name": ["primary_location", "source", "display_name"],
    "authorships.author.display_name": ["authorships", "author", "display_name"],
    "doi": ["doi"],
    "open_access.is_oa": ["open_access", "is_oa"],
}
KEPT = "id title display_name abstract publication_year type language cited_by_count doi biblio".split()
STOP = "the of in and a an for on with to from by at de la et des les der die und von".split()
COMMON = """the of and in for de to a on with from by an at is la et der using data study analysis based effect model system new
science research health""".split()
# Parts of a search whose times are added up by themselves.
KINDS = ["q", "boolean", "distinct", "sort", "rankingScoreThreshold", "filter", "facets", "page", "offset", "attributesToSearchOn"]
STORES = {
    "library": {"searchableAttributes": ["title", "abstract", "authorships.author.display_name"]},
    "stop words": {"searchableAttributes": ["title", "abstract", "authorships.author.display_name"], "stopWords": STOP},
    "every field": {"searchableAttributes": ["*"], "stopWords": STOP},
}


def inside(value, path):
    """What a paper has at a path, through lists."""
    if not path or value is None:
        return value
    if isinstance(value, list):
        return [inside(v, path) for v in value]
    return inside(value.get(path[0]), path[1:]) if isinstance(value, dict) else None


def slim(line):
    paper = json.loads(line)
    kept = {k: paper.get(k) for k in KEPT}
    for path in FIELDS.values():
        if len(path) > 1 and path[0] != "authorships":
            value = inside(paper, path)
            for name in reversed(path):
                value = {name: value}
            kept.update(value)
    kept["authorships"] = [{"author": {"display_name": inside(a, ["author", "display_name"])}} for a in (paper.get("authorships") or [])[:20]]
    return kept


def papers(work):
    for file in sorted((work / "papers").glob("*.ndjson.gz")):
        with gzip.open(file, "rt", encoding="utf-8", errors="replace") as lines:
            yield from map(slim, lines)


def make(papers_of, work, name, sic, records):
    """One store that this version writes, and a sample of its papers to make searches from."""
    store = work / name.replace(" ", "-")
    if (store / "sample.json").exists():
        return
    shutil.rmtree(store, ignore_errors=True)
    chance, sample, last, count = random.Random(name), [], [], 0
    server = Server(sic, store, patience=600)
    try:
        server.do("POST", "/indexes", {"uid": "docs", "primaryKey": "id"})
        server.do("PATCH", DOCS + "/settings", {**STORES[name], "filterableAttributes": list(FIELDS), "sortableAttributes": ["cited_by_count", "publication_year"]})
        # Every field of a paper is five times the words, so it's a fifth of the papers.
        most, part = records // (5 if name == "every field" else 1), []
        for paper in papers(papers_of):
            if count == most:
                last.append(paper)
                if len(last) == 500:
                    break
                continue
            count += 1
            part.append(paper)
            if chance.random() * most < 6000:
                sample.append(paper)
            if len(part) == 25_000:
                assert server.do("POST", DOCS + "/documents", part)["status"] == "succeeded"
                part = []
        assert not part or server.do("POST", DOCS + "/documents", part)["status"] == "succeeded"
        assert server.do("POST", DOCS + "/documents/delete-batch", [p["id"] for p in chance.sample(sample, len(sample) // 10)])["status"] == "succeeded"
        # The new segment comes when the others have been joined: with new papers and some written again.
        still, was = time.monotonic(), None
        while time.monotonic() - still < 10:
            now = sorted((f.name, f.stat().st_size) for f in store.rglob("*.seg"))
            if now != was:
                still, was = time.monotonic(), now
            time.sleep(0.5)
        again = [{**p, "title": f"{p['title'] or ''} the of data"} for p in chance.sample(sample, min(200, len(sample)))]
        assert server.do("POST", DOCS + "/documents", last + again)["status"] == "succeeded"
    finally:
        server.stop()
    print(f"{name}: {count:,} papers, segments of", sorted(f.stat().st_size for f in store.rglob("*.seg")), "bytes", flush=True)
    (store / "sample.json").write_text(json.dumps(sample, ensure_ascii=False))


class Asker:
    """Random searches. The same seed gives the same ones."""

    def __init__(self, seed, sample):
        self.r, self.sample = random.Random(seed), sample

    def chance(self, p):
        return self.r.random() < p

    def words(self, paper=None):
        return re.findall(r"\w+", (paper or self.r.choice(self.sample))["title"] or "") or ["science"]

    def typo(self, word):
        if len(word) < 2:
            return word
        i, letter = 0 if self.chance(0.15) else self.r.randrange(len(word)), self.r.choice("abcdefghijklmnopqrstuvwxyz")
        return self.r.choice([word[:i] + word[i + 1:], word[:i] + letter + word[i:], word[:i] + letter + word[i + 1:],
                              word[:i] + word[i:i + 2][::-1] + word[i + 2:]])

    def text(self):
        r = self.r
        if self.chance(0.12):
            return r.choice(["", r.choice("abcdefghijklmnopqrstuvwxyz0123456789"), f"{r.choice(COMMON)} {r.choice('abcdefghijklmnopqrstuvwxyz')}"])
        paper = r.choice(self.sample)
        words = self.words(paper)
        if self.chance(0.1) and paper["authorships"]:
            words = re.findall(r"\w+", paper["authorships"][0]["author"]["display_name"] or "") or words
        n = min(len(words), r.choice([1, 1, 2, 2, 3, 3, 4, 5, 8]))
        at = r.randrange(len(words) - n + 1)
        words = words[at:at + n]
        if self.chance(0.25):
            r.shuffle(words)
        if self.chance(0.25):
            words.insert(r.randrange(len(words) + 1), r.choice(COMMON))
        if self.chance(0.45):
            for _ in range(r.choice([1, 1, 1, 2, 3])):
                i = r.randrange(len(words))
                words[i] = self.typo(words[i])
        if self.chance(0.2) and len(words) > 1:
            a = r.randrange(len(words) - 1)
            b = r.randrange(a + 1, len(words))
            words[a], words[b] = '"' + words[a], words[b] + '"'
        if self.chance(0.08):
            words.append("-" + r.choice(self.words()))
        text = " ".join(w for w in words if w)
        if self.chance(0.45):
            text = text[:max(1, len(text) - r.randrange(1, 6))]
        elif self.chance(0.3):
            text += " "
        return text.lower() if self.chance(0.5) else text

    def common(self):
        """Pairs of very common words, whose lists are the longest."""
        r = self.r
        words, kind = r.sample(COMMON, r.choice([2, 2, 2, 2, 3])), r.random()
        if kind < 0.4:
            words[-1] = words[-1][:r.randrange(1, len(words[-1]) + 1)]
        elif kind < 0.5:
            words.append(r.choice("abcdefghijklmnopqrstuvwxyz"))
        elif kind < 0.6:
            words.append(r.choice(COMMON) + " ")
        return f'"{" ".join(words)}"' if 0.6 <= kind < 0.65 else " ".join(words)

    def boolean(self):
        r, paper = self.r, self.r.choice(self.sample)

        def some():
            return [w for w in self.words(paper if self.chance(0.8) else None) if w not in ("AND", "OR", "NOT", "NEAR")] or ["science"]

        def word():
            w, kind = r.choice(COMMON) if self.chance(0.4) else r.choice(some()), r.random()
            if len(w) > 4 and kind < 0.12:
                return w[:r.randrange(3, len(w))] + "*"
            return f"{w[:3]}?{w[4:]}" if len(w) > 4 and kind < 0.16 else w

        def part(depth):
            kind = r.random()
            if depth and kind < 0.35:
                return "(" + r.choice([" OR ", " AND ", " "]).join(part(depth - 1) for _ in range(r.choice([2, 2, 3, 5]))) + ")"
            if kind < 0.5:
                words = some()
                at = r.randrange(len(words))
                return '"' + " ".join(words[at:at + r.choice([2, 2, 3])]) + '"'
            if kind < 0.62:
                return f"{word()} NEAR/{r.choice([1, 3, 5, 15])} {word()}"
            return r.choice(["title:", "abstract:"]) + word() if kind < 0.7 else word()

        text = r.choice([" AND ", " OR ", " "]).join(part(2) for _ in range(r.choice([1, 2, 2, 3])))
        return text + (" NOT " + part(1) if self.chance(0.2) else "")

    def value(self, field):
        for _ in range(50):
            value = inside(self.r.choice(self.sample), FIELDS[field])
            if isinstance(value, list):
                value = self.r.choice(value) if value else None
            if value is not None:
                return value
        return 1

    def condition(self):
        r, field = self.r, self.r.choice(list(FIELDS))
        a, b = self.value(field), self.value(field)
        if field in ("publication_year", "cited_by_count") and self.chance(0.6):
            a, b = sorted((a, b))
            return r.choice([f"{field} >= {a}", f"{field} < {b}", f"{field} {a} TO {b}", f"{field} != {a}"])
        a, b = json.dumps(a, ensure_ascii=False), json.dumps(b, ensure_ascii=False)
        return r.choice([f"{field} = {a}"] * 4 + [f"{field} != {a}", f"{field} EXISTS", f"{field} IS NULL", f"{field} IN [{a}, {b}]"])

    def search(self):
        r, kind = self.r, self.r.random()
        q = {"attributesToRetrieve": ["id"], "showRankingScore": True}
        boolean = kind < 0.25
        if boolean:
            q["boolean"] = self.boolean()
            if self.chance(0.3):
                q["wordForms"] = True
        else:
            q["q"] = self.common() if kind < 0.5 else self.text()
            if self.chance(0.4):
                q["matchingStrategy"] = r.choice(["all", "frequency", "last"])
            if self.chance(0.2):
                q["rankingScoreThreshold"] = r.choice([round(r.random(), 3), 0.5, 0.9, 0.99, 1.0])
        if self.chance(0.5):
            q["showRankingScoreDetails"] = True
        if self.chance(0.3):
            q["filter"] = r.choice([" AND ", " OR ", " AND NOT "]).join(self.condition() for _ in range(r.choice([1, 1, 2, 3])))
        if self.chance(0.3):
            q["sort"] = r.sample([f"{field}:{r.choice(['asc', 'desc'])}" for field in ("cited_by_count", "publication_year")], r.choice([1, 1, 2]))
        if self.chance(0.3):
            q["distinct"] = r.choice(list(FIELDS))
        if self.chance(0.1):
            q["attributesToSearchOn"] = r.choice([["title"], ["abstract"], ["title", "abstract"], ["authorships.author.display_name"]])
        if self.chance(0.2):
            q["facets"] = r.sample(["publication_year", "type", "language", "open_access.is_oa", "cited_by_count"], r.choice([1, 2]))
        if self.chance(0.25):
            q["hitsPerPage"], q["page"] = r.choice([1, 5, 20, 50]), r.choice([1, 1, 2, 3, 8, 15, 40])
        else:
            if self.chance(0.6):
                q["limit"] = r.choice([0, 1, 3, 10, 40, 100])
            if self.chance(0.4):
                q["offset"] = r.choice([1, 5, 20, 37, 200, 900, 980, 2000])
        return q


def differences(old, new):
    """What isn't the same in two answers, and the first place where the hits aren't."""
    (status, a), (other, b) = old, new
    if status != other or status != 200:
        return ["status" if status != other else "message"] if (status, a) != (other, b) else []
    what, before, after = [], [h["id"] for h in a["hits"]], [h["id"] for h in b["hits"]]
    if sorted(before) != sorted(after):
        what.append("ids")
    elif before != after:
        what.append("order")
    hits = {h["id"]: h for h in b["hits"]}
    if any(h["id"] in hits and h != hits[h["id"]] for h in a["hits"]):
        what.append("scores")
    return what + sorted(k for k in {*a, *b} - {"hits"} if a.get(k) != b.get(k))


NUMBERS = {"totalHits", "totalPages", "estimatedTotalHits", "facetDistribution", "facetStats"}


def values(paper, field):
    """All values of a paper in a field."""
    found = inside(paper, field.split("."))
    return [v for v in (found if isinstance(found, list) else [found]) if v is not None]


def same_as(value):
    """What values are compared by for distinct, as in Meilisearch: texts decomposed, in lower case and without space around them."""
    return unicodedata.normalize("NFKD", value).lower().strip() if isinstance(value, str) else value


def misfits(server, settings, q, answer):
    """Which numbers of a Boolean search with distinct aren't those of its records. We ask for all matches without distinct, best first,
    leave out those with a value of one before them, and count the rest ourselves."""
    facets, most, patience = q.get("facets", []), settings["pagination"]["maxTotalHits"], server.patience

    def limits(hits, ms):
        assert server.do("PATCH", DOCS + "/settings", {"pagination": {"maxTotalHits": hits}, "searchCutoffMs": ms})["status"] == "succeeded"

    limits(10_000_000, 600_000)
    server.wait_for(600)
    left_out = ("distinct", "facets", "page", "hitsPerPage", "offset", "showRankingScore", "showRankingScoreDetails")
    status, all_of = server.ask("POST", DOCS + "/search", {**{k: v for k, v in q.items() if k not in left_out}, "limit": 10_000_000,
                                                           "attributesToRetrieve": ["id", q["distinct"], *facets]})
    limits(most, settings["searchCutoffMs"])
    server.wait_for(patience)
    if status != 200:
        return ["no answer to compare with"]
    seen, kept = set(), []
    for paper in all_of["hits"]:
        own = {same_as(v) for v in values(paper, q["distinct"])}
        if not own & seen:
            seen |= own
            kept.append(paper)
    wrong = []
    if "totalHits" in answer:
        # A Boolean search says how many there are in all, but has pages only up to the most.
        if (answer["totalHits"], answer["totalPages"]) != (len(kept), -(-min(len(kept), most) // q["hitsPerPage"])):
            wrong.append(f"{len(kept)} records")
    elif answer["estimatedTotalHits"] != len(kept):
        wrong.append(f"{len(kept)} records")
    for field in facets:
        # Facets put values together that compare the same, and tell the count under one of them. A record counts once.
        counted = collections.Counter(v for paper in kept for v in {same_as(v if isinstance(v, str) else json.dumps(v)) for v in values(paper, field)})
        told = answer["facetDistribution"].get(field, {})
        if any(counted[same_as(v)] != n for v, n in told.items()) or len(told) != min(len(counted), 100):
            wrong.append(f"{field}: {small(dict(counted.most_common(5)), 200)}")
        numbers = [v for paper in kept for v in values(paper, field) if type(v) in (int, float)]
        if numbers and answer["facetStats"].get(field) != {"min": min(numbers), "max": max(numbers)}:
            wrong.append(f"{field}: from {min(numbers)} to {max(numbers)}")
    return wrong


def shown(answer, other):
    """The part of an answer that tells it from the other one."""
    status, body = answer
    if status != 200:
        return small(body)
    hits, others = body["hits"], other[1]["hits"] if other[0] == 200 else []
    at = next((i for i, (x, y) in enumerate(zip(hits, others)) if x != y), min(len(hits), len(others)))
    rest = {k: v for k, v in body.items() if k != "hits" and (other[0] != 200 or v != other[1].get(k))}
    return {**{k: small(v) for k, v in rest.items()}, "hits": len(hits), f"hits from {at}": hits[at:at + 3]}


def one(seed, name, work, stores, programs, count, limit):
    """All searches of one seed on one store."""
    counts, faults, notes, lines = collections.Counter(), [], [], []
    sources = [Path(s) / name.replace(" ", "-") for s in stores]
    folders = [Path(work) / "run" / f"{Path(s).name}-{name.replace(' ', '-')}-{seed}-{side}" for s, side in zip(stores, ("old", "new"))]
    asker, servers = Asker(f"{seed} {name}", json.loads((sources[0] / "sample.json").read_text())), []
    try:
        for binary, source, folder in zip(programs, sources, folders):
            copy(source / "data", folder / "data")
            servers.append(Server(binary, folder, patience=limit * 4))
        with ThreadPoolExecutor(2) as both:
            for number, rules in enumerate(RULES):
                # Totals are only compared in full where they aren't cut.
                settings = {"rankingRules": rules, "searchCutoffMs": limit * 1000, "pagination": {"maxTotalHits": 10_000_000 if number in (1, 4, 11) else 1000}}

                def prepare(side):
                    assert servers[side].do("PATCH", DOCS + "/settings", settings)["status"] == "succeeded"

                def allow(side, times):
                    servers[side].wait_for(limit * times * 4)
                    assert servers[side].do("PATCH", DOCS + "/settings", {"searchCutoffMs": limit * 1000 * times})["status"] == "succeeded"

                def ask(side, q):
                    began = time.monotonic()
                    try:
                        status, body = servers[side].ask("POST", DOCS + "/search", q)
                    except Exception as error:
                        ended = servers[side].process.poll() is not None
                        servers[side].kill()
                        servers[side] = Server(programs[side], folders[side], patience=limit * 4)
                        prepare(side)
                        return time.monotonic() - began, 0, "the server ended" if ended else f"no answer ({type(error).__name__})"
                    if isinstance(body, dict):
                        body.pop("processingTimeMs", None), body.pop("requestUid", None)
                    return time.monotonic() - began, status, body

                list(both.map(prepare, (0, 1)))
                for _ in range(max(1, count // len(RULES))):
                    q = asker.search()
                    old, new = both.map(ask, (0, 1), (q, q))
                    counts["searches"] += 1
                    took = {"old": round(old[0], 1), "new": round(new[0], 1)}
                    about = {"store": name, "seed": seed, "settings": settings, "search": q, "seconds": took}
                    if max(old[0], new[0]) > limit / 2 or 0 in (old[1], new[1]):
                        counts["slow searches"] += 1
                        notes.append({**about, "what": "slow", **({"old": old[2], "new": new[2]} if 0 in (old[1], new[1]) else {})})
                    if 0 in (old[1], new[1]):
                        counts["searches without an answer"] += 1
                        if old[1] != 0:
                            faults.append({**about, "what": ["only the new version gives no answer"], "new": new[2]})
                        continue
                    # What was stopped by the time limit depends on the time, so both get ten times as much.
                    if max(old[0], new[0]) >= limit:
                        counts["asked again with more time"] += 1
                        list(both.map(allow, (0, 1), (10, 10)))
                        old, new = both.map(ask, (0, 1), (q, q))
                        list(both.map(allow, (0, 1), (1, 1)))
                        about["seconds"] = {"old": round(old[0], 1), "new": round(new[0], 1)}
                        if 0 in (old[1], new[1]) or max(old[0], new[0]) >= limit * 10:
                            counts["left out at the time limit"] += 1
                            continue
                    counts["compared"] += 1
                    # Both were asked at the same moment, so whatever else the machine did slowed both down.
                    before, after = (round(x[0] * 1000, 1) for x in (old, new))
                    lines.append({"store": name, "seed": seed, "rules": number, "old": before, "new": after, "search": q})
                    for kind in ("all", *(k for k in KINDS if k in q)):
                        counts[f"ms of the old version, {kind}"] += round(before)
                        counts[f"ms of the new version, {kind}"] += round(after)
                    counts["with hits"] += old[1] == 200 and bool(old[2]["hits"])
                    what = differences(old[1:], new[1:])
                    if what and "boolean" in q and "distinct" in q and set(what) <= NUMBERS:
                        # Older versions counted other records than they showed. The new numbers have to be right, not only others.
                        wrong = misfits(servers[1], settings, q, new[2])
                        if not wrong:
                            counts["Boolean with distinct, counted otherwise and right by the new version"] += 1
                            continue
                        about["counted by ourselves"] = wrong
                    if what:
                        counts["differences"] += 1
                        faults.append({**about, "what": what, "old": shown(old[1:], new[1:]), "new": shown(new[1:], old[1:])})
        for side, server in zip(("old", "new"), servers):
            counts[f"most megabytes of the {side} version"] = server.memory()
            if server.traps():
                faults.append({"store": name, "seed": seed, "what": [f"the {side} version stopped a thread"], "log": server.traps()[:5]})
    finally:
        for server in servers:
            server.stop()
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
    return {"counts": counts, "faults": faults, "notes": notes, "lines": lines}


def main():
    p = options(__doc__, "old", "new")
    p.add_argument("--searches", type=int, default=1200, help="how many for each seed on each store, 1200 if left out")
    p.add_argument("--records", type=int, default=1_000_000, help="how many papers, a million if left out. The store with every field gets a fifth")
    p.add_argument("--limit", type=int, default=20, help="seconds after which a search is stopped, 20 if left out")
    args = p.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    if args.fetch:
        for name in (args.old, args.new):
            program(name, args.work, only_fetch=True)
    else:
        (old, about_old), (new, about_new) = (program(name, args.work) for name in (args.old, args.new))
    if not (args.work / "papers").exists():
        # Some files of the snapshot are mostly empty records, so more than are used.
        part = args.work / "papers.part"
        shutil.rmtree(part, ignore_errors=True)
        run(sys.executable, SIC / "bench/openalex.py", "--sample", args.records + 1000, part)
        part.rename(args.work / "papers")
    if args.prepare or args.fetch:
        return
    stores = []
    for sic, about in (old, about_old), (new, about_new):
        folder = args.work.resolve() / "stores" / f"{short(about)}-{args.records}"
        folder.mkdir(parents=True, exist_ok=True)
        for name in STORES:
            make(args.work, folder, name, sic, args.records)
        stores.append(str(folder))
    tasks = [(seed, name, str(args.work.resolve()), stores, (old, new), args.searches, args.limit) for seed in args.seeds for name in STORES]
    work_through(args, "searches", {"old": about_old, "new": about_new, "records": args.records, "searches a round": args.searches, "limit": args.limit}, tasks, one)


if __name__ == "__main__":
    main()
