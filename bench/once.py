#!/usr/bin/env python3
"""Compare sic releases with each of the 1,000 OpenAlex questions asked once.

    python3 bench/once.py STORE QUESTIONS SERVER [SERVER ...]

Use the stopped sic store and questions.json from engines/race.py. Each binary
starts fresh on a private copy. The OS file cache is left alone. Ask for 20
titles with the usual rules, alternating the servers in a shuffled run. Do it
a second time with --extra '{"attributesToHighlight": ["title"]}': marking has
its own questions for the index. Only the first server asked reads from disk,
so with several servers compare the sums rather than single questions.
Older timings that repeated each question could reuse the spelling lists of
its completed words. Keep those results separate from this run.
"""
import argparse, itertools, json, math, os, random, shutil, statistics, tempfile
from contextlib import ExitStack
from pathlib import Path
from bench import clock, start, stop


def copy(source, target):
    # Only the immutable segments and document model can be shared.
    if source.endswith((".seg", ".part")):
        os.link(source, target)
    else:
        shutil.copy2(source, target)


def launch(stack, store, program):
    folder = stack.enter_context(tempfile.TemporaryDirectory(dir=store.parent))
    shutil.copytree(store, folder + "/data", copy_function=copy, ignore=shutil.ignore_patterns("side"))
    process, client, _ = start(os.path.abspath(program), folder)
    stack.callback(stop, process)
    settings = "/indexes/docs/settings"
    if client.ask("GET", settings)["prefixSearch"] != "indexingTime":
        raise SystemExit("This run needs an index built with prefix search enabled.")
    changes = {"rankingRules": None, "typoTolerance": {"enabled": True},
               "searchCutoffMs": 90000, "pagination": {"maxTotalHits": 1000}}
    client.wait(client.ask("PATCH", settings, json.dumps(changes))["taskUid"])
    return client


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("store", type=Path)
    p.add_argument("questions", type=Path)
    p.add_argument("servers", nargs="+")
    p.add_argument("--extra", type=json.loads, default={}, metavar="JSON", help="more fields for each search")
    a = p.parse_args()
    queries = [" ".join(q["words"]) for q in json.loads(a.questions.read_text())]
    if not queries or len(queries) != len(set(queries)):
        p.error("supply at least one question and no duplicates")
    indexes = list(range(len(queries)))
    random.Random(296).shuffle(indexes)
    times = [[] for _ in a.servers]
    different = 0
    with ExitStack() as stack:
        clients = [launch(stack, a.store.resolve(), server) for server in a.servers]
        turns = itertools.cycle(itertools.permutations(range(len(clients))))
        for i in indexes:
            body = json.dumps({"q": queries[i], "limit": 20, "attributesToRetrieve": ["title"], **a.extra})
            answers = []
            for j in next(turns):
                before = clock()
                raw = clients[j].send("POST", "/indexes/docs/search", body)
                times[j].append((clock() - before) * 1000)
                answer = json.loads(raw)
                answer.pop("processingTimeMs")
                answer.pop("requestUid", None)
                answers.append(answer)
            if any(answer != answers[0] for answer in answers):
                print("different", i, queries[i])
                different += 1
    print(f"{len(queries)} questions, {different} different answers")
    print("median   p95   worst     total (ms)")
    for server, values in zip(a.servers, times):
        values.sort()
        print(f"{statistics.median(values):6.2f} {values[math.ceil(.95 * len(values)) - 1]:6.2f} "
              f"{values[-1]:7.2f} {sum(values):9.2f}  {server}")
    if different:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
