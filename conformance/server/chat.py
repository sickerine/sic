#!/usr/bin/env python3
"""Compares chats in Meilisearch and in our server, with a model that says what a script tells it.

    chat.py MEILISEARCH SIC [--rounds N] [--seed N] [--show N]

Each round changes the settings and has the same conversation with both. The model asks for searches, good and bad ones,
several at once, and talks, breaks off or sends nonsense, in pieces cut anywhere. What the client gets has to be the same
to the byte, apart from random ids, and so has everything that the model is asked. At the end the client has to get each
piece as soon as the model has sent it, and the model has to notice when the client leaves.
"""

import argparse
import http.client
import json
import os
import random
import re
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "tasks")]
from ask import Client  # noqa: E402
from elsewhere import Elsewhere  # noqa: E402
from engine import Engine  # noqa: E402
from keys import token  # noqa: E402

MASTER = "a-master-key-of-some-length"
WORDS = "red green blue small large old new house garden river stone".split()
SAID = ["Fine", " and", " \"good\"", "\n", " é", " 🙂", "\\", " <b>", "", " データ"]
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
KEYS = {
    "all": (["chatCompletions", "search"], ["*"]), "films": (["chatCompletions", "search"], ["films"]),
    "no-search": (["chatCompletions"], ["*"]), "no-chat": (["search"], ["*"]),
}


class Model(BaseHTTPRequestHandler):
    """Answers each request of a conversation with the next step of its script, and notes what it was asked.

    Each engine has a model of its own, and each conversation its own path: Meilisearch sometimes asks something once more
    a moment after the answer, for nobody, when the next question was asked or the next conversation has begun.
    """

    protocol_version = "HTTP/1.1"

    def handle(self):
        try:
            super().handle()
        except ConnectionError:
            pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        given = {name: self.headers[name] for name in ("Authorization", "api-key", "OpenAI-Organization", "OpenAI-Project", "OpenAI-Beta", "Content-Type", "Accept")}
        script, asked = self.server.conversations[self.path.split("/")[1]]
        # Each question of a conversation has more messages than the one before.
        question = [self.path, given, body]
        late = question in asked[:-1] and question != asked[-1]
        self.server.late += late
        if not late:
            asked.append(question)
        step = script[min(asked.index(question) if late else len(asked) - 1, len(script) - 1)]
        self.send_response(step.get("status", 200))
        self.send_header("Content-Type", step.get("type", "text/event-stream"))
        # What ends the answer: a length, an empty chunk, or that the connection does.
        chunked = step["ends"] == "chunk"
        if chunked:
            self.send_header("Transfer-Encoding", "chunked")
        elif step["ends"] == "length":
            self.send_header("Content-Length", str(sum(map(len, step["pieces"])) + 9 * step.get("short", False)))
        self.close_connection = not chunked or step.get("short", False)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        try:
            for piece in step["pieces"]:
                self.wfile.write(b"%x\r\n%b\r\n" % (len(piece), piece) if chunked else piece)
                self.wfile.flush()
                if "between" in step and not step["between"]():
                    break
            if chunked and not step.get("short"):
                self.wfile.write(b"0\r\n\r\n")
        except OSError:
            self.close_connection = True
        if "over" in step:
            step["over"].set()

    def log_message(self, *_):
        pass


def some(r, values, least=0, most=3):
    return r.sample(values, min(len(values), r.randint(least, most)))


def chunk(r, delta=None, finish=None, **more):
    choices = [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": finish}]
    if choices and r.random() < 0.1:
        choices[0]["logprobs"] = {"content": [{"token": "a", "logprob": -0.1, "bytes": [97], "top_logprobs": []}]}
    if choices and r.random() < 0.05:
        choices.append({"index": 1, "delta": {"content": "other"}, "finish_reason": None})
    out = {"id": "chat-1", "object": "chat.completion.chunk", "created": 1700000000, "model": "some-model", "choices": choices} | more
    if r.random() < 0.2:
        out |= r.choice([{"system_fingerprint": "fp"}, {"service_tier": "default"}, {"service_tier": None}, {"obfuscation": "x"}, {"usage": None}])
    return out


def condition(r):
    year = r.randint(1, 6)
    return r.choice([f"year = {year}", f"year > {year}", "genres = a", "genres IN [a, b] AND year < 5", "genres EXISTS", ["genres = a", f"year != {year}"], [["genres = b", "genres = c"]]])


def arguments(r):
    """What a model wants to search for."""
    if r.random() < 0.1:
        return r.choice(["", "{", "[]", "null", '{"q":"red"}', '{"index_uid":"a b","q":"","filter":""}', '{"index_uid":"a b" ,"q":""}', '{"q":"","index_uid":"a b" }', '{"index_uid":"a b"', '{"index_uid":3}', '{"index_uid":"films","q":3}', '{"index_uid":"films","q":"red"} x'])
    out = {"index_uid": r.choice(["films"] * 5 + ["books"] * 3 + ["empty", "none"])}
    if r.random() < 0.95:
        out["q"] = " ".join(r.choices(WORDS, k=r.randint(0, 3))) if r.random() < 0.9 else r.choice([None, '"red house"', "red -blue"])
    if r.random() < 0.9:
        out["filter"] = condition(r) if r.random() < 0.6 else r.choice([None, "", [], "year", "nothing = 1", "title = red", 3, {}, "year = "])
    if r.random() < 0.1:
        out["more"] = 1
    return json.dumps(out, ensure_ascii=r.random() < 0.5)


def searching(r, n):
    out = [chunk(r, {"role": "assistant", "content": None})] if r.random() < 0.6 else []
    for i in range(r.choice([1, 1, 1, 2, 3])):
        name = "_meiliSearchInIndex" if r.random() < 0.95 else "look_elsewhere"
        text = arguments(r)
        cut = sorted(r.randint(0, len(text)) for _ in range(r.randint(0, 3)))
        parts = [text[a:b] for a, b in zip([0, *cut], [*cut, len(text)])]
        call = {"index": i, "id": f"call-{n}-{i}", "type": "function", "function": {"name": name, "arguments": parts[0]}}
        out.append(chunk(r, {"tool_calls": [call]}))
        out += [chunk(r, {"tool_calls": [{"index": i, "function": {"arguments": part}}]}) for part in parts[1:]]
    if r.random() < 0.05:
        # All at once, as some do.
        out[-1]["choices"][0]["finish_reason"] = "tool_calls"
    else:
        out.append(chunk(r, {}, "tool_calls"))
    return out


def talking(r):
    words = [chunk(r, {"content": word}) for word in r.choices(SAID, k=r.randint(0, 5))]
    return [chunk(r, {"role": "assistant", "content": ""}), *words, chunk(r, {}, r.choice(["stop", "stop", "length", "content_filter"]))]


def step(r, chunks, last):
    """The answer to one request as bytes, and maybe with something wrong."""
    if r.random() < 0.7:
        chunks.append(chunk(r, usage={"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12, "completion_tokens_details": {"reasoning_tokens": 1}}))
    texts = [json.dumps(c, ensure_ascii=r.random() < 0.5, indent=r.choice([None, None, None, 1])) for c in chunks] + ["[DONE]"]
    out = {"ends": r.choice(["chunk", "chunk", "length", "close"])}
    wrong = r.choice(["status", "type", "json", "form", "error", "bytes", "short", "end"]) if r.random() < (0.3 if last else 0.05) else None
    said = {"message": "too much é", "type": "limit", "param": r.choice([None, "model"]), "code": r.choice([None, "slow"])}
    body = json.dumps(r.choice([{"error": said}, {"error": said}, said, {"object": "error", **said}, {"detail": "no"}, {"error": {**said, "code": 429}}, {"error": "no"}]))
    if wrong in ("status", "type"):
        out |= {"status": r.choice([400, 401, 404, 429, 500, 503])} if wrong == "status" else {"type": r.choice(["application/json", "text/plain"])}
        return out | {"pieces": [r.choice([body, body, body, "no JSON", ""]).encode()]}
    at = r.randrange(len(texts))
    if wrong == "end":
        texts = texts[:at]
    elif wrong in ("json", "form", "error"):
        texts[at] = {"json": r.choice(["{", "no", "", "{} x"]), "form": json.dumps(r.choice([{}, {"choices": 1}, {**chunk(r, {"content": 1})}, {**chunk(r, {}), "created": "x"}])), "error": body}[wrong]
    end = r.choice(["\n", "\n", "\r\n", "\r"])
    whole = b""
    for text in texts:
        if r.random() < 0.05:
            whole += r.choice([": wait", "event: x", "id: 7"]).encode() + end.encode()
        whole += "".join(f"data:{' ' if r.random() < 0.9 else ''}{line}{end}" for line in text.split("\n")).encode() + end.encode()
        if r.random() < 0.02:
            whole += end.encode()
    if wrong == "bytes":
        at = r.randint(0, len(whole))
        whole = whole[:at] + b"\xff" + whole[at:]
    if wrong == "short":
        whole, out["ends"], out["short"] = whole[: r.randint(0, len(whole))], r.choice(["chunk", "length"]), True
    cuts = sorted(r.randint(0, len(whole)) for _ in range(r.randint(0, 6)))
    return out | {"pieces": [p for p in (whole[a:b] for a, b in zip([0, *cuts], [*cuts, len(whole)])) if p]}


def script(r):
    if r.random() < 0.01:
        return [step(r, [chunk(r, {"content": "Again"}), *searching(r, 0)], False)]
    searches = [step(r, searching(r, n), False) for n in range(r.choice([0, 1, 1, 1, 2, 3]))]
    return [*searches, step(r, talking(r), True)]


def message(r):
    text = lambda: " ".join(r.choices(WORDS, k=2)) + r.choice(["", "?", " é"])
    call = {"id": "old", "type": "function", "function": {"name": "_meiliSearchInIndex", "arguments": "{}"}}
    return r.choice([
        lambda: {"role": "user", "content": text()}, lambda: {"role": "assistant", "content": text()},
        lambda: {"role": "user", "content": [{"type": "text", "text": text()}], "name": "someone"},
        lambda: {"role": "system", "content": text()}, lambda: {"role": "assistant", "content": None, "tool_calls": [call]},
        lambda: {"role": "tool", "content": text(), "tool_call_id": "old"},
    ])()


def conversation(r):
    out = {"model": r.choice(["gpt-4o", "gpt-3.5-turbo", "gpt-5", "o3", "mistral-small", ""]), "messages": [message(r) for _ in range(r.randint(0, 3))], "stream": True}
    names = some(r, ["_meiliSearchProgress", "_meiliSearchSources", "_meiliAppendConversationMessage"])
    if names or r.random() < 0.2:
        out["tools"] = [{"type": "function", "function": {"name": n, "description": "Tells", "parameters": {"type": "object"}, "strict": True}} for n in names]
    if r.random() < 0.3:
        out |= r.choice([{"temperature": 0.7}, {"n": 1}, {"max_tokens": 5}, {"tool_choice": "auto"}, {"stream_options": {"include_usage": False}}, {"unknown": 1}, {"stop": ["a"]}, {"seed": 3, "user": "u"}, {"top_p": 1}])
    if r.random() < 0.08:
        out |= r.choice([{"n": 2}, {"stream": False}, {"stream": None}, {"messages": None}, {"messages": [{"role": "nobody"}]}, {"model": 1}, {"temperature": "x"},
                         {"tools": [{"type": "function", "function": {"name": "_meiliSearchInIndex"}}]}, {"tools": [{"type": "function", "function": {"name": "mine"}}]}])
    return out


def workspace(r, path):
    source = r.choice(["openAi", "mistral", "azureOpenAi", "vLlm"])
    out = {"source": source, "baseUrl": path + r.choice(["", "/v1", "/v1/", "/a b"]), "apiKey": "secret"}
    if source == "azureOpenAi" or r.random() < 0.2:
        out |= {"deploymentId": "mine", "apiVersion": r.choice(["2024-02-01", "a&b"])}
    out |= {name: name for name in some(r, ["orgId", "projectId"], 0, 2)}
    if r.random() < 0.1:
        out.pop(r.choice(["apiKey", "deploymentId", "source"]), None)
    if r.random() < 0.5:
        out["prompts"] = {name: f"The {name}, é" for name in some(r, ["system", "searchDescription", "searchQParam", "searchFilterParam", "searchIndexUidParam"], 1)}
    return out


def chat_settings(r):
    out = {"description": r.choice(["", "All the films, é"])}
    if r.random() < 0.6:
        out["documentTemplate"] = r.choice(["{{doc.title}} of {{doc.year}}", "{% for f in fields %}{{f.name}}: {{f.value}}\n{% endfor %}", "{% for f in fields %}{% if f.is_searchable %}{{f.value}} {% endif %}{% endfor %}", "{{doc.kind}}", ""])
    if r.random() < 0.3:
        out["documentTemplateMaxBytes"] = r.choice([1, 9, 30])
    how = {"limit": r.choice([1, 3, 10])} if r.random() < 0.6 else {}
    if r.random() < 0.6:
        how |= r.choice([{"sort": ["year:desc"]}, {"matchingStrategy": "all"}, {"distinct": "year"}, {"rankingScoreThreshold": 0.6}, {"attributesToSearchOn": ["title"]}, {"sort": ["title:asc"]}, {"attributesToSearchOn": ["nothing"]}])
    if how:
        out["searchParameters"] = how
    return out


def document(r, i):
    out = {"id": i, "title": " ".join(r.choices(WORDS, k=r.randint(1, 5))), "year": r.randint(1, 6), "genres": some(r, ["a", "b", "c", "Dé, f"]), "text": " ".join(r.choices(WORDS, k=9))}
    return out | ({"kind": r.choice(["x", None, {"y": 1}])} if r.random() < 0.7 else {})


def who(r):
    """The key that a conversation comes with."""
    name = r.choice([None, None, "all", "all", "films", "no-search", "no-chat"])
    if name is None:
        return MASTER
    if r.random() < 0.5:
        return codes[name][1]
    rules = r.choice([["*"], ["films"], {"films": {"filter": "year > 2"}, "books": None}, {"*": {"filter": "genres = a"}}, {"books": {}}])
    return token(codes[name][1], {"apiKeyUid": codes[name][0], "searchRules": rules})


def ask(engine, path, body, key):
    connection = http.client.HTTPConnection("127.0.0.1", engine.port, timeout=60)
    connection.request("POST", path, json.dumps(body), {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        response = connection.getresponse()
        text = response.read().decode(errors="backslashreplace")
    except (OSError, http.client.HTTPException) as e:
        return [0, {}, type(e).__name__]
    finally:
        connection.close()
    return [response.status, {name: response.getheader(name) for name in ("Content-Type", "Cache-Control", "X-Accel-Buffering", "Transfer-Encoding")}, UUID.sub("ID", text)]


def in_order(text):
    """Meilisearch does several searches of one request in any order. So what's told about them is sorted by their ids."""
    out, calls = [], []
    named = "_meiliSearchProgress" in text or "_meiliAppendConversationMessage" in text

    def flush():
        out.extend(part for _, parts in sorted(calls, key=lambda c: (c[0], c[1])) for part in parts)
        calls.clear()

    for event in text.split("\n\n"):
        found = re.search(r'\\"(?:call_id|tool_call_id|id)\\":\\"(call-\d-\d)', event) if "_meili" in event else None
        if found and calls and calls[-1][0] == found[1]:
            calls[-1][1].append(event)
        elif found:
            calls.append((found[1], [event]))
        elif '"response_error"' in event:
            if named and calls:
                calls[-1][1].append(event)
            else:
                calls.append(("", [event]))
        else:
            flush()
            out.append(event)
    flush()
    return out


def sorted_calls(asked):
    sorted_questions = []
    for path, given, body in asked:
        out, tools = [], []
        for m in [*body["messages"], None]:
            if m and m["role"] == "tool" and m["tool_call_id"].startswith("call-"):
                tools.append(m)
                continue
            out += sorted(tools, key=lambda t: t["tool_call_id"])
            tools = []
            if m:
                out.append(m | ({"tool_calls": sorted(m["tool_calls"], key=lambda c: c["id"])} if m.get("tool_calls") else {}))
        sorted_questions.append([path, given, body | {"messages": out}])
    return sorted_questions


def difference(one, two, where="answer"):
    if isinstance(one, dict) and isinstance(two, dict):
        for name in [*one, *(n for n in two if n not in one)]:
            if (found := difference(one.get(name, "(missing)"), two.get(name, "(missing)"), f"{where}.{name}")):
                return found
        return None
    if isinstance(one, list) and isinstance(two, list):
        for i, (a, b) in enumerate(zip(one, two)):
            if (found := difference(a, b, f"{where}[{i}]")):
                return found
        return None if len(one) == len(two) else f"{where}: {len(one)} and {len(two)}, then {str((one + two[len(one):])[min(len(one), len(two)):][:1])[:600]}"
    return None if one == two and type(one) is type(two) else f"{where}\n    Meilisearch {str(one)[:900]}\n    sic         {str(two)[:900]}"


def passes_on(engine, model):
    """Whether each piece comes before the model sends the next, and the model hears that the client has left."""
    r, got, left, over, late = random.Random(0), threading.Semaphore(0), threading.Event(), threading.Event(), []

    def between():
        if not left.is_set() and not got.acquire(timeout=5):
            late.append(1)
            return False
        time.sleep(0.01)
        return True

    pieces = [f"data: {json.dumps(chunk(r, {'content': str(i)}))}\n\n".encode() for i in range(2000)]
    model.server.conversations["last"] = [{"pieces": pieces, "ends": "chunk", "between": between, "over": over}], []
    connection = http.client.HTTPConnection("127.0.0.1", engine.port, timeout=10)
    connection.request("POST", "/chats/w/chat/completions", json.dumps({"model": "m", "messages": [], "stream": True}), {"Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"})
    response = connection.getresponse()
    for i in range(20):
        while not (line := response.readline()).startswith(b"data:"):
            if not line:
                return False
        if f'"content":"{i}"'.encode() not in line:
            return False
        got.release()
    left.set()
    response.close()
    connection.close()
    return over.wait(5) and not late


codes = {}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("meilisearch")
    parser.add_argument("sic")
    parser.add_argument("--rounds", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--show", type=int, default=10)
    o = parser.parse_args()
    r = random.Random(o.seed)
    os.environ["OPENAI_API_KEY"] = "from outside"
    models = [Elsewhere(Model), Elsewhere(Model)]
    for model in models:
        model.server.conversations, model.server.late = {}, 0
    with tempfile.TemporaryDirectory() as folder:
        both = [Engine(p, f"{folder}/{name}", "--master-key", MASTER, "--experimental-allowed-ip-networks", "any") for name, p in (("meilisearch", o.meilisearch), ("sic", o.sic))]
        clients = [Client(e, MASTER) for e in both]
        documents = {uid: [document(r, i) for i in range(60)] for uid in ("films", "books")}
        ids = {name: str(uuid.UUID(int=r.getrandbits(128), version=4)) for name in KEYS}
        for c in clients:
            c.call("PATCH", "/experimental-features", {"chatCompletions": True})
            for name, (actions, indexes) in KEYS.items():
                codes[name] = ids[name], c.call("POST", "/keys", {"uid": ids[name], "actions": actions, "indexes": indexes, "expiresAt": None}, 201)["key"]
            for uid, all in documents.items():
                c.write("PATCH", f"/indexes/{uid}/settings", {"filterableAttributes": ["year", "genres"] if uid == "films" else ["genres"], "sortableAttributes": ["year"], "displayedAttributes": ["*"] if uid == "films" else ["title", "year"]})
                c.write("POST", f"/indexes/{uid}/documents", all)
            c.write("PATCH", "/indexes/empty/settings", {"filterableAttributes": ["genres"]})
        different = streamed = searched = 0
        for n in range(o.rounds):
            if n % 10 == 0:
                changed = {uid: chat_settings(r) for uid in documents}
                for c in clients:
                    for uid, settings in changed.items():
                        c.write("PATCH", f"/indexes/{uid}/settings", {"chat": None})
                        c.write("PATCH", f"/indexes/{uid}/settings", {"chat": settings})
            settings, body, key, steps = workspace(r, f"/{n}"), conversation(r), who(r), script(r)
            path = "/chats/none/chat/completions" if r.random() < 0.02 else "/chats/w/chat/completions"
            answers = []
            for e, model in zip(both, models):
                asked = []
                model.server.conversations[str(n)] = steps, asked
                head = {"Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"}
                connection = http.client.HTTPConnection("127.0.0.1", e.port, timeout=60)
                told = []
                for method, given in ("DELETE", None), ("PATCH", settings):
                    connection.request(method, "/chats/w/settings", given and json.dumps(given | {"baseUrl": model.address + given["baseUrl"]}), head)
                    reply = connection.getresponse()
                    told.append([reply.status, reply.read().decode().replace(model.address, "")])
                connection.close()
                status, headers, text = ask(e, path, body, key)
                answers.append({"settings": told[1], "status": status, "headers": headers, "events": in_order(text), "asked": sorted_calls(list(asked))})
            streamed += answers[0]["status"] == 200
            searched += sum(len(a[2]["messages"]) > len(body["messages"]) + 1 for a in answers[0]["asked"][-1:] if body.get("messages") is not None)
            if (found := difference(*answers)):
                different += 1
                if different <= o.show:
                    print(f"round {n}: {found}\n  {json.dumps(body)}\n  {json.dumps(settings)}\n  chat of the indexes: {json.dumps(changed)}\n  the model: {steps}\n", flush=True)
        for name, c, e, model in zip(("Meilisearch", "sic"), clients, both, models):
            c.call("PATCH", "/chats/w/settings", {"source": "openAi", "apiKey": "x", "baseUrl": model.address + "/last"})
            if not passes_on(e, model):
                different += 1
                print(f"{name} keeps pieces back, or doesn't leave the model when the client leaves")
            e.stop()
            model.stop()
            if name == "sic" and model.server.late:
                different += 1
                print(f"sic asked the model {model.server.late} times for nobody")
    print(f"{o.rounds} conversations compared, {streamed} of them streamed and {searched} with searches, {different} different")
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
