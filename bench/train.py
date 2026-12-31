"""What a program with counters does before the one that people download is built: version.sh starts it.

    train.py PROGRAM FOLDER       writes made-up documents into FOLDER, loads and searches them, and has the program write its counts
    train.py text COUNTS OUT      copies counts that llvm-profdata wrote as text, without those that no program may be shaped by

All documents are made up, the same each time and without the web, but they're as long, as mixed and as often repeated as real
papers, products and articles. The kinds of searches are those of count.py and some more. It ends with an error if anything is
refused or fails, for a program that was trained with half of it would be slow at the other half, and nobody would see why.
"""
import concurrent.futures, glob, gzip, itertools, json, os, random, re, signal, subprocess, sys, tempfile, time
import bench, count, languages
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "conformance"))
SHAPES = {"twins": 20000, "spread": 12000, "deep": 3000, "every": 5000, "huge": 60, "changes": 20000}
SPOKEN = {"de": "german", "zh": "chinese", "ja": "japanese", "ko": "korean", "th": "thai"}
COLORS, TYPES = "red green blue black white grey silver brown".split(), ["article"] * 6 + ["book", "dataset", "review", "preprint"]
DOCS, SEARCH, LINES = "/indexes/docs/documents", "/indexes/docs/search", "application/x-ndjson"
# How code with secrets branches may not depend on what's usual. The built-in models are a program of their own.
SECRET = re.compile(r"std\.crypto|std\.rand|[._]tls|x509|sic\.embed[._]")
# A Boolean search may not have a word that is one of its operators.
OPERATOR = re.compile(r"\b(and|or|not|near)\b", re.I)


def lines(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as out:
        out.writelines(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows)


def rows_of(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def make(data):
    from cases import WORDS
    chance = random.Random("made up")
    for name, n in SHAPES.items():
        subprocess.run([sys.executable, f"{HERE}/shapes.py", name, data, "--count", str(n)], check=True, stdout=subprocess.DEVNULL)
    parts = [c + v for c in "b c d f g h k l m n p r s t v w st tr ch pl".split() for v in ("a", "e", "i", "o", "u", "an", "er", "ing", "ion", "al")]
    # Real texts have words of all lengths, the usual ones short, and some with capitals, marks or numbers in them.
    words = list(dict.fromkeys("".join(chance.choices(parts, k=1 + min(i // 60, chance.randint(1, 4)))) for i in range(50_000)))
    weights = list(itertools.accumulate(1 / (i + 3) for i in range(len(words))))

    def usual(n):
        out = chance.choices(words, cum_weights=weights, k=n)
        for i in range(n):
            x = chance.random()
            if x < .15: out[i] = out[i].capitalize()
            elif x < .17: out[i] = f"{out[i]}-{chance.choice(words)}"
            elif x < .19: out[i] = str(chance.randint(1, 2030))
            elif x < .26: out[i] += chance.choice(",.;:)")
            elif x < .265: out[i] = out[i].replace("e", "é").replace("o", "ö").replace("a", "á")
        return " ".join(out)

    def called():
        return " ".join(w.capitalize() for w in chance.choices(words[200:5000], k=2))

    fields = [usual(2) for _ in range(26)]

    def paper(i):
        k = f"W{chance.randrange(10**9, 5 * 10**9)}"
        topics = [{"id": f"https://topics.example/T{chance.randrange(20000)}", "display_name": usual(5), "score": round(chance.random(), 4),
                   "field": {"id": f"https://topics.example/{f}", "display_name": fields[f]}} for f in chance.choices(range(26), k=3)]
        title = usual(chance.randint(4, 18))
        return {"id": k, "doi": f"https://doi.example/10.{i % 9000 + 1000}/{k.lower()}" if chance.random() < .8 else None, "title": title, "display_name": title,
                "ids": {"openalex": f"https://works.example/{k}", "mag": k[1:]}, "publication_date": f"{chance.randint(1950, 2025)}-{chance.randint(1, 12):02}-{chance.randint(1, 28):02}",
                "publication_year": int(chance.triangular(1950, 2025, 2020)), "language": chance.choice(["en"] * 8 + ["de", "fr", None]), "type": chance.choice(TYPES),
                "primary_location": {"is_oa": chance.random() < .4, "landing_page_url": f"https://doi.example/10.{i % 9000 + 1000}/{'.'.join(chance.choices(words, k=3))}/{k.lower()}", "source": {"display_name": usual(3), "type": "journal"}},
                "open_access": {"is_oa": chance.random() < .4, "oa_status": chance.choice(["closed", "gold", "green"]), "oa_url": None},
                "authorships": [{"author": {"display_name": called(), "id": f"https://people.example/A{chance.randrange(10**9)}", "orcid": None}, "countries": [], "is_corresponding": j == 0,
                                 "institutions": [{"display_name": usual(3), "country_code": "XX"}] * (chance.random() < .4)} for j in range(min(30, int(chance.paretovariate(.9))))],
                "primary_topic": topics[0], "topics": topics, "keywords": [{"display_name": usual(2), "score": round(chance.random(), 5)} for _ in range(4)],
                "cited_by_count": int(chance.paretovariate(.5)) % 5000 - 1, "fwci": round(chance.expovariate(1), 6), "referenced_works": [f"https://works.example/W{chance.randrange(10**10)}" for _ in range(int(chance.paretovariate(.6)) % 40)],
                "counts_by_year": [{"year": y, "cited_by_count": chance.randrange(30)} for y in range(2020, 2020 + chance.randrange(6))],
                "abstract": usual(chance.randint(60, 250)) if chance.random() < .6 else None, "updated_date": "2025-10-10T00:00:00.000000"}

    papers = [paper(i) for i in range(9000)]
    lines(f"{data}/openalex/0000.ndjson", papers)
    brands = [called().split()[0] for _ in range(700)]
    lines(f"{data}/products.ndjson", ({"id": f"p{i}", "title": usual(chance.randint(4, 25)), "brand": chance.choice(brands), "color": chance.choice(COLORS), "points": usual(chance.randint(0, 160)), "locale": "us",
        "price": round(chance.lognormvariate(3.2, 1), 2), "stock": chance.randrange(500), "rating": round(chance.uniform(1, 5), 1), "reviews": chance.randrange(100000), "in_stock": chance.random() < .875} for i in range(12000)))
    for language, name in SPOKEN.items():
        known = WORDS[name].split()
        letters = [c for w in known for c in w]
        some = known + ["".join(chance.choices(letters, k=chance.randint(1, 4) + (4 if language in ("de", "th") else 0))) for _ in range(3000)]
        heavy = list(itertools.accumulate(1 / (i + 2) for i in range(len(some))))
        gap = "" if language in languages.STRETCH else " "
        def said(n): return gap.join(chance.choices(some, cum_weights=heavy, k=n))
        lines(f"{data}/languages/{language}.ndjson", ({"id": i, "title": said(chance.randint(2, 5)), "text": ("。" if language in ("zh", "ja") else ". ").join(said(chance.randint(9, 25)) + (f" {usual(1)} " if chance.random() < .2 else "") for _ in range(chance.randint(2, 9)))} for i in range(400)))

    # Sorting common words uses a different walk from eight windows on. A much smaller second upload stays a segment of its own.
    for part, start, end in [(0, 0, 8), (1, 8, 9)]:
        lines(f"{data}/windows/{part}.ndjson", ({"id": i, "text": usual(4), "body": usual(6), "year": chance.randrange(1990, 2025),
                                                "n": chance.randrange(5000)} for i in range(start * 65536, end * 65536)))


def counted(name, data):
    """The searches of count.py, for its two sets and more shapes."""
    count.WHOLE.setdefault(name, 3000), count.YEARS.setdefault(name, "year")
    if name == "windows":
        shape = bench.SETS["changes"]
        bench.SETS[name] = {**shape, "files": "windows/*.ndjson", "settings": {**shape["settings"], "searchableAttributes": ["text", "body"],
                                                          "sortableAttributes": ["n", "year"], "searchCutoffMs": 60000}}
    plan, files, asked = count.prepared(name, data)
    asked["boolean"] = [b for b in asked["boolean"] if not OPERATOR.search(re.sub(r" OR |\) NOT ", " ", b["boolean"]))]
    if name == "windows":
        # Besides a few scattered matches, cover a sort with many ties at the page boundary.
        asked["few"] = [{**q, "filter": f"n >= {n}", "showRankingScore": True} for q, n in zip(asked["typing"], (4999, 4995, 4980, 4950))]
        asked["tied"] = [{**q, "sort": ["year:asc"], "showRankingScore": True} for q in asked["common"][:4]]
        asked["distinct_narrow"] = [{"q": "", "filter": f, "distinct": field, "sort": [order], "showRankingScore": True}
                                    for field in ("year", "n") for f in ("n < 15", "year < 1994") for order in ("year:asc", "n:desc")]
    searches = [("/indexes/docs/ask" if kind.startswith("ask") else SEARCH, b) for kind, bodies in asked.items() for b in bodies]
    if name == "windows":
        return {"indexes": {"docs": plan["settings"]}, "loads": [("POST", DOCS, f, LINES) for f in files], "asked": searches}
    whole, late = count.others(name, files, asked, random.Random(3))
    with open(files[0], "rb") as f:
        small = [("POST", DOCS, part, LINES) for _ in range(10) if (part := b"".join(itertools.islice(f, 50)))]
    geo = {"filterableAttributes": ["_geo"], "sortableAttributes": ["_geo"]}
    return {
        "indexes": {"docs": plan["settings"]},
        "loads": [("POST", DOCS + "/delete-batch", f, "application/json") if f.endswith(".delete.json") else ("POST", DOCS, f, "application/json" if f.endswith(".json") else LINES) for f in files],
        "asked": searches,
        "changes": small,
        "late": [("whole", geo, whole, [])] + [(index, settings, None, [(f"/indexes/{index}/search", b) for b in bodies]) for index, settings, bodies in late.values()],
    }


def shop(data):
    chance = random.Random("shop")
    file = f"{data}/products.ndjson"
    rows, n = rows_of(file), count.SEARCHES
    texts = [t for r in rows if len(t := re.findall(r"\w+", r["title"])) > 3]

    def some(k):
        t = chance.choice(texts)
        at = chance.randrange(len(t) - k + 1)
        return " ".join(t[at:at + k])

    def typed():
        q = some(chance.randint(1, 3))
        return q[:max(2, len(q) - chance.randint(0, 4))]

    def wrong():
        q = some(3)
        at = chance.randrange(1, len(q))
        return q[:at] + chance.choice("aeiourstln") + q[at + 1:]

    def brand(): return json.dumps(chance.choice(rows)["brand"], ensure_ascii=False)
    def under(): return f"in_stock = true AND price < {chance.choice([10, 20, 50, 100])}"
    kinds = {
        "words": lambda: {"q": some(2)}, "typing": lambda: {"q": typed()}, "typos": lambda: {"q": wrong()}, "phrase": lambda: {"q": f'"{some(2)}"'},
        "filter": lambda: {"q": typed(), "filter": under()},
        "filters": lambda: {"q": typed(), "filter": [[f"brand = {brand()}", f"brand = {brand()}"], under(), f"rating {chance.randint(2, 4)} TO 5"]},
        "brand": lambda: {"q": "", "filter": f"brand IN [{brand()}, {brand()}] AND NOT color = red"},
        "price": lambda: {"q": some(1), "sort": ["price:asc"], "filter": under()}, "best": lambda: {"q": "", "sort": ["rating:desc", "price:asc"]},
        "facets": lambda: {"q": typed(), "facets": ["brand", "color", "rating", "price"], "filter": under()},
        "all facets": lambda: {"q": some(1), "facets": ["*"], "hitsPerPage": 24, "page": 2}, "distinct": lambda: {"q": some(1), "distinct": "brand"},
        "marks": lambda: {"q": some(2), "attributesToHighlight": ["title", "points"], "attributesToCrop": ["points"], "cropLength": 20, "showMatchesPosition": True, "attributesToRetrieve": ["id", "title", "price"]},
        "scores": lambda: {"q": some(2), "showRankingScore": True, "showRankingScoreDetails": True}, "last": lambda: {"q": typed(), "matchingStrategy": "frequency"},
        "one field": lambda: {"q": some(1), "attributesToSearchOn": ["title"], "limit": 100},
        "boolean": lambda: {"boolean": f"({some(1)} OR {some(1)}) AND NOT {some(1)}"},
    }
    asked = {kind: [(SEARCH, one()) for _ in range(n)] for kind, one in kinds.items()}
    asked["boolean"] = [(p, b) for p, b in asked["boolean"] if not OPERATOR.search(re.sub(r" OR |\) AND NOT ", " ", b["boolean"]))]
    asked["values"] = [("/indexes/docs/facet-search", {"facetName": "brand", "facetQuery": chance.choice(rows)["brand"][:3], "q": typed()}) for _ in range(n)]
    asked["several"] = [("/multi-search", {"queries": [{"indexUid": "docs", "q": typed()}, {"indexUid": "docs", "q": some(2), "facets": ["color"]}, {"indexUid": "docs", "q": "", "filter": under()}]}) for _ in range(n // 2)]
    asked["joined"] = [("/multi-search", {"federation": {"limit": 20}, "queries": [{"indexUid": "docs", "q": typed()}, {"indexUid": "docs", "q": some(2), "federationOptions": {"weight": .8}}]}) for _ in range(n // 2)]

    def ids(k): return chance.sample([r["id"] for r in rows], k)
    def prices(k): return "".join(json.dumps({"id": i, "price": round(chance.uniform(1, 200), 2), "stock": chance.randrange(100)}) + "\n" for i in ids(k)).encode()
    sheet = "id:string,title,price:number\n" + "".join(f'n{i},"{some(3)}",{chance.randrange(99)}.5\n' for i in ids(200))
    fields = ["id", "brand", "color", "price", "in_stock", "rating"]
    return {
        "indexes": {"docs": {"searchableAttributes": ["title", "brand", "color", "points"], "sortableAttributes": ["price", "rating"], "synonyms": {"tv": ["television"]},
                             "stopWords": ["the", "and"], "filterableAttributes": fields + ["stock"]}},
        "loads": [("POST", DOCS, file, LINES)], "asked": sum(asked.values(), []),
        "clients": [b for kind in ("typing", "filter", "facets", "words", "price") for b in asked[kind]] * 2,
        "changes": [("PUT", DOCS, prices(1), LINES) for _ in range(10)] + [("PUT", DOCS, prices(500), LINES) for _ in range(3)] +
                   [("POST", DOCS + "/delete", json.dumps({"filter": f"price > {p}"}).encode(), "application/json") for p in (300, 250, 200)] +
                   [("POST", DOCS + "/delete-batch", json.dumps(ids(40)).encode(), "application/json") for _ in range(3)] +
                   [("POST", DOCS, sheet.encode(), "text/csv"), ("POST", DOCS, gzip.compress(json.dumps(rows[:300]).encode()), "application/json", "gzip")],
        "asked after": asked["words"] + asked["price"],
        "late": [("docs", {"filterableAttributes": fields + ["locale"]}, None, [(SEARCH, {"q": "", "filter": "locale = us"})]),
                 ("docs", {"searchableAttributes": ["title", "brand"]}, None, asked["words"])],
    }


def spoken(data):
    plan = {"indexes": {}, "loads": [], "asked": []}
    for language in SPOKEN:
        file = f"{data}/languages/{language}.ndjson"
        plan["indexes"][language] = {"searchableAttributes": ["title", "text"]}
        plan["loads"].append(("POST", f"/indexes/{language}/documents", file, LINES))
        _, kinds = languages.questions(language, rows_of(file))
        plan["asked"] += [(f"/indexes/{language}/search", b) for kind in ("title", "words", "misspelled", "phrase", "marks") for b in kinds[kind][:25]]
    return plan


def meaning(data):
    """Vectors that come with the documents."""
    chance, wide, n = random.Random("vectors"), 96, count.SEARCHES
    rows = rows_of(f"{data}/products.ndjson")[:5000]
    middles = [[chance.gauss(0, 1) for _ in range(wide)] for _ in range(40)]
    def near(): return [round(x + chance.gauss(0, .7), 4) for x in chance.choice(middles)]
    def by(share, **more): return {"hybrid": {"embedder": "mine", "semanticRatio": share}, "vector": near(), **more}
    def q(): return " ".join(re.findall(r"\w+", chance.choice(rows)["title"])[:2])
    body = "".join(json.dumps({k: r[k] for k in ("id", "title", "brand", "price", "in_stock")} | {"_vectors": {"mine": near()}}, ensure_ascii=False) + "\n" for r in rows)
    kinds = [lambda: by(1), lambda: by(1, filter="in_stock = true AND price < 20"), lambda: by(1, filter="price > 150"), lambda: by(1, limit=100),
             lambda: by(.5, q=q()), lambda: by(.7, q=q(), filter="in_stock = true", facets=["brand"])]
    return {
        "indexes": {"docs": {"embedders": {"mine": {"source": "userProvided", "dimensions": wide}}, "filterableAttributes": ["price", "in_stock", "brand"], "searchableAttributes": ["title"]}},
        "loads": [("POST", DOCS, body.encode(), LINES)],
        "asked": [(SEARCH, one()) for one in kinds for _ in range(n)] + [("/indexes/docs/similar", {"id": r["id"], "embedder": "mine"}) for r in chance.sample(rows, n)],
    }


SETS = {name: counted for name in ("openalex", *SHAPES, "windows")} | {"products": shop, "languages": spoken, "vectors": meaning}


def write_counts(process):
    """The server's child does the work. On this signal a program with counters writes them and ends, and the server with it."""
    children = subprocess.run(["pgrep", "-P", str(process.pid)], capture_output=True, text=True).stdout.split()
    if len(children) != 1:
        raise SystemExit(f"the server has {len(children)} children instead of one")
    os.kill(int(children[0]), signal.SIGUSR2)
    # One without counters is started again instead.
    if process.wait(60):
        raise SystemExit("the program couldn't write its counts")


def work(name, program, data):
    began = time.time()
    plan = SETS[name](name, data) if SETS[name] is counted else SETS[name](data)
    with tempfile.TemporaryDirectory() as folder:
        process, client, _ = bench.start(program, folder)

        def change(method, path, body, *kind):
            if isinstance(body, str):
                with open(body, "rb") as f:
                    return client.ask(method, path, f, *kind)["taskUid"]
            return client.ask(method, path, body, *kind)["taskUid"]

        def ask(bodies, connection=None):
            for path, body in bodies:
                (connection or client).send("POST", path, json.dumps(body))

        try:
            for index, settings in plan["indexes"].items():
                bench.create(client, settings, index)
            if name == "windows":
                # These short documents are for searches alone. The other sets teach the compiler how to load.
                for r in plan["loads"]:
                    client.wait(change(*r))
                bench.stop(process)
                process, client, _ = bench.start(program, folder)
            else:
                for task in [change(*r) for r in plan["loads"]]:
                    client.wait(task)
            ask(plan["asked"])
            if many := plan.get("clients"):
                with concurrent.futures.ThreadPoolExecutor(8) as eight:
                    list(eight.map(lambda k: ask(many[k::8], bench.Client(client.port)), range(8)))
            for r in plan.get("changes", []):
                client.wait(change(*r))
            ask(plan.get("asked after", []))
            for index, settings, documents, bodies in plan.get("late", []):
                if documents:
                    bench.create(client, settings, index)
                    client.wait(change("POST", f"/indexes/{index}/documents", json.dumps(documents).encode(), "application/json"))
                else:
                    client.wait(change("PATCH", f"/indexes/{index}/settings", json.dumps(settings).encode(), "application/json"))
                    ask(bodies)
            write_counts(process)
        finally:
            process.terminate()
            process.wait()
    return f"trained with {name} in {time.time() - began:.0f} s"


def train(program, data):
    os.environ["MEILI_EXPERIMENTAL_ASK"] = "true"
    make(data)
    with concurrent.futures.ProcessPoolExecutor(3) as three:
        for done in [three.submit(work, name, os.path.abspath(program), data) for name in SETS]:
            print(done.result(), flush=True)


def text(counts, out):
    """llvm-profdata puts an empty line after each function: its name, then what it counted."""
    with open(counts) as f:
        blocks = f.read().split("\n\n")
    kept = [b for b in blocks if not SECRET.search(next((row for row in b.split("\n") if row and row[0] not in ":#"), ""))]
    # Of all functions about half ran when this was written.
    ran = sum(1 for b in kept if re.search(r"# Counter Values:\n(?:0\n)*[1-9]", b))
    if ran < len(kept) / 4:
        raise SystemExit(f"only {ran} of {len(kept)} functions ran")
    print(f"{ran} of {len(kept)} functions ran, {len(blocks) - len(kept)} left out")
    with open(out, "a") as f:
        f.write("\n\n".join(kept))


if __name__ == "__main__":
    text(*sys.argv[2:]) if sys.argv[1] == "text" else train(*sys.argv[1:])
