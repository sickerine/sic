#!/usr/bin/env python3
"""Runs the tests of Meilisearch's JavaScript SDK against a program and keeps score.

    js.py PATH_TO_BINARY [FILTER] [--jobs N] [--against RUN] [--out FOLDER]

FILTER is a part of a test file's name, such as `documents`. The first run fetches the SDK from
$MEILISEARCH_JS_SOURCE, a URL or a folder, into $SIC_CONFORMANCE_DIR (~/.cache/sic-conformance)
and installs what it needs with pnpm. Services on other machines that the tests name are replaced
by one here.
"""

import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from elsewhere import Elsewhere
from engine import Engine
from score import WORK, arguments, program, report

SOURCE = os.environ.get("MEILISEARCH_JS_SOURCE", "https://github.com/meilisearch/meilisearch-js")
COMMIT = "869e64df0cb94d3c1597ef71e6b14b62b3d176cf"  # 0.64.2, which is for Meilisearch 1.60
CHECKOUT = WORK / f"meilisearch-js-{COMMIT[:7]}"
# Addresses the tests have a server call.
OUTSIDE = re.compile(r'"https://(?:example\.com|baseurl\.com|api\.openai\.com)([^"]*)"')
CLUTTER = re.compile(r"\n +at .*node_modules.*|" + re.escape(f"{CHECKOUT}/"))


def set_up():
    WORK.mkdir(parents=True, exist_ok=True)
    with open(WORK / "lock-js", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not CHECKOUT.exists():
            fetch()
        for path in (CHECKOUT / "tests").glob("*.test.ts"):
            text = path.read_text()
            here = OUTSIDE.sub(r"`${process.env.ELSEWHERE}\1`", text)
            if here != text:
                path.write_text(here)


def fetch():
    print("fetching the SDK", file=sys.stderr)
    source = Path(SOURCE).expanduser()
    source = f"file://{source.resolve()}" if source.exists() else SOURCE
    new = CHECKOUT.with_suffix(".new")
    shutil.rmtree(new, ignore_errors=True)
    subprocess.run(["git", "init", "-q", str(new)], check=True)
    subprocess.run(["git", "-C", str(new), "fetch", "-q", "--depth", "1", source, COMMIT], check=True)
    subprocess.run(["git", "-C", str(new), "checkout", "-q", COMMIT], check=True)
    install = ["pnpm", "install", "--frozen-lockfile", "--ignore-scripts", "--filter", "meilisearch"]
    subprocess.run(install, cwd=new, check=True, stdout=sys.stderr)
    new.rename(CHECKOUT)


def left_out():
    lines = (Path(__file__).parent / "js-left-out.txt").read_text().splitlines()
    return [line.split("  ")[0] for line in lines if line and not line.startswith("#")]


def run(binary, files, folder):
    """Runs test files, one after the other, with a server of their own."""
    # The key and the option are what the SDK's own set-up has.
    engine = Engine(binary, folder, "--master-key", "masterKey", "--experimental-allowed-ip-networks", "any")
    elsewhere = Elsewhere()
    results = Path(folder) / "results.json"
    environment = {**os.environ, "MEILISEARCH_URL": f"http://127.0.0.1:{engine.port}", "NO_COLOR": "1"}
    environment["ELSEWHERE"] = elsewhere.address
    environment.pop("VOYAGE_API_KEY", None)
    command = ["pnpm", "exec", "vitest", "run", "--reporter=json", f"--outputFile={results}", *files]
    try:
        done = subprocess.run(command, cwd=CHECKOUT, env=environment, capture_output=True, text=True)
    finally:
        engine.stop()
        elsewhere.stop()
    if not results.exists():
        sys.exit(done.stdout + done.stderr)
    return json.loads(results.read_text())["testResults"]


def read(found):
    """The state of each test and what's known of the failed ones."""
    states, failures, rules = {}, [], left_out()
    for file in found:
        of = Path(file["name"]).name.removesuffix(".test.ts")
        broken = CLUTTER.sub("", file.get("message") or "")
        if not file["assertionResults"]:
            states[of] = "failed"
            failures.append({"test": of, "message": broken or "no test ran"})
        for test in file["assertionResults"]:
            name = " > ".join([of, *test["ancestorTitles"], test["title"]])
            same = sum(1 for other in states if other.split(" #")[0] == name)
            left = any(name.startswith(rule) for rule in rules)
            name += f" #{same + 1}" if same else ""
            states[name] = "skipped" if left else "passed" if test["status"] == "passed" else "failed"
            if states[name] == "failed":
                # Those that are skipped are so because what they need couldn't be set up.
                message = CLUTTER.sub("", "\n".join(test["failureMessages"])) or broken or "its set-up failed"
                failures.append({"test": name, "message": message})
    return states, failures


def main():
    parser = arguments(__doc__)
    parser.add_argument("--jobs", type=int, default=3, help="servers at a time")
    options = parser.parse_args()
    options.binary = program(options.binary)
    set_up()
    files = sorted((CHECKOUT / "tests").glob("*.test.ts"), key=lambda path: -path.stat().st_size)
    files = [f"tests/{path.name}" for path in files if options.filter in path.name]
    if not files:
        sys.exit(f"no test file has {options.filter!r} in its name")
    # The slowest files, which wait for many tasks, go to different servers.
    slow = [f"tests/{name}.test.ts" for name in ("documents", "embedders", "task")]
    files = [name for name in slow if name in files] + [name for name in files if name not in slow]
    started = time.monotonic()
    (WORK / "tmp").mkdir(exist_ok=True)
    unsteady = []
    with tempfile.TemporaryDirectory(dir=WORK / "tmp") as folder, ThreadPoolExecutor(options.jobs) as pool:
        shares = [files[part :: options.jobs] for part in range(min(options.jobs, len(files)))]
        jobs = [pool.submit(run, options.binary, share, f"{folder}/{at}") for at, share in enumerate(shares)]
        states, failures = read([result for job in jobs for result in job.result()])
        # A few failures can come from a busy machine: the SDK waits 5 seconds for a task. Many can't.
        failed = {failure["test"] for failure in failures}
        if 0 < len(failed) <= 20:
            again = sorted({f"tests/{name.split(' > ')[0]}.test.ts" for name in failed})
            better, _ = read(run(options.binary, again, f"{folder}/again"))
            unsteady = [name for name in failed if better.get(name) == "passed"]
            states |= {name: "passed" for name in unsteady}
            failures = [failure for failure in failures if failure["test"] not in unsteady]
    seconds = time.monotonic() - started
    notes = ["passed only when run again, alone: " + ", ".join(unsteady)] if unsteady else []
    sys.exit(report("js", options, states, lambda name: name.split(" > ")[0], failures, seconds, notes))


if __name__ == "__main__":
    main()
