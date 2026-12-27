#!/usr/bin/env python3
"""Boolean searches in Elasticsearch and sic, over the same words of the same records, each counted exactly.

    race.py questions RAW                make WORK/boolean.json from what questions.py wrote
    race.py check                        compare the counts of both sides
    race.py warm|cold|once|many SIDE...  times of `elastic`, `sic`, `until` (Elasticsearch counting up to 10,000) and `before` (an older
                                         sic, BEFORE in the environment) in turns. `once` asks each question a single time on a
                                         fresh server whose files aren't in memory, three times over
    race.py tables SIC NAME              write the numbers to ../boolean.json and print them as tables. SIC is its commit, and
                                         the Elasticsearch measured under NAME is the one that counts

Both are asked over HTTP and give 10 whole records by relevance, or 100 by year, and the exact number of all. sic gets the text
of a search, Elasticsearch the same tree as its own queries: `term`, `prefix`, `wildcard`, `match_phrase`, `intervals` and
`bool`. Its index has sic's words at sic's places, so the numbers have to be the same.

KINDS in the environment has the kinds of questions to ask, with `;` between them. WORK, SIC and BOOLEAN there are the folder of engines/race.py, sic, and the program that sic.boolean.main builds.
The rest is as in engines/race.py. Results go to WORK/boolean-results.json.
"""
import datetime, itertools, json, multiprocessing, os, random, statistics, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../engines"))
import machine, race
from engines import Http
from race import WORK, YEAR, Refused

BOOLEAN = os.environ.get("BOOLEAN", os.path.expanduser("~/.cache/sic/work/boollang/boolean"))
NAME = os.environ.get("NAME", "")  # to keep results of several states of one side
COMMON = "the of and in a for with on to study analysis effect using based".split()
# Nothing here is rare, so every phrase has to be looked at in many records.
HARD = ['"quality of life" OR "standard of care" OR "point of care" OR "end of life" OR "level of evidence"',
        '"in this study" OR "in this paper" OR "this paper presents" OR "we present a"', '"a case of" OR "a study of" OR "an analysis of"',
        '("quality of life" OR "health related quality of life") NOT "of the"', '"in vitro" OR "in vivo" OR "in situ" OR "ex vivo"',
        '"the effect of" OR "the effects of" OR "the impact of" OR "the role of"', '"the use of" NOT "the use of the"',
        '"on the other hand" OR "in addition to" OR "as well as" OR "in order to"', '"the results of the study" OR "results of this study"',
        '"the development of the" OR "the analysis of the" OR "the structure of the"', '(the OR of) NEAR/2 (and OR in)', '"of the"']

NAMES = {"words": "2 to 4 words joined by AND", "groups": "groups of OR joined by AND", "not a common word": "NOT a common word", "phrases": "a phrase",
         "near": "two words with NEAR/3", "beginnings": "a beginning of a word and a word", "hard phrases": "phrases of common words",
         "small reviews": "search for a review, 5 to 19 terms", "reviews": "search for a review, 20 to 183 terms", "reviews, count": "the same, only counted",
         "reviews, filter": "the same with a filter", "reviews, sort": "the same, newest 100"}


def leaves(t):
    kind, inside = next(iter(t.items()))
    return leaves(inside) if kind == "not" else sum(map(leaves, inside)) if kind in ("all", "any", "near") else 1


def places(t):
    """The attributes that a tree is limited to."""
    kind, inside = next(iter(t.items()))
    if kind == "not":
        return places(inside)
    return set().union(*map(places, inside)) if kind in ("all", "any", "near") else set(t["in"])


def trees(texts):
    lines = "".join(json.dumps(t) + "\n" for t in texts).encode()
    out = subprocess.run([BOOLEAN, "trees", *race.SEARCHABLE], input=lines, stdout=subprocess.PIPE, check=True).stdout
    return [json.loads(l) for l in out.splitlines()]


def make_questions(raw):
    chance, raw, out = random.Random(3), json.load(open(raw)), {}
    asked = raw["titles"]
    pool = sorted({w for q in asked for w in q["words"] if len(w) > 3 and w not in COMMON})

    def group(w, n):
        return "(" + " OR ".join([w] + chance.sample(pool, n)) + ")"
    texts = {
        "words": [" AND ".join(q["words"][:4]) for q in asked],
        "groups": [" AND ".join(group(w, chance.randint(1, 4)) for w in q["words"][:3]) for q in asked],
        "not a common word": [f"{max(q['words'], key=len)} NOT {chance.choice(COMMON)}" for q in asked],
        "phrases": ['"' + " ".join(q["words"]) + '"' for q in asked],
        "near": [f"{q['words'][0]} NEAR/3 {q['words'][1]}" for q in asked],
        "beginnings": [f"{w[:chance.randint(4, len(w) - 1)]}* AND {min(q['words'], key=len)}" for q in asked if len(w := max(q["words"], key=len)) > 5],
        "hard phrases": HARD,
    }
    reviews = [r["text"] for r in raw["reviews"]]
    read = [(text, tree) for text, tree in zip(reviews, trees(reviews)) if "error" not in tree and tree not in ({"all": []}, {"any": []}) and places(tree) <= {"title"}]
    texts["small reviews"] = [t for t, tree in read if 5 <= leaves(tree) < 20]
    texts["reviews"] = [t for t, tree in read if 20 <= leaves(tree) <= 200]
    filters = [q["filter"] for q in asked]
    for kind, some in texts.items():
        some = list(dict.fromkeys(some))[:200]
        out[kind] = [{"text": t, "tree": tree, "filter": f} for t, tree, f in zip(some, trees(some), filters)]
    for more in "count", "filter", "sort":
        out["reviews, " + more] = [{**q, "row": more} for q in out["reviews"]]
    json.dump(out, open(WORK + "/boolean.json", "w"), indent=0)
    for kind, some in out.items():
        n = sorted(leaves(q["tree"]) for q in some)
        print(f"{kind:20} {len(some):4} questions, {n[0]} to {n[-1]} terms, half have up to {n[len(n) // 2]}")
    print(f"{len(read)} of {len(reviews)} reviews could be read")


def field(t):
    return "title_words" if t["in"] else "text"


def is_open(word):
    return "*" in word or "?" in word


def single(word, f):
    return {"wildcard": {f: {"value": word}}} if is_open(word) else {"term": {f: {"value": word}}}


def query(t, scored):
    """A tree as a query of Elasticsearch. A place without a word is a `.` there."""
    kind, inside = next(iter(t.items()))
    if kind == "word":
        return single(inside[0], field(t))
    if kind == "beginning":
        return {"prefix": {field(t): {"value": inside}}}
    if kind == "all":
        sure, never = [x for x in inside if "not" not in x], [x["not"] for x in inside if "not" in x]
        return {"bool": {**({"must" if scored else "filter": [query(x, scored) for x in sure]} if sure else {}), **({"must_not": [query(x, False) for x in never]} if never else {})}}
    if kind == "any":
        return {"bool": {"should": [query(x, scored) for x in inside], "minimum_should_match": 1}}
    if kind == "not":
        return {"bool": {"must_not": [query(inside, False)]}}
    if kind == "phrase" and all("word" in p and not is_open(p["word"][0]) for p in inside):
        words = ["."] * (inside[-1]["at"] + 1)
        for p in inside:
            words[p["at"]] = p["word"][0]
        return {"match_phrase": {field(t): {"query": "\n".join(words) + "\n"}}}
    return {"intervals": {"title_words" if places(t) else "text": intervals(t)}}


def intervals(t):
    kind, inside = next(iter(t.items()))
    if kind == "word":
        return {"wildcard": {"pattern": inside[0]}} if is_open(inside[0]) else {"match": {"query": inside[0] + "\n"}}
    if kind == "beginning":
        return {"prefix": {"prefix": inside}}
    if kind == "any":
        return {"any_of": {"intervals": [intervals(x) for x in inside]}}
    if kind == "near":
        return {"all_of": {"intervals": [intervals(x) for x in inside], "max_gaps": t["within"], "ordered": t["ordered"]}}
    # Its intervals have no holes, so a phrase with a word left out of the index may have any there.
    return {"all_of": {"intervals": [intervals({k: x for k, x in p.items() if k != "at"}) for p in inside], "max_gaps": inside[-1]["at"] + 1 - len(inside), "ordered": True}}


class Elastic(race.Elastic):
    label, exact = "elastic", True

    def request(self, row, q, tell=False):
        row = q.get("row")
        scored = row in (None, "filter")
        body = {"size": 0 if tell or row == "count" else 100 if row == "sort" else 10, "track_total_hits": self.exact or 10000}
        inside = query(q["tree"], scored)
        limits = [{"range": {f: {"gte": v}}} if op == ">=" else {"term": {f: v}} for f, op, v in q["filter"]] if row == "filter" else []
        body["query"] = {"bool": {"must" if scored else "filter": [inside], **({"filter": limits} if limits else {})}}
        if row == "sort":
            body["sort"] = [{YEAR: "desc"}]
        return "POST", "/docs/_search?request_cache=false", json.dumps(body)

    def total(self, answer):
        return answer["hits"]["total"]["value"]


class Until(Elastic):
    """As it comes: it stops counting at 10,000."""
    label, exact = "elastic to 10,000", False


class Ours(race.Ours):
    label = "sic"

    def prepare(self):
        pass

    def request(self, row, q, tell=False):
        row = q.get("row")
        body = {"boolean": q["text"], "limit": 0 if tell or row == "count" else 100 if row == "sort" else 10}
        if row == "filter":
            body["filter"] = self.filter(q)
        if row == "sort":
            body["sort"] = [YEAR + ":desc"]
        return "POST", "/indexes/docs/search", json.dumps(body)

    asker = race.super_asker

    def total(self, answer):
        return answer["estimatedTotalHits"]


class Before(Ours):
    """An older sic, over files of its own."""
    kind, label, program = "before", "sic before", os.environ.get("BEFORE")


SIDES = {"elastic": Elastic, "until": Until, "sic": Ours, "before": Before}


def keep(side, how, out):
    path = WORK + "/boolean-results.json"
    all = json.load(open(path)) if os.path.exists(path) else {}
    all.setdefault(side, {}).setdefault(how, {}).update(out)
    json.dump(all, open(path, "w"), indent=1)


def check(asked):
    sides, out = [Ours(), Elastic()], {}
    [s.start() for s in sides]
    try:
        everything = [s.total(json.loads(s.http.raw(*s.request(None, {"text": "", "tree": {"all": []}}, True))[1])) for s in sides]
        print("records:", everything)
        for kind, some in asked.items():
            found, refused = [], 0
            for q in some:
                answers = [s.http.raw(*s.request(None, q, True)) for s in sides]
                if any(status != 200 for status, _ in answers):
                    refused += 1
                    print("refused", kind, q["text"][:200], *[a[:300] for status, a in answers if status != 200])
                    continue
                found.append((q["text"], *[s.total(json.loads(a)) for s, (_, a) in zip(sides, answers)]))
            apart = [x for x in found if x[1] != x[2]]
            totals = sorted(x[1] for x in found)
            out[kind] = {"asked": len(some), "refused": refused, "same": len(found) - len(apart), "found": [totals[0], totals[len(totals) // 2], totals[-1]] if totals else [], "apart": apart[:20]}
            print(f"{kind:20}", {k: v for k, v in out[kind].items() if k != "apart"}, *apart[:3], sep="\n  " if apart else " ", flush=True)
    finally:
        [s.stop() for s in sides]
    keep("check", NAME or "counts", out)


def possible(ask, some):
    """The questions that get an answer at all."""
    out = []
    for q in some:
        try:
            ask(None, q)
            out.append(q)
        except Refused:
            pass
    return out


def warm(side, some, others):
    side.start()
    ask = side.asker()
    asked = possible(ask, some)
    until = machine.now() + 5
    while machine.now() < until and asked:
        for q in asked:
            ask(None, q)
    rounds = [[ask(None, q) for q in asked] for _ in range(5)]
    return [statistics.median(t) for t in zip(*rounds)], len(some) - len(asked), {}


def evict(side):
    """Drops a side's files from memory. What another program has mapped stays, and then nothing here is cold."""
    left, whole = side.evict(), sum(machine.sizes(machine.files(side.data)).values())
    if left > whole / 100:
        sys.exit(f"{side.label}: {left / 1e6:,.0f} of {whole / 1e6:,.0f} MB stay in memory, so another program has these files open. Give the race a copy of its own.")


def cold(side, some, others, always=True):
    """Java is slow until it has compiled what it runs often, so both sides get other questions first."""
    side.start()
    ask, times, reads, refused = side.asker(), [], [], 0
    possible(ask, others)
    evict(side)
    for q in some[-50:] if always else some:
        if always:
            evict(side)
        before = side.read()
        try:
            times.append(ask(None, q))
        except Refused:
            refused += 1
            continue
        reads.append([b - a for a, b in zip(before, side.read())])
    return times, refused, {"read": statistics.fmean(r[0] for r in reads), "reads": statistics.fmean(r[1] for r in reads)} if reads else {}


def once(side, some, others):
    return cold(side, some, others, False)


def client(side, some, seed, results):
    ask, chance, times, refused = side.asker(), random.Random(seed), [], []
    began = machine.now()
    while machine.now() - began < 8:
        try:
            times.append(ask(None, chance.choice(some)))
        except Refused as e:
            refused.append(str(e))
    results.put((times, refused, machine.now() - began))


def many(side, some, others):
    """Answers that a server refuses because it has too much to do don't count."""
    side.start()
    asked, results = possible(side.asker(), some), multiprocessing.Queue()
    clients = [multiprocessing.Process(target=client, args=(side, asked, i, results)) for i in range(16)] if asked else []
    [c.start() for c in clients]
    found = [results.get(timeout=120) for _ in clients]
    [c.join() for c in clients]
    busy = [x for _, r, _ in found for x in r]
    if busy:
        print("too busy:", busy[0][:400])
    return [t for times, _, _ in found for t in times], len(some) - len(asked), {"a_second": sum(len(t) / s for t, _, s in found), "busy": len(busy)}


def close(found):
    """Whether two sides are too near each other for one round to say which is faster. The same side differs by up to a half from one round to the next."""
    return any(max(a[k], b[k]) < 1.5 * min(a[k], b[k]) for a, b in itertools.combinations(found, 2) for k in ("p50", "p95"))


def tables(commit, state):
    """`state` is the NAME of the Elasticsearch that goes by that name alone; others keep theirs too."""
    kept = json.load(open(WORK + "/boolean-results.json"))
    names = {side: "elasticsearch" if side == "elastic, " + state else side.replace("elastic", "elasticsearch") for side in kept if side != "check"}
    searches, memory, worst = {}, {}, {}
    for side, name in names.items():
        for step, kinds in kept[side].items():
            how = "clients" if step == "many" else step
            for kind, text in NAMES.items():
                x = kinds.get(kind, {})
                if "p50" in x:
                    searches.setdefault(text, {}).setdefault(name, {})[how] = [round(x["a_second"]), None] if step == "many" else [round(x["p50"], 2), round(x["p95"], 2)]
                    worst.setdefault(text, {}).setdefault(name, {})[how] = round(x["worst"], 1)
                    # Megabytes besides cached files.
                    most = memory.setdefault("16 clients" if step == "many" else "one client", {})
                    most[name] = max(most.get(name, 0), round(x["used"]["peak"] / 1e6))
    counts = {NAMES[kind]: {k: x[k] for k in ("asked", "refused", "same")} for some in kept.get("check", {}).values() for kind, x in some.items()}
    folders = {"sic": f"{WORK}/sic/data", "elasticsearch": f"{WORK}/elastic/data"}
    disk = {name: round(sum(machine.sizes(machine.files(os.path.realpath(folder))).values()) / 1e9, 2) for name, folder in folders.items()}
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../boolean.json"), "w") as f:
        json.dump({"sic": commit, "date": datetime.date.today().isoformat(), "searches": searches, "worst": worst, "memory_mb": memory, "disk_gb": disk, "counts": counts}, f, indent=1)
    print("memory", memory, "disk", disk)
    for how in ("once", "warm", "cold", "clients"):
        print(f"\n{how}\n\n| | " + " | ".join(names.values()) + " |\n|---|" + "---:|" * len(names))
        for kind, x in searches.items():
            cells = [x.get(name, {}).get(how) for name in names.values()]
            print(f"| {kind} | " + " | ".join("" if c is None else f"{c[0]:,}" if how == "clients" else " / ".join(map(three, [*c, worst[kind][name][how]])) for name, c in zip(names.values(), cells)) + " |")


def three(x):
    """A number with about three digits."""
    return f"{x:,.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 else f"{x:.2f}"


def main():
    step, rest = sys.argv[1], sys.argv[2:]
    if step == "tables":
        return tables(*rest)
    if step == "questions":
        return make_questions(rest[0])
    asked = json.load(open(WORK + "/boolean.json"))
    kinds = [k for k in asked if k in os.environ.get("KINDS", k).split(";")]
    if step == "check":
        return check({k: asked[k] for k in kinds})
    sides = [SIDES[name]() for name in rest]
    print("==", step, *rest, NAME, flush=True)
    for kind in kinds:
        others = [q for k in asked if k.split(",")[0] != kind.split(",")[0] and k != "hard phrases" for q in asked[k]]
        others = random.Random(7).sample(others, 300)
        rounds = {side.label: [] for side in sides}
        # Asked once is a single time that much can disturb, so all of it is done three times unless the sides are far apart.
        for turn in range(3 if step == "once" else 1):
            if turn and not close([race.summary([statistics.median(t) for t in zip(*r)]) for r in rounds.values() if r]):
                break
            for side in sides[turn:] + sides[:turn]:
                try:
                    times, refused, more = {"warm": warm, "cold": cold, "once": once, "many": many}[step](side, asked[kind], others)
                    used = side.stop()
                finally:
                    side.stop()
                if not times:
                    continue
                rounds[side.label].append(times)
                if turn:
                    times = [statistics.median(t) for t in zip(*rounds[side.label])]
                out = {**race.summary(times), "worst": max(times), "times": times, **more}
                keep(side.label + (f", {NAME}" if NAME and side.kind == "elastic" else ""), step, {kind: {**out, "refused": refused, "used": used, "rounds": turn + 1}})
                print(f"{kind:20} {side.label:18} {out['p50']:9.2f} {out['p95']:9.2f} {out['worst']:9.2f} ms", *(f"{k} {v:.0f}" for k, v in more.items()), f"refused {refused}" * (refused > 0), flush=True)


if __name__ == "__main__":
    main()
