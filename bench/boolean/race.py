#!/usr/bin/env python3
"""Boolean searches in Elasticsearch and sic, over the same words of the same records, each counted exactly.

    race.py questions RAW PUBLISHED      make WORK/boolean.json from what questions.py wrote, and from a JSON list of searches as they stand
                                         in articles, with the codes of other databases
    race.py check                        compare the counts of both sides
    race.py warm|cold|many SIDE...       times of `elastic`, `sic`, `alone` (sic on one core), `until` (Elasticsearch counting up to
                                         10,000) and `before` (an older sic, BEFORE in the environment), one after the other
    race.py again STEP SIDE              measure a side once more, keep nothing, and end with 1 if it's more than 15% from what is kept
    race.py tables NAME                  write the numbers to ../boolean.json and print them as tables. The Elasticsearch
                                         measured under NAME is the one that counts

Both are asked over HTTP and give 10 whole records by relevance, or 100 by year, and the exact number of all. sic gets the text
of a search, Elasticsearch the same tree as its own queries: `term`, `prefix`, `wildcard`, `match_phrase`, `intervals` and
`bool`. Its index has sic's words at sic's places, so the numbers have to be the same.

A side that's measured isn't measured again until its program, files, memory or questions change. So a new sic can be raced
without the hours that Elasticsearch takes, after `again` has shown that the machine is still as it was.

KINDS in the environment has the kinds of questions to ask, with `;` between them. WORK, SIC and BOOLEAN there are the folder of engines/race.py, sic, and the program that sic.programs.boolean.main builds.
The rest is as in engines/race.py. Results go to WORK/boolean-results.json.
"""
import datetime, hashlib, json, multiprocessing, os, random, statistics, subprocess, sys, time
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

# sic stores the rows of up to 14 pairs of neighbours, each in both orders, all from the 15 words that most records have.
# These are the 20 that most of the 10 million have, so a phrase that isn't made of them alone has no stored pair.
FREQUENT = "of the and a in for to is on by with 1 this from s as that an are be".split()

NAMES = {"words": "2 to 4 words joined by AND", "groups": "groups of OR joined by AND", "not a common word": "NOT a common word", "phrases": "a phrase",
         "near": "two words with NEAR/3", "beginnings": "a beginning of a word and a word", "hard phrases": "phrases of common words",
         "small reviews": "search for a review, 5 to 19 terms", "reviews": "search for a review, 20 to 183 terms", "reviews, count": "the same, only counted",
         "reviews, filter": "the same with a filter", "reviews, sort": "the same, newest 100", "published": "searches of other databases",
         "two words": "a phrase of two words, none stored as a pair"}


def leaves(t):
    kind, inside = next(iter(t.items()))
    return leaves(inside) if kind == "not" else sum(map(leaves, inside)) if kind in ("all", "any", "near") else 1


def places(t):
    """The attributes that a tree is limited to."""
    kind, inside = next(iter(t.items()))
    if kind == "not":
        return places(inside)
    return set().union(*map(places, inside)) if kind in ("all", "any", "near") else set(t["in"])


def mixed(t):
    """Whether some words near each other are limited to the title and others aren't. Elasticsearch has no query for that."""
    kind, inside = next(iter(t.items()))
    if kind == "near":
        return len({bool(x["in"]) for x in ends(t)}) > 1
    return mixed(inside) if kind == "not" else kind in ("all", "any") and any(map(mixed, inside))


def ends(t):
    kind, inside = next(iter(t.items()))
    return [x for y in inside for x in ends(y)] if kind in ("all", "any", "near") else [t]


def trees(texts, how="trees", names=race.SEARCHABLE):
    lines = "".join(json.dumps(t) + "\n" for t in texts).encode()
    out = subprocess.run([BOOLEAN, how, *names], input=lines, stdout=subprocess.PIPE, check=True).stdout
    return [json.loads(l) for l in out.splitlines()]


def pairs(asked):
    """Two neighbours from anywhere in each of these pieces of titles, unless sic may have stored their rows as a pair."""
    chance, out = random.Random(5), []
    for q in asked:
        at = chance.randrange(len(q["words"]) - 1)
        two = q["words"][at:at + 2]
        if not set(two) <= set(FREQUENT):
            out.append('"' + " ".join(two) + '"')
    return out


def make_questions(raw, published):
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
        "two words": pairs(asked[200:]),
    }
    reviews = [r["text"] for r in raw["reviews"]]
    # What sic takes for another database's it reads by that one's rules, and Elasticsearch would get another question.
    reviews = [text for text, other in zip(reviews, trees(reviews, "paste")) if other is None]
    read = [(text, tree) for text, tree in zip(reviews, trees(reviews)) if "error" not in tree and tree not in ({"all": []}, {"any": []}) and places(tree) <= {"title"}]
    texts["small reviews"] = [t for t, tree in read if 5 <= leaves(tree) < 20]
    texts["reviews"] = [t for t, tree in read if 20 <= leaves(tree) <= 200]
    # Elasticsearch has the words of the title by themselves, but not those of title and abstract. Without an `abstract` a search
    # for either is one in everything, for both sides.
    ours = [x["boolean"] for x in trees(json.load(open(published)), "paste", ["title"]) if x and "boolean" in x]
    ours = [t for t, tree in zip(ours, trees(ours)) if "error" not in tree and places(tree) <= {"title"} and not mixed(tree)]
    filters = [q["filter"] for q in asked]
    for kind, some in texts.items():
        some = list(dict.fromkeys(some))[:200]
        out[kind] = [{"text": t, "tree": tree, "filter": f} for t, tree, f in zip(some, trees(some), filters)]
    # Only now, so that the others keep their filters.
    broken = {r["text"] for r in raw["reviews"] if "broken" in r}
    out["reviews"] = [q for q in out["reviews"] if q["text"] not in broken]
    ours = list(dict.fromkeys(random.Random(4).sample(ours, len(ours))))
    out["published"] = [{"text": t, "tree": tree} for t, tree in zip(ours, trees(ours))]
    for more in "count", "filter", "sort":
        out["reviews, " + more] = [{**q, "row": more} for q in out["reviews"]]
    json.dump(out, open(WORK + "/boolean.json", "w"), indent=0)
    for kind, some in out.items():
        n = sorted(leaves(q["tree"]) for q in some)
        print(f"{kind:20} {len(some):4} questions, {n[0]} to {n[-1]} terms, half have up to {n[len(n) // 2]}")
    print(f"{len(read)} of {len(reviews)} reviews could be read, and {len(ours)} published searches")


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
        some = [single(w, field(t)) for w in inside]
        return some[0] if len(some) == 1 else {"bool": {"should": some, "minimum_should_match": 1}}
    if kind == "beginning":
        return {"prefix": {field(t): {"value": inside}}}
    if kind == "all":
        sure, never = [x for x in inside if "not" not in x], [x["not"] for x in inside if "not" in x]
        return {"bool": {**({"must" if scored else "filter": [query(x, scored) for x in sure]} if sure else {}), **({"must_not": [query(x, False) for x in never]} if never else {})}}
    if kind == "any":
        return {"bool": {"should": [query(x, scored) for x in inside], "minimum_should_match": 1}}
    if kind == "not":
        return {"bool": {"must_not": [query(inside, False)]}}
    if kind == "phrase" and all(len(p.get("word", [])) == 1 and not is_open(p["word"][0]) for p in inside):
        words = ["."] * (inside[-1]["at"] + 1)
        for p in inside:
            words[p["at"]] = p["word"][0]
        return {"match_phrase": {field(t): {"query": "\n".join(words) + "\n"}}}
    return {"intervals": {"title_words" if places(t) else "text": intervals(t)}}


def intervals(t):
    kind, inside = next(iter(t.items()))
    if kind == "word":
        some = [{"wildcard": {"pattern": w}} if is_open(w) else {"match": {"query": w + "\n"}} for w in inside]
        return some[0] if len(some) == 1 else {"any_of": {"intervals": some}}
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

    def state(self):
        # Those of its indexes. What it notes about itself in _state is new after every start.
        files = [f for f in machine.files(self.data) if os.path.basename(f).startswith("_") and os.path.basename(os.path.dirname(f)) == "index"]
        return [self.home, race.HEAP, sorted((os.path.basename(f), n) for f, n in machine.sizes(files).items())]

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

    def start(self):
        """Waits until it has nothing left to do for itself, such as joining segments of an older load."""
        super().start()
        until = machine.now() + 60
        while machine.now() < until:
            before = self.group.cpu()
            time.sleep(1)
            if self.group.cpu() - before < 0.01 and not any(os.path.basename(f) == "joining" for f in machine.files(self.data)):
                return
        sys.exit("sic is still busy with its files")

    def state(self):
        files = [f for f in machine.files(self.data) if f.endswith(".seg")]
        return [hashlib.sha1(open(self.program, "rb").read()).hexdigest(), sorted((os.path.basename(f), n) for f, n in machine.sizes(files).items())]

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


class Alone(Ours):
    """sic with a single core, where it can't share a search over several."""
    label = "sic, one core"

    def __init__(self):
        super().__init__()
        self.command = ["taskset", "-c", str(min(os.sched_getaffinity(0))), *self.command]


class Before(Ours):
    """An older sic, over files of its own."""
    kind, label, program = "before", "sic before", os.environ.get("BEFORE")


SIDES = {"elastic": Elastic, "until": Until, "sic": Ours, "alone": Alone, "before": Before}


def kept():
    path = WORK + "/boolean-results.json"
    return json.load(open(path)) if os.path.exists(path) else {}


def keep(side, how, out):
    all = kept()
    all.setdefault(side, {}).setdefault(how, {}).update(out)
    json.dump(all, open(WORK + "/boolean-results.json", "w"), indent=1)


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
            out[kind] = {"asked": len(some), "refused": refused, "same": len(found) - len(apart), "found": [totals[0], totals[len(totals) // 2], totals[-1]] if totals else [], "apart": apart}
            print(f"{kind:20}", {k: v for k, v in out[kind].items() if k != "apart"}, *apart[:3], sep="\n  " if apart else " ", flush=True)
            keep("check", NAME or "counts", {kind: out[kind]})
    finally:
        [s.stop() for s in sides]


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


def disk(side):
    """Faults that went to the disk, and reads of it."""
    return side.group.faults() + side.read()[1]


def warm(side, some, others):
    """Five rounds in which next to nothing comes from the disk. If something else took the memory, it starts over."""
    side.start()
    ask = side.asker()
    asked = possible(ask, some)
    if not asked:
        return [], len(some), {}
    for _ in range(4):
        # Until all that they need is in memory, and for five seconds at least, so that Java has compiled it.
        began, last = machine.now(), 0
        while machine.now() < began + 5 or last > len(asked) / 100 and machine.now() < began + 60:
            before = disk(side)
            for q in asked:
                ask(None, q)
            last = disk(side) - before
        cpu, before = side.group.cpu(), disk(side)
        rounds = [[ask(None, q) for q in asked] for _ in range(5)]
        cpu, read = side.group.cpu() - cpu, disk(side) - before
        if read <= 5 * len(asked) / 100:
            return [statistics.median(t) for t in zip(*rounds)], len(some) - len(asked), {"disk": read, **spent(cpu, sum(rounds, []))}
        print(f"{side.label}: {read} times to the disk in {5 * len(asked)} questions, once more", flush=True)
    raise Cold()


class Cold(Exception):
    """What was to be measured warm wasn't."""


def spent(cpu, times):
    """Milliseconds for a question on average: of all processors together, and by the clock."""
    return {"cpu": cpu * 1000 / len(times), "wall": statistics.fmean(times)} if times else {}


def cold(side, some, others):
    """Java is slow until it has compiled what it runs often, so both sides get other questions first."""
    side.start()
    ask, times, reads, refused, cpu = side.asker(), [], [], 0, 0
    possible(ask, others)
    for q in some[-50:]:
        side.evict()
        before, began = side.read(), side.group.cpu()
        try:
            times.append(ask(None, q))
        except Refused:
            refused += 1
            continue
        cpu += side.group.cpu() - began
        reads.append([b - a for a, b in zip(before, side.read())])
    return times, refused, {"read": statistics.fmean(r[0] for r in reads), "reads": statistics.fmean(r[1] for r in reads), **spent(cpu, times)} if reads else {}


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
    before = side.group.cpu()
    clients = [multiprocessing.Process(target=client, args=(side, asked, i, results)) for i in range(16)] if asked else []
    [c.start() for c in clients]
    found = [results.get(timeout=120) for _ in clients]
    [c.join() for c in clients]
    cpu = side.group.cpu() - before
    busy = [x for _, r, _ in found for x in r]
    if busy:
        print("too busy:", busy[0][:400])
    times = [t for times, _, _ in found for t in times]
    return times, len(some) - len(asked), {"a_second": sum(len(t) / s for t, _, s in found), "busy": len(busy), **spent(cpu, times)}


def measured(side, step, kind, some):
    """What is kept of a side, if it's still the same that would be measured now."""
    side.name = side.label + (f", {NAME}" if NAME and side.kind == "elastic" else "")
    side.of = hashlib.sha1(json.dumps([side.state(), [side.request(None, q)[2] for q in some]]).encode()).hexdigest()
    x = kept().get(side.name, {}).get(step, {}).get(kind, {})
    return x if x.get("of") == side.of and (step != "warm" or "disk" in x) else {}


def one_round(side, step, some, others):
    """What a side does with one kind of question. Nothing if it refuses all of them."""
    try:
        times, refused, more = {"warm": warm, "cold": cold, "many": many}[step](side, some, others)
        used = side.stop()
        return {**race.summary(times), "worst": max(times), "times": times, **more, "refused": refused, "used": used, "date": datetime.date.today().isoformat(), "version": side.version} if times else None
    finally:
        side.stop()


def told(kind, name, out):
    print(f"{kind:20} {name:32} {out['p50']:9.2f} {out['p95']:9.2f} {out['worst']:9.2f} ms", *(f"{k} {out[k]:.0f}" for k in ("disk", "read", "reads", "a_second", "busy") if k in out), *(f"{k} {out[k]:.2f}" for k in ("cpu", "wall") if k in out), f"refused {out['refused']}" * (out["refused"] > 0), flush=True)


def turn(sides, step, kind, some, others):
    """Measures the sides that need it, one after the other. Returns whether it could."""
    done = True
    for side in sides:
        if measured(side, step, kind, some):
            continue
        try:
            out = one_round(side, step, some, others)
        except Cold:
            print(f"{kind:20} {side.name:32} never warm", flush=True)
            done = False
            continue
        if not out:
            print(f"{kind:20} {side.name:32} refused all", flush=True)
            continue
        keep(side.name, step, {kind: {**out, "of": side.of}})
        told(kind, side.name, out)
    return done


def again(side, step, kind, some, others):
    """Whether a side is as fast as when it was measured."""
    before = measured(side, step, kind, some)
    if not before:
        sys.exit(f"{side.name} isn't measured for {kind}")
    now = one_round(side, step, some, others)
    [told(kind, side.name, x) for x in (before, now)]
    return all(max(before[k], now[k]) <= 1.15 * min(before[k], now[k]) for k in ("p50", "p95"))


def tables(state):
    """`state` is the NAME of the Elasticsearch that goes by that name alone; others keep theirs too."""
    all = kept()
    names = {side: "elasticsearch" if side == "elastic, " + state else side.replace("elastic", "elasticsearch") for side in all if side != "check"}
    searches, memory, worst, dates, cpu, faults, read, versions = {}, {}, {}, {}, {}, {}, {}, {}
    for side, name in names.items():
        for step, kinds in all[side].items():
            how = "clients" if step == "many" else step
            for kind, text in NAMES.items():
                x = kinds.get(kind, {})
                if "p50" in x:
                    dates.setdefault(name, set()).add(x["date"])
                    versions.setdefault(name.split(",")[0], set()).add(x.get("version"))
                    searches.setdefault(text, {}).setdefault(name, {})[how] = [round(x["a_second"]), None] if step == "many" else [round(x["p50"], 2), round(x["p95"], 2)]
                    worst.setdefault(text, {}).setdefault(name, {})[how] = round(x["worst"], 1)
                    if "cpu" in x:
                        cpu.setdefault(text, {}).setdefault(name, {})[how] = [round(x["cpu"], 2), round(x["wall"], 2)]
                    if "disk" in x:
                        faults.setdefault(text, {})[name] = x["disk"]
                    if step == "cold":
                        # Megabytes and reads for a question on average.
                        read.setdefault(text, {})[name] = [round(x["read"] / 1e6, 2), round(x["reads"])]
                    # Megabytes besides cached files.
                    most = memory.setdefault("16 clients" if step == "many" else "one client", {})
                    most[name] = max(most.get(name, 0), round(x["used"]["peak"] / 1e6))
    if mixed := {name: v for name, v in versions.items() if len(v) > 1 or None in v}:
        sys.exit(f"Not all of one known version: {mixed}")
    counts = {NAMES[kind]: {k: x[k] for k in ("asked", "refused", "same")} for some in all.get("check", {}).values() for kind, x in some.items()}
    folders = {"sic": f"{WORK}/sic/data", "elasticsearch": f"{WORK}/elastic/data"}
    disk = {name: round(sum(machine.sizes(machine.files(os.path.realpath(folder))).values()) / 1e9, 2) for name, folder in folders.items()}
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../boolean.json"), "w") as f:
        json.dump({"versions": {name: v for name, (v,) in versions.items()}, "dates": {name: sorted(d) for name, d in dates.items()}, "searches": searches, "worst": worst, "cpu": cpu, "disk": faults, "read": read, "memory_mb": memory, "disk_gb": disk, "counts": counts}, f, indent=1)
    print("memory", memory, "disk", disk)
    for how in ("warm", "cold", "clients"):
        print(f"\n{how}\n\n| | " + " | ".join(names.values()) + " |\n|---|" + "---:|" * len(names))
        for kind, x in searches.items():
            cells = [x.get(name, {}).get(how) for name in names.values()]
            print(f"| {kind} | " + " | ".join("" if c is None else f"{c[0]:,}" if how == "clients" else " / ".join(map(three, [*c, worst[kind][name][how]])) for name, c in zip(names.values(), cells)) + " |")
    print("\nprocessor time / time by the clock, milliseconds on average\n\n| | " + " | ".join(f"{name}, {how}" for name in names.values() for how in ("warm", "cold", "clients")) + " |")
    for kind, x in cpu.items():
        print(f"| {kind} | " + " | ".join(" / ".join(map(three, x.get(name, {}).get(how, []))) for name in names.values() for how in ("warm", "cold", "clients")) + " |")


def three(x):
    """A number with about three digits."""
    return f"{x:,.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 else f"{x:.2f}"


def main():
    step, rest = sys.argv[1], sys.argv[2:]
    if step == "tables":
        return tables(*rest)
    if step == "questions":
        return make_questions(*rest)
    asked = json.load(open(WORK + "/boolean.json"))
    kinds = [k for k in asked if k in os.environ.get("KINDS", k).split(";")]
    if step == "check":
        return check({k: asked[k] for k in kinds})
    repeat = step == "again"
    if repeat:
        step, *rest = rest
    sides, same, done = [SIDES[name]() for name in rest], True, True
    if step == "warm":
        # Everything is read into memory first anyway, and the files may be links to ones that others are using.
        machine.evict = lambda *_: 0
    print("==", step, *rest, NAME, flush=True)
    for kind in kinds:
        # All published searches are counted, and as many timed as of the other kinds.
        some = asked[kind][:200]
        others = [q for k in asked if k.split(",")[0] != kind.split(",")[0] and k != "hard phrases" for q in asked[k]]
        others = random.Random(7).sample(others, 300)
        if repeat:
            same = again(sides[0], step, kind, some, others) and same
        else:
            done = turn(sides, step, kind, some, others) and done
    if not same:
        sys.exit("The machine isn't as it was")
    if not done:
        sys.exit("Something else needed the memory")


if __name__ == "__main__":
    main()
