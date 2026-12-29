"""What the runs of a test suite have in common: the table, the files for later, the comparison."""

import argparse
import collections
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

WORK = Path(os.environ.get("SIC_CONFORMANCE_DIR", "~/.cache/sic-conformance")).expanduser().resolve()


def arguments(description):
    parser = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("binary", type=Path)
    parser.add_argument("filter", nargs="?", default="")
    parser.add_argument("--against", type=Path, help="an earlier run; otherwise the last full one of the same binary")
    parser.add_argument("--out", type=Path, help="where to write the results")
    return parser


def program(path):
    path = path.resolve()
    if not os.access(path, os.X_OK) or path.is_dir():
        sys.exit(f"{path} isn't a program")
    return path


def version(binary):
    """What a program says it is, such as `sic 0.1.0-nightly.1`. It's kept with every result."""
    return subprocess.run([str(binary), "--version"], capture_output=True, text=True, check=True).stdout.splitlines()[0]


def cause(failure):
    """Failures with the same cause are likely to have this in common."""
    request = failure.get("request")
    where = ""
    if request:
        path = re.sub(r"\?.*", "", request["path"])
        path = re.sub(r"^/indexes/[^/]+", "/indexes/*", path)
        path = re.sub(r"^/(tasks|batches|keys|webhooks|dynamic-search-rules)/[^/]+", r"/\1/*", path)
        status = failure.get("response", {}).get("status", "no answer")
        where = f"{request['method']} {path} -> {status}: "
    message = failure["message"].split("\n")[0]
    try:
        # A refusal says more than what's different about it.
        answer = json.loads(failure.get("response", {}).get("body", ""))
        refusal = answer["message"] if failure["response"]["status"] >= 400 else (answer.get("error") or {}).get("message")
    except (ValueError, KeyError, TypeError, AttributeError):
        refusal = None
    if "difference" in failure:
        message = failure["difference"]
    if refusal:
        message = f"{refusal.splitlines()[0]} | {message}"
    message = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d+", "*", message)
    return where + message[:260]


def report(suite, options, states, area, failures, seconds, notes=(), logs=None):
    """Prints and keeps the results. `states` has passed, failed or skipped for each test, and
    `failures` a record with at least `test` and `message` for each failed one."""
    runs = WORK / "runs"
    out = options.out or runs / f"{time.strftime('%m%d-%H%M%S')}-{suite}-{os.getpid()}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "logs").mkdir(exist_ok=True)
    for old in (out / "logs").iterdir():
        old.unlink()
    for name, log in (logs or {}).items():
        (out / "logs" / (name.replace("::", ".") + ".txt")).write_text(log)
    (out / "failures.jsonl").write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in failures))
    summary = {"binary": str(options.binary), "version": version(options.binary), "filter": options.filter, "seconds": round(seconds), "tests": states}
    (out / "results.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))

    counts = collections.defaultdict(collections.Counter)
    for name, state in states.items():
        counts[area(name)][state] += 1
        counts["all"][state] += 1
    print(f"{'':28}{'passed':>8}{'failed':>8}{'skipped':>8}")
    for name in [*sorted(counts.keys() - {"all"}), "all"]:
        count = counts[name]
        ran = count["passed"] + count["failed"]
        share = f"{100 * count['passed'] / ran:7.1f}%" if ran else ""
        print(f"{name:28}{count['passed']:8}{count['failed']:8}{count['skipped']:8}{share}")
    print(f"\n{seconds:.0f} seconds, results in {out}")
    for note in notes:
        print(note)
    if failures:
        print("\nWhat failures have in common (one of them in brackets):")
        groups = collections.defaultdict(list)
        for failure in failures:
            groups[cause(failure)].append(failure["test"])
        for what, tests in sorted(groups.items(), key=lambda group: -len(group[1]))[:40]:
            print(f"{len(tests):5}  {what}  [{tests[0]}]")
        print("\nfailures.jsonl has what is known of each failure.")

    pointer = runs / (f"last-{suite}-" + hashlib.sha256(str(options.binary).encode()).hexdigest()[:12])
    before = options.against or (Path(pointer.read_text()) if pointer.exists() else None)
    if before:
        before = before / "results.json" if before.is_dir() else before
    if options.against and not before.exists():
        sys.exit(f"{options.against} has no results")
    if before and before.exists():
        old = json.loads(before.read_text())["tests"]
        broken = [name for name, state in states.items() if state == "failed" and old.get(name) == "passed"]
        fixed = [name for name, state in states.items() if state == "passed" and old.get(name) == "failed"]
        print(f"\nCompared with {before.parent}: {len(broken)} newly broken, {len(fixed)} newly passing")
        for name in broken:
            print(f"  broken: {name}")
        for name in fixed:
            print(f"  fixed:  {name}")
    if not options.filter:
        runs.mkdir(exist_ok=True)
        pointer.write_text(str(out.resolve()))
    return 1 if failures else 0
