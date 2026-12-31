"""The same compact papers as in the typing trial."""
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
