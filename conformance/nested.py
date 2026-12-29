"""Random cases for `compare.py --nested`: fields inside other fields, wherever a field can be named.

A field that's asked for has neighbours in the same object that aren't, with the same words. There are enough documents, and enough
words that begin the same way, for what sic only does in larger indexes. Nothing changes after the documents came: what
Meilisearch then keeps of beginnings that many words have is its own affair, see not-tested.md.
"""

import random

STEMS = "me re sea sun red star rive meta river".split()
SEARCHABLE = [
    ["book.title", "body"], ["book.title", "body"], ["body", "book.title"], ["book.title"], ["book.title", "body", "parts.name"],
    ["parts.name", "book.title"], ["book.author.name", "body"], ["book.author", "book.title"], ["book", "body"], ["parts", "body"], ["*"],
]
NAMES = ["book.title", "book.note", "book.author.name", "book.author.note", "parts.name", "parts.note", "body"]
WIDER = ["book", "book.author", "parts", "book.*", "parts.*", "*"]
VALUES = ["book.year", "book.kind", "book.author.born", "parts.size", "parts.kind"]


class Maker:
    def __init__(self, seed):
        self.random = random.Random(seed)
        self.stems = self.random.sample(STEMS, self.pick(1, 2, 4))
        # How many longer words begin with each. From some hundreds on, sic reads the field of a few documents instead of their lists.
        self.endings = self.pick(3, 600, 3000)
        self.count = self.pick(1200, 4000, 9000)

    def pick(self, *some):
        return self.random.choice(some)

    def chance(self, share):
        return self.random.random() < share

    def word(self):
        stem = self.pick(*self.stems)
        longer = f"{stem}{self.random.randrange(self.endings)}"
        return self.pick(stem, stem, longer, longer, stem[: self.random.randint(2, len(stem))])

    def text(self, *lengths):
        return " ".join(self.word() for _ in range(self.pick(*lengths)))

    def value(self, name):
        many = self.count // 4
        return {"year": self.random.randint(1990, 1999), "kind": self.pick("a", "b", "c", f"k{self.random.randrange(many)}"),
                "born": self.random.randrange(many), "size": self.random.randint(0, 9)}[name.split(".")[-1]]

    def some(self, whole):
        """An object without a few of its members."""
        return {name: value for name, value in whole.items() if not self.chance(0.07)}

    def document(self, number):
        author = self.some({"note": self.text(1, 2), "name": self.text(1, 2), "born": self.value("born")})
        book = self.some({"note": self.text(1, 3), "title": self.text(1, 1, 2, 4), "year": self.value("year"), "kind": self.value("kind"), "author": author})
        part = lambda: self.some({"note": self.text(1, 2), "name": self.text(1, 2), "kind": self.value("kind"), "size": self.value("size")})
        members = list(self.some({"book": book, "body": self.text(1, 2, 6), "parts": [part() for _ in range(self.pick(0, 1, 1, 3))]}).items())
        self.random.shuffle(members)
        return {"id": number, **dict(members)}

    def settings(self):
        body = {"searchableAttributes": self.pick(*SEARCHABLE), "filterableAttributes": self.pick(VALUES, VALUES, ["book", "parts"]), "sortableAttributes": VALUES}
        self.searchable = body["searchableAttributes"]
        if self.chance(0.2):
            body["rankingRules"] = self.pick(["sort", "words", "typo", "proximity", "attribute", "exactness"], ["words", "typo", "exactness", "attribute"],
                                             ["attribute", "words", "typo"], ["words", "book.year:desc", "typo", "attribute"])
        if self.chance(0.2):
            body["distinctAttribute"] = self.pick("book.kind", "book.author.born", "parts.kind")
        if self.chance(0.2):
            body["displayedAttributes"] = ["id", *self.random.sample(NAMES + VALUES + WIDER[:3], 5)]
        if self.chance(0.15):
            body["typoTolerance"] = self.pick({"disableOnAttributes": ["book.title"]}, {"disableOnAttributes": ["parts.name", "body"]}, {"enabled": False})
        return body

    def query(self):
        words = [self.word() for _ in range(self.pick(1, 1, 1, 2, 3))]
        if self.chance(0.6):
            # One that isn't finished yet, often just what many words begin with.
            words[-1] = self.pick(self.pick(*self.stems), words[-1][: self.random.randint(1, 4)])
        if self.chance(0.05):
            words[0] = f'"{words[0]}"'
        return " ".join(words) + self.pick("", "", "", " ")

    def filter(self):
        name = self.pick(*VALUES)
        value = self.value(name)
        return self.pick(f"{name} = {value}", f"{name} != {value}", f"{name} EXISTS", f"{name} NOT EXISTS", f"{name} IN [{value}, {self.value(name)}]",
                         f"{self.pick('book.year', 'parts.size', 'book.author.born')} {self.pick('>', '<=')} {self.random.randint(0, 9)}")

    def question(self):
        body = {"q": self.query(), "limit": self.pick(1, 1, 1, 3, 20, 100), "showRankingScore": True}
        if self.chance(0.3):
            # Nothing but what somebody types.
            return {"method": "POST", "path": "/indexes/a/search", "body": body}
        if self.chance(0.5):
            body["attributesToRetrieve"] = self.pick(["id"], ["id"], ["book.title"], ["id", "parts.name"], ["book"], ["id", "book.author.name"])
        if self.chance(0.35):
            chosen = [name for name in self.searchable if name != "*"] or NAMES
            body["attributesToSearchOn"] = self.pick([self.pick(*chosen)], [self.pick(*chosen)], [self.pick(*NAMES)], [self.pick(*WIDER)], chosen)
        if self.chance(0.3):
            body["attributesToHighlight"] = self.random.sample(NAMES + WIDER, self.pick(1, 1, 2))
        if self.chance(0.2):
            body["attributesToCrop"] = [name + self.pick("", ":1", ":3") for name in self.random.sample(NAMES + WIDER, self.pick(1, 1, 2))]
            body["cropLength"] = self.pick(1, 3, 10)
        if self.chance(0.2):
            body["showMatchesPosition"] = True
        if self.chance(0.2):
            body["sort"] = [name + self.pick(":asc", ":desc") for name in self.random.sample(VALUES, self.pick(1, 1, 2))]
        if self.chance(0.2):
            body["filter"] = self.filter()
        if self.chance(0.2):
            body["distinct"] = self.pick("book.kind", "book.author.born", "parts.kind")
        if self.chance(0.1):
            body["facets"] = self.random.sample(VALUES, 2)
        if self.chance(0.2):
            body["showRankingScoreDetails"] = True
        if self.chance(0.15):
            body["matchingStrategy"] = self.pick("all", "frequency")
        if self.chance(0.15):
            body["offset"] = self.pick(1, 5, 50)
        return {"method": "POST", "path": "/indexes/a/search", "body": body}


def make(seed):
    maker = Maker(seed)
    steps = [{"method": "PATCH", "path": "/indexes/a/settings", "body": maker.settings()}]
    documents = [maker.document(number) for number in range(maker.count)]
    parts = maker.pick(1, 1, 3)
    size = -(-len(documents) // parts)
    steps += [{"method": "POST", "path": "/indexes/a/documents", "body": documents[at : at + size]} for at in range(0, len(documents), size)]
    return steps + [maker.question() for _ in range(80)]
