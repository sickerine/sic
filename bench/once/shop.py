#!/usr/bin/env python3
"""One document for each value in a made-up shop: by brand (few values, some products without one) and by groups of five.

    shop.py WORK BASE NEW [PRODUCTS ROUNDS]

Both search the store that BASE loads, in turns, three rounds, the lowest count of each. Replies are compared whole. In both orders.
WORK/shop.json has every count. It ends with 1 if a reply differs."""
import json, os, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench import create, settle, start, stop
from large import compared

THINGS = "shoe boot shirt jacket lamp table chair phone case charger cable bag bottle knife pan towel pillow watch ring toy puzzle drill hammer brush mirror clock rug curtain desk shelf".split()
KINDS = "red blue green black white small large wooden steel cotton leather light heavy folding electric outdoor kids men women travel kitchen garden winter summer vintage modern soft waterproof wireless mini".split()
ASKED = ["shoe", "shoes", "red shoe", "leather b", "black jacket", "wireless charger", "phone case", "kitch", "wooden table", "lamp", "blue cot", "steel bottle", "s", "winter boot men", "mini dril", "garden chair",
         "women watch", "vintage clock", "jackt", "folding desk", "soft pillow", "kids toy puz", "travel bag", "knife", "green rug"]


def products(path, count):
    r = random.Random(7)
    brands = [f"Brand {i}" for i in range(250)]
    weights = [1 / (i + 1) for i in range(250)]
    with open(path, "w") as f:
        for i in range(count):
            title = " ".join(r.sample(KINDS, r.randint(1, 4)) + [r.choice(THINGS)] + ([r.choice(THINGS)] if r.random() < 0.2 else []))
            d = {"id": i, "title": title, "text": " ".join(r.choice(KINDS + THINGS) for _ in range(12)), "group": i // 5, "price": r.randint(1, 500)}
            if r.random() > 0.03:
                d["brand"] = r.choices(brands, weights)[0]
            f.write(json.dumps(d) + "\n")


def main():
    work, servers = Path(sys.argv[1]).resolve(), [os.path.abspath(x) for x in sys.argv[2:4]]
    count, turns = map(int, sys.argv[4:] or (300_000, 3))
    home = work / "store"
    home.mkdir(parents=True)
    products(work / "products.ndjson", count)
    process, client, _ = start(servers[0], str(home), "--log-level", "ERROR")
    create(client, {"searchableAttributes": ["title", "text"], "filterableAttributes": ["brand", "group", "price"], "sortableAttributes": ["price"]})
    with open(work / "products.ndjson", "rb") as f:
        client.wait(client.ask("POST", "/indexes/docs/documents", f.read(), "application/x-ndjson")["taskUid"])
    settle(process, client)
    stop(process)
    bad, kept = False, {}
    for mode in ("meilisearch", "sic"):
        os.environ["MEILI_SEARCH_MODE"] = mode
        asked = []
        for field in ("brand", "group"):
            asked += [[f"by {field}", {"q": q, "distinct": field}] for q in ASKED]
            asked += [[f"by {field}, filter", {"q": q, "distinct": field, "filter": "price < 100"}] for q in ASKED]
            asked += [[f"by {field}, numbered", {"q": q, "distinct": field, "page": 2, "hitsPerPage": 20}] for q in ASKED]
            asked += [[f"by {field}, facets", {"q": q, "distinct": field, "facets": ["brand"]}] for q in ASKED]
            asked += [[f"by {field}, sorted", {"q": q, "distinct": field, "sort": ["price:asc"]}] for q in ASKED]
        asked += [["no distinct", {"q": q}] for q in ASKED]
        rounds = [compared(servers, str(home / "data"), work, asked, {}, turn) for turn in range(turns)]
        low = [[min(r["counts"][n][i] for r in rounds) / 1e6 for i in (0, 1)] for n in range(len(asked))]
        print(f"\n{mode}: million instructions before and after, then the searches over both +5% and +3 M")
        for kind in dict.fromkeys(k for k, _ in asked):
            mine = [n for n, (k, _) in enumerate(asked) if k == kind]
            a, b = (sum(low[n][i] for n in mine) for i in (0, 1))
            dear = [f"{asked[n][1]['q']} {low[n][0]:.1f} {low[n][1]:.1f}" for n in mine if low[n][1] > low[n][0] * 1.05 and low[n][1] > low[n][0] + 3]
            print(f"  {kind:22}{a:9.1f}{b:9.1f}{100 * b / a - 100:+7.1f}%  {'; '.join(dear)}")
        kept[mode] = {"asked": asked, "low": low}
        different = [d for r in rounds for d in r["different"]]
        print(f"  {len({d['question'] for d in different})} of {len(asked)} answers differ")
        for d in different[:8]:
            bad = True
            print("   ", d["what"], asked[d["question"]], [[h["id"] for h in x.get("hits", [])][:20] + [x.get("estimatedTotalHits", x.get("totalHits"))] for x in d["replies"]])
    (work / "shop.json").write_text(json.dumps(kept))
    sys.exit(bad)


# Each side is a new process that reads this file again.
if __name__ == "__main__":
    main()
