"""first465_replies.py TOOLS SIC STORE FOLDER SEARCHES OUT: the whole replies of the searches that ask for the details of their scores, a line each with its number."""
import json, os, shutil, sys
from pathlib import Path

bench, sic, store, folder, searches, out = sys.argv[1:]
sys.path[:0] = [bench, bench + "/engines"]
from bench import settle, start, stop
from cold_words import copy
from large import tied
from survey import read

place = Path(folder) / "replies"
shutil.copytree(Path(store) / "data", place / "data", copy_function=copy)
process, client, _ = start(os.path.abspath(sic), str(place), "--log-level", "ERROR")
guard = tied(process.pid)
try:
    client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps({"searchCutoffMs": 600_000}))["taskUid"])
    settle(process)
    some = [(n, body) for n, (_, body) in enumerate(read(Path(searches)), 1) if body.get("showRankingScoreDetails")]
    with open(out, "w") as file:
        for n, body in some:
            print(json.dumps({"search": n, "body": body, "reply": client.ask("POST", "/indexes/docs/search", json.dumps(body))}, ensure_ascii=False), file=file, flush=True)
    print(f"{len(some)} whole replies kept")
finally:
    guard.kill(), guard.communicate(), stop(process)
    shutil.rmtree(place, ignore_errors=True)
