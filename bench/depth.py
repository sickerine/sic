#!/usr/bin/env python3
"""How deep does a page with one paper per year reach, and what would it cost to look there once?

    depth.py WORK SERVER OUT

WORK is what large.py loaded with SERVER. For each of the 20 searches that large.py asks with `distinct`, in both orders of results: the
instructions with distinct values, with pages that have numbers and so need the exact number of groups, without distinct values but with
20 to 128 hits, and with only the papers of rare years, which is all that has to be looked at once the common years were seen. The lowest of
three rounds counts. Of the 128 hits it's told where the twentieth year comes and whether all before it have every word without typos."""
import json, os, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from large import Pair

WORDS = ["o", "VIC", "3", "2002 20", "Paul s l", "Edit", "f", "L Hut", "in addit", "of U", "sativa L", "analysis o", "etching o", "companies i",
         "Divided Consc", "des Sklaven a", "IN RO", "Social Relationships an", "Desenvolvimento Espacia"]
YEAR, DEPTHS, ROUNDS, WANT = "publication_year", (20, 32, 64, 128), 3, 20
# A year with fewer papers than that is looked up among its own papers.
RARE = 5000


def page(hits):
    """Hits down to the one with the twentieth year or without one, whether they're enough, and whether all have every word without typos."""
    seen, kept = set(), 0
    for n, hit in enumerate(hits, 1):
        year = hit.get(YEAR)
        if year is None or year not in seen:
            kept += 1
            seen.add(year)
        if kept == WANT:
            break
    # The hits that sic's own order adds after those with every word have no such rules, and another way already looks 128 deep for them.
    ranks = [hit.get("_rankingScoreDetails", {}) for hit in hits[:n]] if hits else []
    clean = bool(ranks) and all("words" in rank and rank["words"]["matchingWords"] == rank["words"]["maxMatchingWords"] and rank.get("typo", {}).get("typoCount", 0) == 0 for rank in ranks)
    return len(ranks), kept == WANT, clean


def main():
    work, server, out = Path(sys.argv[1]).resolve(), os.path.abspath(sys.argv[2]), Path(sys.argv[3])
    store, found = str(work / "store/data"), {}
    for path in Path(store).rglob("*"):
        if path.is_file():
            with open(path, "rb", buffering=0) as f:
                while f.read(8 << 20):
                    pass
    for mode in ("sic", "meilisearch"):
        os.environ["MEILI_SEARCH_MODE"] = mode
        told = {}
        for turn in range(ROUNDS):
            pair = Pair([server], [store], work, {"faceting": {"maxValuesPerFacet": 2000}})

            def ask(body):
                pair.sides[0][1].send(("", body))
                counts, faults, _, reply = pair.get(0)
                if "refused" in reply:
                    raise SystemExit(f"{body}: {reply['refused']}")
                return counts[0], reply

            try:
                years = ask({"q": "", "limit": 0, "facets": [YEAR]})[1]["facetDistribution"][YEAR]
                rare = sorted(int(y) for y, n in years.items() if n < RARE)
                only = f"{YEAR} IN {rare} OR {YEAR} NOT EXISTS"
                found["years"] = {"all": len(years), "rare": len(rare), "papers of rare years": sum(years[str(y)] for y in rare), "papers": sum(years.values())}
                for q in WORDS[::-1 if turn % 2 else 1]:
                    plain = {"q": q, "attributesToRetrieve": [YEAR]}
                    bodies = {"distinct": {**plain, "distinct": YEAR}, "groups": {**plain, "distinct": YEAR, "page": 1, "hitsPerPage": WANT},
                              **{f"{n} hits": {**plain, "limit": n} for n in DEPTHS}, "rare": {**plain, "filter": only, "limit": 0, "facets": [YEAR]}}
                    one = told.setdefault(q, {"cost": {}})
                    for name, body in bodies.items():
                        cost, reply = ask(body)
                        one["cost"][name] = min(cost, one["cost"].get(name, cost))
                        one.setdefault("totals", {})[name] = reply.get("totalHits", reply.get("estimatedTotalHits"))
                        if name == "distinct":
                            one["page"] = [hit.get(YEAR) for hit in reply["hits"]]
                    if turn == 0:
                        hits = ask({**plain, "limit": DEPTHS[-1], "showRankingScoreDetails": True})[1]["hits"]
                        one["depth"], one["full"], one["clean"] = page(hits)
            finally:
                pair.end()
        found[mode] = told
    out.write_text(json.dumps(found, ensure_ascii=False, indent=1))
    report(found)


def report(found):
    print("years:", ", ".join(f"{n:,} {name}" for name, n in found["years"].items()))
    for mode in ("sic", "meilisearch"):
        old = new = settled = 0
        print(f"\norder {mode}: million instructions\n{'':26}{'distinct':>9}{'groups':>9}" + "".join(f"{f'{n} hits':>9}" for n in DEPTHS) + f"{'rare':>9}  20th year at, total, groups")
        for q, one in found[mode].items():
            cost = {name: n / 1e6 for name, n in one["cost"].items()}
            # What one look would take: as many hits as it needs, or all 128 for nothing and then today's way.
            good = one["clean"] and (one["full"] or one["depth"] < DEPTHS[-1])
            looked = next((n for n in DEPTHS if n >= one["depth"]), DEPTHS[-1]) if good else DEPTHS[-1]
            price = cost[f"{looked} hits"] + (cost["rare"] if good else cost["distinct"])
            old, new, settled = old + cost["distinct"], new + price, settled + good
            print(f"{q[:25]:26}" + "".join(f"{n:9.1f}" for n in cost.values())
                  + f"  {one['depth'] if one['full'] else '-':>4}{'' if one['clean'] else ' typos'}, {one['totals']['distinct']}, {one['totals']['groups']}")
        print(f"together {old:,.0f} -> {new:,.0f} ({new / old - 1:+.1%}), one look is enough for {settled} of {len(found[mode])}")


if __name__ == "__main__":
    main()
