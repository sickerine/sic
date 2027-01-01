"""The same compact papers and product searches as in the typing and small shop trials."""
import collections, random, re
from bench import questions
import concurrent.futures, gzip, json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import openalex
WANT, PART = 1_026_000, 40_000
FLAT = ["id", "doi", "title", "abstract", "publication_year", "type", "language", "cited_by_count"]
SETTINGS = {"searchableAttributes": ["title", "abstract", "authorships.author.display_name"], "sortableAttributes": ["cited_by_count", "publication_year"],
            "filterableAttributes": ["publication_year", "type", "language", "open_access.is_oa", "cited_by_count", "primary_topic.field.display_name", "doi",
                                     "primary_location.source.display_name", "authorships.author.display_name"], "searchCutoffMs": 60000}


def small(line):
    d = json.loads(openalex.document(line)); o = {k: d.get(k) for k in FLAT}
    o["authorships"] = [{"author": {"display_name": (a.get("author") or {}).get("display_name")}} for a in d.get("authorships") or []]
    o["open_access"] = {"is_oa": (d.get("open_access") or {}).get("is_oa")}
    o["primary_topic"] = {"field": {"display_name": ((d.get("primary_topic") or {}).get("field") or {}).get("display_name")}}
    o["primary_location"] = {"source": {"display_name": ((d.get("primary_location") or {}).get("source") or {}).get("display_name")}}
    return json.dumps(o, ensure_ascii=False, separators=(",", ":")) + "\n"


def fetch(out, i, url, most):
    for left in (2, 1, 0):
        try:
            n, f = 0, None
            with urllib.request.urlopen(url) as r, gzip.open(r) as lines:
                for line in lines:
                    if n == most: break
                    if n % PART == 0: f and f.close(); f = open(f"{out}/{i}-{n // PART:03}.ndjson", "w", errors="surrogatepass")
                    f.write(small(line)); n += 1
            f and f.close(); return n
        except OSError:
            if not left: raise


def papers(out):
    os.makedirs(out); files, _ = openalex.pick(WANT); jobs, left = [], WANT
    with concurrent.futures.ProcessPoolExecutor(3) as pool:
        for i, f in enumerate(files):
            n = min(left, f["meta"]["record_count"]); left -= n
            if n: jobs.append(pool.submit(fetch, out, i, f["url"].replace("s3://openalex/", openalex.PLACE).replace("=", "%3D"), n))
        assert sum(j.result() for j in jobs) == WANT



TEXTS = ["title", "brand", "color", "points"]
PLAN = {
    "text": "title", "sort": "price:asc", "facets": ["brand", "color", "rating"],
    "settings": {"searchableAttributes": TEXTS, "sortableAttributes": ["price", "rating"],
                 "filterableAttributes": ["id", "brand", "color", "price", "stock", "in_stock", "rating"]},
    "filters": ["in_stock = true AND price < 50", "rating >= 4.5 OR stock > 100"],
}
SEARCHES, CHANGES = 100, 20


def asked(file, people):
    """What's asked, by kind: bench.py's kinds, what people asked the shop, and what a search page sends with each letter."""
    out, chance = questions(PLAN, [file], SEARCHES), random.Random(3)
    texts = [q["text"] for q in people]
    letters = [t[:n] for t in texts[:40] for n in range(1, len(t) + 1)]
    letters = chance.sample(letters, min(SEARCHES, len(letters)))
    some = [chance.choice(texts) for _ in range(SEARCHES)]
    # The commonest beginnings of words in titles, which is what a search page asks after two letters.
    begins = collections.Counter(w[:2] for line in open(file) for w in set(re.findall(r"[a-z]{3,}", json.loads(line)["title"].lower())))
    often = [b for b, _ in begins.most_common(60)]
    page = {"limit": 20, "facets": PLAN["facets"], "attributesToHighlight": ["*"], "attributesToCrop": ["points"]}
    return {
        **out,
        "asked": [{"q": t} for t in some],
        "asked, all words": [{"q": t, "matchingStrategy": "all", "filter": "in_stock = true"} for t in some],
        "asked, cheapest first": [{"q": t, "filter": "in_stock = true", "sort": ["price:asc"]} for t in some],
        "two letters": [{"q": t} for t in often],
        "each letter": [{"q": t} for t in letters],
        "each letter, whole page": [{"q": t, **page} for t in letters],
        "marks": [{"q": t, "attributesToHighlight": ["*"], "attributesToCrop": ["points"]} for t in some],
        "shop page": [{"q": "", "filter": f"in_stock = true AND price < {chance.randint(5, 200)}", **page} for _ in some],
        "facet search": [{"facetName": "brand", "facetQuery": t[:chance.randint(1, 4)]} for t in some],
        "a hundred hits": [{"q": t, "limit": 100} for t in some],
    }
