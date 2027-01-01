"""Checks Boolean searches over HTTP: together with everything else a search can have, on a store of their own."""
import argparse
import random
import tempfile
from pathlib import Path
from urllib.parse import quote

from ask import Client, check_boost
from engine import Engine

WORDS = "heart hearts lung cancer risk risks trial trials care caring health".split()
# Each with whether words find their other forms.
SEARCHES = [
    ("heart AND lung", False, lambda w: {"heart", "lung"} <= w),
    ("heart lung", False, lambda w: {"heart", "lung"} <= w),
    ("(heart OR lung) NOT cancer", False, lambda w: bool({"heart", "lung"} & w) and "cancer" not in w),
    ("hea* care", False, lambda w: bool({"heart", "hearts", "health"} & w) and "care" in w),
    ("NOT heart", False, lambda w: "heart" not in w),
    ("zebra", False, lambda w: False),
    ("", False, lambda w: True),
    ("notes:heart", False, lambda w: False),
    ("lung NOT notes:lung", False, lambda w: "lung" in w),
    ("hearts AND trial", True, lambda w: bool({"heart", "hearts"} & w) and bool({"trial", "trials"} & w)),
    ("(caring OR lung) NOT risks", True, lambda w: bool({"care", "caring", "lung"} & w) and not {"risk", "risks"} & w),
    ("\"trial\" care", True, lambda w: "trial" in w and bool({"care", "caring"} & w)),
]


def make(count):
    r = random.Random(5)
    return [{"id": i, "title": " ".join(r.choices(WORDS, k=r.randint(1, 4))), "text": " ".join(r.choices(WORDS, k=r.randint(0, 9))),
             "year": r.randint(2000, 2009), "group": r.randint(0, 40), **({"cited": r.choice([0, r.randint(1, 5000)])} if r.random() < .8 else {})} for i in range(count)]


def combinations(c, path, records, route="/search"):
    for text, forms, fits in SEARCHES:
        truth = [d for d in records if fits(set((d["title"] + " " + d["text"]).split()))]
        ids = {d["id"] for d in truth}

        def ask(**more):
            return c.call("POST", path + route, {"boolean": text, "wordForms": forms, "attributesToRetrieve": ["id"], **more})

        # The number is exact, whatever part of it can be had.
        assert ask(limit=0)["estimatedTotalHits"] == len(truth), text
        page = ask(limit=30, showRankingScore=True)
        assert page["estimatedTotalHits"] == len(truth) and len(page["hits"]) == min(30, len(truth)), text
        assert {h["id"] for h in page["hits"]} <= ids
        order = [(-h["_rankingScore"], h["id"]) for h in page["hits"]]
        assert order == sorted(order), text
        parts = [h["id"] for start in range(0, 30, 7) for h in ask(limit=min(7, 30 - start), offset=start)["hits"]]
        assert parts == [h["id"] for h in page["hits"]], text
        assert ask(offset=5000, limit=5)["estimatedTotalHits"] == len(truth)
        pages = ask(page=2, hitsPerPage=9)
        assert pages["totalHits"] == len(truth) and pages["totalPages"] == -(-min(100, len(truth)) // 9), (text, pages)
        assert [h["id"] for h in pages["hits"]] == [h["id"] for h in page["hits"]][9:18]

        some = [d for d in truth if d["year"] >= 2005]
        few = ask(filter="year >= 2005", facets=["year"], limit=1000)
        assert few["estimatedTotalHits"] == len(some)
        assert few["facetDistribution"]["year"] == {str(y): n for y in range(2000, 2010) if (n := sum(d["year"] == y for d in some))}, text
        assert len(few["hits"]) == min(100, len(some))

        by_year = ask(sort=["year:desc"], limit=100, attributesToRetrieve=["id", "year"])
        assert by_year["estimatedTotalHits"] == len(truth)
        assert [h["year"] for h in by_year["hits"]] == sorted((d["year"] for d in truth), reverse=True)[:100], text

        groups = {d["group"] for d in truth}
        for more in {}, {"sort": ["year:asc"]}:
            one = ask(distinct="group", limit=100, attributesToRetrieve=["id", "group"], showRankingScore=True, **more)
            assert one["estimatedTotalHits"] == len(groups), (text, more, one["estimatedTotalHits"], len(groups))
            assert sorted(h["group"] for h in one["hits"]) == sorted(groups), (text, more)
            if not more:
                best = ask(limit=100, attributesToRetrieve=["id", "group"])["hits"]
                first = list({h["group"]: h["id"] for h in reversed(best)}.items())
                assert {h["group"]: h["id"] for h in one["hits"]}.items() >= set(first) or len(truth) > 100, text

        titles = [d for d in records if fits(set(d["title"].split()))]
        assert ask(attributesToSearchOn=["title"], limit=0)["estimatedTotalHits"] == len(titles), text
        got = c.call("GET", f"{path}/search?boolean={quote(text)}&limit=30&wordForms={str(forms).lower()}")
        assert got["estimatedTotalHits"] == len(truth) and [h["id"] for h in got["hits"]] == [h["id"] for h in page["hits"]]

    alike = [{"boolean": t, "wordForms": forms, "limit": 0} for t, forms, _ in SEARCHES]
    many = c.call("POST", "/multi-search", {"queries": [{"indexUid": "books", **q} for q in alike]})["results"]
    assert [m["estimatedTotalHits"] for m in many] == [c.call("POST", path + "/search", q)["estimatedTotalHits"] for q in alike]
    union = [d for d in records if {"heart"} & set((d["title"] + " " + d["text"]).split()) or "lung" in d["title"].split()]
    both = c.call("POST", "/multi-search", {"federation": {"limit": 100}, "queries": [{"indexUid": "books", "boolean": "heart"}, {"indexUid": "books", "boolean": "title:lung"}]})
    assert both["estimatedTotalHits"] == len(union) and {h["id"] for h in both["hits"]} <= {d["id"] for d in union}, both["estimatedTotalHits"]


def apart(ranked, field):
    """Those of the ranked records that have no value of one before them. One without any always counts."""
    seen, kept = set(), []
    for d in ranked:
        own = d.get(field)
        own = set(own if isinstance(own, list) else [] if own is None else [own])
        if own & seen: continue
        seen |= own
        kept.append(d)
    return kept


def facets_of(records, field):
    values = [v for d in records for v in (d[field] if isinstance(d.get(field), list) else [d[field]] if d.get(field) is not None else [])]
    return {str(v): values.count(v) for v in set(values)}


def distinct(c, seed=11):
    """Hits, their number and the facets are about the same records, however many are shown and whatever the values have in common."""
    r, path = random.Random(seed), "/indexes/shared"
    people = [f"p{i}" for i in range(60)]
    records = [{"id": i, "title": " ".join(r.choices(WORDS, k=r.randint(1, 6))), "year": r.randint(2000, 2009), "group": r.choice([1, 1, 1, 1, r.randint(2, 30), None]),
                "people": r.sample(people[:r.choice([5, 60])], r.randint(0, 4)), "_geo": {"lat": r.randint(0, 9), "lng": 0}} for i in range(700)]
    c.write("POST", "/indexes", {"uid": "shared", "primaryKey": "id"})
    # No record has notes.
    c.write("PATCH", path + "/settings", {"searchableAttributes": ["title", "notes"], "filterableAttributes": ["year", "group", "people"], "sortableAttributes": ["year", "_geo"]})
    for part in records[:400], records[400:650], records[650:]: c.write("POST", path + "/documents", part)
    c.write("DELETE", path + "/documents/3", None)
    # The best record shares a value with each of the others, or the two others are shown and it isn't.
    c.write("POST", "/indexes", {"uid": "three", "primaryKey": "id"})
    c.write("PATCH", "/indexes/three/settings", {"filterableAttributes": ["group"]})
    three = [{"id": 1, "title": "heart lung", "group": ["a", "b"]}, {"id": 2, "title": "heart", "group": ["a"]}, {"id": 3, "title": "heart", "group": ["b"]}]
    c.write("POST", "/indexes/three/documents", three)
    for text, first in ("heart", [2, 3]), ("heart OR lung", [1]):
        for page, number in ({"limit": 0}, "estimatedTotalHits"), ({}, "estimatedTotalHits"), ({"page": 1, "hitsPerPage": 1}, "totalHits"), ({"page": 1}, "totalHits"):
            a = c.call("POST", "/indexes/three/search", {"boolean": text, "distinct": "group", "facets": ["group"], **page})
            assert a[number] == len(first) and a["facetDistribution"]["group"] == {"a": 1, "b": 1}, (text, page, a)
            assert [h["id"] for h in a["hits"]] == first[:page.get("limit", page.get("hitsPerPage", 20))], (text, page, a)
    by_id = {d["id"]: d for d in records}
    for text, forms, _ in SEARCHES:
        for more in {}, {"filter": "year >= 2003"}, {"sort": ["year:desc"]}, {"sort": ["_geoPoint(4, 0):asc", "year:asc"]}:
            def ask(**other):
                return c.call("POST", path + "/search", {"boolean": text, "wordForms": forms, "attributesToRetrieve": ["id"], **more, **other})

            ranked = [by_id[h["id"]] for h in ask(limit=1000)["hits"]]
            for field in "people", "group":
                kept = apart(ranked, field)
                ids, facets = [d["id"] for d in kept], {f: facets_of(kept, f) for f in ("year", "people", "group")}
                about = text, more, field
                for limit, offset in (1000, 0), (0, 0), (1, 0), (7, 0), (7, 3), (3, 500):
                    a = ask(distinct=field, limit=limit, offset=offset)
                    assert [h["id"] for h in a["hits"]] == ids[offset:offset + limit], (about, limit, offset)
                    assert a["estimatedTotalHits"] == len(kept), (about, limit, offset, a["estimatedTotalHits"], len(kept))
                    b = ask(distinct=field, limit=limit, offset=offset, facets=["year", "people", "group"])
                    assert b["hits"] == a["hits"] and b["estimatedTotalHits"] == len(kept), (about, limit, offset, b["estimatedTotalHits"], len(kept))
                    assert b["facetDistribution"] == facets, (about, limit, offset, b["facetDistribution"], facets)
                a = ask(distinct=field, page=2, hitsPerPage=5, facets=["year"])
                assert [h["id"] for h in a["hits"]] == ids[5:10] and a["totalHits"] == len(kept) and a["facetDistribution"]["year"] == facets["year"], about


def mistakes(c, path):
    for body, message in [
        ({"boolean": "(heart OR lung"}, "Index `books`: Invalid `boolean`: The bracket at character 1 is never closed."),
        ({"boolean": "heart AND"}, "Index `books`: Invalid `boolean`: `AND` at character 7 has nothing after it."),
        ({"boolean": "heart", "q": "lung"}, "`boolean` can't be used together with `q`."),
        ({"boolean": "heart", "rankingScoreThreshold": 0.5}, "`boolean` can't be used together with `rankingScoreThreshold`."),
        ({"boolean": 5}, "Invalid value type at `.boolean`: expected a string, but found a positive integer: `5`"),
    ]:
        x = c.call("POST", path + "/search", body, 400)
        assert (x["code"], x["message"]) == ("invalid_search_boolean", message), x
    for body, message in [
        ({"q": "heart", "wordForms": True}, "`wordForms` can only be used together with `boolean`."),
        ({"boolean": "heart", "wordForms": "yes"}, "Invalid value type at `.wordForms`: expected a boolean, but found a string: `\"yes\"`"),
    ]:
        x = c.call("POST", path + "/search", body, 400)
        assert (x["code"], x["message"]) == ("invalid_search_word_forms", message), x
    # Whoever makes a mistake without it is told what Meilisearch tells.
    x = c.call("POST", path + "/search", {"bolean": "heart"}, 400)
    assert "`boolean`" not in x["message"] and "`wordForms`" not in x["message"], x


def pasted(c, path):
    """Searches from other databases find what the reply says they were read as."""
    for text, name, ours, notes in [
        ("(heart or lung).mp. not cancer.ti.", "Ovid", "(heart OR lung) NOT title:cancer", 1),
        ("1. exp Heart/\n2. lung$.mp.\n3. or/1-2\n4. limit 3 to english", "Ovid", "\"Heart\" OR lung*", 3),
        ("heart[ti] OR lung[tiab] AND care", "PubMed", "(title:heart OR lung) AND care", 2),
        ("TITLE(heart OR lung AND care) AND PUBYEAR > 2004", "Scopus", "title:((heart OR lung) AND care)", 3),
        ("TS=(heart NEAR/2 care)", "Web of Science", "heart NEAR/2 care", 2),
    ]:
        for page, more in ("/search", {}), ("/search", {"filter": "year > 2004"}), ("/search", {"page": 1}):
            a = c.call("POST", path + page, {"boolean": text, **more})
            read = a.pop("booleanRead")
            assert (read["from"], read["boolean"], len(read["notes"])) == (name, ours, notes), read
            b = c.call("POST", path + page, {"boolean": ours, **more})
            assert "booleanRead" not in b and all(a[k] == b[k] for k in a if k not in ("processingTimeMs", "requestUid")), text
            assert a["hits"] == b["hits"] and a["hits"], text
    many = c.call("POST", "/multi-search", {"queries": [{"indexUid": "books", "boolean": t} for t in ("heart", "heart[ti]")]})["results"]
    assert "booleanRead" not in many[0] and many[1]["booleanRead"]["boolean"] == "title:heart"
    both = c.call("POST", "/multi-search", {"federation": {}, "queries": [{"indexUid": "books", "boolean": t} for t in ("heart", "heart[ti]")]})
    assert {k: v["boolean"] for k, v in both["booleansRead"].items()} == {"1": "title:heart"}
    x = c.call("POST", path + "/search", {"boolean": "(heart OR lung[ti]"}, 400)
    assert x["message"] == "Index `books`: Invalid `boolean`: The bracket at character 1 is never closed.", x


def shown(c, path):
    c.write("POST", path + "/documents", [{"id": 9001, "title": "Heartbeat of quiet zebras", "text": "A quiet zebra. Zebras of the quiet savanna"}])
    a = c.call("POST", path + "/search", {"boolean": "zeb* AND \"quiet savanna\" NOT lung", "attributesToHighlight": ["*"], "showMatchesPosition": True})
    assert a["hits"][0]["_formatted"]["title"] == "Heartbeat of quiet <em>zeb</em>ras", a
    assert a["hits"][0]["_formatted"]["text"] == "A quiet <em>zeb</em>ra. <em>Zeb</em>ras of the <em>quiet savanna</em>", a
    c.write("DELETE", path + "/documents/9001", None)


def check(binary, folder):
    path, records = "/indexes/books", make(700)
    top = {"boolean": "heart OR care OR (risk NEAR/2 trial)", "limit": 100, "showRankingScore": True}
    engine = Engine(binary, folder)
    try:
        c = Client(engine)
        c.write("POST", "/indexes", {"uid": "books", "primaryKey": "id"})
        # No record has notes.
        c.write("PATCH", path + "/settings", {"searchableAttributes": ["title", "text", "notes"], "filterableAttributes": ["year", "group"], "sortableAttributes": ["year", "cited"],
                                                 "pagination": {"maxTotalHits": 100}})
        c.write("POST", path + "/documents", records)
        c.call("POST", path + "/search", dict(top, limit=0))
        c.call("POST", path + "/search", dict(top, sort=["year:asc"]))
        c.call("POST", path + "/search", top)
        combinations(c, path, records)
        distinct(c)
        mistakes(c, path)
        pasted(c, path)
        shown(c, path)
        c.write("POST", path + "/documents", [dict(d, title=d["title"] + " trial") for d in records[:50]])
        records = [dict(d, title=d["title"] + " trial") for d in records[:50]] + records[50:]
        combinations(c, path, records)
        first = c.call("POST", path + "/search", top)["hits"]
        c.write("POST", path + "/compact", {})
        assert c.call("POST", path + "/search", top)["hits"] == first
    finally:
        engine.stop()
    engine = Engine(binary, folder, "--experimental-ask")
    try:
        c = Client(engine)
        assert c.call("POST", path + "/search", top)["hits"] == first
        assert c.call("POST", path + "/ask", top)["hits"] == first
        assert c.call("POST", path + "/ask", {"boolean": "heart[ti]"})["booleanRead"]["boolean"] == "title:heart"
        combinations(c, path, records, "/ask")
        for text, forms, _ in SEARCHES:
            q = {"boolean": text, "wordForms": forms, "limit": 100, "showRankingScore": True, "attributesToRetrieve": ["id"]}
            plain, lifted = c.call("POST", path + "/ask", q), c.call("POST", path + "/ask", {**q, "boostBy": "cited"})
            # Without a word to look for, every record matches equally well and a number has no weight to go by.
            if text in ("NOT heart", ""):
                assert plain["hits"] == lifted["hits"], text
            else:
                check_boost(records, plain, lifted, text)
            pages = [c.call("POST", path + "/ask", {**q, "boostBy": "cited", "limit": 20, "offset": 20 * i, **({"facets": ["year"]} if i == 1 else {})})["hits"] for i in range(5)]
            assert [h for p in pages for h in p] == lifted["hits"], text
        for text in "trials", "\"trials\"":
            for forms in {}, {"wordForms": True}:
                q = {"boolean": text, "showRankingScore": True, **forms}
                assert c.call("POST", path + "/ask", q)["hits"] == c.call("POST", path + "/search", q)["hits"] != []
    finally:
        engine.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    with tempfile.TemporaryDirectory() as db:
        check(parser.parse_args().binary, db)
    print("ok")
