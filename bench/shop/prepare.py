#!/usr/bin/env python3
"""Makes the shop: products of Amazon's Shopping Queries set with a price, stock and rating from a seed, and what people ask.

    prepare.py FOLDER PRODUCTS [--seed N]

FOLDER is where the two .parquet files are, or are downloaded to (1.2 GB). Writes products-N.ndjson, numbers-N.tsv and questions-N.json there.
Needs pyarrow.
"""
import argparse, hashlib, json, os, random, re, urllib.request
import pyarrow.parquet as parquet

FROM = "https://media.githubusercontent.com/media/amazon-science/esci-data/main/shopping_queries_dataset/shopping_queries_dataset_"
FILES = {"examples": "4a735b693b4a424a6fc67f5be6e4c811495c488bbf66d02a602d308b2744263a", "products": "25124442d064d64b26f74082d6fa09438d679efc0c183cf28d19064a2b65a265"}
KINDS = [("plain", 3), ("stock", 6), ("brand", 4), ("facets", 4), ("price", 3)]


def fetch(folder, name):
    path = f"{folder}/shopping_queries_dataset_{name}.parquet"
    if not os.path.exists(path):
        urllib.request.urlretrieve(FROM + name + ".parquet", path + ".part")
        with open(path + ".part", "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != FILES[name]:
                raise SystemExit(f"{name} isn't the file these numbers were measured with")
        os.rename(path + ".part", path)
    return parquet.ParquetFile(path)


def numbers(r):
    """A price that ends as prices do, how many there are, and what buyers think. One product in eight is sold out."""
    price = min(9999, int(r.lognormvariate(3.2, 1.0)) + 1) + r.choice([-0.01, -0.01, -0.05, 0, 0.49])
    stock = 0 if r.random() < 0.125 else min(5000, int(r.expovariate(1 / 60)) + 1)
    return round(max(price, 0.49), 2), stock, round(min(5, max(1, r.gauss(4.2, 0.6))), 1), int(r.paretovariate(0.6)) % 100000


def misspell(r, text):
    """One wrong, missing, doubled or swapped letter in a word long enough for all engines to look for typos."""
    words = text.split()
    long = [i for i, w in enumerate(words) if len(w) >= 6 and w.isascii() and w.isalpha()]
    if not long:
        return text
    i = r.choice(long)
    w, at = words[i], r.randrange(1, len(words[i]) - 1)
    words[i] = r.choice([w[:at] + r.choice("aeiourstln") + w[at + 1:], w[:at] + w[at + 1:], w[:at] + w[at] + w[at:], w[:at] + w[at + 1] + w[at] + w[at + 2:]])
    return " ".join(words)


def main(keep=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder"), p.add_argument("products", type=int), p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    r = random.Random(a.seed)
    asked, wanted = {}, {}
    for part in fetch(a.folder, "examples").iter_batches(columns=["query_id", "query", "product_id", "product_locale", "esci_label"]):
        for q, text, product, place, label in zip(*(c.to_pylist() for c in part.columns)):
            asked[q] = (text, place)
            wanted.setdefault(q, []).append((f"{place}-{product}", label))
    order = sorted(asked)
    r.shuffle(order)
    # A smaller shop has what the first questions are about, so that they find something.
    chosen, about = {}, []
    for q in order:
        if len(chosen) >= a.products:
            break
        about.append(q)
        for k, _ in wanted[q]:
            chosen[k] = None
    chosen = dict.fromkeys(list(chosen)[:a.products])
    left, out = a.products, open(f"{a.folder}/products-{a.products}.ndjson", "w")
    table = open(f"{a.folder}/numbers-{a.products}.tsv", "w")

    def put(k, d):
        d["id"] = k
        d["price"], d["stock"], d["rating"], d["reviews"] = numbers(r)
        d["in_stock"] = d["stock"] > 0
        out.write(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")
        table.write(f"{k}\t{d['price']}\t{d['stock']}\n")

    again = []
    for part in fetch(a.folder, "products").iter_batches(columns=["product_id", "product_title", "product_bullet_point", "product_brand", "product_color", "product_locale"]):
        for product, title, points, brand, color, place in zip(*(c.to_pylist() for c in part.columns)):
            k = f"{place}-{product}"
            if k not in chosen or left == 0:
                continue
            d = {"id": k, "title": title or "", "brand": brand or "", "color": color or "", "points": re.sub(r"\s+", " ", points or ""), "locale": place}
            chosen[k] = d["brand"]
            put(k, d)
            left -= 1
            if a.products > 1_800_000 and len(again) < 400_000 and r.random() < 0.3:
                again.append(d)
    # The set has fewer than two million. The rest are offers of others for the same products.
    for i in range(left):
        d = again[i]
        put(d["id"] + "-b", d)
    out.close(), table.close()
    kinds, questions = [k for k, n in KINDS for _ in range(n)], []
    for q in about[:20000]:
        text, place = asked[q]
        brands = [chosen.get(k) for k, label in wanted[q] if label == "E" and chosen.get(k)]
        kind = r.choice(kinds)
        if kind == "brand" and not brands:
            kind = "stock"
        questions.append({"kind": kind, "text": misspell(r, text) if r.random() < 0.2 else text, "brand": r.choice(brands) if kind == "brand" else None,
                          "most": r.choice([10, 20, 50, 100, 300])})
    json.dump(questions, open(f"{a.folder}/questions-{a.products}.json", "w"), ensure_ascii=False)
    if keep:
        keep(asked, wanted, order, about, questions)
    print(a.products, "products,", max(left, 0), "of them again,", len(questions), "questions")


if __name__ == "__main__":
    main()
