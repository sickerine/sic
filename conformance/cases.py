"""Random cases for compare.py: settings, documents and questions that are likely to disagree.

A case is a list of requests, each a dict with `method`, `path`, and maybe `query` (parameters of
the address), `body` (JSON) or `text` (a body as it is, with its `type`). The indexes are called
`a` and `b`. A request with `"to": "far"` is for the other server of a network.
"""

import json
import random
from fnmatch import fnmatchcase

# Few words, close to each other: they share beginnings, are typos of each other, or can be split
# and joined into each other.
WORDS = {
    "english": """sun sunflower sunflowers flower flowers flow flows flowing sunny sin son song long lung the a of
        and to in it is was moon moonlight light lights lighthouse house houses housing horse horses hose
        whole hole holes water waterfall fall falls fallen fell full fool cat cats car card cart care careful
        scare score store story stories storm star stars start started starting art heart earth hearth
        quick quickly quack brown browns crown crow grow row fox foxes box boxes jump jumped jumps over
        lazy hazy dog dogs dig dug red read reed bread bead beard new york newyork news paper newspaper
        some thing something nothing anything international internationalization extraordinary
        extraordinarily ordinary ordinarily run running runner ran wonderful wonderfully wonder""",
    "accents": """café cafe cafés élève eleve naïve naive résumé resume Straße strasse straße größe grosse
        Übung ubung uebung œuvre oeuvre ærø aero ålesund alesund señor senor İstanbul istanbul ısı isi
        łódź lodz žluťoučký zlutoucky Đà đường duong phở pho smörgåsbord smorgasbord""",
    "german": """Donaudampfschifffahrt Dampfschiff Schifffahrt Haustür Haus Tür Türen Krankenhaus kranken Kinder
        Kindergarten Garten Bundesbahn Bahn Hof Bahnhof Hofbahn""",
    "slavic": """привет приветствие мир мира миру мирный война и мир ёлка елка ёлки Москва москва московский
        дом дома домой українська мова книга книги книга""",
    "greek": "Ελλάδα ελλαδα λόγος λογος λόγοι Οδυσσέας οδυσσεας σοφός σοφοσ ΣΟΦΟΣ",
    "chinese": """人人生而自由 在尊严和权利上一律平等 自由 平等 人生 中华人民共和国 中华 人民 共和国 小化妆包 化妆包
        化妆 小 包 東京 东京 漢字 汉字""",
    "japanese": "東京のお寿司 東京 お寿司 寿司 関西国際空港 関西 国際 空港 すもももももももものうち ひらがな カタカナ らーめん ラーメン",
    "korean": "안녕하세요 안녕 세계 한국어 한국 서울 서울시 김치 김치찌개 찌개",
    "thai": "สวัสดี สวัสดีครับ ประเทศไทย ไทย ภาษาไทย ภาษา กรุงเทพ",
    "khmer": "សួស្តី ភាសាខ្មែរ ខ្មែរ កម្ពុជា ភ្នំពេញ ប្រទេសកម្ពុជា",
    "turkish": "ISPARTA ısparta ısı ISI İzmir izmir iğne İĞNE kalabalık KALABALIK şeker Şeker çiçek ÇİÇEK öğrenci",
    "hebrew": "שלום עולם שָׁלוֹם ספר ספרים ירושלים",
    "arabic": "السلام عليكم سلام كتاب الكتاب كِتَاب مدرسة المدرسة العالم",
    "marks": """c++ c# c .net don't dont o'neill oneill state-of-the-art state art well-known wellknown a.b.c
        user@example.com @user #tag tag snake_case snake case camelCase camel rock'n'roll at&t 50% $100
        x/y 😀 👍🏽 ☕ e.g. U.S.A. usa J.R.R. jrr -- ... “quoted” «quoted»""",
    "numbers": "1 12 123 1234 12345 1984 1985 2001 20 200 2000 3.14 3 14 0.5 007 7 1e5 x1 x12 mp3 4k v2 2nd",
}
SEPARATORS = [" "] * 30 + [", ", ". ", "; ", " - ", "-", "'", "/", "_", "\n", "  ", " | ", ": ", "! ", "。", "、", "\u00a0", "\t"]
LONG = "pneumonoultramicroscopicsilicovolcanoconiosis"
# Words that only long texts have, each once and far from the start, so that where they are decides.
FAR = ["quartz", "zephyr", "oxbow"]
LOCALES = ["eng", "fra", "deu", "jpn", "cmn", "zho", "rus", "tha", "kor", "heb", "ara", "tur", "ell", "en", "fr", "ja", "zh"]
RULES = ["words", "typo", "proximity", "attributeRank", "sort", "wordPosition", "exactness"]
JUNK = [None, True, False, 0, 1, -1, 1.5, 10**20, "", "doggo", "*", [], {}, [None], ["title"], [["title"]], {"a": 1}, "1", "title:asc"]
ROUTES = {
    "displayedAttributes": "PUT", "searchableAttributes": "PUT", "filterableAttributes": "PUT",
    "sortableAttributes": "PUT", "rankingRules": "PUT", "stopWords": "PUT", "nonSeparatorTokens": "PUT",
    "separatorTokens": "PUT", "dictionary": "PUT", "synonyms": "PUT", "distinctAttribute": "PUT",
    "proximityPrecision": "PUT", "typoTolerance": "PATCH", "wordPosition": "PATCH", "faceting": "PATCH",
    "pagination": "PATCH", "embedders": "PATCH", "searchCutoffMs": "PUT", "localizedAttributes": "PUT",
    "facetSearch": "PUT", "prefixSearch": "PUT",
}


def paths(value, at="", found=None):
    """Every path with a value in a document, the way filters and sorting see them."""
    found = {} if found is None else found
    if isinstance(value, dict):
        if at:
            found.setdefault(at, [])
        for name, inner in value.items():
            if name not in ("_geo", "_geojson", "_vectors"):
                paths(inner, f"{at}.{name}" if at else name, found)
    elif isinstance(value, list):
        found.setdefault(at, [])
        for inner in value:
            paths(inner, at, found)
    else:
        found.setdefault(at, []).append(value)
    return found


# How many documents come at once at most.
BATCH = 50000


class Maker:
    """Makes one case."""

    def __init__(self, seed, documents=None, whole=False, skip=(), large=0, network=False, often=()):
        self.random = random.Random(seed)
        self.given, self.whole, self.large, self.network, self.often = documents, whole, large, network, often
        # Meilisearch finds no values of a field it could sort by, or tell apart, before it could filter by it.
        self.unfindable = set()
        # And `documents/fetch` loses documents whose field to sort by is there but empty.
        self.hollow = set()
        # Once there are documents, a change of `disableOnNumbers` leaves some of their words behind.
        self.begun = False
        self.shapes = "_geojson" not in skip
        self.topics = [topic for topic in WORDS if topic not in skip]
        self.repeats = "settings" in often
        # Among documents with several vectors, Meilisearch's order with `distinct` depends on the limit.
        self.several = self.chance(0.2)
        self.locales = [name for name in LOCALES if name != "deu" or "german" not in skip]
        self.words, self.known, self.used = [], {}, []
        # Whether a field has texts of 300 to 1,500 words.
        self.far = not large and not documents and self.chance(self.wanted(0.1, "far"))
        # The settings of index `a` as they should be by now, to ask mostly for what's possible.
        self.current, self.other = {}, False
        self.dimensions = {}
        # An embedder keeps its number of dimensions: Meilisearch keeps vectors that don't fit a new one, and goes by the first it finds.
        self.lengths = {name: self.random.randint(3, 8) for name in ("default", "other")}
        self.steps = []

    def chance(self, share):
        return self.random.random() < share

    def wanted(self, share, *names):
        return 0.7 if share and any(name in self.often for name in names) else share

    def some(self, items, least=0, most=None):
        items = list(items)
        most = len(items) if most is None else min(most, len(items))
        return self.random.sample(items, self.random.randint(min(least, most), most))

    def pick(self, *items):
        return self.random.choice(items)

    def quarter(self, low=-20, high=20):
        """Numbers that are the same everywhere, and often equal."""
        return self.random.randint(low, high) / 4

    # Text

    def misspell(self, word):
        at = self.random.randrange(len(word) + 1)
        letter = self.random.choice(word + "aeiost")
        return self.pick(
            word[:at] + word[at + 1 :],
            word[:at] + letter + word[at:],
            word[:at] + letter + word[at + 1 :],
            word[:at] + word[at + 1 : at + 2] + word[at : at + 1] + word[at + 2 :],
        )

    def word(self, sloppy=0.1):
        # Some words are a lot more common than others.
        word = self.words[int(len(self.words) * self.random.random() ** 2)]
        while self.chance(sloppy):
            change = self.random.randrange(8)
            if change < 3:
                word = self.misspell(word)
            elif change == 3:
                word = word[: self.random.randint(1, max(1, len(word)))]
            elif change == 4:
                word += self.random.choice(self.words)
            elif change == 5:
                word = self.pick(word.upper(), word.capitalize(), word.swapcase())
            elif change == 6:
                word = word[: len(word) // 2] + self.pick(" ", "-", "'", ".") + word[len(word) // 2 :]
            else:
                word += self.pick("s", "ing", "e", "'s", "\u0301")
        return word

    def text(self, length, sloppy=0.05):
        parts = []
        for _ in range(length):
            parts += [self.word(sloppy), self.random.choice(SEPARATORS)]
        return "".join(parts[:-1])

    def far_text(self):
        """A long text with a few words of its own, as often between the places 64 and 128 as between 512 and 1,024."""
        words = [self.word(0.05) for _ in range(self.random.randint(300, 1500))]
        for word in self.some(FAR, 1):
            words[min(int(2 ** self.random.uniform(5, 11)), len(words) - 1)] = word
        return " ".join(word + ("." if self.chance(0.02) else "") for word in words)

    def fitting(self):
        """Words that a setting is about, or that only long texts have. Chance alone hardly ever asks for those."""
        ways = []
        synonyms = list(self.current.get("synonyms") or {})
        if synonyms and self.chance(self.wanted(0.1, "synonyms")):
            ways.append(lambda: [self.random.choice(synonyms)])
        stops = self.current.get("stopWords")
        texts = [text for text in self.texts if text.count(" ") > 1] if stops and self.chance(self.wanted(0.1, "stopWords")) else []
        if texts:
            def phrase():
                words = self.random.choice(texts).split()
                at = self.random.randrange(max(1, len(words) - 2))
                # Any word may be where a stop word is.
                return ['"' + " ".join([*words[at : at + 1], self.random.choice(stops), *words[at + 2 : at + 3]]).replace('"', "") + '"']
            ways.append(phrase)
        if self.far and self.chance(0.4):
            ways.append(lambda: self.some(FAR, 1, 2))
        if not ways:
            return None
        words = self.random.choice(ways)()
        for _ in range(self.pick(0, 0, 1, 2)):
            words.insert(self.random.randint(0, len(words)), self.word())
        return " ".join(words)

    def query(self):
        fitting = self.fitting()
        if fitting:
            return fitting
        kind = self.random.random()
        if kind < 0.05:
            return self.pick("", " ", "\"", "-", "\"\"", "  the ", "*", LONG, LONG * 6)
        if kind < 0.45 and self.texts:
            # Words from a document are likelier to find something together.
            words = self.random.choice(self.texts).split()
            at = self.random.randrange(len(words)) if words else 0
            words = words[at : at + self.random.randint(1, 5)]
            if self.chance(0.3):
                self.random.shuffle(words)
            words = [self.misspell(word) if self.chance(0.2) else word for word in words]
        else:
            words = [self.word(0.3) for _ in range(self.pick(1, 1, 1, 2, 2, 3, 3, 4, 6, 12))]
        if words and self.chance(0.3):
            words[-1] = words[-1][: self.random.randint(1, max(1, len(words[-1])))]
        if self.chance(0.15):
            low = self.random.randrange(len(words) + 1)
            high = self.random.randint(low, len(words))
            words = [*words[:low], '"' + " ".join(words[low:high]) + '"', *words[high:]]
        if self.chance(0.1):
            words.insert(self.random.randrange(len(words) + 1), "-" + self.word())
        return " ".join(words) + self.pick("", "", "", "", " ")

    # Documents

    def make_fields(self):
        """Which fields the documents have, and how to make a value for each."""
        long = self.pick(6, 20, 60)
        scalars = [
            lambda: self.random.randint(-3, 12), lambda: str(self.random.randint(-3, 12)), self.quarter,
            lambda: True, lambda: False, lambda: None, lambda: "", lambda: [], lambda: {}, self.word,
            lambda: "true", lambda: "null", lambda: [1, "1", None, "x"], lambda: 2**53 + 1, lambda: -0.0,
            lambda: {"deep": [{"er": self.random.randint(0, 3)}]}, lambda: "1.0", lambda: " 5 ", lambda: 1e300,
        ]
        kinds = {
            "title": lambda: self.text(self.random.randint(1, 5)),
            "overview": lambda: self.far_text() if self.far and self.chance(0.2) else self.text(self.random.randint(0, long)),
            "description": lambda: self.text(self.random.randint(0, long)),
            "tags": lambda: [self.word() for _ in range(self.random.randint(0, 4))],
            "genre": lambda: self.random.choice(self.categories),
            "genres": lambda: self.some(self.categories, 0, 3),
            "color": lambda: self.pick("red", "Red", "RED", "réd", "blue", "blue ", "green"),
            "year": lambda: self.random.randint(1984, 1990),
            "price": self.quarter,
            "rank": lambda: self.random.randint(0, 3),
            "available": lambda: self.chance(0.5),
            "mixed": lambda: self.random.choice(scalars)(),
            "date": lambda: f"20{self.random.randint(10, 13)}-0{self.random.randint(1, 9)}-01",
            "author": lambda: {"name": self.text(2), "born": {"year": self.random.randint(1950, 1954), "city": self.word()}},
            "cast": lambda: [{"name": self.text(2), "role": self.word(), "age": self.random.randint(20, 24)}
                             for _ in range(self.random.randint(0, 3))],
            "author.name": lambda: self.text(2),
            "sku": lambda: f"SKU-{self.random.randint(0, 4)}",
            "count": lambda: self.random.randint(0, 100000),
        }
        names = self.some(kinds, 2, 9)
        if self.far and "overview" not in names:
            names.append("overview")
        if "author" in names and "author.name" in names and self.chance(0.99):
            names.remove("author.name")
        return {name: (kinds[name], self.pick(1, 1, 1, 0.8, 0.4)) for name in names}

    def vector(self, name):
        # Where many vectors point the same way, Meilisearch's search for the nearest misses some, and
        # not the same ones each time.
        return [self.random.randint(-256, 256) / 256 for _ in range(self.dimensions[name])]

    def document(self, number):
        made = [("id", number)]
        made += [(name, make()) for name, (make, often) in self.fields.items() if self.chance(often)]
        if self.geo and self.chance(0.85):
            place = {"lat": self.quarter(-30, 30), "lng": self.quarter(-40, 40)}
            made.append(("_geo", self.pick(place, place, place, {k: str(v) for k, v in place.items()})))
        if self.geo and self.chance(0.4) and self.shapes:
            lat, lng = self.quarter(-30, 30), self.quarter(-40, 40)
            corners = [[lng, lat], [lng + 4, lat], [lng + 4, lat + 3], [lng, lat + 3], [lng, lat]]
            made.append(("_geojson", self.pick({"type": "Point", "coordinates": [lng, lat]}, {"type": "Polygon", "coordinates": [corners]})))
        if self.dimensions and self.chance(0.98):
            made.append(("_vectors", {
                name: self.pick(self.vector(name), self.vector(name), [self.vector(name) for _ in range(1 + self.several)],
                                {"embeddings": self.vector(name), "regenerate": False}, None)
                for name in self.dimensions}))
        if self.chance(0.1):
            self.random.shuffle(made)
        return dict(made)

    def new_id(self):
        if self.ids == "words":
            return self.pick("a", "b-", "C_", "x1") + str(self.random.randint(0, self.large or 40))
        return self.random.randint(0, self.pick(self.large, 100 * self.large) if self.large else self.pick(20, 60, 10**6))

    def learn(self, documents):
        for document in documents:
            self.used.append(document.get("id"))
            for path, values in paths(document).items():
                # A whole long text is no value to filter by: it makes addresses that no server takes.
                self.known.setdefault(path, []).extend(value for value in values[:3] if len(str(value)) < 1000)
                if all(value is None or str(value).strip() == "" for value in values):
                    self.hollow.add(path)
                self.texts += [value for value in values if isinstance(value, str) and value.strip()]

    # Settings

    def path(self, setting=None):
        """A field, and mostly one that a setting such as `filterableAttributes` has."""
        if self.chance(0.02):
            return self.pick("nope", "titl", "author.nope", "", "*", "_geo", "id")
        allowed = self.allowed(setting) if setting else []
        return self.random.choice(allowed if allowed and self.chance(0.98) else self.names)

    def allowed(self, setting):
        return [name for name in self.current.get(setting) or [] if name in self.names]

    def able(self, setting, share):
        """Whether to use what a setting has to allow."""
        possible = self.allowed(setting)
        if setting == "sortableAttributes":
            possible = possible and "sort" in self.current.get("rankingRules", ["sort"])
        return self.chance(share if possible else 0.02)

    def place(self, setting, name="_geo"):
        return self.geo and self.chance(0.98 if name in (self.current.get(setting) or []) else 0.02)

    def pattern(self):
        path = self.path()
        return self.pick(path, path, path, "*", path.split(".")[0], path.split(".")[0] + ".*", path[:3] + "*", "*" + path[-3:])

    def setting(self, name):
        words = lambda most: [self.word() for _ in range(self.random.randint(0, most))]
        size = self.random.randint
        if name in ("displayedAttributes", "searchableAttributes"):
            some = self.pick(["*"], [self.pattern() for _ in range(size(1, 4))], self.some(self.names, 1, 5), self.some(self.names, 1))
            # Meilisearch shows the vectors that a search asks for only if they aren't displayed.
            return some + ["_vectors"] if name == "displayedAttributes" and self.chance(0.3) else some
        if name == "filterableAttributes":
            rules = self.some(self.names, len(self.names) // 2) + (["_geo", "_geojson"] if self.geo else [])
            for _ in range(self.pick(0, 0, 1, 2)):
                rules.insert(size(0, len(rules)), {
                    "attributePatterns": [self.pattern() for _ in range(size(1, 2))],
                    "features": {"facetSearch": self.chance(0.6),
                                 "filter": {"equality": self.chance(0.7), "comparison": self.chance(0.6)}}})
            return rules
        if name == "sortableAttributes":
            return self.some(self.names, len(self.names) // 2) + (["_geo"] if self.geo else [])
        if name == "rankingRules":
            rules = list(RULES)
            if self.chance(0.3):
                rules[rules.index("attributeRank")] = "attribute"
                rules.remove("wordPosition")
            if self.chance(0.6):
                self.random.shuffle(rules)
            if self.chance(0.4):
                rules = rules[: size(0, len(rules))]
            for _ in range(self.pick(0, 0, 0, 1, 2)):
                rules.insert(size(0, len(rules)), f"{self.path()}:{self.pick('asc', 'desc')}")
            return rules
        if name in ("stopWords", "dictionary"):
            return words(4)
        if name in ("separatorTokens", "nonSeparatorTokens"):
            return self.some(["-", "_", "'", "#", "@", "|", "&", "/", ".", "+", "a", "ll", "😀"], 0, 3)
        if name == "synonyms":
            return {self.text(self.pick(1, 1, 2, 3)): [self.text(self.pick(1, 1, 2, 3)) for _ in range(size(1, 3))]
                    for _ in range(size(0, 4))}
        if name == "distinctAttribute":
            return self.path()
        if name == "proximityPrecision":
            return self.pick("byWord", "byAttribute")
        if name == "typoTolerance":
            # Where only words without typos begin with it, Meilisearch takes 1,000 words for a beginning.
            return self.parts({
                "enabled": self.chance(0.7), "disableOnWords": words(3),
                **({} if self.large else {"disableOnAttributes": self.some(self.names, 0, 2)}),
                **({} if self.large or self.begun else {"disableOnNumbers": self.chance(0.5)}),
                "minWordSizeForTypos": self.parts({"oneTypo": size(0, 6), "twoTypos": size(4, 10)})})
        if name == "wordPosition":
            return self.parts({"enabled": self.chance(0.5)})
        if name == "faceting":
            return self.parts({"maxValuesPerFacet": size(1 if self.large else 0, 6),
                               "sortFacetValuesBy": {self.pattern(): self.pick("alpha", "count") for _ in range(size(0, 3))}})
        if name == "pagination":
            return {"maxTotalHits": size(0, 30)}
        if name == "embedders":
            self.dimensions = {name: self.lengths[name] for name in self.pick(["default"], ["default", "other"])}
            return {name: {"source": "userProvided", "dimensions": count,
                           **self.parts({"distribution": {"mean": 0.5, "sigma": self.pick(0.1, 0.3)}}, 0.2)}
                    for name, count in self.dimensions.items()}
        if name == "searchCutoffMs":
            return None if self.large else self.pick(5000, 60000, None)
        if name == "localizedAttributes":
            return [{"locales": self.some(self.locales, 0, 2), "attributePatterns": [self.pattern() for _ in range(size(1, 2))]}
                    for _ in range(size(1, 2))]
        if name == "facetSearch":
            return self.chance(0.7)
        if name == "prefixSearch":
            return self.pick("indexingTime", "disabled")
        raise KeyError(name)

    def parts(self, value, share=0.6):
        return {name: inner for name, inner in value.items() if self.chance(share)}

    def unsearchable(self, name):
        """Whether the rule for a field says that its values can't be searched."""
        for rule in self.current.get("filterableAttributes") or []:
            patterns = [rule] if isinstance(rule, str) else rule["attributePatterns"]
            if any(fnmatchcase(name, pattern) or name.startswith(pattern + ".") for pattern in patterns):
                return not isinstance(rule, str) and not rule["features"]["facetSearch"]
        return False

    def set(self, name):
        """A new value for a setting of index `a`."""
        if name == "filterableAttributes":
            before = self.allowed("sortableAttributes") + [self.current.get("distinctAttribute")]
            before += [name for name in self.names if self.unsearchable(name)]
            before += [rule.rpartition(":")[0] for rule in self.current.get("rankingRules") or []]
            self.unfindable |= set(filter(None, before)) - {name for name in self.allowed(name) if not self.unsearchable(name)}
        value = self.setting(name)
        if name == "stopWords":
            # Synonyms that were there before keep working for a word that becomes a stop word, and don't start to when it no longer is one.
            synonyms = json.dumps(self.current.get("synonyms"), ensure_ascii=False)
            value = [word for word in value if word not in synonyms]
            value += [word for word in self.current.get(name) or [] if word in synonyms]
        self.current[name] = value
        return self.current[name]

    def settings(self, index="a"):
        often = {"filterableAttributes": 0.95, "sortableAttributes": 0.9, "searchableAttributes": 0.6, "rankingRules": 0.5,
                 "embedders": 0.25, "distinctAttribute": 0.12, "displayedAttributes": 0.15, "pagination": 0.12}
        if self.large:
            often["rankingRules"] = 0.85
        make = self.set if index == "a" else self.setting
        # Among thousands of vectors Meilisearch's search for the nearest misses some.
        never = [name for name, no in {"embedders": index != "a" or self.large or self.given, "distinctAttribute": self.several}.items() if no]
        return {name: make(name) for name in ROUTES if self.chance(self.wanted(often.get(name, 0.2), name)) and name not in never}

    # Filters and sorting

    def value(self, path):
        if self.chance(0.75) and self.known.get(path):
            value = self.random.choice(self.known[path])
        else:
            value = self.pick(self.random.randint(-3, 12), self.quarter(), self.random.randint(1984, 1990), "red", "1", "true", self.word())
        if isinstance(value, bool) or value is None:
            return str(value).lower().replace("none", "null")
        if isinstance(value, (int, float)):
            return str(value) if abs(value) < 1e15 else f"'{value}'"
        if self.chance(0.1):
            value = value.upper()
        quote = self.pick("'", '"')
        return quote + value.replace("\\", "\\\\").replace(quote, "\\" + quote) + quote

    def condition(self):
        if self.dimensions and self.chance(0.06):
            path = self.pick("", ".default", ".other", ".nope", ".default.userProvided", ".default.regenerate", ".default.fragments.x",
                             ".default.documentTemplate", ".default.nope")
            return f"_vectors{path} {self.pick('EXISTS', 'EXISTS', 'NOT EXISTS', '= 1')}"
        path = self.path("filterableAttributes")
        name = path if path.replace("_", "").replace(".", "").isalnum() and self.chance(0.9) else json.dumps(path, ensure_ascii=False)
        kind = self.random.random()
        if kind < 0.15 and self.place("filterableAttributes"):
            lat, lng = self.quarter(-30, 30), self.quarter(-40, 40)
            return self.pick(
                f"_geoRadius({lat}, {lng}, {self.pick(1, 1000, 300000, 2000000)})",
                f"_geoBoundingBox([{lat + self.pick(1, 5)}, {lng + self.pick(1, 5, 20)}], [{lat}, {lng}])",
                f"_geoBoundingBox([{lat + 5}, {lng - 300 if lng > 0 else lng}], [{lat}, {lng + 5}])")
        if kind < 0.2 and self.place("filterableAttributes", "_geojson"):
            lat, lng = self.quarter(-30, 30), self.quarter(-40, 40)
            return f"_geoPolygon([{lat}, {lng}], [{lat + 5}, {lng}], [{lat + 5}, {lng + 6}], [{lat}, {lng + 4}])"
        if kind < 0.5:
            return f"{name} {self.pick('=', '=', '=', '!=')} {self.value(path)}"
        if kind < 0.65:
            return f"{name} {self.pick('<', '<=', '>', '>=')} {self.value(path)}"
        if kind < 0.72:
            return f"{name} {self.value(path)} TO {self.value(path)}"
        if kind < 0.82:
            values = ", ".join(self.value(path) for _ in range(self.random.randint(0, 3)))
            return f"{name} {self.pick('IN', 'NOT IN')} [{values}]"
        if kind < 0.9:
            word = self.value(path)
            return f"{name} {self.pick('CONTAINS', 'NOT CONTAINS', 'STARTS WITH', 'NOT STARTS WITH')} {word}"
        if path in self.unfindable:
            return f"{name} {self.pick('EXISTS', 'NOT EXISTS', 'IS NULL', 'IS NOT NULL')}"
        return f"{name} {self.pick('EXISTS', 'NOT EXISTS', 'IS NULL', 'IS NOT NULL', 'IS EMPTY', 'IS NOT EMPTY')}"

    def expression(self, depth=2):
        if depth == 0 or self.chance(0.5):
            return self.condition()
        kind = self.random.random()
        if kind < 0.2:
            return f"NOT {self.expression(depth - 1)}"
        joined = f" {self.pick('AND', 'OR')} ".join(self.expression(depth - 1) for _ in range(self.random.randint(2, 3)))
        return f"({joined})" if self.chance(0.4) else joined

    def filter(self):
        if self.chance(0.7):
            return self.expression()
        return [self.expression(1) if self.chance(0.6) else [self.expression(1) for _ in range(self.random.randint(0, 3))]
                for _ in range(self.random.randint(0, 3))]

    def sort(self):
        keys = [f"{self.path('sortableAttributes')}:{self.pick('asc', 'desc')}" for _ in range(self.random.randint(1, 2))]
        if self.chance(0.4) and self.place("sortableAttributes"):
            point = f"_geoPoint({self.quarter(-30, 30)}, {self.quarter(-40, 40)})"
            keys.insert(self.random.randint(0, len(keys)), f"{point}:{self.pick('asc', 'desc')}")
        return keys

    # Questions

    def facets(self):
        return self.pick(["*"], self.some(self.allowed("filterableAttributes"), 1, 3), [self.path("filterableAttributes")])

    def hybrid(self):
        name = self.random.choice(list(self.dimensions))
        return {"vector": self.vector(name), "hybrid": {"embedder": name, "semanticRatio": self.pick(0, 0.2, 0.5, 0.5, 0.8, 1)}}

    def search(self, plain=False):
        """The parameters of a search. `plain` leaves out what a federated search refuses."""
        body = {"q": self.query()} if self.chance(0.93) else {}
        wanted = self.wanted
        some = lambda share, name, make: body.update({name: make()}) if self.chance(wanted(share, name)) else None
        can = lambda setting, share, name, make: body.update({name: make()}) if self.able(setting, wanted(share, name)) else None
        size = self.random.randint
        attributes = lambda: self.pick(["*"], [self.pattern() for _ in range(size(0, 3))], self.some(self.names, 0, 3))
        if not plain:
            if self.chance(wanted(0.12, "page", "hitsPerPage")):
                some(0.8, "page", lambda: size(0, 4))
                some(0.8, "hitsPerPage", lambda: size(0, 6))
            else:
                some(0.2, "offset", lambda: size(0, 8))
                some(0.3, "limit", lambda: self.pick(0, 1, 3, 5, 100, 2000))
            can("filterableAttributes", 0.25, "facets", self.facets)
        can("filterableAttributes", 0.35, "filter", self.filter)
        can("sortableAttributes", 0.25, "sort", self.sort)
        can("filterableAttributes", 0 if self.several else 0.12, "distinct", lambda: self.path("filterableAttributes"))
        some(0.35, "matchingStrategy", lambda: self.pick("last", "all", "frequency"))
        if self.chance(wanted(0.12, "attributesToSearchOn")):
            searchable = self.current.get("searchableAttributes") or ["*"]
            body["attributesToSearchOn"] = self.some(self.names if "*" in searchable else searchable, 0, 3)
            if self.chance(0.1):
                body["attributesToSearchOn"].append(self.pattern())
        some(0.12, "attributesToRetrieve", attributes)
        some(0.25, "attributesToHighlight", attributes)
        if self.chance(wanted(0.25, "attributesToCrop")):
            body["attributesToCrop"] = [name + self.pick("", "", f":{size(0, 12)}") for name in attributes()]
            some(0.5, "cropLength", lambda: size(0, 12))
            some(0.2, "cropMarker", lambda: self.pick("", "[…]", "✂"))
        some(0.05, "highlightPreTag", lambda: self.pick("**", "", "<mark class=\"x\">"))
        some(0.05, "highlightPostTag", lambda: self.pick("**", "", "</mark>"))
        some(0.2, "showMatchesPosition", lambda: True)
        some(0.5, "showRankingScore", lambda: True)
        some(0.5, "showRankingScoreDetails", lambda: True)
        some(0 if self.several else 0.08, "rankingScoreThreshold", lambda: self.pick(0, 0.2, 0.5, 0.9, 1))
        some(0.05, "locales", lambda: self.some(self.locales, 0, 2))
        some(0.02, "showPerformanceDetails", lambda: True)
        if self.dimensions and self.chance(0.4):
            body.update(self.hybrid())
            some(0.3, "retrieveVectors", lambda: True)
        if self.network:
            some(0.02 if plain else 0.5, "useNetwork", lambda: self.chance(0.9))
        return body

    def address(self, body):
        """The same parameters, for an address."""
        flat = {}
        for name, value in body.items():
            if name == "hybrid":
                flat["hybridEmbedder"] = value["embedder"]
                flat["hybridSemanticRatio"] = value["semanticRatio"]
            elif isinstance(value, list):
                flat[name] = json.dumps(value) if name == "filter" else ",".join(str(item) for item in value)
            else:
                flat[name] = str(value).lower() if isinstance(value, bool) else value
        return flat

    def multi(self):
        federated = self.chance(self.wanted(0.6, "federation"))
        # What's possible is known of `a` only.
        queries = [{"indexUid": "a", **self.search(federated)} if not self.other or self.chance(0.75) else
                   {"indexUid": "b", "q": self.query(), "showRankingScore": True} for _ in range(self.random.randint(1, 4))]
        body = {"queries": queries}
        if federated:
            size = self.random.randint
            federation = self.parts({"limit": size(0, 20), "offset": size(0, 4)}, 0.3)
            if self.chance(0.15):
                federation = {"page": size(0, 3), "hitsPerPage": size(0, 5)}
            if self.chance(self.wanted(0.4, "facetsByIndex")):
                federation["facetsByIndex"] = {name: self.pick(None, ["*"], self.facets()) for name in (["a", "b"] if self.other else ["a"])}
                if self.chance(0.5):
                    federation["mergeFacets"] = self.parts({"maxValuesPerFacet": size(0, 5)})
            if self.able("filterableAttributes", 0.1) and not self.several:
                federation["distinct"] = self.path("filterableAttributes")
            body["federation"] = federation
            for query in queries:
                if self.chance(0.4):
                    query["federationOptions"] = self.parts({"weight": self.pick(0, 0.5, 1, 2.5)}, 0.95)
                if self.chance(self.wanted(0.12 if self.network else 0.02, "queryPosition")):
                    query.setdefault("federationOptions", {})["queryPosition"] = self.pick(0, 1, 8)
                if self.network and self.chance(0.8):
                    query.setdefault("federationOptions", {})["remote"] = "nope" if self.chance(0.02) else self.pick("near", "far", "far")
            if self.network and self.chance(0.3):
                for query in queries:
                    query.get("federationOptions", {}).pop("remote", None)
                    query["useNetwork"] = True
        step = {"method": "POST", "path": "/multi-search", "body": body}
        if self.chance(self.wanted(0.25, "metadata")):
            step["metadata"] = True
        return step

    def facet_search(self):
        path = self.path("filterableAttributes")
        if any((path + ".").startswith(name + ".") for name in self.unfindable):
            path = "nope"
        body = {"facetName": path}
        if self.chance(0.75):
            value = self.random.choice(self.known.get(path) or [self.word()])
            value = value if isinstance(value, str) else self.value(path)
            body["facetQuery"] = self.pick(value, value[: self.random.randint(0, 4)], value[: self.random.randint(0, 9)], self.misspell(value))
        if self.chance(0.4):
            body.update({name: value for name, value in self.search(True).items() if name in (
                "q", "filter", "matchingStrategy", "attributesToSearchOn", "rankingScoreThreshold", "locales")})
        if self.chance(0.3):
            body["exhaustiveFacetCount"] = True
        if self.network and self.chance(0.4):
            body["useNetwork"] = True
        return {"method": "POST", "path": "/indexes/a/facet-search", "body": body}

    def known_id(self):
        return self.random.choice(self.used) if self.used and self.chance(0.85) else self.new_id()

    def similar(self):
        body = {"id": self.known_id(), "embedder": self.random.choice(list(self.dimensions) or ["default"])}
        body.update({name: value for name, value in self.search().items() if name in (
            "offset", "limit", "filter", "attributesToRetrieve", "showRankingScore", "showRankingScoreDetails",
            "rankingScoreThreshold", "retrieveVectors")})
        return {"method": "POST", "path": "/indexes/a/similar", "body": body}

    def browse(self):
        size = self.random.randint
        body = self.parts({
            "offset": size(0, 10), "limit": size(0, 30), "fields": self.some(self.names, 0, 3) + self.pick([], ["*"]),
            "retrieveVectors": True, "ids": [self.known_id() for _ in range(size(0, 4))]}, 0.25)
        if self.able("filterableAttributes", 0.3):
            body["filter"] = self.filter()
        if self.able("sortableAttributes", 0.3):
            body["sort"] = [key for key in self.sort() if key.rpartition(":")[0] not in self.hollow]
        # Meilisearch merges documents of several servers by the type of their coordinates before the distance.
        if self.network and "_geo" not in str(body.get("sort")) and self.chance(0.4):
            body["useNetwork"] = True
        if self.chance(0.3):
            if isinstance(body.get("filter"), list):
                del body["filter"]
            return {"method": "GET", "path": "/indexes/a/documents", "query": self.address(body)}
        return {"method": "POST", "path": "/indexes/a/documents/fetch", "body": body}

    def get(self):
        size = self.random.randint
        name = self.random.choice(list(ROUTES))
        return self.pick(
            {"method": "GET", "path": f"/indexes/a/documents/{self.known_id()}", "query": self.parts(
                {"fields": ",".join(self.some(self.names, 0, 3)), "retrieveVectors": "true"}, 0.3)},
            {"method": "GET", "path": self.pick("/indexes/a/settings", f"/indexes/a/settings/{kebab(name)}")},
            {"method": "GET", "path": self.pick("/indexes/a/stats", "/stats", "/indexes/a", "/indexes", "/version", "/experimental-features")},
            {"method": "POST", "path": "/indexes/a/fields", "body": self.parts({"offset": size(0, 4), "limit": size(0, 8), "filter": self.parts({
                "attributePatterns": [self.pattern()], "displayed": self.chance(0.5), "searchable": self.chance(0.5),
                "sortable": self.chance(0.5), "distinct": self.chance(0.5), "rankingRule": self.chance(0.5),
                "filterable": self.chance(0.5)}, 0.25)}, 0.5)},
            {"method": "GET", "path": "/tasks", "query": {"limit": size(0, 6), "indexUids": "a", **self.parts({
                "statuses": self.pick("failed", "succeeded,failed", "enqueued"), "reverse": "false",
                "types": self.pick("settingsUpdate", "documentAdditionOrUpdate,documentDeletion")}, 0.3)}},
        )

    def question(self):
        kind = self.random.random()
        if "federation" in self.often and kind < 0.5:
            return self.multi()
        if kind < 0.55:
            return {"method": "POST", "path": "/indexes/a/search", "body": self.search()}
        if kind < 0.61:
            return {"method": "GET", "path": "/indexes/a/search", "query": self.address(self.search())}
        if kind < 0.73:
            return self.multi()
        if kind < 0.81:
            return self.facet_search()
        if kind < 0.85:
            return self.similar() if self.dimensions or self.chance(0.1) else self.facet_search()
        if kind < 0.93:
            return self.browse()
        return self.get()

    # Bad input

    def spoil(self, step):
        """Makes one thing wrong with a request, but never leaves searches too little time: what's found then is up to the machine."""
        step = self.spoiled(json.loads(json.dumps(step)))
        try:
            body = json.loads(step["text"]) if "text" in step else step.get("body")
        except ValueError:
            return step
        alone = step["path"].endswith("/search-cutoff-ms")
        time = body if alone else body.get("searchCutoffMs") if isinstance(body, dict) else None
        if isinstance(time, (int, float)) and not isinstance(time, bool) and 0 <= time < 1000:
            step.pop("text", None)
            step["body"] = 5000 if alone else {**body, "searchCutoffMs": 5000}
        return step

    def spoiled(self, step):
        kind = self.random.random()
        if kind < 0.08:
            step["path"] = step["path"].replace("/a", self.pick("/nope", "/a b", "/a,b", "/%C3%A9", "/" + "x" * 600), 1)
            return step
        if kind < 0.12:
            step["method"] = self.pick("GET", "POST", "PUT", "PATCH", "DELETE")
            return step
        if "query" in step and (kind < 0.6 or "body" not in step):
            if step["query"] and self.chance(0.6):
                step["query"][self.random.choice(list(step["query"]))] = self.pick("", "x", "-1", "1.5", "true", "null", "a,b", "[")
            else:
                step["query"][self.pick("limt", "q", "nope", "Limit")] = "1"
            return step
        if "body" not in step:
            step["query"] = {self.pick("limit", "nope", "offset"): self.pick("x", "-1", "2")}
            return step
        if kind < 0.24:
            text = json.dumps(step.pop("body"), ensure_ascii=False)
            at = self.random.randrange(len(text) + 1)
            step["text"] = self.pick(text[:at], text[:at] + self.pick(",", "}", "x", '"') + text[at:], text + text, "", "null")
            step["type"] = self.pick(*["application/json"] * 5, "text/plain", "text/csv", "application/x-ndjson", "")
            return step
        # Anywhere in the body, with a preference for what's near the top.
        inner = step["body"]
        if not isinstance(inner, (dict, list)):
            step["body"] = self.random.choice(JUNK)
            return step
        while True:
            keys = list(inner) if isinstance(inner, dict) else list(range(len(inner)))
            if isinstance(inner, dict) and (not keys or self.chance(0.25)):
                wrong = self.pick("nope", "q", "limit", *((self.misspell(self.random.choice(keys)),) if keys else ()))
                inner[wrong] = self.random.choice(JUNK)
                return step
            if not keys:
                inner.append(self.random.choice(JUNK))
                return step
            key = self.random.choice(keys)
            if isinstance(inner[key], (dict, list)) and self.chance(0.6):
                inner = inner[key]
                continue
            if isinstance(inner[key], str) and inner[key] and self.chance(0.6):
                at = self.random.randrange(len(inner[key]))
                inner[key] = inner[key][:at] + self.pick("", "(", "'", "=", " AND ", ":", ",", "[") + inner[key][at + 1 :]
            else:
                inner[key] = self.random.choice(JUNK)
            return step

    # Writes

    def add(self, count, index="a"):
        documents = [self.document(self.new_id()) for _ in range(count)]
        self.learn(self.random.sample(documents, min(count, 1000)))
        if index == "a":
            documents += self.crowds
            self.crowds = []
        step = {"method": self.pick("POST", "POST", "PUT"), "path": f"/indexes/{index}/documents", "body": documents}
        if self.chance(0.3):
            step["query"] = {"primaryKey": "id"}
        if self.chance(0.05) or count > 5000:
            step["text"] = "\n".join(json.dumps(document, ensure_ascii=False) for document in step.pop("body"))
            step["type"] = "application/x-ndjson"
        return step

    def change(self):
        kind = self.random.randrange(12)
        if self.repeats and kind < 6:
            kind += 4 if kind > 1 else 8
        size = self.random.randint
        if kind < 2:
            return self.add(size(1, self.large // 5 if self.large and self.chance(0.5) else 10))
        if kind < 4:
            # Parts of documents, which keep the rest of what they had.
            documents = [self.parts(self.document(self.new_id()), 0.4) for _ in range(size(1, 8))]
            documents = [{"id": self.known_id(), **document} for document in documents]
            self.learn(documents)
            return {"method": "PUT", "path": "/indexes/a/documents", "body": documents,
                    "query": self.parts({"skipCreation": "true"}, 0.2)}
        if kind == 4:
            return self.pick(
                {"method": "DELETE", "path": f"/indexes/a/documents/{self.known_id()}"},
                {"method": "POST", "path": "/indexes/a/documents/delete-batch",
                 "body": [self.known_id() for _ in range(size(0, self.large // 10 or 9))]})
        if kind == 5:
            return {"method": "POST", "path": "/indexes/a/documents/delete", "body": {"filter": self.filter()}}
        if kind < 9:
            name = self.random.choice(list(ROUTES))
            if self.large and name == "embedders" or self.several and name == "distinctAttribute":
                return self.change()
            path = f"/indexes/a/settings/{kebab(name)}"
            if self.chance(0.25):
                self.current.pop(name, None)
                if name == "embedders":
                    self.dimensions = {}
                return {"method": "DELETE", "path": path}
            return {"method": ROUTES[name], "path": path, "body": self.set(name)}
        if kind == 9:
            return {"method": "PATCH", "path": "/indexes/a/settings", "body": self.settings()}
        if kind == 10:
            return self.pick(
                {"method": "DELETE", "path": "/indexes/a/documents"}, {"method": "DELETE", "path": "/indexes/a/settings"},
                {"method": "POST", "path": "/swap-indexes", "body": [{"indexes": ["a", "b"], **self.pick({}, {}, {"rename": True})}]},
                {"method": "PATCH", "path": "/indexes/a", "body": {"primaryKey": self.pick("id", "title")}},
                {"method": "POST", "path": "/indexes", "body": {"uid": "a"}})
        return self.spoil(self.change())

    # The whole

    def prepare(self):
        """Chooses the fields and words of index `a`, or takes them from the documents given. Returns those."""
        self.texts = []
        self.geo = self.chance(0.3)
        self.ids = self.pick("numbers", "numbers", "words")
        self.fields, self.crowds, documents = {}, [], []
        if self.given:
            count = len(self.given) if self.whole else self.large or self.random.randint(5, 400)
            documents = self.given if self.whole else self.random.sample(self.given, min(count, len(self.given)))
            self.geo = False
            self.learn(documents if len(documents) < 1000 else self.random.sample(documents, 1000))
            self.words = [word for text in self.random.sample(self.texts, min(60, len(self.texts))) for word in text.split()][:400] or ["a"]
        else:
            topics = ["english"] + self.some(self.topics, 4 if "languages" in self.often else 0, None if "languages" in self.often else 3)
            words = [word for topic in topics for word in WORDS[topic].split()]
            self.words = self.random.sample(words, min(len(words), self.pick(6, 15, 40, 100)))
            self.words += [LONG] if self.chance(0.1) else []
            self.categories = [self.word() for _ in range(4)] + ["Red", "red"]
            self.fields = self.make_fields()
            if "beginnings" in self.often:
                self.crowd()
        self.names = list(self.fields) or list(self.known)
        for name in list(self.names):
            self.names += {"author": ["author.name", "author.born.year", "author.born.city"],
                           "cast": ["cast.name", "cast.age"], "mixed": ["mixed.deep.er"]}.get(name, [])
        return documents

    def crowd(self):
        """Beginnings that 100 words or more have: Meilisearch looks those up in another way than others.
        No other document gets the ids of these: it keeps a beginning as it was once fewer words have it."""
        texts = [name for name in ("title", "overview", "description", "tags") if name in self.fields] or ["title"]
        for word in self.some(self.words, 1, 3):
            beginning = word[: self.random.randint(1, 4)]
            self.words.append(beginning)
            self.crowds.append({"id": 10**7 + len(self.crowds), self.pick(*texts): " ".join(f"{beginning}{number}" for number in range(100, 200))})

    def questions(self, count):
        for _ in range(count):
            step = self.question()
            self.steps.append(self.spoil(step) if self.chance(0.08) else step)

    def renew_prefixes(self):
        """Meilisearch keeps what it knows of the beginnings of 100 words or more when settings change what words there are,
        or when documents go and leave fewer words.

        In languages with few letters, or without spaces, a few hundred documents have that many."""
        if ("/settings" in self.steps[-1]["path"] or "beginnings" in self.often) and self.current.get("prefixSearch") != "disabled":
            path = "/indexes/a/settings/prefix-search"
            self.steps += [{"method": "PUT", "path": path, "body": value} for value in ("disabled", "indexingTime")]

    def distinct_offsets(self):
        """Offsets around both the group count and the document count, through both search pipelines."""
        n = self.random.randint(2, 10)
        docs = [{"id": i, "g": 1, "t": "red blue"} for i in range(n)] + [{"id": n, "g": 2, "t": "red"}]
        steps = [{"method": "PATCH", "path": "/indexes/a/settings",
                  "body": {"filterableAttributes": ["g"], "sortableAttributes": ["id"], "searchableAttributes": ["t"]}},
                 {"method": "POST", "path": "/indexes/a/documents", "body": docs}]
        query = {"distinct": "g", "filter": "g = 1", "facets": ["g"], "limit": 1}
        past = {**query, "offset": n + 1}
        for legacy in (False, True):
            if legacy:
                steps.append({"method": "PATCH", "path": "/experimental-features", "body": {"legacySearch": True}})
            for body in (past, {**query, "offset": n}, {**query, "offset": 1, "limit": 0, "sort": ["id:desc"]},
                         {**past, "q": "red blue", "rankingScoreThreshold": 0.9}):
                steps.append({"method": "POST", "path": "/indexes/a/search", "body": body})
            steps.append({"method": "POST", "path": "/multi-search", "body": {"queries": [{"indexUid": "a", **past}]}})
            steps.append({"method": "POST", "path": "/multi-search", "body": {
                "queries": [{"indexUid": "a", "filter": "g = 1"}],
                "federation": {"offset": n + 1, "limit": 1, "distinct": "g", "facetsByIndex": {"a": ["g"]}}}})
        return steps

    def make(self):
        documents = self.prepare()
        settings = {"method": "PATCH", "path": "/indexes/a/settings", "body": self.settings()}
        if self.given:
            size = min(BATCH, self.large // 3) if self.large else self.pick(len(documents), len(documents) // 3 + 1)
            adds = [{"method": "POST", "path": "/indexes/a/documents", "query": {"primaryKey": "id"} if "id" in documents[0] else {},
                     "body": documents[at : at + size]} for at in range(0, len(documents), size)]
        elif self.large:
            size = min(BATCH, self.large // 3)
            adds = [self.add(self.random.randint(size // 2, size)) for _ in range(self.large * 4 // 3 // size)]
        else:
            adds = [self.add(self.pick(1, 5, 20, 60, 150)) for _ in range(self.pick(1, 1, 1, 2, 3))]
        if self.large:
            settings["body"]["searchCutoffMs"] = self.set("searchCutoffMs")
        # Settings mostly come first, but have to do the same when documents are there already.
        self.steps = [settings, *adds]
        if self.chance(0.3):
            self.steps = [*adds, settings]
            settings["body"].get("typoTolerance", {}).pop("disableOnNumbers", None)
            self.renew_prefixes()
        self.begun = True
        if self.chance(0.4):
            self.steps += [{"method": "PATCH", "path": "/indexes/b/settings", "body": self.settings("b")}]
            self.other = True
            self.steps += [self.add(self.random.randint(1, 20), "b")] if not self.given else []
        if self.network:
            alike = settings["body"] if self.chance(0.8) else self.settings("b")
            self.steps += [{**settings, "body": alike, "to": "far"}, {**self.add(self.pick(1, 20, 60)), "to": "far"}]
        begun = len(self.steps)
        self.questions(1500 if self.whole else 40)
        asked = self.steps[begun:]
        if not self.given:
            for _ in range(self.pick(0, 1, 2, 4)):
                self.steps.append(self.change())
                self.renew_prefixes()
                if self.repeats:
                    # The same questions as before the change, so that nothing old may be kept.
                    self.steps += self.random.sample(asked, 12)
                self.questions(12)
        return self.steps


def kebab(name):
    return "".join("-" + letter.lower() if letter.isupper() else letter for letter in name)


def make(seed, documents=None, whole=False, skip=(), large=0, network=False, often=()):
    """`skip` has names of WORDS to do without, `large` is about how many documents to have, or 0.
    With `network`, some requests are for another server, which has an index `a` of its own.
    `often` has names of parameters that most searches should have, and of settings that most indexes should.
    It may also have `languages` for words of many languages together, `beginnings` for ones that 100 words
    have, `far` for texts of 300 to 1,500 words, `federation` for searches in several indexes, and `settings`
    for changes of settings with the same questions before and after."""
    maker = Maker(seed, documents, whole, skip, large, network, often)
    # Keep the sequence of random choices unchanged for ordinary cases.
    if not (documents or large or network) and ("legacySearch" in often or (not any(often) and random.Random(f"offset:{seed}").randrange(50) == 0)):
        return maker.distinct_offsets()
    return maker.make()
