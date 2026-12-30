"""Search the same index between changes of settings and runs of one-document updates."""

import random

from cases import RULES, WORDS


def make(seed):
    r = random.Random(seed)
    words = r.sample([w for w in WORDS["english"].split() if len(w) >= 4], 6)
    first, second = words[:2]
    genres = r.sample(["river", "forest", "desert", "lake", "ocean", "field", "hill"], r.randint(3, 7))
    old, new = r.sample(["quartz", "zephyr", "oxbow", "fjord"], 2)
    size = r.choice([60, 180, 600])
    steps = []

    def send(method, path, body):
        steps.append({"method": method, "path": "/indexes/a/" + path, "body": body})

    def text():
        return " ".join(r.choices(words, k=r.randint(1, 5)))

    def rank():
        return r.choice([r.randrange(5), r.randrange(size), [r.randrange(5), r.randrange(size)]])

    # Only the first document has the value we replace and look for again.
    docs = [{"id": i, "title": text(), "body": text(), "genre": r.choice(genres), "rank": rank()} for i in range(size)]
    docs[0].update(title=first + " " + second, body=first, genre=old, rank=-1)
    settings = {"searchableAttributes": ["title", "body"], "rankingRules": RULES}
    send("PATCH", "settings", {**settings, "filterableAttributes": ["genre", "rank"], "sortableAttributes": ["rank", "genre"]})
    send("POST", "documents", docs)

    # Hold the questions fixed so a change of answers can be traced to the last writes.
    questions = []
    for query in [first, first + " " + second, second[:3], second + " " + first]:
        order = ["rank:asc" if query == first else "rank:" + r.choice(["asc", "desc"])]
        if r.randrange(2):
            order.append("genre:" + r.choice(["asc", "desc"]))
        search = {"q": query, "sort": order, "distinct": "genre", "rankingScoreThreshold": r.choice([0.2, 0.5, 0.8, 0.95]),
                  "facets": ["genre", "rank"], "showRankingScore": True, "attributesToRetrieve": ["id", "genre", "rank"]}
        questions += [{**search, "page": 1, "hitsPerPage": 3}, {**search, "offset": 1, "limit": 2}]

    def ask():
        for body in questions:
            send("POST", "search", body)
        for value in (old, new):
            send("POST", "facet-search", {"facetName": "genre", "facetQuery": value, "exhaustiveFacetCount": True})
        send("POST", "facet-search", {"facetName": "genre", "q": first, "filter": "rank >= 2", "exhaustiveFacetCount": True})

    def edit(value):
        # Some ids change several times. No intervening question reads the lists or facet values.
        ids = r.sample(range(1, size), r.randint(4, 12))
        for _ in range(r.choice([12, 24, 48])):
            changes = {"title": text(), "body": text(), "genre": r.choice(genres), "rank": rank()}
            fields = r.sample(list(changes), r.randint(1, 3))
            send("PUT", "documents", [{"id": r.choice(ids), **{key: changes[key] for key in fields}}])
        send("PUT", "documents", [{"id": 0, "genre": value, "rank": size + 1 if value == new else -1, "title": first + " " + text()}])

    ask()
    edit(new)
    ask()
    rules = [rule for rule in RULES if rule != "sort"]
    rules.insert(r.choice([0, 1, len(rules)]), "sort")
    send("PATCH", "settings", {"searchableAttributes": ["body"], "rankingRules": rules})
    ask()
    edit(old)
    ask()
    send("PATCH", "settings", settings)
    ask()
    return steps
