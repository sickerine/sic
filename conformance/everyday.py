#!/usr/bin/env python3
"""Does with Meilisearch and sic what people do who move over: ten everyday uses of real papers and a made-up shop, with whole answers compared.

    everyday.py MEILISEARCH SIC PAPERS [PART ...] [--seed N] [--out FOLDER]

PAPERS has an OpenAlex work per line, as `bench/openalex.py --first 20000 FOLDER` writes them. Shop, csv, hurry, tasks and
meaning don't read it, so it may be `-` for them. Two Meilisearch get the same requests. An answer only counts as different if
both Meilisearch give the same one, twice, and sic another. Without PART it does all of them:

    languages   papers in all languages in one index with default settings
    shop        products with filters, facets, sorting, pages and what InstantSearch sends, and again after prices and stock changed
    papers      whole papers, with marks and cuts in every field
    several     many searches in one request, by index and as one list
    csv         tables as programs export them
    hurry       settings that change while documents come in, and nobody waits
    tasks       lists of tasks and batches, page by page
    keys        a web page with keys and tenant tokens, and what a browser asks before
    moving      dumps and snapshots, each server's in the other, and going on from there
    meaning     words and meaning together, with an embedder behind HTTP
"""
import argparse, base64, collections, csv, hashlib, hmac, http.client, http.server, io, itertools, json, math, random, re, shutil, sys, tempfile, threading, time, urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tasks"))
from compare import differences, untie
from engine import Engine
from lives import ABSENT, HIDDEN, TIMES

HEADERS = ("content-type", "access-control-allow-origin", "access-control-allow-methods", "access-control-allow-headers", "access-control-expose-headers", "access-control-max-age", "access-control-allow-credentials", "vary", "allow", "location")


def clean(value):
    if isinstance(value, dict):
        # What documents say may have any name.
        return {k: v if k in ("hits", "facetDistribution", "facetStats", "facetsByIndex", "fieldDistribution") else ("a time" if v is not None else None) if k in TIMES else clean(v)
                for k, v in value.items() if k not in HIDDEN and k not in ABSENT}
    return [clean(v) for v in value] if isinstance(value, list) else value


def digit(one, two):
    """Meilisearch reads some numbers with a mistake in the last digit, see not-tested.md."""
    if isinstance(one, str) and isinstance(two, str):
        one, two = (re.sub(r"</?\w+[^>]*>|__/?ais-highlight__", "", x) for x in (one, two))
    if isinstance(one, str) and isinstance(two, str) and re.fullmatch(r"-?\d+\.\d{10,}", one) and re.fullmatch(r"-?\d+\.\d{10,}", two):
        # As marked and cut fields have them.
        one, two = float(one), float(two)
    return isinstance(one, float) and isinstance(two, float) and abs(one - two) <= 1e-15 * max(abs(one), abs(two))


def level(real, ours, near):
    """Our hits in Meilisearch's order, as far as only the last bits of a score decide about it. They also decide who is left out at the
    beginning and the end of a page."""
    if not all(isinstance(h, dict) and "_rankingScore" in h for h in [*real, *ours]) or any(a["_rankingScore"] < b["_rankingScore"] for a, b in zip(ours, ours[1:])):
        return ours
    close, left, found = lambda a, b: abs(a["_rankingScore"] - b["_rankingScore"]) <= near, list(ours), []
    for hit in real:
        edge = close(hit, real[0]) or close(hit, real[-1])
        same = next((h for h in left if h["id"] == hit["id"]), None) or edge and next((h for h in left if close(h, hit) and all(h["id"] != x["id"] for x in real)), None)
        if not same or not close(same, hit):
            return ours
        left.remove(same)
        found.append(same if same["id"] == hit["id"] else hit)
    return found + left


class Server:
    def __init__(self, binary, folder, *options, key=None):
        self.binary, self.folder, self.options, self.key = binary, folder, options, key
        self.start()

    def start(self, *more):
        self.engine = Engine(self.binary, self.folder, "--experimental-allowed-ip-networks", "any", *(["--master-key", self.key] if self.key else []), *self.options, *more)
        self.connection = http.client.HTTPConnection("127.0.0.1", self.engine.port, timeout=120)

    def send(self, method, path, body=None, kind="application/json", key=None, headers=()):
        head = {**({"Content-Type": kind} if body is not None and kind else {}), **dict(headers)}
        if key or self.key and key != "":
            head["Authorization"] = f"Bearer {key or self.key}"
        data = body.encode() if isinstance(body, str) else body if body is None or isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        for again in (False, True):
            try:
                self.connection.request(method, path, data, head)
                answer = self.connection.getresponse()
                text = answer.read()
                break
            except (ConnectionError, http.client.HTTPException):
                self.connection.close()
                if again:
                    raise
        try:
            text = json.loads(text)
        except ValueError:
            text = text.decode(errors="replace")
        # Meilisearch puts lists in headers in any order, another one after each start.
        return answer.status, {name: ", ".join(sorted(re.split(", *", answer.getheader(name)), key=str.lower)) for name in HEADERS if answer.getheader(name)}, text

    def wait(self, uid):
        until = time.monotonic() + 120
        while (task := self.send("GET", f"/tasks/{uid}")[2])["status"] in ("enqueued", "processing"):
            if time.monotonic() > until:
                raise SystemExit(f"{self.binary}: task {uid} takes too long")
            time.sleep(0.005)
        return task


class Part:
    """Three servers and what's found out with them."""

    def __init__(self, options, name, key=None):
        self.name, self.options, self.r = name, options, random.Random(f"{options.seed} {name}")
        self.folder = Path(tempfile.mkdtemp())
        self.binaries = [options.meilisearch, options.meilisearch, options.sic]
        self.servers = [Server(b, f"{self.folder}/{n}", key=key) for n, b in zip(("a", "b", "sic"), self.binaries)]
        self.count, self.found, self.steps = collections.Counter(), [], []
        # How far scores may be apart: those of vectors are sums of 32-bit numbers, which each processor adds in an order of its own.
        self.near = 0
        self.new = (None, [])

    def ask(self, method, path, body=None, **more):
        """Compares one answer and gives Meilisearch's."""
        a, b, sic = self.servers
        get = lambda s: [clean(x) for x in s.send(method, path, body, **more)]
        real, ours = get(a), get(sic)
        self.count["asked"] += 1
        self.note(real)
        alone = re.fullmatch(r"/indexes/(\w+)/search", path) if method == "POST" and not self.near else None
        wide = lambda: clean(a.send(method, path, {**{k: v for k, v in body.items() if k not in ("page", "hitsPerPage")}, "offset": 0, "limit": 1000}, **more)[2]) if self.near and method == "POST" else None
        self.judge(real, ours, lambda: (get(b), get(a)), wide=wide, renewed=lambda: [get(s) for s in self.renewed(alone[1], a)] if alone else [], about={"method": method, "path": path, "body": body, **{k: str(v) for k, v in more.items()}})
        return real[2]

    def note(self, real):
        """Counts what Meilisearch answers, since servers that both find nothing or refuse everything agree too."""
        status, body = real[0], real[2]
        if status >= 400:
            self.count[f"refused with {status}"] += 1
        elif isinstance(body, dict):
            hits = [*body.get("hits", []), *(h for x in body.get("results", []) if isinstance(x, dict) for h in x.get("hits", []))]
            self.count["with hits"] += bool(hits)

    def renewed(self, uid, source):
        """A new Meilisearch and a new sic with the settings and documents that this index has now."""
        written = self.count["written"]
        state = (uid, written, id(source))
        if self.new[0] != state:
            for s in self.new[1]:
                s.engine.stop()
            settings, documents = source.send("GET", f"/indexes/{uid}/settings")[2], []
            while len(more := source.send("GET", f"/indexes/{uid}/documents?limit=500&offset={len(documents)}")[2]["results"]) == 500:
                documents += more
            documents += more
            key = source.send("GET", f"/indexes/{uid}")[2]["primaryKey"]
            servers = [Server(b, f"{self.folder}/new-{uid}-{written}-{i}", key=source.key) for i, b in enumerate(self.binaries[1:])]
            for s in servers:
                for method, path, body in (("PATCH", f"/indexes/{uid}/settings", settings), ("POST", f"/indexes/{uid}/documents?primaryKey={key}", documents)):
                    task = s.wait(s.send(method, path, body)[2]["taskUid"])
                    if task["status"] != "succeeded":
                        raise SystemExit(f"a new index refuses the same: {str(task)[:600]}")
            self.new = (state, servers)
        return self.new[1]

    def fit(self, real, ours):
        """Our answer, with Meilisearch's choice wherever equals can be chosen from."""
        if not isinstance(real, list) or len(real) != 3:
            return ours
        body = untie(real[2], ours[2])
        if self.near and "hits" in real[2] and "hits" in body:
            body = {**body, "hits": level(real[2]["hits"], body["hits"], self.near)}
        return [*ours[:2], body]

    def missed(self, real, ours, wide):
        """Whether Meilisearch only lacks hits that it finds itself when it's asked for a thousand. Its search for the nearest goes through a
        graph and can miss some, see not-tested.md."""
        if real[0] != 200 or ours[0] != 200 or not wide or {at.split("[")[1].split(".")[-1] for at, *_ in differences(real, ours, 1e-12)} != {"hits"}:
            return False
        hits, all_ = ours[2]["hits"], [h["id"] for h in wide["hits"]]
        first = all_.index(hits[0]["id"]) if hits and hits[0]["id"] in all_ else None
        return first is not None and not differences(wide["hits"][first : first + len(hits)], level(wide["hits"][first : first + len(hits)], hits, self.near), self.near)

    def judge(self, real, said, again, about, renewed=lambda: [], wide=lambda: None):
        ours = self.fit(real, said)
        differ = differences(real, ours, 1e-12)
        if not differ:
            self.count["same"] += 1
            return
        if self.near and all(re.search(r"(_rankingScore|\.(similarity|score|weightedRankingScore))$", at) and isinstance(x, float) and isinstance(y, float) and abs(x - y) <= self.near for at, x, y in differ):
            self.count["the last bit of a score"] += 1
            return
        if all(digit(x, y) for _, x, y in differ):
            self.count["last digit of a number"] += 1
            return
        others, new = again(), []
        if any(differences(real, other, 1e-12) for other in others):
            kind = "Meilisearch wavers"
        elif (new := renewed()) and not differences(new[0], self.fit(new[0], said), 1e-12):
            # It keeps some of what words once began with, see not-tested.md.
            kind = "Meilisearch right only in a new index"
        elif self.missed(real, ours, wide()):
            kind = "Meilisearch misses one of the nearest"
        else:
            kind = "DIFFERENT"
        differ = [d for d in differ if not digit(d[1], d[2])]
        self.count[kind] += 1
        self.found.append({"part": self.name, "kind": kind, "asked": about, "differ": [[at, str(x)[:300], str(y)[:300]] for at, x, y in differ[:12]], "places": len(differ), "real": str(real)[:6000], "sic": str(ours)[:6000],
                           **({"a new sic says the same": not differences(new[1], self.fit(new[1], said), 1e-12), "a new Meilisearch and a new sic": [[at, str(x)[:200], str(y)[:200]] for at, x, y in differences(new[0], self.fit(new[0], new[1]), 1e-12)[:6]]} if new else {})})

    def write(self, method, path, body=None, wait=True, sure=False, **more):
        """Sends a write to all, and compares the task it becomes. Without wait only its number counts. If it's sure, Meilisearch has to do it."""
        self.steps.append((method, path, body, more))
        answers = [s.send(method, path, body, **more) for s in self.servers]
        if wait and all(isinstance(a[2], dict) and "taskUid" in a[2] for a in answers):
            tasks = [clean(s.wait(a[2]["taskUid"])) for s, a in zip(self.servers, answers)]
        else:
            tasks = [None] * 3
        real, other, ours = [[a[0], clean(a[1]), clean(a[2]), t] for a, t in zip(answers, tasks)]
        self.count["written"] += 1
        if tasks[0]:
            self.count[f"tasks {tasks[0]['status']}"] += 1
        if sure and (not tasks[0] or tasks[0]["status"] != "succeeded"):
            raise SystemExit(f"{self.name}: Meilisearch didn't do {method} {path}: {str(real)[:600]}")
        self.judge(real, ours, lambda: (other,), {"method": method, "path": path, "body": str(body)[:1500], **{k: str(v) for k, v in more.items()}})
        return answers[0][2]

    def settle(self):
        """Waits until nobody has anything to do."""
        for s in self.servers:
            until = time.monotonic() + 300
            while s.send("GET", "/tasks?statuses=enqueued,processing&limit=1")[2]["total"]:
                if time.monotonic() > until:
                    raise SystemExit(f"{s.binary} has tasks left")
                time.sleep(0.02)

    def everything(self, uid):
        """All documents, settings and statistics of an index."""
        for offset in range(0, 200_000, 500):
            if len(self.ask("GET", f"/indexes/{uid}/documents?limit=500&offset={offset}").get("results", ())) < 500:
                break
        for path in ("settings", "stats", ""):
            self.ask("GET", f"/indexes/{uid}/{path}".rstrip("/"))

    def end(self):
        for s in [*self.servers, *self.new[1]]:
            if broken := s.engine.log().count("\n  #0 "):
                self.count[f"BREAKDOWNS of {s.binary.name}"] += broken
                print(s.engine.breakdown()[-5000:], flush=True)
            s.engine.stop()
        shutil.rmtree(self.folder, ignore_errors=True)


# What people have, and what they type


def misspelt(word, r):
    if len(word) < 4:
        return word
    i = r.randrange(1, len(word) - 1)
    return r.choice([word[:i] + word[i + 1:], word[:i] + word[i + 1] + word[i] + word[i + 2:], word[:i] + r.choice("aeiorst") + word[i + 1:], word[:i] + word[i] + word[i:]])


def typed(text, r):
    """What somebody types who looks for this text."""
    text = str(text)
    if r.random() < .05:
        return text[:60]
    words = text.split()
    if not words:
        return ""
    if max(map(len, words)) > 25 or re.search(r"[\u0e00-\u0eff\u3040-\u30ff\u4e00-\u9fff]", text):
        # Without spaces between the words.
        dense = r.choice(words) if len(words) > 1 else text
        i = r.randrange(len(dense))
        return dense[i:i + r.randint(1, 7)]
    n = min(r.choice([1, 1, 2, 2, 3, 4, 6]), len(words))
    i = r.randrange(len(words) - n + 1)
    asked = words[i:i + n] if r.random() < .7 else r.sample(words, n)
    if r.random() < .25:
        j = r.randrange(n)
        asked[j] = misspelt(asked[j], r)
    if r.random() < .08 and n > 1:
        asked[:2] = [asked[0] + asked[1]]
    if r.random() < .08 and n > 1:
        asked = ['"' + " ".join(asked[:2]) + '"', *asked[2:]]
    if r.random() < .05:
        asked[-1] = "-" + asked[-1]
    if r.random() < .4:
        asked[-1] = asked[-1][:r.randint(1, len(asked[-1]))]
    q = " ".join(asked) + (" " if r.random() < .15 else "")
    return r.choice([q, q, q.lower(), q.upper() if r.random() < .2 else q])


def shown(r):
    """What else a search on a page asks for."""
    return r.choice([
        {}, {}, {"limit": 50}, {"showRankingScore": True}, {"showRankingScoreDetails": True}, {"hitsPerPage": 12, "page": r.randint(1, 4)}, {"offset": 20, "limit": 20},
        {"attributesToHighlight": ["*"]}, {"attributesToHighlight": ["*"], "highlightPreTag": "__ais-highlight__", "highlightPostTag": "__/ais-highlight__", "attributesToCrop": ["*:12"]},
        {"attributesToCrop": ["*"], "cropLength": r.choice([5, 10, 30])}, {"showMatchesPosition": True}, {"matchingStrategy": r.choice(["all", "frequency", "last"])},
        {"rankingScoreThreshold": r.choice([.2, .5, .8])}, {"attributesToRetrieve": ["id", "title"]}])


BRANDS = "Acme|Bosch|L'Oréal|Nike|Adidas|H&M|Levi's|Søstrene Grene|Müller|3M|IKEA|Philips|Le Creuset|Dr. Martens|Samsung|Apple|Sony|No Name|Zara|Under Armour".split("|")
THINGS = "running shoes|t-shirt|T Shirt|espresso machine|USB-C cable|wireless headphones|denim jacket|water bottle|coffee beans|desk lamp|laptop stand|yoga mat|crème brûlée torch|wi-fi router|bluetooth speaker|kids' bicycle|hiking boots|phone case|LED bulb|ski goggles|blue jeans|cast iron pan|office chair|toothbrush".split("|")
COLORS = "black|white|navy blue|red|green|grey|rosé|off-white|multicolour".split("|")
KINDS = {"Clothing": ["Shoes", "Tops", "Trousers"], "Home & Kitchen": ["Coffee", "Lighting", "Cookware"], "Electronics": ["Audio", "Cables", "Phones"], "Sport": ["Outdoor", "Winter", "Fitness"]}
SIZES = ["XS", "S", "M", "L", "XL", "36", "37.5", "42", "10 oz", "1,5 l", '27"', "2 x 4 m"]


def product(i, r):
    kind = r.choice(list(KINDS))
    inner = r.choice(KINDS[kind])
    brand, thing, color = r.choice(BRANDS), r.choice(THINGS), r.choice(COLORS)
    price = round(r.choice([r.uniform(1, 40), r.uniform(20, 400), r.randint(1, 99) + .99]), 2)
    one = {
        "id": i, "group": f"G{i // 4}", "sku": f"{brand[:2].upper()}-{1000 + i}-{color[0].upper()}{r.randint(1, 9)}", "ean": str(4_000_000_000_000 + i * 7919),
        "title": f"{brand} {thing} {r.choice(['', color, 'Pro', '2.0', 'XL', 'for women', 'Edition ' + str(r.randint(2019, 2027))])}".strip(), "brand": brand, "color": color,
        "description": " ".join(r.choice([f"{thing.capitalize()} in {color}, size {r.choice(SIZES)}.", f"Our best {inner.lower()} yet!", "Free returns within 30 days.", f"Works with {r.choice(BRANDS)} and {r.choice(BRANDS)}.", "100% cotton; wash at 40°.", "Made in Italy.", f"Weighs {r.randint(100, 2000)} g."]) for _ in range(r.randint(1, 6))),
        "categories": {"lvl0": kind, "lvl1": f"{kind} > {inner}"}, "tags": r.sample(["sale", "new", "eco", "gift", "bestseller"], r.randint(0, 3)),
        "price": price, "stock": r.choice([0, 0, r.randint(1, 500)]), "available": r.random() < .8, "rating": r.choice([None, round(r.uniform(1, 5), 1)]), "reviews": int(r.paretovariate(.7)),
        "released": r.randint(1_500_000_000, 1_790_000_000), "variants": [{"size": s, "price": round(price + r.randint(0, 5), 2), "stock": r.randint(0, 9)} for s in r.sample(SIZES, r.randint(0, 4))],
    }
    if r.random() < .3:
        one["sale_price"] = round(price * .8, 2)
    if r.random() < .5:
        one["_geo"] = {"lat": round(r.uniform(36, 60), 4), "lng": round(r.uniform(-9, 25), 4)}
    return one


SHOP = {
    "searchableAttributes": ["title", "brand", "sku", "ean", "categories", "tags", "description", "variants.size"],
    "filterableAttributes": ["brand", "color", "categories.lvl0", "categories.lvl1", "tags", "price", "stock", "available", "rating", "variants.size", "variants.price", "released", "group", "_geo", "sale_price"],
    "sortableAttributes": ["price", "rating", "reviews", "released", "title", "_geo"], "distinctAttribute": "group",
    "rankingRules": ["words", "typo", "proximity", "attribute", "sort", "exactness", "reviews:desc"],
    "synonyms": {"sneakers": ["running shoes"], "tee": ["t-shirt", "t shirt"], "navy": ["navy blue"], "headset": ["headphones"]}, "stopWords": ["the", "for", "in", "with"],
    "typoTolerance": {"disableOnAttributes": ["sku", "ean"], "disableOnWords": ["bosch"]}, "faceting": {"maxValuesPerFacet": 20, "sortFacetValuesBy": {"*": "count", "variants.size": "alpha"}}, "pagination": {"maxTotalHits": 3000},
}


def wish(r):
    """A filter that a page of a shop makes."""
    some = [f'brand = "{r.choice(BRANDS)}"', [f'brand = "{b}"' for b in r.sample(BRANDS, 3)], f'"categories.lvl0" = "{r.choice(list(KINDS))}"', f"price {r.randint(1, 50)} TO {r.randint(50, 400)}", "available = true", "stock > 0", "rating >= 4",
            f'tags IN [{", ".join(r.sample(["sale", "new", "eco", "gift"], 2))}]', "sale_price EXISTS", "rating IS NOT NULL", "tags IS EMPTY", f'variants.size = "{r.choice(["M", "42", "10 oz"])}"', f"_geoRadius({r.randint(40, 55)}, {r.randint(0, 15)}, 400000)", f'NOT color = "{r.choice(COLORS)}"', f'price = {r.randint(1, 99)}.99', 'brand STARTS WITH "L"']
    chosen = r.sample(some, r.randint(1, 3))
    return chosen if r.random() < .6 else " AND ".join(f"({' OR '.join(c)})" if isinstance(c, list) else c for c in chosen)


def visit(products, r):
    p = r.choice(products)
    q = r.choice([typed(p["title"], r), typed(p["title"], r), typed(p["title"], r), typed(p["description"], r), p["sku"], p["sku"].lower()[:7], p["ean"], p["ean"][-6:], p["brand"].lower(), "sneakers", "tee " + p["color"], "", p["title"].replace("-", " "), p["title"].replace(" ", "-")])
    body = {"q": q, **shown(r)}
    if r.random() < .5:
        body["filter"] = wish(r)
    if r.random() < .5:
        body["facets"] = r.choice([["*"], ["brand", "color", "price"], ["categories.lvl0", "categories.lvl1", "rating"], ["variants.size", "tags"]])
    if r.random() < .3:
        body["sort"] = r.choice([["price:asc"], ["price:desc"], ["rating:desc", "price:asc"], ["released:desc"], ["title:asc"], ["_geoPoint(48.85, 2.35):asc"]])
    return body


def works(options, count=None):
    with open(options.papers) as lines:
        return [json.loads(line) for line in itertools.islice(lines, count)]


# The ten


def languages(options):
    p = Part(options, "languages")
    r, kept = p.r, collections.defaultdict(list)
    for w in works(options):
        if w.get("title") and len(kept[w.get("language")]) < 250:
            kept[w.get("language")].append({"id": w["id"], "language": w.get("language"), "title": w["title"], "abstract": (w.get("abstract") or "")[:3000], "keywords": [k["display_name"] for k in w.get("keywords") or []]})
    documents = [d for some in kept.values() for d in some]
    r.shuffle(documents)
    print("languages:", {k: len(v) for k, v in kept.items()}, flush=True)
    for i in range(0, len(documents), 1000):
        p.write("POST", "/indexes/world/documents", documents[i:i + 1000], sure=True)
    for language, some in kept.items():
        for _ in range(min(200, 20 * len(some))):
            d = r.choice(some)
            p.ask("POST", "/indexes/world/search", {"q": typed(d["title"] if r.random() < .6 or not d["abstract"] else d["abstract"], r), **shown(r)})
    p.write("PATCH", "/indexes/world/settings", {"filterableAttributes": ["language", "keywords"], "sortableAttributes": ["title"]})
    for language, some in kept.items():
        for _ in range(30):
            p.ask("POST", "/indexes/world/search", {"q": typed(r.choice(some)["title"], r), **shown(r), "filter": f'language = "{language}"', "facets": ["language", "keywords"], **r.choice([{}, {"sort": ["title:asc"]}])})
            if key := (r.choice(some)["keywords"] or [""])[0]:
                p.ask("POST", "/indexes/world/facet-search", {"facetName": "keywords", "facetQuery": key[:r.randint(1, 9)]})
    p.everything("world")
    return p


def disjunctive(body, r):
    """What InstantSearch sends for one page: the hits, and the counts of each chosen facet as if it weren't chosen."""
    chosen = {"brand": r.sample(BRANDS, 2), "color": [r.choice(COLORS)]}
    parts = {k: [f'"{k}"="{v}"' for v in vs] for k, vs in chosen.items()}
    base = {"indexUid": "shop", "q": body["q"], "attributesToHighlight": ["*"], "highlightPreTag": "__ais-highlight__", "highlightPostTag": "__/ais-highlight__"}
    return {"queries": [{**base, "facets": ["brand", "color", "price"], "filter": list(parts.values()), "limit": 21, "offset": 0}, *({**base, "facets": [k], "filter": [v for n, v in parts.items() if n != k], "limit": 0, "offset": 0} for k in parts)]}


def shop(options):
    p = Part(options, "shop")
    r = p.r
    products = [product(i, r) for i in range(4000)]
    p.write("PATCH", "/indexes/shop/settings", SHOP)
    for i in range(0, len(products), 1000):
        p.write("POST", "/indexes/shop/documents", products[i:i + 1000], sure=True)
    # Another way round: everything as it comes, and the settings when the shop finds that it needs them.
    p.write("POST", "/indexes/late/documents", products[:2000])
    p.write("PUT", "/indexes/late/settings/filterable-attributes", ["brand", "color", "price", "tags", "rating", "categories", "variants", "available", "stock", "sale_price", "_geo"])
    p.write("PUT", "/indexes/late/settings/sortable-attributes", ["price", "rating", "released", "title", "_geo"])

    def look(n):
        for _ in range(n):
            body = visit(products, r)
            p.ask("POST", f"/indexes/{r.choice(['shop', 'shop', 'late'])}/search", body)
            if r.random() < .2:
                p.ask("POST", "/multi-search", disjunctive(body, r))
            if r.random() < .1:
                p.ask("POST", "/indexes/shop/facet-search", {"facetName": r.choice(["brand", "categories.lvl1", "tags"]), "facetQuery": r.choice(BRANDS)[:r.randint(0, 5)], "q": body["q"], "filter": body.get("filter", [])})

    look(1200)
    for _ in range(6):
        some = r.sample(products, 200)
        p.write("PUT", "/indexes/shop/documents", [{"id": x["id"], "stock": r.randint(0, 5), "price": round(x["price"] * r.uniform(.7, 1.2), 2)} for x in some])
        p.write("POST", "/indexes/shop/documents", [product(x["id"], r) for x in some[:30]])
        p.write("POST", "/indexes/shop/documents/delete-batch", [x["id"] for x in some[:10]])
        look(120)
    p.write("POST", "/indexes/shop/documents/delete", {"filter": "stock = 0 AND available = false"})
    p.write("PATCH", "/indexes/shop/settings", {"synonyms": {"kettle": ["espresso machine"]}, "distinctAttribute": None, "stopWords": []})
    look(300)
    p.everything("shop")
    return p


def papers(options):
    p = Part(options, "papers")
    r, some = p.r, works(options, 2500)
    for i in range(0, len(some), 500):
        p.write("POST", "/indexes/papers/documents?primaryKey=id", some[i:i + 500], sure=True)

    def look(n, more):
        for _ in range(n):
            w = r.choice(some)
            names = [a["author"]["display_name"] for a in w.get("authorships") or [] if (a.get("author") or {}).get("display_name")]
            q = r.choice([typed(w.get("title") or "", r), typed(w.get("abstract") or "", r), r.choice(names or [""]), w.get("doi") or "", w["id"], str(w.get("publication_year"))])
            p.ask("POST", "/indexes/papers/search", {"q": q, **shown(r), **more(r)})
    look(400, lambda r: {})
    fields = ["publication_year", "type", "language", "open_access.is_oa", "primary_topic.field.display_name", "authorships.author.display_name", "authorships.institutions.country_code", "cited_by_count", "publication_date", "is_retracted"]
    p.write("PATCH", "/indexes/papers/settings", {"filterableAttributes": fields, "sortableAttributes": ["cited_by_count", "publication_date", "title"]})
    look(500, lambda r: {"facets": r.choice([["*"], fields[:4], fields[4:7]]), **r.choice([{}, {"filter": r.choice(["publication_year >= 2015", "open_access.is_oa = true AND cited_by_count > 5", 'authorships.institutions.country_code IN ["US", "DE", "ID"]', 'publication_date > "2020-01-01"', "NOT language = en", "is_retracted = false"])}]), **r.choice([{}, {"sort": ["cited_by_count:desc"]}, {"sort": ["publication_date:desc", "title:asc"]}])})
    p.write("PATCH", "/indexes/papers/settings", {"searchableAttributes": ["title", "abstract", "authorships.author.display_name"], "displayedAttributes": ["id", "title", "abstract", "publication_year", "authorships"]})
    look(300, lambda r: r.choice([{}, {"attributesToSearchOn": ["title"]}, {"attributesToSearchOn": ["authorships.author.display_name"]}]))
    for path in ("fields=id,title&limit=100", "filter=publication_year%20%3E%202020&limit=50", "ids=" + ",".join(w["id"] for w in some[:5]), "sort=cited_by_count:desc&limit=30&fields=id,cited_by_count"):
        p.ask("GET", f"/indexes/papers/documents?{path}")
    for w in some[:50]:
        p.ask("GET", f"/indexes/papers/documents/{w['id']}?fields=id,title,authorships")
    p.ask("POST", "/indexes/papers/fields", {})
    p.everything("papers")
    return p


def fill(p, options):
    """Four indexes as one application has them."""
    r = p.r
    products = [product(i, r) for i in range(1500)]
    some = [{"id": w["id"], "title": w["title"], "abstract": (w.get("abstract") or "")[:2000], "year": w.get("publication_year"), "kind": w.get("type"), "language": w.get("language")} for w in works(options, 2500) if w.get("title")]
    people = list({a["author"]["id"].rsplit("/", 1)[-1]: {"key": a["author"]["id"].rsplit("/", 1)[-1], "name": a["author"]["display_name"], "country": (a.get("countries") or [None])[0]} for w in works(options, 1500) for a in w.get("authorships") or [] if (a.get("author") or {}).get("id")}.values())[:4000]
    help_ = [{"slug": f"page-{i}", "title": f"How do I return {t}?", "body": f"Send your {t} back within {i + 7} days. The {b} warranty lasts {i % 5 + 1} years."} for i, (t, b) in enumerate(itertools.product(THINGS, BRANDS[:8]))]
    p.write("PATCH", "/indexes/shop/settings", SHOP)
    p.write("POST", "/indexes/shop/documents", products, sure=True)
    p.write("POST", "/indexes", {"uid": "articles", "primaryKey": "id"})
    p.write("PATCH", "/indexes/articles/settings", {"filterableAttributes": ["year", "kind", "language"], "sortableAttributes": ["year"]})
    p.write("POST", "/indexes/articles/documents", some, sure=True)
    p.write("POST", "/indexes/people/documents?primaryKey=key", people, sure=True)
    p.write("PATCH", "/indexes/people/settings", {"filterableAttributes": ["country"]})
    p.write("POST", "/indexes/help/documents?primaryKey=slug", "\n".join(json.dumps(d) for d in help_), kind="application/x-ndjson", sure=True)
    texts = {"shop": [x["title"] for x in products], "articles": [x["title"] for x in some], "people": [x["name"] for x in people], "help": [x["title"] for x in help_]}
    return products, texts


def together(p, products, texts, n, key=None):
    r = p.r
    for _ in range(n):
        q = typed(r.choice(texts[r.choice(list(texts))]), r)
        queries = []
        for uid in r.sample(list(texts), r.randint(1, len(texts))):
            one = {"indexUid": uid, "q": q}
            if uid == "shop" and r.random() < .5:
                one["filter"] = wish(r)
            if uid == "articles" and r.random() < .5:
                one["filter"] = "year > 2010"
            queries.append(one)
        if r.random() < .4:
            p.ask("POST", "/multi-search", {"queries": [{**one, **shown(r)} for one in queries]}, key=key)
            continue
        federation = r.choice([{}, {}, {"limit": 30, "offset": r.choice([0, 10])}, {"page": r.randint(1, 3), "hitsPerPage": 8}])
        if r.random() < .4:
            federation = {**federation, "facetsByIndex": {one["indexUid"]: {"shop": ["brand", "color", "price"], "articles": ["year", "kind"], "people": ["country"], "help": None}[one["indexUid"]] for one in queries}, **r.choice([{}, {"mergeFacets": {}}])}
        for one in queries:
            if r.random() < .4:
                one["federationOptions"] = {"weight": r.choice([.3, .9, 1.5, 2])}
            one.update(r.choice([{}, {}, {"showRankingScore": True}, {"attributesToHighlight": ["title", "name"]}, {"attributesToCrop": ["abstract:8", "body:5"]}]))
        p.ask("POST", "/multi-search", {"federation": federation, "queries": queries}, key=key)


def several(options):
    p = Part(options, "several")
    products, texts = fill(p, options)
    together(p, products, texts, 900)
    p.write("POST", "/indexes", {"uid": "next", "primaryKey": "id"})
    p.write("POST", "/indexes/next/documents", products[:300])
    p.write("POST", "/swap-indexes", [{"indexes": ["shop", "next"]}])
    for path in ("/indexes", "/indexes?limit=2&offset=1", "/stats", "/health"):
        p.ask("GET", path)
    together(p, products, texts, 200)
    p.write("DELETE", "/indexes/next")
    together(p, products, texts, 100)
    return p


def table(p, products):
    """The products as some program exports them."""
    r = p.r
    names = ["title", "sku", "price", "stock", "available", "description", "ean", "tags", "rating"]
    r.shuffle(names)
    names.insert(r.randrange(len(names)), "id")
    kinds = {"price": r.choice([":number", ":number", ""]), "stock": r.choice([":number", ""]), "available": r.choice([":boolean", ""]), "title": r.choice(["", ":string"]), "rating": r.choice([":number", ""])}
    mark, comma, out = r.choice([",", ",", ";", "\t", "|"]), r.random() < .06, io.StringIO()
    write = csv.writer(out, delimiter=mark, quoting=r.choice([csv.QUOTE_MINIMAL, csv.QUOTE_ALL, csv.QUOTE_NONNUMERIC]), lineterminator=r.choice(["\n", "\r\n"]))
    write.writerow([n + kinds.get(n, "") for n in names])
    for x in products:
        row = {**x, "tags": ", ".join(x["tags"]), "available": r.choice(["true", "false"]), "rating": x["rating"] if x["rating"] is not None else "", "description": x["description"].replace(". ", r.choice([".\n", '. "', ". "])), "price": str(x["price"]).replace(".", ",") if comma else x["price"]}
        if r.random() < .01:
            row["title"] = r.choice([" leading space", "", "007", "=SUM(A1)", "null", "a,b;c|d", "1e5", "NaN"])
        write.writerow([row[n] for n in names])
    text = out.getvalue()
    if r.random() < .25:
        text = r.choice(["\ufeff" + text, text.rstrip(), text + "\n\n", text.replace("true", "TRUE"), text.replace("id", "id:number", 1), text + mark.join("1" * 3) + "\n", text.replace("sku", "title", 1), text.replace("false", "0"), text.replace("false", "")])
    return text, mark


def csvs(options):
    p = Part(options, "csv")
    r, products = p.r, [product(i, p.r) for i in range(3000)]
    p.write("PATCH", "/indexes/t/settings", {"filterableAttributes": ["price", "stock", "available", "rating", "tags"], "sortableAttributes": ["price"]})
    for i in range(220):
        text, mark = table(p, products if i == 0 else r.sample(products, r.choice([1, 3, 10, 40])))
        path = r.choice(["/indexes/t/documents", "/indexes/t/documents?primaryKey=id", f"/indexes/n{i}/documents"])
        if mark != "," or r.random() < .2:
            path += ("&" if "?" in path else "?") + "csvDelimiter=" + urllib.parse.quote(mark if r.random() < .97 else ",")
        p.write(r.choice(["POST", "PUT"]), path, text, kind=r.choice(["text/csv", "text/csv", "text/csv; charset=utf-8"]))
        uid = path.split("/")[2]
        p.ask("GET", f"/indexes/{uid}/documents?limit=50")
        for _ in range(4):
            p.ask("POST", f"/indexes/{uid}/search", {"q": typed(r.choice(products)["title"], r), **shown(r), **({"filter": r.choice(["price > 20", "available = true", 'available = "true"', "stock = 0", "rating IS NULL", 'rating = ""', "price < 20 AND stock > 3"]), "facets": ["available", "stock"]} if uid == "t" else {})})
    p.everything("t")
    return p


def rush(p, options, rounds):
    """Uploads, changes and settings, one right after the other, without waiting."""
    r = p.r
    products, uid = [product(i, r) for i in range(3000)], "rush"
    p.write("POST", f"/indexes/{uid}/documents", products[:200], wait=False)
    for i in range(rounds):
        kind = r.random()
        if kind < .5:
            some = products[r.randrange(2800):][:200] if r.random() < .5 else r.sample(products, 60)
            p.write("POST", f"/indexes/{uid}/documents", some, wait=False)
        elif kind < .7:
            p.write("PUT", f"/indexes/{uid}/documents", [{"id": x["id"], "stock": r.randint(0, 99), "note": f"seen {i}"} for x in r.sample(products, 80)], wait=False)
        elif kind < .78:
            p.write("POST", f"/indexes/{uid}/documents/delete-batch", [x["id"] for x in r.sample(products, 40)], wait=False)
        elif kind < .82:
            p.write("POST", f"/indexes/{uid}/documents/delete", {"filter": r.choice(["stock = 7", 'brand = "3M"'])}, wait=False)
        else:
            p.write("PATCH", f"/indexes/{uid}/settings", r.choice([
                {"filterableAttributes": ["brand", "stock", "price", "color"]}, {"filterableAttributes": ["brand", "stock", "price", "tags"], "sortableAttributes": ["price"]}, {"searchableAttributes": ["title", "description"]}, {"searchableAttributes": ["*"]},
                {"stopWords": ["the", "in"]}, {"synonyms": {"tee": ["t-shirt"]}}, {"sortableAttributes": ["price", "rating"]}, {"rankingRules": ["words", "sort", "typo", "proximity", "attribute", "exactness"]}, {"typoTolerance": {"minWordSizeForTypos": {"oneTypo": 4}}}, {"distinctAttribute": r.choice(["group", None])}]), wait=False)
    p.settle()
    return products


def hurry(options):
    """The same requests go to one more Meilisearch, which gets each only when it's done with the one before. That's what has to come out.
    It still keeps some of what words once began with, see not-tested.md, so a new one with the same documents is asked where it differs from sic."""
    p = Part(options, "hurry")
    calm = Server(options.meilisearch, f"{p.folder}/calm")

    def all_(s):
        found = [d for o in range(0, 4000, 1000) for d in s.send("GET", f"/indexes/rush/documents?limit=1000&offset={o}")[2]["results"]]
        return [sorted(found, key=lambda d: d["id"])]

    def both(get, about):
        p.count["asked"] += 1
        right = get(calm)
        p.count["Meilisearch in a hurry not as when it's waited for"] += bool(differences(right, get(p.servers[0]), 1e-12))
        p.judge(right, get(p.servers[2]), lambda: (), about, renewed=lambda: [get(s) for s in p.renewed("rush", calm)] if "body" in about else [])

    def loose(body):
        """A search without the order of equally good hits, which goes by how tasks fell into batches."""
        def get(s):
            status, _, answer = s.send("POST", "/indexes/rush/search", {**body, "showRankingScore": True, "limit": 1000})
            answer = clean(answer)
            if status == 200 and distinct:
                # Which one of a group is shown goes by the order of the documents, too.
                answer = {"hits": [{"id": h.get(distinct, h["id"]), "_rankingScore": h["_rankingScore"]} for h in answer["hits"]], "estimatedTotalHits": answer["estimatedTotalHits"]}
            if status == 200:
                hits = answer["hits"]
                if len(hits) == 1000:
                    # Of the last ones there may be more that are as good.
                    hits = [h for h in hits if h["_rankingScore"] > hits[-1]["_rankingScore"] + 1e-9]
                answer["hits"] = sorted(hits, key=lambda h: (-round(h["_rankingScore"], 9), str(h["id"])))
            return [status, {}, answer]
        return get
    for turn in range(6):
        p.steps = []
        products = rush(p, options, 50)
        states = []
        for method, path, body, more in p.steps:
            states.append(calm.wait(calm.send(method, path, body, **more)[2]["taskUid"])["status"])
        distinct = calm.send("GET", "/indexes/rush/settings/distinct-attribute")[2]
        both(all_, {"what": f"all documents after round {turn}", "tasks": len(states), "failed": states.count("failed")})
        both(lambda s: [clean(s.send("GET", f"/tasks?limit={len(states)}")[2]["results"][k]["status"]) for k in range(len(states))], {"what": "how the tasks ended"})
        for path in ("settings", "stats"):
            both(lambda s: list(map(clean, s.send("GET", f"/indexes/rush/{path}"))), {"what": path})
        for _ in range(80):
            body = {k: v for k, v in visit(products, p.r).items() if k in ("q", "facets", "matchingStrategy", "attributesToHighlight", "highlightPreTag", "highlightPostTag")}
            body = {**body, **({"filter": p.r.choice(["stock > 50", 'brand = "3M"', "price < 20", "stock = 7"])} if p.r.random() < .5 else {}), **({"facets": ["brand", "stock"]} if "facets" in body else {})}
            both(loose(body), {"body": body})
    p.servers.append(calm)
    return p


def tasks(options):
    p = Part(options, "tasks")
    r, products = p.r, [product(i, p.r) for i in range(400)]
    begin = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
    for i in range(70):
        uid = r.choice(["a", "b", "c"])
        r.choice([
            lambda: p.write("POST", f"/indexes/{uid}/documents", r.sample(products, 5)), lambda: p.write("POST", f"/indexes/{uid}/documents?customMetadata=import-{i}", r.sample(products, 5)), lambda: p.write("PUT", f"/indexes/{uid}/documents", [{"id": 1, "x": i}]),
            lambda: p.write("PATCH", f"/indexes/{uid}/settings", {"stopWords": [f"w{i}"]}), lambda: p.write("DELETE", f"/indexes/{uid}/documents/{r.randrange(400)}"), lambda: p.write("POST", f"/indexes/{uid}/documents", [{"no": "id here"}]),
            lambda: p.write("POST", f"/indexes/{uid}/documents", [{"id": "not valid!"}]), lambda: p.write("POST", "/indexes", {"uid": uid}), lambda: p.write("DELETE", "/indexes/nowhere"), lambda: p.write("POST", "/swap-indexes", [{"indexes": ["a", "b"]}]),
            lambda: p.write("POST", f"/indexes/{uid}/documents/delete", {"filter": "price > 5"}), lambda: p.write("PATCH", f"/indexes/{uid}", {"primaryKey": "sku"})])()

    def look():
        newest = p.ask("GET", "/tasks?limit=1")["results"][0]["uid"]
        for route in ("tasks", "batches"):
            at = None
            while True:
                page = p.ask("GET", f"/{route}?limit=7" + (f"&from={at}" if at is not None else ""))
                if (at := page["next"]) is None:
                    break
            for _ in range(130):
                asked = r.sample([
                    ("statuses", r.choice(["succeeded", "failed", "failed,canceled", "enqueued", "processing"])), ("types", r.choice(["documentAdditionOrUpdate", "settingsUpdate,indexCreation", "documentDeletion", "indexSwap", "taskDeletion,taskCancelation"])),
                    ("indexUids", r.choice(["a", "a,b", "nowhere", "c"])), ("uids", ",".join(str(r.randint(0, newest + 2)) for _ in range(4))), ("reverse", r.choice(["true", "false"])), ("from", str(r.randint(0, newest + 3))), ("limit", str(r.choice([0, 1, 5, 200]))),
                    ("afterEnqueuedAt", begin), ("beforeFinishedAt", begin), ("batchUids", str(r.randint(0, newest))), ("canceledBy", str(r.randint(0, newest)))], r.randint(1, 3))
                p.ask("GET", f"/{route}?" + urllib.parse.urlencode(asked))
            for i in range(newest + 2):
                p.ask("GET", f"/{route}/{i}")
        p.ask("GET", "/stats")
    look()
    p.write("DELETE", "/tasks?statuses=failed")
    p.write("DELETE", "/tasks?types=settingsUpdate&indexUids=a")
    p.write("POST", "/tasks/cancel?statuses=enqueued,processing")
    p.write("POST", "/tasks/cancel")
    p.write("DELETE", "/tasks")
    look()
    return p


def token(key, uid, rules, exp=None, alg="HS256"):
    part = lambda x: base64.urlsafe_b64encode(json.dumps(x, separators=(",", ":")).encode()).rstrip(b"=")
    head = part({"alg": alg, "typ": "JWT"}) + b"." + part({"searchRules": rules, "apiKeyUid": uid, **({"exp": exp} if exp else {})})
    return (head + b"." + base64.urlsafe_b64encode(hmac.new(key.encode(), head, getattr(hashlib, "sha" + alg[2:])).digest()).rstrip(b"=")).decode()


def keys(options):
    p = Part(options, "keys", key="a-master-key-of-the-owner")
    r = p.r
    products, texts = fill(p, options)
    listed = [s.send("GET", "/keys")[2]["results"] for s in p.servers]
    plain = [[{k: v for k, v in key.items() if k not in ("key", "uid", *TIMES)} for key in some] for some in listed]
    p.count["asked"] += 1
    p.judge([plain[0]], [plain[2]], lambda: ([plain[1]],), {"what": "the keys that are there from the start"})
    made, now = [], int(time.time())
    for i, body in enumerate([
            {"name": "web", "actions": ["search"], "indexes": ["*"], "expiresAt": None}, {"name": "shop only", "actions": ["search", "documents.get"], "indexes": ["shop"], "expiresAt": "2030-01-01"}, {"actions": ["*"], "indexes": ["art*"], "expiresAt": "2031-05-05T10:00:00Z"},
            {"description": "import", "actions": ["documents.*", "tasks.get", "indexes.create"], "indexes": ["shop", "new"], "expiresAt": None}, {"actions": ["settings.get", "stats.get", "version"], "indexes": ["*"], "expiresAt": None}, {"actions": ["search"], "indexes": ["shop"], "expiresAt": "2001-01-01"}, {"actions": ["fly"], "indexes": ["*"], "expiresAt": None}]):
        answers = [s.send("POST", "/keys", {**body, "uid": f"6062abda-a5aa-4414-ac91-ecd7944c0f8{i}"}) for s in p.servers]
        p.count["asked"] += 1
        real, other, ours = [[a[0], a[1], clean(a[2])] for a in answers]
        p.judge(real, ours, lambda: (other,), {"what": "a new key", "body": body})
        if answers[0][0] == 201:
            made.append(answers[0][2])
    paths = [("GET", "/indexes", None), ("GET", "/keys?limit=0", None), ("GET", "/stats", None), ("GET", "/tasks?limit=3", None), ("GET", "/indexes/shop/documents?limit=2", None), ("GET", "/indexes/articles/settings", None), ("GET", "/version", None), ("GET", "/health", None),
             ("POST", "/indexes/shop/search", {"q": "shoes"}), ("GET", "/indexes/articles/search?q=water", None), ("POST", "/indexes/nowhere/search", {"q": ""}), ("POST", "/multi-search", {"queries": [{"indexUid": "shop", "q": "red"}, {"indexUid": "articles", "q": "red"}]}), ("GET", "/indexes/shop/stats", None)]
    rules = [["*"], {"*": {}}, {"shop": {"filter": 'brand = "Nike"'}}, {"shop": {"filter": [["price < 50"], "available = true"]}, "articles": None}, {"*": {"filter": "year > 2015"}}, ["shop", "help"], {"art*": {}}, {}, {"shop": {"filter": "nope ="}}, {"shop": {"filter": "unknown = 1"}}]

    def round_():
        for key in [*(k["key"] for k in made), "wrong", ""]:
            for method, path, body in paths:
                p.ask(method, path, body, key=key)
        for key in made:
            for rule in rules:
                for exp, alg in ((None, "HS256"), (now + 86400, "HS512"), (now - 10, "HS256")):
                    t = token(key["key"], key["uid"], rule, exp, alg)
                    for method, path, body in r.sample(paths[8:], 3):
                        p.ask(method, path, body, key=t)
        t = token(made[0]["key"], made[0]["uid"], {"*": {}, "shop": {"filter": 'color = "red"'}})
        together(p, products, texts, 80, key=t)
        for _ in range(80):
            p.ask("POST", "/indexes/shop/search", visit(products, r), key=t)
        for bad in (t + "x", t.replace(".", "", 1), t[:-4], "a.b.c", token("other", made[0]["uid"], ["*"]), token(made[0]["key"], "6062abda-a5aa-4414-ac91-ecd7944c0fff", ["*"])):
            p.ask("POST", "/indexes/shop/search", {"q": ""}, key=bad)
    round_()
    # What a browser sends from another address.
    origin = {"Origin": "https://shop.example"}
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        for path in ("/indexes/shop/search", "/multi-search", "/keys", "/nowhere", "/"):
            p.ask("OPTIONS", path, key="", headers={**origin, "Access-Control-Request-Method": method, "Access-Control-Request-Headers": "authorization,content-type,x-meilisearch-client"})
            p.ask("OPTIONS", path, key="", headers={**origin, "Access-Control-Request-Method": method})
    for headers in (origin, {}, {**origin, "X-Meilisearch-Client": "Meilisearch instant-meilisearch (v0.2)"}, {"Origin": "null"}):
        for method, path, body in paths:
            p.ask(method, path, body, headers=headers)
            p.ask(method, path, body, key="", headers=headers)
        p.ask("OPTIONS", "/multi-search", key="", headers=headers)
        p.ask("HEAD", "/health", headers=headers)
        p.ask("PUT", "/indexes/shop/search", {}, headers=headers)
    for body in ({"name": "renamed"}, {"description": None}, {"actions": ["*"]}, {"expiresAt": None}):
        p.ask("PATCH", f"/keys/{made[0]['uid']}", body)
    p.ask("GET", f"/keys/{made[1]['key']}")
    p.ask("DELETE", f"/keys/{made[1]['uid']}")
    p.ask("DELETE", f"/keys/{made[1]['uid']}")
    round_()
    return p


def moving(options):
    master = "a-master-key-of-the-owner"
    p = Part(options, "moving", key=master)
    r = p.r
    products, texts = fill(p, options)
    for i, uid in enumerate(("shop", "articles")):
        for s in p.servers:
            s.send("POST", "/keys", {"uid": f"6062abda-a5aa-4414-ac91-ecd7944c0f8{i}", "actions": ["search"], "indexes": [uid], "expiresAt": None})
    p.write("POST", "/indexes/shop/documents", [{"no": "id"}])
    p.write("PATCH", "/experimental-features", {"containsFilter": True})
    old = p.servers

    def made(s, route):
        task = s.wait(s.send("POST", route)[2]["taskUid"])
        if task["status"] != "succeeded":
            raise SystemExit(f"{s.binary} {route}: {task}")
        return task.get("details") or {}
    dumps = {name: f"{s.folder}/dumps/{made(s, '/dumps')['dumpUid']}.dump" for name, s in (("meilisearch", old[0]), ("sic", old[2]))}
    for s in (old[0], old[1], old[2]):
        made(s, "/snapshots")
    # A snapshot only suits the program that made it: its name is that of the folder of data.
    for s in old:
        s.engine.stop()

    def look(name):
        p.name = f"moving, {name}"
        for uid in ("shop", "articles", "people", "help"):
            p.everything(uid)
        for path in ("/tasks?limit=100", "/batches?limit=100", "/indexes", "/stats", "/experimental-features", "/keys?limit=1&offset=1"):
            p.ask("GET", path)
        together(p, products, texts, 200)
        for _ in range(200):
            p.ask("POST", "/indexes/shop/search", visit(products, r))
        for i, uid in enumerate(("shop", "articles")):
            key = hmac.new(master.encode(), f"6062abda-a5aa-4414-ac91-ecd7944c0f8{i}".encode(), hashlib.sha256).hexdigest()
            for other in ("shop", "articles"):
                p.ask("POST", f"/indexes/{other}/search", {"q": "blue", "limit": 3}, key=key)
        # And life goes on.
        p.write("POST", "/indexes/shop/documents", [product(x, r) for x in r.sample(range(2000), 100)])
        p.write("PUT", "/indexes/people/documents", [{"key": "A1", "name": "Ada Lovelace"}])
        p.write("PATCH", "/indexes/articles/settings", {"stopWords": ["of"]})
        p.write("DELETE", "/indexes/help")
        together(p, products, {k: v for k, v in texts.items() if k != "help"}, 60)
        p.ask("GET", "/tasks?limit=6")
        for s in p.servers:
            s.engine.stop()
    for name, dump in dumps.items():
        p.servers = [Server(b, f"{p.folder}/from-{name}-{i}", "--import-dump", dump, key=master) for i, b in enumerate(p.binaries)]
        look(f"dump of {name}")
    found = [next(Path(f"{s.folder}/snapshots").iterdir()) for s in old]
    p.servers = [Server(b, f"{p.folder}/snapped-{i}", "--import-snapshot", str(f), key=master) for i, (b, f) in enumerate(zip(p.binaries, found))]
    look("snapshots")
    p.name = "moving"
    p.servers = []
    return p


WIDTH = 48


def vector(text):
    """Texts with the same words point the same way. Words weigh as their letters say, so that no two texts do so exactly."""
    out = [0.0] * WIDTH
    for word in re.findall(r"\w+", text.lower()):
        x = random.Random(word)
        for i in range(WIDTH):
            out[i] += x.gauss(0, 1)
    length = math.sqrt(sum(x * x for x in out)) or 1
    return [round(x / length, 6) for x in out] if any(out) else [1.0] + [0.0] * (WIDTH - 1)


class Embedder(http.server.BaseHTTPRequestHandler):
    seen = collections.defaultdict(collections.Counter)
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        texts = json.loads(self.rfile.read(int(self.headers["content-length"])))["texts"]
        self.seen[self.path].update(texts)
        body = json.dumps({"vectors": [vector(t) for t in texts]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def meaning(options):
    service = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Embedder)
    threading.Thread(target=service.serve_forever, daemon=True).start()
    p = Part(options, "meaning")
    p.near = 2.5e-7
    r = p.r
    products = [{k: v for k, v in product(i, r).items() if k != "group"} for i in range(700)]
    names = ("a", "b", "sic")

    def setting(s, name):
        return {**{k: v for k, v in SHOP.items() if k != "distinctAttribute"}, "embedders": {
            "service": {"source": "rest", "url": f"http://127.0.0.1:{service.server_port}/{name}", "request": {"texts": ["{{text}}", "{{..}}"]}, "response": {"vectors": ["{{embedding}}", "{{..}}"]}, "dimensions": WIDTH, "documentTemplate": "A {{doc.title}} by {{doc.brand}}{% if doc.color %}, {{doc.color}}{% endif %}. {{doc.description | truncatewords: 12}}"},
            "own": {"source": "userProvided", "dimensions": WIDTH}}}
    for s, name in zip(p.servers, names):
        s.wait(s.send("PATCH", "/indexes/shop/settings", setting(s, name))[2]["taskUid"])
    for x in products:
        x["_vectors"] = {"own": vector(x["title"])} if x["id"] % 5 else {"own": None}
    p.write("POST", "/indexes/shop/documents", products, sure=True)
    read = [dict(Embedder.seen[f"/{n}"]) for n in names]

    def look(n):
        for _ in range(n):
            body = visit(products, r)
            for k in ("rankingScoreThreshold", "page", "hitsPerPage", "sort"):
                r.random() < .7 and body.pop(k, None)
            body["hybrid"] = {"embedder": r.choice(["service", "service", "own"]), **r.choice([{}, {"semanticRatio": r.choice([0, .2, .5, .8, 1])}])}
            if body["hybrid"]["embedder"] == "own":
                # Never quite a title, or the last bit of its score decides whether a hit is by its words or by its vector.
                body["vector"] = vector(f"{body['q']} please")
            p.ask("POST", "/indexes/shop/search", {**body, "showRankingScore": True, **r.choice([{}, {}, {"retrieveVectors": True, "limit": 3}])})
            if r.random() < .2:
                p.ask("POST", "/indexes/shop/similar", {"id": r.randrange(700), "embedder": r.choice(["service", "own"]), "limit": 8, "showRankingScore": True, **r.choice([{}, {"filter": "price < 100"}])})
    look(500)
    p.write("PUT", "/indexes/shop/documents", [{"id": i, "price": 5} for i in range(0, 200, 3)])
    p.write("PUT", "/indexes/shop/documents", [{"id": i, "title": f"{BRANDS[i % 9]} umbrella"} for i in range(0, 100, 7)])
    p.write("POST", "/indexes/shop/documents/delete-batch", list(range(300, 340)))
    look(200)
    p.count["asked"] += 1
    p.judge([sorted(read[0].items())], [sorted(read[2].items())], lambda: ([sorted(read[1].items())],), {"what": "the texts that the embedder got with the documents, and how often"})
    p.ask("GET", "/stats")
    service.shutdown()
    return p


PARTS = {"languages": languages, "shop": shop, "papers": papers, "several": several, "csv": csvs, "hurry": hurry, "tasks": tasks, "keys": keys, "moving": moving, "meaning": meaning}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("meilisearch", type=lambda x: Path(x).resolve())
    parser.add_argument("sic", type=lambda x: Path(x).resolve())
    parser.add_argument("papers", type=Path)
    parser.add_argument("parts", nargs="*", choices=[[], *PARTS])
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path, help="gets PART.json with every answer that differs")
    options = parser.parse_args()
    asked = bad = 0
    for name in options.parts or PARTS:
        began = time.monotonic()
        p = PARTS[name](options)
        p.end()
        print(f"{name}: {dict(p.count)} in {time.monotonic() - began:.0f} s", flush=True)
        for one in p.found[:200 if options.out else 8]:
            if one["kind"] == "DIFFERENT":
                print("  ", json.dumps({k: v for k, v in one.items() if k not in ("real", "sic", "part", "kind")}, ensure_ascii=False)[:1400])
        if options.out:
            options.out.mkdir(exist_ok=True)
            (options.out / f"{name}.json").write_text(json.dumps(p.found, indent=1, ensure_ascii=False))
        asked += p.count["asked"]
        bad += p.count["DIFFERENT"] + p.count[f"BREAKDOWNS of {options.sic.name}"]
    print(f"{asked} questions on {len(options.parts or PARTS)} everyday uses, {bad} differ")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
