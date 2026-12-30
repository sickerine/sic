"""Compares marked and cropped documents and the places of matches with Meilisearch's.

usage: compare.py MEILISEARCH FORMAT TEXT FOLDER [--seed N] [--documents N] [--queries N] [--show N]

MEILISEARCH is started on a free port with its database in FOLDER, which has to be new or empty.
FORMAT and TEXT are built from sic.programs.format.main and sic.programs.text.main. What a query looks for is
worked out here, as far as it goes without typos: its words, words that start with the last one,
its phrases and synonyms.
"""

import argparse, json, random, subprocess, sys, time, unicodedata, urllib.request
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from engine import free_port  # noqa: E402

LETTERS = {
    "Latin": "abcdefghijklmnopqrstuvwxyzéàçöåñüÉÀß",
    "Greek": "αβγδεζηθικλμνξοπρστυφχψωςάέ",
    "Cyrillic": "абвгдежзийклмнопрстуфхцчшщъыьэюяё",
    "Hebrew": "אבגדהוזחטיכלמנסעפצקרשת",
    "Arabic": "ابتثجحخدذرزسشصضطظعغفقكلمنهوي",
}
BETWEEN = [" "] * 14 + [", ", ". ", "-", "'", " (", ") ", "! ", "\n", "… ", "？", "  ", "/", " — "]


def word(r, script):
    w = "".join(r.choice(LETTERS[script]) for _ in range(r.randint(3, 9)))
    if r.random() < 0.2:
        w = w[0].upper() + w[1:]
    if r.random() < 0.05:
        w = unicodedata.normalize("NFD", w)
    if r.random() < 0.05:
        w = w[:2] + "ﬁ" + w[2:]
    return w


LOCALES = [{}, {}, {}, {"locales": ["fa"]}, {"locales": ["ar"]}]
NAMES = ["t", "a", "b", "ab", "a.b", "t.a", "a.b.c"]


def value(r, text, depth):
    """Something to put in a document, up to so many levels deep."""
    k = r.random()
    if depth > 0 and k < 0.25:
        return {n: value(r, text, depth - 1) for n in r.sample(NAMES[:4] if depth < 3 else NAMES, r.randint(0, 3))}
    if depth > 0 and k < 0.4:
        return [value(r, text, depth - 1) for _ in range(r.randint(0, 4))]
    if k < 0.5:
        return r.choice([None, True, False, 0, 7, -12, 3.25, 1200, 10**15, 0.001])
    return text()


def paths(x, before=""):
    """The names of everything in a document, in order."""
    if isinstance(x, list):
        for y in x:
            if isinstance(y, (dict, list)):
                yield from paths(y, before)
    elif isinstance(x, dict):
        for k, y in x.items():
            yield before + k
            yield from paths(y, before + k + ".")


def lines(program, rows):
    p = subprocess.run(program, input="".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows).encode(), stdout=subprocess.PIPE, check=True)
    return [json.loads(x) for x in p.stdout.decode().split("\n") if x]


class Server:
    def __init__(self, program, folder):
        self.port = free_port()
        self.process = subprocess.Popen(
            [program, "--db-path", f"{folder}/db", "--dump-dir", f"{folder}/dumps", "--snapshot-dir", f"{folder}/snapshots",
             "--no-analytics", "--http-addr", f"127.0.0.1:{self.port}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                self.ask("GET", "/health")
                return
            except OSError:
                time.sleep(0.1)
        raise SystemExit("Meilisearch didn't start")

    def ask(self, method, path, body=None):
        q = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", method=method, data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(q) as a:
            return json.load(a)

    def do(self, method, path, body):
        t = self.ask(method, path, body)["taskUid"]
        while True:
            a = self.ask("GET", f"/tasks/{t}")
            if a["status"] in ("succeeded", "failed"):
                assert a["status"] == "succeeded", a
                return
            time.sleep(0.02)


def main():
    a = argparse.ArgumentParser()
    for x in ("meilisearch", "format", "text", "folder"):
        a.add_argument(x)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--documents", type=int, default=60)
    a.add_argument("--queries", type=int, default=1500)
    a.add_argument("--show", type=int, default=3)
    a = a.parse_args()
    r = random.Random(a.seed)
    words = [word(r, s) for s in ["Latin"] * 5 + list(LETTERS) for _ in range(6)] + ["12", "7", "3"]
    stop = r.sample(words, 3)

    def text():
        t = "".join(r.choice(words) + r.choice(BETWEEN) for _ in range(r.choice([3, 12, 40, 150])))
        return r.choice(BETWEEN) + t if r.random() < 0.3 else t

    documents = [{"id": i, "t": text()} | {n: value(r, text, 3) for n in r.sample(NAMES[1:], r.randint(1, 4))} for i in range(a.documents)]
    every = list(dict.fromkeys(k for d in documents for k in d))
    every += list(dict.fromkeys(p for d in documents for p in paths(d) if p not in every))
    shown = every if r.random() < 0.4 else ["id", "t"] + r.sample(every[2:], (len(every) - 2) // 2)
    shown = [x for x in every if x in shown]
    synonyms = {}
    for w in r.sample(words, 6):
        synonyms[w] = [" ".join(r.sample(words, r.randint(1, 3))) for _ in range(r.randint(1, 2))]

    def tokens(text, **locales):
        return lines([a.text, "tokens"], [{"text": text, "stop": stop, **locales}])[0]["tokens"]

    languages = {"a*": r.choice([["fa"], ["ara", "eng"]])} if r.random() < 0.5 else {}
    dictionary = sorted({w for x in lines([a.text, "tokens"], [{"text": t, "stop": stop, **({"locales": languages["a*"]} if languages and k.startswith("a") else {})}
                                                                  for d in documents for k, t in texts(d)]) for w, _ in x["words"]})
    known = lambda x, **locales: [t[1] for t in tokens(x, **locales) if t[0] == "word"]
    # A query without languages has those of all fields that have some, and its synonyms are read like it.
    usual = {"locales": sorted(languages["a*"])} if languages else {}
    same = {str(l): {" ".join(known(k)): [known(x, **l) for x in v] for k, v in synonyms.items()} for l in [usual, *LOCALES]}

    server = Server(a.meilisearch, a.folder)
    try:
        server.do("POST", "/indexes", {"uid": "a", "primaryKey": "id"})
        server.do("PATCH", "/indexes/a/settings", {"stopWords": stop, "synonyms": synonyms, "typoTolerance": {"enabled": False},
                                                        "localizedAttributes": [{"attributePatterns": [k], "locales": v} for k, v in languages.items()],
                                                        "displayedAttributes": ["*"] if shown == every else shown})
        server.do("POST", "/indexes/a/documents", documents)
        asked = right = 0
        for n in range(a.queries):
            q = []
            size = r.randint(1, 4)
            for i in range(size):
                w = r.choice(words)
                if r.random() < 0.25:
                    t = r.choice(documents)["t"].split()
                    k = r.randrange(len(t))
                    q.append('"' + " ".join(t[k:k + r.randint(1, 5)]).replace('"', "") + '"')
                elif i == size - 1 and r.random() < 0.5:
                    # Pieces of words in other places could make up a word together.
                    q.append(w[:r.randint(1, len(w))])
                else:
                    q.append(w)
            q = " ".join(q)
            if r.random() < 0.2:
                q += " "
            names = every + ["nothing", "t.nothing"]
            wish = {"highlight": r.choice([[], ["*"], r.sample(names, 2), ["t"]]), "marker": r.choice(["…", "", "[cut]"]), "places": r.random() < 0.6,
                    "crop": [x + r.choice(["", ":1", ":2", ":5", ":40", ":0", ":x"]) for x in r.choice([[], ["*"], ["t"], r.sample(names, 2), ["t", "*"], ["*", "t"]])],
                    "crop_length": r.choice([0, 1, 3, 10])}
            wanted = r.choice([["*"], ["*"], r.sample(names, 3), []])
            if apart(wish["crop"], every):
                continue
            locales = r.choice(LOCALES)
            hits = server.ask("POST", "/indexes/a/search", {
                "q": q, "limit": 5, "showMatchesPosition": wish["places"], "attributesToHighlight": wish["highlight"], "cropMarker": wish["marker"],
                "attributesToCrop": wish["crop"], "cropLength": wish["crop_length"], "attributesToRetrieve": wanted + ["id"], **locales})["hits"]
            terms = terms_of(tokens(q, **(locales or usual)), dictionary, same[str(locales or usual)])
            if terms is None or not hits:
                continue
            whole = server.ask("POST", "/indexes/a/documents/fetch", {"ids": [h["id"] for h in hits], "limit": 5})["results"]
            whole = {d["id"]: json.dumps(cut(d, shown, every), ensure_ascii=False) for d in whole}
            of = {"*": locales["locales"]} if locales else {k: v for k in every if k.startswith("a") for v in languages.values()}
            row = {"locales": of, "documents": [whole[h["id"]] for h in hits], "names": every, "displayed": shown, "terms": terms, "stop": stop, **wish,
                   "retrieved": shown if "*" in wanted else [x for x in shown if x in wanted + ["id"]]}
            for h, x in zip(hits, lines([a.format], [row])[0]):
                asked += 1
                h = {k: v for k, v in h.items() if k in ("_formatted", "_matchesPosition")}
                same_one = json.dumps(h, sort_keys=True) == json.dumps(x, sort_keys=True)
                right += same_one
                if not same_one and asked - right <= a.show:
                    print("query", repr(q), {k: v for k, v in row.items() if k not in ("documents", "names", "terms")})
                    for name, theirs, ours in list(differences(h, x))[:3]:
                        print(f"  {name}\n    theirs {str(theirs)[:600]!r}\n    ours   {str(ours)[:600]!r}")
        print(f"{right} of {asked} documents are the same")
        return asked != right
    finally:
        server.process.terminate()
        server.process.wait()


def differences(a, b, name=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in dict.fromkeys([*a, *b]):
            yield from differences(a.get(k, "(nothing)"), b.get(k, "(nothing)"), f"{name}/{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from differences(x, y, f"{name}/{i}")
    elif a != b:
        yield name, a, b


def texts(x, name=""):
    """All texts and numbers with the names of their fields."""
    if isinstance(x, dict):
        for k, y in x.items():
            yield from texts(y, f"{name}.{k}" if name else k)
    elif isinstance(x, list):
        for y in x:
            yield from texts(y, name)
    elif x is not None:
        yield name, x if isinstance(x, str) else json.dumps(x)


def apart(crop, every):
    """Whether the crop lengths depend on which of two nested fields Meilisearch happened to see first."""
    of = {}
    for x in crop:
        name = x.split(":")[0]
        for y in every if name == "*" else [name]:
            of[y] = x
    nested = [x for x in of if x in every and "." in x]
    return any(of[x] != of[y] and y.startswith(x + ".") for x in nested for y in nested)


def cut(x, shown, every):
    """What Meilisearch shows of a document."""
    if shown == every:
        return x
    return {k: part(y, shown, k) for k, y in x.items() if any((n + ".").startswith(k + ".") for n in shown)}


def part(x, names, at):
    if isinstance(x, list):
        return [part(y, names, at) for y in x]
    if not isinstance(x, dict):
        return x
    inside = lambda k: any(f"{n}.".startswith(f"{at}.{k}.") or f"{at}.{k}.".startswith(n + ".") for n in names)
    return {k: part(y, names, f"{at}.{k}") for k, y in x.items() if inside(k)}


def terms_of(tokens, dictionary, synonyms):
    """The terms of a query without its typos; None if it has something this doesn't know."""
    terms = []
    phrase = None
    place = 0
    trailing = bool(tokens) and tokens[-1][0] in ("soft", "hard")
    for i, (kind, w, *_) in enumerate(tokens):
        if kind in ("soft", "hard"):
            for _ in range(w.count('"')):
                if phrase is None:
                    phrase = []
                else:
                    real = [k for k, x in enumerate(phrase) if x is not None]
                    if real:
                        terms.append({"phrases": [phrase], "first": place - len(phrase) + real[0], "last": place - 1})
                    phrase = None
            if phrase and kind == "hard":
                return None
            if "-" in w:
                return None
            continue
        if phrase is not None:
            phrase.append(None if kind == "stop" else w)
            place += 1
            continue
        if kind == "stop" and not (i == len(tokens) - 1):
            place += 1
            continue
        t = {"words": [], "first": place, "last": place, "phrases": [p for p in synonyms.get(w, []) if p]}
        if i == len(tokens) - 1:
            t.update(prefix=True, typed=len(w), words=[x for x in dictionary if x.startswith(w)])
        elif w in dictionary:
            t["words"] = [w]
        terms.append(t)
        place += 1
    if phrase is not None:
        return None
    return terms


if __name__ == "__main__":
    sys.exit(main())
