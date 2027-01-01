#!/usr/bin/env python3
"""What does a page with one paper per value cost if the ranking is looked at once, and what does the number of groups cost by itself?

    depth.py WORK SERVER OUT

WORK is what large.py loaded with SERVER. For the 19 different searches that large.py asks with `distinct`, by year (few values, 3% of the papers
have none), by citations (some thousand values, no paper without one) and by DOI (millions of values). The lowest count of three rounds with new servers.

Nothing outside the engine stops at the thousandth group, so its price is the lowest of these, each of which is enough to tell the number or the cap:
  blank   papers without a value, limit 0: each is a group, so it ends at the cap. Only where there are that many.
  every   facets of the field, limit 0: reads the value of every match once, more than any count of groups has to.
Both are asked in Meilisearch's order, as sic's order looks for a page of 20 even with limit 0.
Told besides, and not used for the sum: `zero` is distinct with limit 0, `counted` is distinct with hitsPerPage 0, `absent` is NOT EXISTS with limit 0,
`count` is the search alone with limit 0. At last the cap is lifted to tell how many match and how many of these have no value."""
import json, os, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from large import Pair

WORDS = ["o", "VIC", "3", "2002 20", "Paul s l", "Edit", "f", "L Hut", "in addit", "of U", "sativa L", "analysis o", "etching o", "companies i",
         "Divided Consc", "des Sklaven a", "IN RO", "Social Relationships an", "Desenvolvimento Espacia"]
FIELDS, DEPTHS, ROUNDS, WANT, CAP = ("publication_year", "cited_by_count", "doi"), (20, 32, 64, 128), 3, 20, 1000
LIFTED = 20_000_000


def page(hits, field):
    """Hits down to the twentieth group, whether they're enough, and whether all have every word without typos."""
    seen, kept = set(), 0
    for n, hit in enumerate(hits, 1):
        value = hit.get(field)
        if value is None or value not in seen:
            kept += 1
            seen.add(value)
        if kept == WANT:
            break
    # The hits that sic's own order adds after those with every word have no such rules, and another way already looks 128 deep for them.
    ranks = [hit.get("_rankingScoreDetails", {}) for hit in hits[:n]] if hits else []
    clean = bool(ranks) and all("words" in rank and rank["words"]["matchingWords"] == rank["words"]["maxMatchingWords"] and rank.get("typo", {}).get("typoCount", 0) == 0 for rank in ranks)
    return len(ranks), kept == WANT, clean


def asker(pair):
    def ask(body):
        pair.sides[0][1].send(("", body))
        counts, _, _, reply = pair.get(0)
        if "refused" in reply:
            raise SystemExit(f"{body}: {reply['refused']}")
        return counts[0], reply
    return ask


def bodies(q, field, mode):
    plain = {"q": q, "attributesToRetrieve": [field]}
    some = {"distinct": {**plain, "distinct": field}, **{f"{n} hits": {**plain, "limit": n} for n in DEPTHS}}
    if mode == "meilisearch":
        some |= {"zero": {**plain, "distinct": field, "limit": 0}, "counted": {**plain, "distinct": field, "page": 1, "hitsPerPage": 0},
                 "absent": {**plain, "filter": f"{field} NOT EXISTS", "limit": 0}, "blank": {**plain, "filter": blank(field), "limit": 0},
                 "every": {**plain, "facets": [field], "limit": 0}, "count": {**plain, "limit": 0}}
    return some


def blank(field):
    return f"{field} NOT EXISTS OR {field} IS NULL"


def total(reply):
    return reply.get("totalHits", reply.get("estimatedTotalHits"))


def main():
    work, server, out = Path(sys.argv[1]).resolve(), os.path.abspath(sys.argv[2]), Path(sys.argv[3])
    store, found = str(work / "store/data"), {}
    for path in Path(store).rglob("*"):
        if path.is_file():
            with open(path, "rb", buffering=0) as f:
                while f.read(8 << 20):
                    pass
    for mode in ("meilisearch", "sic"):
        os.environ["MEILI_SEARCH_MODE"] = mode
        told = found[mode] = {field: {} for field in FIELDS}
        for turn in range(ROUNDS):
            pair = Pair([server], [store], work, {})
            try:
                ask = asker(pair)
                for field in FIELDS:
                    for q in WORDS[::-1 if turn % 2 else 1]:
                        one = told[field].setdefault(q, {"cost": {}, "first": {}, "totals": {}})
                        for name, body in bodies(q, field, mode).items():
                            cost, reply = ask(body)
                            one["cost"][name] = min(cost, one["cost"].get(name, cost))
                            one["totals"][name] = total(reply)
                            # A filter may be kept, and then only the first search with it pays for it.
                            one["first"].setdefault(name, cost)
                        if turn == 0:
                            hits = ask({"q": q, "attributesToRetrieve": [field], "limit": DEPTHS[-1], "showRankingScoreDetails": True})[1]["hits"]
                            one["depth"], one["full"], one["clean"] = page(hits, field)
                            one["groups"] = total(ask({"q": q, "distinct": field, "page": 1, "hitsPerPage": WANT, "attributesToRetrieve": [field]})[1])
            finally:
                pair.end()
        out.write_text(json.dumps(found, ensure_ascii=False, indent=1))
    os.environ["MEILI_SEARCH_MODE"] = "meilisearch"
    pair = Pair([server], [store], work, {"pagination": {"maxTotalHits": LIFTED}})
    try:
        ask = asker(pair)
        found["papers"] = {"": total(ask({"q": "", "limit": 0})[1]), **{field: total(ask({"q": "", "filter": blank(field), "limit": 0})[1]) for field in FIELDS}}
        for q in WORDS:
            n = total(ask({"q": q, "limit": 0})[1])
            for field in FIELDS:
                none = total(ask({"q": q, "filter": blank(field), "limit": 0})[1])
                for mode in ("meilisearch", "sic"):
                    found[mode][field][q] |= {"matches": n, "blank": none}
    finally:
        pair.end()
    out.write_text(json.dumps(found, ensure_ascii=False, indent=1))
    report(found)


def price(one):
    """The cheapest search that's enough to tell the number of groups, or that they're as many as the cap."""
    some = {"every": one["cost"]["every"]}
    if one["totals"]["blank"] >= CAP:
        some["blank"] = one["cost"]["blank"]
    name = min(some, key=some.get)
    return name, some[name] / 1e6


def report(found):
    papers = found["papers"]
    print(f"{papers['']:,} papers; without a value: " + ", ".join(f"{field} {papers[field]:,}" for field in FIELDS))
    for field in FIELDS:
        for mode in ("sic", "meilisearch"):
            old = ideal = plain = counts = settled = 0
            print(f"\n{field}, order {mode}: million instructions. Then the 20th group at, matches, without a value, groups, total told\n{'':20}{'distinct':>9}"
                  + "".join(f"{f'{n} hits':>9}" for n in DEPTHS) + f"{'the count':>16}")
            for q, one in found[mode][field].items():
                cost = {name: n / 1e6 for name, n in one["cost"].items()}
                by, count = price(found["meilisearch"][field][q])
                good = one["clean"] and (one["full"] or one["depth"] < DEPTHS[-1])
                # One pass that ends at the twentieth group, and without the engine's help 64 hits first and 128 if they don't do. What one look
                # can't settle pays for it and for today's way.
                needed = cost[f"{next(n for n in DEPTHS if n >= one['depth'])} hits"] if good else cost["64 hits"] + cost["distinct"]
                steps = cost["64 hits"] + (cost["128 hits"] if one["clean"] and one["depth"] > 64 else 0) + (0 if good else cost["distinct"])
                old, settled = old + cost["distinct"], settled + good
                ideal, plain, counts = ideal + needed, plain + steps, counts + (count if good else 0)
                print(f"{q[:19]:20}{cost['distinct']:9.1f}" + "".join(f"{cost[f'{n} hits']:9.1f}" for n in DEPTHS) + f"{count:10.1f} {by}"
                      f"  {one['depth'] if one['full'] else '-'}{'' if one['clean'] else ' typos'}, {one['matches']:,}, {one['blank']:,}, {one['groups']}, {one['totals']['distinct']}")
            print(f"today {old:,.0f}, one look is enough for {settled} of {len(found[mode][field])}, the counts {counts:,.0f}")
            for name, pages in (("one pass to the 20th group", ideal), ("64 hits, then 128", plain)):
                print(f"  {name}: {pages:,.0f} + {counts:,.0f} = {pages + counts:,.0f} ({(pages + counts) / old - 1:+.1%})")
        print(f"\n{field}, what the engine says for parts, Meilisearch's order; the first time in brackets\n{'':20}" + "".join(f"{name:>17}" for name in ("zero", "counted", "absent", "blank", "every", "count")))
        for q, one in found["meilisearch"][field].items():
            print(f"{q[:19]:20}" + "".join(f"{one['cost'][name] / 1e6:9.1f} ({one['first'][name] / 1e6:5.0f})" for name in ("zero", "counted", "absent", "blank", "every", "count")))


if __name__ == "__main__":
    main()
