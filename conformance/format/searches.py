"""Compares what two servers mark, crop and place in the hits of the same searches, with typos and
beginnings of words, where it depends on the words that a search takes for matches.

usage: searches.py MEILISEARCH SIC FOLDER [--seed N] [--documents N] [--words N] [--queries N] [--show N] [--texts FILE]

Both are started on free ports with their databases in FOLDER, which has to be new or empty. Only
hits that both found are compared. Texts are made up, or taken from FILE, a JSON string to a line, with searches for
parts of them, also with other widths, Kana and typos.
"""

import argparse, json, random, sys, unicodedata, urllib.error

from compare import Server, differences

LETTERS = "aabcdeeilmnoorrsttu"
OTHERS = ["こ", "の", "度", "クーポン", "で", "無料", "スパゲッティー", "カンー", "ガラス", "頂きました", "化妆", "包", "中国", "人民", "한국어", "의", "형태", "ภาษา", "ไทย", "jump。", "Ærø", "straße", "ﬁt"]
BETWEEN = [" "] * 14 + [", ", ". ", "-", "'", "。", "\n"]


def change(r, w):
    """A word with a typo or two, or cut off."""
    for _ in range(r.choice([0, 0, 1, 1, 2])):
        i = r.randrange(len(w))
        w = r.choice([w[:i] + w[i + 1:], w[:i] + r.choice(LETTERS) + w[i:], w[:i] + r.choice(LETTERS) + w[i + 1:], w[:i] + w[i:i + 2][::-1] + w[i + 2:]]) or w
    return w[:r.randint(1, len(w))] if r.random() < 0.3 else w


def part(r, text):
    """A few letters of a text, as somebody else might write them."""
    i = r.randrange(len(text) or 1)
    w = text[i:i + r.randint(1, 8)] or "a"
    way = r.randrange(8)
    if way == 0:
        w = unicodedata.normalize("NFKC", w)
    elif way == 1:
        w = "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in w)
    elif way == 2:
        w = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in w)
    elif way == 3 and len(w) > 2:
        i = r.randrange(len(w))
        w = r.choice([w[:i] + w[i + 1:], w[:i] + w[i:i + 2][::-1] + w[i + 2:], w[:i] + r.choice(text) + w[i:], w[:i] + " " + w[i:]])
    return w


def main():
    a = argparse.ArgumentParser()
    for x in ("meilisearch", "sic", "folder"):
        a.add_argument(x)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--documents", type=int, default=200)
    a.add_argument("--words", type=int, default=40, help="how many different words; from about 1500 on many beginnings are common")
    a.add_argument("--queries", type=int, default=2000)
    a.add_argument("--show", type=int, default=3)
    a.add_argument("--texts")
    a = a.parse_args()
    r = random.Random(a.seed)
    words = ["".join(r.choice(LETTERS) for _ in range(r.randint(2, 10))) for _ in range(a.words)]
    # Words that are close to one another.
    words += [change(r, w) for w in words for _ in range(3)]
    words += [r.choice(words) + r.choice(words) for _ in range(20)] + OTHERS * r.choice([1, 1, 8])

    texts = [x for x in map(json.loads, open(a.texts)) if x] if a.texts else []
    if texts:
        words = [part(r, r.choice(texts)) for _ in words]

    def text():
        if texts:
            return r.choice(texts)[:r.choice([60, 300, 1000])]
        return "".join(r.choice(words) + r.choice(BETWEEN) for _ in range(r.choice([2, 6, 20])))

    documents = [{"id": i, "n": r.randrange(6), "t": text(), "u": [text() for _ in range(r.randint(0, 2))]} for i in range(a.documents)]
    if r.random() < 0.3:
        # Vectors that no embedder is for are a field like others, but not shown.
        for d in r.sample(documents, len(documents) // 3):
            d["_vectors"] = {"x": [1, 2]}
    settings = {"synonyms": {w: [" ".join(r.sample(words, r.randint(1, 2)))] for w in r.sample(words, 5)}, "stopWords": r.sample(words, 2),
                "filterableAttributes": ["n"], "sortableAttributes": ["n"], "searchableAttributes": ["t", "u"],
                "displayedAttributes": r.choice([["*"], ["*"], ["id", "t"], ["u", "n", "id"]]),
                "nonSeparatorTokens": r.choice([[], [], ["-"]]), "proximityPrecision": r.choice(["byWord", "byWord", "byAttribute"]),
                "localizedAttributes": r.choice([None, None, [{"attributePatterns": [r.choice(["*", "t"])], "locales": r.choice([[], ["jpn"], ["cmn"], ["jpn", "cmn"]])}]]),
                "rankingRules": r.sample(["words", "sort", "typo", "proximity"], 4) + ["attribute", "exactness"],
                "typoTolerance": {"minWordSizeForTypos": r.choice([{"oneTypo": 5, "twoTypos": 9}, {"oneTypo": 3, "twoTypos": 5}])}}
    servers = []
    try:
        for i, program in enumerate((a.meilisearch, a.sic)):
            s = Server(program, f"{a.folder}/{i}")
            servers.append(s)
            s.do("POST", "/indexes", {"uid": "a", "primaryKey": "id"})
            s.do("PATCH", "/indexes/a/settings", settings)
            s.do("POST", "/indexes/a/documents", documents)
        asked = right = 0
        for _ in range(a.queries):
            q = " ".join(change(r, r.choice(words)) for _ in range(r.randint(1, 4)))
            if r.random() < 0.3:
                # What follows each other in a document, so that all words match, and their joins too.
                there = r.choice(documents)["t"].split(" ")
                i = r.randrange(len(there))
                q = " ".join(r.choice([w, w, change(r, w or "a")]) for w in there[i:i + r.randint(2, 4)])
            if texts and r.random() < 0.7:
                q = " ".join(part(r, r.choice(documents)["t"]) for _ in range(r.randint(1, 3)))
            if r.random() < 0.1:
                q = f'"{q}"'
            elif r.random() < 0.15:
                # Some of the words, or from one on to the end.
                parts = q.split(" ")
                i = r.randrange(len(parts))
                j = r.randint(i + 1, len(parts))
                q = " ".join(parts[:i] + ['"' + " ".join(parts[i:j]) + r.choice(['"', '"' if j < len(parts) else ""])] + parts[j:])
            if r.random() < 0.2:
                q += " "
            wish = {"q": q, "limit": 50, "showMatchesPosition": True, "attributesToHighlight": ["*"],
                    "matchingStrategy": r.choice(["last", "all", "frequency"])}
            if r.random() < 0.3:
                wish |= {"attributesToCrop": ["t"], "cropLength": r.choice([1, 3, 10])}
            if r.random() < 0.3:
                wish["filter"] = f"n = {r.randrange(6)}"
            if r.random() < 0.3:
                wish["sort"] = [r.choice(["n:asc", "n:desc"])]
            if r.random() < 0.3:
                wish |= {"offset": r.choice([1, 3, 20]), "limit": r.choice([1, 5, 50])}
            if r.random() < 0.3:
                wish["attributesToRetrieve"] = r.choice([["id"], ["t", "id"], ["id", "u", "n"], ["id", "_vectors"]])
            if r.random() < 0.3:
                wish["attributesToHighlight"] = r.choice([[], ["t"], ["n", "u"]])
            if r.random() < 0.3:
                wish["showMatchesPosition"] = False
            if r.random() < 0.3:
                wish["showRankingScore"] = True
            if r.random() < 0.2:
                wish["attributesToSearchOn"] = [r.choice("tu")]
            if r.random() < 0.1:
                wish["locales"] = r.choice([[], ["jpn"], ["cmn"]])
            found = []
            try:
                for s in servers:
                    found.append({h["id"]: h for h in s.ask("POST", "/indexes/a/search", wish)["hits"]})
            except urllib.error.HTTPError as e:
                # Meilisearch fails when it crops a text that ends with a phrase longer than the part to show.
                if e.code != 500 or found:
                    raise
                continue
            theirs, ours = found
            wrong = False
            for k in theirs.keys() & ours.keys():
                asked += 1
                x, y = (h[k] for h in (theirs, ours))
                x.pop("_rankingScore", 0), y.pop("_rankingScore", 0)
                right += x == y
                if x != y and not wrong:
                    wrong = True
                    a.show -= 1
                    if a.show >= 0:
                        print("query", json.dumps(wish, ensure_ascii=False), settings["typoTolerance"], "document", k)
                        for name, p, o in list(differences(x, y))[:3]:
                            print(f"  {name}\n    theirs {str(p)[:600]!r}\n    ours   {str(o)[:600]!r}")
        print(f"{right} of {asked} hits are the same")
        return asked != right
    finally:
        for s in servers:
            s.process.terminate()
            s.process.wait()


if __name__ == "__main__":
    sys.exit(main())
