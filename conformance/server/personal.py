#!/usr/bin/env python3
"""Compares searches whose hits are put in order for a user in Meilisearch and in our server, on random rules and in a network.

    personal.py MEILISEARCH SIC [--rounds N] [--seed N] [--show N]

Both know only one service that finds the order, so this makes copies of them in which its address is one on this machine.
What they send there has to be equal as well.
"""

import argparse
import json
import platform
import random
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from elsewhere import Elsewhere  # noqa: E402
from engine import Engine  # noqa: E402
from rules import FIELDS, ask, difference, document, plain, request, rule, settle, short  # noqa: E402

SERVICE = b"https://api.cohere.ai/v1/rerank"
OPTIONS = ["--experimental-personalization-api-key", "secret", "--experimental-allowed-ip-networks", "any"]
USERS = ["", "likes red houses", 'a "quoted"\nline é']


class Ranker(BaseHTTPRequestHandler):
    """Gives the documents an order by chance, or doesn't."""

    mood, luck, asked = "fine", 0, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Ranker.asked.append([self.path, self.headers["Authorization"], self.headers["Content-Type"], body | {"documents": [json.loads(d) for d in body["documents"]]}])
        mood = Ranker.mood if len(Ranker.asked) == 1 or Ranker.mood in ("400", "401", "404", "422") else "fine"
        order = list(range(len(body["documents"])))
        random.Random(Ranker.luck).shuffle(order)
        if mood == "few":
            order = order[: len(order) // 2] + [len(order) + 3] + order[:1]
        if mood == "more":
            order += order
        results = [{"index": i, "relevance_score": 0.5} for i in order]
        if mood == "odd":
            results.append({"index": -1})
        answer = b"no JSON" if mood == "broken" else json.dumps({"id": "x", "results": results} if mood != "empty" else {}).encode()
        self.send_response(int(mood) if mood.isdigit() else 200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *_):
        pass


def aimed(program, address, to):
    """A copy that asks `address` instead of the service."""
    code = Path(program).read_bytes()
    assert code.count(SERVICE) == 1, program
    # Nothing else in it may move.
    Path(to).write_bytes(code.replace(SERVICE, f"{address}/".encode().ljust(len(SERVICE), b"x")))
    Path(to).chmod(0o755)
    if platform.system() == "Darwin":
        subprocess.run(["codesign", "--force", "--sign", "-", to], check=True, capture_output=True)
    return to


def personal(r):
    path, body = request(r)
    parts = body["queries"] if "queries" in body else [body]
    if "federation" in body:
        if r.random() < 0.9:
            body["federation"]["personalize"] = {"userContext": r.choice(USERS)}
        if r.random() < 0.3:
            for q in parts:
                if r.random() < 0.7:
                    q["federationOptions"]["remote"] = r.choice("ab")
                else:
                    q["useNetwork"] = True
    else:
        for q in parts:
            if r.random() < 0.9:
                q["personalize"] = {"userContext": r.choice(USERS)}
            if r.random() < 0.1:
                q["useNetwork"] = True
    for q in parts:
        if r.random() < 0.1:
            q["q"] = None
        if r.random() < 0.2:
            q |= {"attributesToRetrieve": r.choice([["id"], ["title", "size"], []]), "attributesToHighlight": ["*"]}
        q["retrieveVectors"] = r.random() < 0.1
    return path, body


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("meilisearch")
    parser.add_argument("sic")
    parser.add_argument("--rounds", type=int, default=50)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--show", type=int, default=5)
    o = parser.parse_args()
    r = random.Random(o.seed)
    service = Elsewhere(Ranker)
    with tempfile.TemporaryDirectory() as folder:
        programs = [aimed(p, service.address, f"{folder}/{name}") for p, name in ((o.meilisearch, "meilisearch"), (o.sic, "sic"))]
        pairs = [[Engine(p, f"{p}-{name}", *OPTIONS) for name in "ab"] for p in programs]
        settings = {"filterableAttributes": FIELDS, "sortableAttributes": ["year", "size.w"], "embedders": {"own": {"source": "userProvided", "dimensions": 3}}, "searchCutoffMs": 60000}
        documents = {(name, uid): [document(r, i) for i in range(start, start + 40)] for name, start in (("a", 0), ("b", 100)) for uid in ("one", "two")}
        for pair in pairs:
            remotes = {name: {"url": f"http://127.0.0.1:{e.port}"} for name, e in zip("ab", pair)}
            for name, e in zip("ab", pair):
                for uid in ("one", "two"):
                    settle(e, "PATCH", f"/indexes/{uid}/settings", settings)
                    settle(e, "POST", f"/indexes/{uid}/documents", documents[name, uid])
                ask(e, "PATCH", "/experimental-features", {"dynamicSearchRules": True, "network": True})
                ask(e, "PATCH", "/network", {"self": name, "remotes": remotes})
        asked = sent = different = 0
        for n in range(o.rounds):
            rules = [rule(r) for _ in range(r.randint(0, 3))]
            for pair in pairs:
                settle(pair[0], "DELETE", "/dynamic-search-rules")
                for i, x in enumerate(rules):
                    settle(pair[0], "PATCH", f"/dynamic-search-rules/rule-{i}", x)
            for _ in range(20):
                path, body = personal(r)
                Ranker.mood = "fine" if r.random() < 0.6 else r.choice(["few", "more", "odd", "broken", "empty", "400", "401", "404", "422", "429", "500", "503"])
                Ranker.luck = r.random()
                answers = []
                for pair in pairs:
                    Ranker.asked = []
                    answers.append([*plain(ask(pair[0], "POST", path, body)), Ranker.asked])
                asked += 1
                sent += len(answers[0][2]) > 0
                where = difference(*answers)
                if where is None:
                    continue
                different += 1
                if different <= o.show:
                    print(f"round {n}: {where}\n  {path} {json.dumps(body)} {Ranker.mood}\n  rules {json.dumps(rules)}\n  Meilisearch {short(answers[0][:2])}\n  sic         {short(answers[1][:2])}\n")
        for pair in pairs:
            for e in pair:
                e.stop()
    service.stop()
    print(f"{asked} answers compared, {sent} of them put in order for a user, {different} different")
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
