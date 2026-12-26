"""Random documents with a bit of everything, the settings for them, and filters about them."""
import json

TEXTS = ["a", "A", " a ", "b", "B b", "ab", "abc", "Abd", "été", "ETE", "e\u0301te\u0301", "Straße", "STRASSE", "ﬁn", "fin", "東京", "とうきょう", "Ⅷ", "viii", "ß", "İ", "I", "ı",
         "1", "01", "1.0", "-1", "1e1", "10", "2", "true", "false", "null", "", " ", "\t", "\n", "x\ny", "a'b", 'a"b', "a\\b", "🦀", "crab 🦀", "Σ", "ς", "σίγμα", "ΣΊΓΜΑ",
         "z" * 467, "z" * 468, "z" * 469, "Z" * 480, "é" * 300, "東" * 200, "\u200d", "\u00a0nbsp\u00a0", "inf", "NaN", "9007199254740993", "0.1", "ａｂｃ", "𝔞𝔟𝔠"]
NUMBERS = [0, -0.0, 0.0, 1, -1, 2, 3, 10, 1.0, 1.5, -1.5, 0.1, 0.2, 0.30000000000000004, 1e10, 1e21, 1e-7, -1e-7, 1e300, -1e300, 5e-324, 1.7976931348623157e308, 9007199254740991,
           9007199254740993, 18446744073709551615, -9223372036854775808, 123456.789, 1e16, 0.1 + 0.7, 100, 1000, 42]
FIELDS = ["n", "s", "m", "o", "o.a", "o.b", "o.b.c", "o.d.e", "list", "list.x", "deep", "deep.list.y", "rare", "id"]


def scalar(r):
    k = r.random()
    if k < .4:
        return r.choice(NUMBERS) if r.random() < .6 else r.randrange(-20, 20)
    if k < .85:
        return r.choice(TEXTS)
    return r.choice([True, False, None])


def anything(r, depth=0):
    k = r.random()
    if depth > 2 or k < .55:
        return scalar(r)
    if k < .8:
        return [anything(r, depth + 1) for _ in range(r.choice([0, 1, 2, 3, 5]))]
    return {r.choice("abcxy"): anything(r, depth + 1) for _ in range(r.randrange(4))}


def document(r, key):
    d = {"id": key}
    if r.random() < .8:
        d["n"] = r.choice(NUMBERS) if r.random() < .3 else r.randrange(100) if r.random() < .5 else round(r.uniform(-50, 50), 2)
    if r.random() < .8:
        d["s"] = r.choice(TEXTS)
    if r.random() < .7:
        d["m"] = anything(r)
    if r.random() < .6:
        d["o"] = {k: anything(r, 1) for k in ("a", "b", "d") if r.random() < .6} if r.random() < .9 else anything(r)
    if r.random() < .1:
        d["o.a"] = scalar(r)
    if r.random() < .5:
        d["list"] = [{"x": scalar(r)} if r.random() < .7 else scalar(r) for _ in range(r.randrange(5))]
    if r.random() < .3:
        d["deep"] = {"list": [{"y": [scalar(r), [scalar(r)]]}]}
    if r.random() < .01:
        d["rare"] = r.choice(["one", 1, None, [], {}])
    if r.random() < .6:
        d["_geo"] = r.choice([None, place(r), place(r), place(r), place(r)])
    return d


def place(r):
    lat = r.choice([-90, 90, 0]) if r.random() < .05 else round(r.uniform(-90, 90), r.choice([0, 2, 6])) if r.random() < .5 else round(r.gauss(48, 2), 5)
    lng = r.choice([-180, 180, 0]) if r.random() < .05 else round(r.uniform(-180, 180), r.choice([0, 2, 6])) if r.random() < .5 else round(r.gauss(2, 2), 5)
    lat, lng = max(-90, min(90, lat)), max(-180, min(180, lng))
    return {"lat": str(lat) if r.random() < .1 else lat, "lng": lng}


RULES = [
    ["*"],
    ["n", "s", "m", "o", "list", "deep", "rare", "id", "_geo"],
    ["o.b", "n", "_geo", {"attributePatterns": ["s", "l*"], "features": {"facetSearch": False, "filter": {"equality": True, "comparison": False}}},
     {"attributePatterns": ["*a*", "deep*"], "features": {"facetSearch": True, "filter": {"equality": False, "comparison": True}}},
     {"attributePatterns": ["m"], "features": {"facetSearch": True, "filter": {"equality": False, "comparison": False}}}, "id", "m"],
    [{"attributePatterns": ["*"], "features": {"facetSearch": True, "filter": {"equality": True, "comparison": True}}}],
]


def without_blanks(value):
    """The same with every string of only spaces as "blank". Meilisearch loses track of those, and of values close to
    them, once a later batch of documents changes a field that has enough values."""
    return with_texts(value, lambda s: s if s == "" or s.strip() else "blank")


def without_empty(value):
    return with_texts(value, lambda s: s or "empty")


def with_texts(value, change):
    if isinstance(value, str):
        return change(value)
    if isinstance(value, list):
        return [with_texts(x, change) for x in value]
    if isinstance(value, dict):
        return {k: with_texts(x, change) for k, x in value.items()}
    return value


def quote(s):
    if r_plain(s):
        return s
    return json.dumps(s, ensure_ascii=False)


def r_plain(s):
    return s.isalnum() and s.isascii() and not s.isupper()


def word(r):
    if r.random() < .5:
        return quote(r.choice(TEXTS))
    if r.random() < .5:
        return repr(r.choice(NUMBERS))
    return str(r.randrange(-20, 100))


def leaf(r, depth):
    f = r.choice(FIELDS) if r.random() < .97 else r.choice(["unknown", "o.zzz", "_geo.lat", "_geo.lng", "_geo", "_vectors", "_shard", "_geojson", "o.a.b"])
    f = quote(f) if r.random() < .1 else f
    k = r.random()
    if k < .3:
        return f"{f} {r.choice(['=', '=', '!='])} {word(r)}"
    if k < .5:
        return f"{f} {r.choice(['<', '<=', '>', '>='])} {word(r)}"
    if k < .6:
        return f"{f} {word(r)} TO {word(r)}"
    if k < .7:
        return f"{f} {r.choice(['', 'NOT '])}IN [{', '.join(word(r) for _ in range(r.choice([0, 1, 2, 5, 20])))}]"
    if k < .8:
        return f"{f} {r.choice(['EXISTS', 'NOT EXISTS', 'IS NULL', 'IS NOT NULL', 'IS EMPTY', 'IS NOT EMPTY'])}"
    if k < .88:
        return f"{f} {r.choice(['', 'NOT '])}{r.choice(['CONTAINS', 'STARTS WITH'])} {word(r)}"
    if k < .92:
        extra = r.choice(["", "", ", 5", ", 2", ", 1e9"]) if r.random() < .2 else ""
        a, b = place(r), r.choice([10, 1000, 50000, 200000, 1e6, 1e7, 2.1e7, -1, 0])
        return f"_geoRadius({a['lat']}, {a['lng'] if r.random() < .97 else 190}, {b}{extra})"
    if k < .96:
        a, b = place(r), place(r)
        top, low = max(float(a["lat"]), float(b["lat"])), min(float(a["lat"]), float(b["lat"]))
        if r.random() < .03:
            top, low = low, top
        return f"_geoBoundingBox([{top}, {a['lng']}], [{low}, {b['lng']}])"
    return "(" + tree(r, depth + 1) + ")"


def tree(r, depth=0):
    if depth > 3:
        return "n = 1"
    out = ("NOT " if r.random() < .15 else "") + leaf(r, depth)
    for _ in range(r.choice([0, 0, 1, 1, 2, 3])):
        out += r.choice([" AND ", " AND ", " OR "]) + ("NOT " if r.random() < .15 else "") + leaf(r, depth)
    return out
