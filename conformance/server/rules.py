#!/usr/bin/env python3
"""Compares what dynamic search rules do to searches in Meilisearch and in our server, on random rules.

    rules.py MEILISEARCH SIC [--rounds N] [--seed N] [--show N] [--limits]

Each round makes new rules and sends the same searches to both: alone, in pages, by meaning, among the
values of a facet, several at once, and as one list. The answers have to be equal, apart from times.
With `--limits` both are started with low limits for what rules may cost, others for each seed.
"""

import argparse
import http.client
import json
import os
import random
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import Engine  # noqa: E402

WORDS = "red green blue small large old new house garden river stone".split()
TAGS = ["a", "b", "c", "d"]
FIELDS = ["tags", "year", "kind", "size.w"]
# From none to more than what the rules and searches here need.
LIMITS = {"MAX_COUNTED_WORDS": 4, "WORD_FUEL": 8, "MAX_ACTIVE_RULES": 4, "MAX_PIN_ACTIONS": 5, "MAX_SCALE_ACTIONS": 5, "SCALE_FUEL": 6, "FILTER_FUEL": 12, "FILTER_OR_FUEL": 7, "FILTER_AND_FUEL": 7, "FILTER_DEPTH_FUEL": 5}


def ask(engine, method, path, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", engine.port, timeout=60)
    connection.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json"} if body is not None else {})
    response = connection.getresponse()
    text = response.read()
    connection.close()
    return response.status, json.loads(text) if text else None


def settle(engine, method, path, body=None):
    status, task = ask(engine, method, path, body)
    assert status == 202, (status, task)
    while True:
        done = ask(engine, "GET", f"/tasks/{task['taskUid']}")[1]
        if done["status"] == "succeeded":
            return
        assert done["status"] != "failed", done
        time.sleep(0.005)


def some(r, values, least=1, most=3):
    return r.sample(values, min(len(values), r.randint(least, most)))


def document(r, i):
    d = {"id": i, "title": " ".join(r.choices(WORDS, k=r.randint(1, 5))), "tags": some(r, TAGS, 0), "year": r.randint(1, 6), "size": {"w": r.randint(1, 3)}}
    if r.random() < 0.7:
        d["kind"] = r.choice(["x", "y", "Z"])
    d["_vectors"] = {"own": [round(r.uniform(-1, 1), 3) for _ in range(3)] if r.random() < 0.8 else None}
    return d


def value(r, field):
    return {"tags": r.choice(TAGS), "kind": r.choice(["x", "y", "z"])}.get(field) or r.randint(1, 6)


def condition(r, depth=2):
    if depth and r.random() < 0.5:
        parts = [condition(r, depth - 1) for _ in range(r.randint(2, 3))]
        return "(" + r.choice([" AND ", " OR "]).join(parts) + ")"
    f = r.choice(FIELDS)
    v = value(r, f)
    text = r.choice([f"{f} = {v}", f"{f} = {v}", f"{f} != {v}", f"{f} IN [{v}, {value(r, f)}]", f"{f} EXISTS", f"{f} IS EMPTY", f"year > {r.randint(1, 6)}", f"year {r.randint(1, 3)} TO {r.randint(3, 6)}"])
    return f"NOT {text}" if r.random() < 0.15 else text


def moment(r):
    return (datetime.now(timezone.utc) + timedelta(days=r.choice([-3, 3]))).strftime("%Y-%m-%dT%H:%M:%SZ")


def rule(r):
    conditions = {}
    if r.random() < 0.2:
        conditions["time"] = {k: moment(r) for k in some(r, ["start", "end"], 1, 1)}
    if r.random() < 0.4:
        conditions["query"] = {"words": " ".join(some(r, WORDS + ["long" * 70] * 2))} if r.random() < 0.7 else {"isEmpty": r.random() < 0.5}
    if r.random() < 0.3:
        conditions["filter"] = {"values": {f: value(r, f) if r.random() < 0.6 else [value(r, f) for _ in range(2)] for f in some(r, FIELDS, 1, 2)}}
    actions = {}
    if r.random() < 0.6:
        actions["pin"] = [{"id": str(r.randint(0, 45)), "position": r.choice([0, 0, 1, 2, 3, 5, 9, 30])} for _ in range(r.randint(1, 3))]
    if r.random() < 0.6 or not actions:
        actions["scale"] = []
        for _ in range(r.randint(1, 2)):
            scale = {"weight": r.choice([0, 0.1, 0.5, 0.9, 1, 1.5, 3, 20])}
            if r.random() < 0.5:
                scale["ids"] = [str(r.randint(0, 45)) for _ in range(r.randint(1, 6))]
            if "ids" not in scale or r.random() < 0.3:
                scale["filter"] = condition(r, 1) if r.random() < 0.9 else "unknown = 3"
            actions["scale"].append(scale)
    for part in actions.values():
        for action in part:
            if r.random() < 0.3:
                action["indexUid"] = r.choice(["one", "two"])
    out = {"conditions": conditions, "actions": actions, "active": r.random() < 0.95}
    if r.random() < 0.6:
        out["precedence"] = r.randint(0, 4)
    return out


def search(r, alone=True):
    q = {"q": " ".join(r.choices(WORDS, k=r.randint(1, 3))) if r.random() < 0.7 else "", "showRankingScore": True, "showRankingScoreDetails": True}
    if r.random() < 0.1:
        q["q"] = r.choice(['"red house"', "red -blue", "blue blue", "gre"])
    if r.random() < 0.5:
        q["filter"] = condition(r)
    if r.random() < 0.3:
        q["sort"] = some(r, ["year:asc", "size.w:desc"], 1, 2)
    if r.random() < 0.2:
        q["rankingScoreThreshold"] = r.choice([0.2, 0.5, 0.9])
    if r.random() < 0.3:
        q["hybrid"] = {"embedder": "own", "semanticRatio": r.choice([0, 0.2, 0.5, 0.8, 1])}
        q["vector"] = [round(r.uniform(-1, 1), 3) for _ in range(3)]
    if r.random() < 0.3:
        q["matchingStrategy"] = r.choice(["all", "frequency"])
    if alone:
        if r.random() < 0.3:
            q["facets"] = ["tags", "year"]
        if r.random() < 0.3:
            q["distinct"] = r.choice(["year", "kind", "tags"])
        q |= page(r)
    return q


def page(r):
    if r.random() < 0.3:
        return {"page": r.randint(0, 3), "hitsPerPage": r.choice([1, 3, 7])}
    return {"offset": r.choice([0, 0, 0, 1, 4, 20]), "limit": r.choice([0, 1, 3, 5, 20, 60])}


def request(r):
    kind = r.random()
    if kind < 0.6:
        return "/indexes/one/search", search(r)
    if kind < 0.65:
        q = search(r, False)
        return "/indexes/one/facet-search", {"facetName": "tags", **{k: q[k] for k in ("q", "filter", "matchingStrategy", "hybrid", "vector") if k in q}}
    if kind < 0.75:
        return "/multi-search", {"queries": [{"indexUid": r.choice(["one", "two"]), **search(r)} for _ in range(2)]}
    federation = page(r)
    if r.random() < 0.3:
        federation["distinct"] = r.choice(["year", "kind"])
    if r.random() < 0.3:
        federation["facetsByIndex"] = {"one": ["tags"], "two": ["year"]}
    ways = search(r, False)
    queries = []
    for _ in range(r.randint(1, 3)):
        q = search(r, False)
        q.pop("sort", None)
        if "sort" in ways:
            q["sort"] = ways["sort"]
        queries.append({"indexUid": r.choice(["one", "one", "two"]), "federationOptions": {"weight": r.choice([1, 1, 0.5, 2])}, **q})
    return "/multi-search", {"federation": federation, "queries": queries}


def plain(v):
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items() if k not in ("processingTimeMs", "requestUid", "lastUpdatedAt")}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


def difference(a, b, path=""):
    """Where two answers differ first. Similarities are only close to each other."""
    if isinstance(a, dict) and isinstance(b, dict):
        if list(a) != list(b):
            return f"{path}: {list(a)} or {list(b)}"
        parts = [(f"{path}.{k}", a[k], b[k]) for k in a]
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return f"{path}: {len(a)} or {len(b)}"
        parts = [(f"{path}[{i}]", x, y) for i, (x, y) in enumerate(zip(a, b))]
    elif isinstance(a, float) and isinstance(b, float) and abs(a - b) < 1e-6:
        return None
    else:
        return None if a == b and type(a) is type(b) else f"{path}: {json.dumps(a)} or {json.dumps(b)}"
    return next((d for d in (difference(x, y, at) for at, x, y in parts) if d), None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("meilisearch")
    parser.add_argument("sic")
    parser.add_argument("--rounds", type=int, default=50)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--show", type=int, default=5)
    parser.add_argument("--limits", action="store_true")
    o = parser.parse_args()
    r = random.Random(o.seed)
    if o.limits:
        low = {name: r.randint(0, most) for name, most in LIMITS.items() if r.random() < 0.4}
        os.environ |= {f"MEILI_EXPERIMENTAL_DSR_FUEL_{name}": str(n) for name, n in low.items()}
        print("limits:", low)
    with tempfile.TemporaryDirectory() as folder:
        engines = [Engine(o.meilisearch, f"{folder}/meilisearch"), Engine(o.sic, f"{folder}/sic")]
        settings = {"filterableAttributes": FIELDS, "sortableAttributes": ["year", "size.w"], "embedders": {"own": {"source": "userProvided", "dimensions": 3}}, "searchCutoffMs": 60000}
        for uid in ("one", "two"):
            documents = [document(r, i) for i in range(40)]
            for e in engines:
                settle(e, "PATCH", f"/indexes/{uid}/settings", settings)
                settle(e, "POST", f"/indexes/{uid}/documents", documents)
        for e in engines:
            ask(e, "PATCH", "/experimental-features", {"dynamicSearchRules": True})
        asked = different = changed = 0
        for n in range(o.rounds):
            rules = [rule(r) for _ in range(r.randint(1, 4))]
            for e in engines:
                settle(e, "DELETE", "/dynamic-search-rules")
                for i, x in enumerate(rules):
                    settle(e, "PATCH", f"/dynamic-search-rules/rule-{i}", x)
            # Which of two rules of the same second is listed first depends on how their times look as texts.
            kept = [sorted(plain(ask(e, "POST", "/dynamic-search-rules", {}))[1]["results"], key=lambda x: x["uid"]) for e in engines]
            wanted = [("rules", None, kept)]
            for _ in range(20):
                path, body = request(r)
                wanted.append((path, body, [plain(ask(e, "POST", path, body)) for e in engines]))
            for path, body, (theirs, ours) in wanted:
                asked += 1
                changed += '"pin": ' in json.dumps(theirs) or '"scale": ' in json.dumps(theirs)
                where = difference(theirs, ours)
                if where is None:
                    continue
                different += 1
                if different <= o.show:
                    print(f"round {n}: {where}\n  {path} {json.dumps(body)}\n  rules {json.dumps(rules)}\n  Meilisearch {short(theirs)}\n  sic         {short(ours)}\n")
        for e in engines:
            e.stop()
    print(f"{asked} answers compared, {changed} of them changed by a rule, {different} different")
    return 1 if different else 0


def short(answer):
    """Hits as their keys and scores, the rest as it is."""
    def cut(v):
        if isinstance(v, dict) and "_rankingScore" in v:
            details = v.get("_rankingScoreDetails", {})
            marks = {k: details[k] for k in ("pin", "scale") if k in details}
            return [v.get("id"), v.get("_federation", {}).get("indexUid", ""), round(v["_rankingScore"], 4), marks]
        if isinstance(v, dict):
            return {k: cut(x) for k, x in v.items() if k != "queryVector"}
        return [cut(x) for x in v] if isinstance(v, (list, tuple)) else v
    return json.dumps(cut(answer))


if __name__ == "__main__":
    sys.exit(main())
