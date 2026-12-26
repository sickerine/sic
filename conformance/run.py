#!/usr/bin/env python3
"""Runs Meilisearch's own tests against a program and keeps score.

    run.sh PATH_TO_BINARY [FILTER] [--jobs N] [--against RUN] [--out FOLDER] [--left-out]

FILTER is a part of a test's name, such as `search::geo` or `milli::`. Everything is kept in
$SIC_CONFORMANCE_DIR (~/.cache/sic-conformance): the checkout, what was built, and the runs. The
first run fetches Meilisearch from $MEILISEARCH_SOURCE, a URL or a folder, and builds the tests,
which takes some minutes. Any number of runs can go on at once.
"""

import collections
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from score import WORK, arguments, program, report

HERE = Path(__file__).resolve().parent
OFFICIAL = HERE / "official"
SOURCE = os.environ.get("MEILISEARCH_SOURCE", "https://github.com/meilisearch/meilisearch")
CHECKOUT = WORK / "meilisearch"

# Test programs: package, name of the target, and what goes before the names of its tests.
PROGRAMS = [
    ("meilisearch", "integration", ""),
    ("meilisearch", "content_type", "content_type::"),
    ("milli-over-http", "milli", "milli::"),
    ("milli-over-http", "over_http", "milli::"),
]

# What a test says when it gives up waiting.
TOO_LATE = re.compile(r"^(task \d+ doesn't finish|the test took more than|.* got no answer: no answer in)", re.M)


def set_up():
    """Fetches, patches and builds, unless that's done. The lock it returns keeps others from
    changing the checkout during a run."""
    WORK.mkdir(parents=True, exist_ok=True)
    version = hashlib.sha256()
    for path in sorted(OFFICIAL.rglob("*")):
        if path.is_file() and path.name != "left-out.txt" and "__pycache__" not in path.parts:
            version.update(str(path.relative_to(OFFICIAL)).encode() + b"\0" + path.read_bytes())
    version = version.hexdigest()
    built = WORK / "built"
    lock = open(WORK / "lock", "w")
    fcntl.flock(lock, fcntl.LOCK_SH)
    if built.exists() and built.read_text() == version:
        return lock
    fcntl.flock(lock, fcntl.LOCK_EX)
    if not (built.exists() and built.read_text() == version):
        built.unlink(missing_ok=True)
        build()
        built.write_text(version)
    fcntl.flock(lock, fcntl.LOCK_SH)
    return lock


def build():
    git = ["git", "-C", str(CHECKOUT)]
    if not (CHECKOUT / ".git").exists():
        print("fetching Meilisearch v1.60.1", file=sys.stderr)
        source = Path(SOURCE).expanduser()
        source = f"file://{source.resolve()}" if source.exists() else SOURCE
        clone = ["git", "clone", "-q", "-c", "advice.detachedHead=false", "--depth", "1"]
        subprocess.run([*clone, "--branch", "v1.60.1", source, str(CHECKOUT)], check=True)
    subprocess.run([*git, "checkout", "-q", "--", "."], check=True)
    subprocess.run([*git, "clean", "-fdq", "crates"], check=True)
    subprocess.run([sys.executable, str(OFFICIAL / "prepare.py"), str(CHECKOUT)], check=True)
    print("building the tests", file=sys.stderr)
    (WORK / "bin").mkdir(exist_ok=True)
    wanted = {(package, target) for package, target, _ in PROGRAMS}
    for package in dict.fromkeys(package for package, _, _ in PROGRAMS):
        # Apart, because together they'd get each other's features of shared libraries.
        command = ["cargo", "test", "--locked", "-p", package, "--no-run", "--message-format=json"]
        environment = {**os.environ, "CARGO_TARGET_DIR": str(WORK / "target")}
        environment.setdefault("CARGO_BUILD_JOBS", "6")
        environment |= {"CARGO_PROFILE_DEV_DEBUG": "0", "CARGO_INCREMENTAL": "0"}
        done = subprocess.run(command, cwd=CHECKOUT, env=environment, stdout=subprocess.PIPE, text=True)
        messages = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
        if done.returncode:
            sys.exit("".join(m["message"]["rendered"] or "" for m in messages if m["reason"] == "compiler-message"))
        for message in messages:
            if message.get("executable") and (package, message["target"]["name"]) in wanted:
                shutil.copy2(message["executable"], WORK / "bin" / f"{package}-{message['target']['name']}")
    # Many gigabytes, and of no use until the patch changes.
    shutil.rmtree(WORK / "target")


def left_out():
    rules = {}
    for line in (OFFICIAL / "left-out.txt").read_text().splitlines():
        if line and not line.startswith("#"):
            start, reason = line.split(None, 1)
            rules[start] = reason
    return rules


def area(name):
    parts = name.split("::")
    if parts[0] == "milli":
        return "ranking (milli)" if "new::tests" in name else "search (milli)"
    if parts[:2] == ["search", "multi"]:
        return "multi-search"
    return {"content_type": "http", "dashboard": "http", "snapshot": "dumps"}.get(parts[0], parts[0])


def run_program(program, names, binary, jobs, folder):
    """Runs the named tests of one program. Returns name -> (state, output)."""
    package, target, prefix = program
    crate = CHECKOUT / "crates" / package
    environment = {
        **os.environ,
        "SIC_BINARY": str(binary),
        "TMPDIR": folder,
        "INSTA_UPDATE": "no",
        "INSTA_WORKSPACE_ROOT": str(CHECKOUT),
        "CARGO_MANIFEST_DIR": str(crate),
        "NO_COLOR": "1",
    }
    environment.pop("RUST_BACKTRACE", None)
    command = [str(WORK / "bin" / f"{package}-{target}"), "--test-threads", str(jobs), "--exact"]
    command += [name.removeprefix(prefix) for name in names]
    results, output, reading = {}, collections.defaultdict(list), None
    process = subprocess.Popen(
        command, cwd=crate, env=environment, text=True, errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    for line in process.stdout:
        if state := re.fullmatch(r"test (\S+)(?: - should panic)? \.\.\. (ok|FAILED|ignored)(?:, .*)?\n", line):
            results[prefix + state[1]] = {"ok": "passed", "FAILED": "failed", "ignored": "skipped"}[state[2]]
            if sys.stderr.isatty():
                print(f"\r{len(results)} of {len(names)} ", end="", file=sys.stderr)
        elif start := re.fullmatch(r"---- (\S+) stdout ----\n", line):
            reading = prefix + start[1]
        elif line == "failures:\n":
            reading = None
        elif reading:
            output[reading].append(line)
    process.wait()
    if sys.stderr.isatty():
        print("\r" + " " * 20 + "\r", end="", file=sys.stderr)
    for name in names:
        if name not in results:
            results[name] = "failed"
            output[name] = [f"the test program ended ({process.returncode}) before this test did\n"]
    return {name: (results[name], "".join(output[name])) for name in names}


def explain(name, output):
    """What an agent needs to know of a failure: the last request, what was expected, what came."""
    failure = {"test": name, "area": area(name)}
    steps = re.split(r"^(?=>>> )", output, flags=re.M)
    if len(steps) > 1:
        # What follows the last answer is what the test said about it.
        found = re.match(r">>> (\S+) (.*)\n(.*)\n(?:<<< (\d+)\n(.*)\n)?", steps[-1])
        if found:
            failure["request"] = {"method": found[1], "path": found[2], "body": found[3]}
            if found[4]:
                failure["response"] = {"status": int(found[4]), "body": found[5]}
    changes = re.findall(r"^ *\d* +\d* +│([-+ ])(.*)$", output, flags=re.M)
    if changes:
        first = {sign: text.strip() for sign, text in reversed(changes) if sign != " "}
        expected, got = first.get("-", "nothing"), first.get("+", "nothing")
        same = len(os.path.commonprefix([expected, got]))
        if same > 40:
            expected, got = "…" + expected[same - 20 :], "…" + got[same - 20 :]
        failure["difference"] = f"expected {expected[:90]}, got {got[:90]}"
        failure["expected"] = "\n".join(text for sign, text in changes if sign != "+")
        failure["got"] = "\n".join(text for sign, text in changes if sign != "-")
    if panic := re.search(r"^thread '.*?' .*?panicked at (.*?):\n(.*?)(?:^note: |\Z)", output, flags=re.M | re.S):
        failure["at"], failure["message"] = panic[1], panic[2].strip()
        if "insta" in panic[1]:
            failure["message"] = "the answer isn't the one in the snapshot"
    else:
        failure["message"] = output.strip()[-2000:]
    return failure


def main():
    parser = arguments(__doc__)
    parser.add_argument("--jobs", type=int, default=4, help="tests at a time, each with at most a server of its own")
    parser.add_argument("--left-out", action="store_true", help="also run what left-out.txt leaves out")
    options = parser.parse_args()
    options.binary = program(options.binary)
    lock = set_up()

    rules = {} if options.left_out else left_out()
    results, selected = {}, []
    for tests in PROGRAMS:
        package, target, prefix = tests
        listing = [str(WORK / "bin" / f"{package}-{target}"), "--list", "--format", "terse"]
        listing = subprocess.run(listing, check=True, capture_output=True, text=True).stdout
        names = [prefix + line.removesuffix(": test") for line in listing.splitlines() if line.endswith(": test")]
        names = [name for name in names if options.filter in name]
        for name in names:
            if any(name.startswith(start) for start in rules):
                results[name] = ("skipped", "")
        selected.append((tests, [name for name in names if name not in results]))
    if not any(names for _, names in selected) and not results:
        sys.exit(f"no test has {options.filter!r} in its name")

    started = time.monotonic()
    (WORK / "tmp").mkdir(exist_ok=True)
    unsteady = []
    with tempfile.TemporaryDirectory(dir=WORK / "tmp") as folder:
        for tests, names in selected:
            if not names:
                continue
            found = run_program(tests, names, options.binary, options.jobs, folder)
            failed = [name for name in names if found[name][0] == "failed"]
            # What waited too long, or a few failures, can come from a busy machine. Many can't.
            late = [name for name in failed if TOO_LATE.search(found[name][1])]
            suspects = failed if len(failed) <= 20 else late if len(late) <= 40 else []
            if suspects:
                again = run_program(tests, suspects, options.binary, 1, folder)
                unsteady += [name for name in suspects if again[name][0] == "passed"]
                found |= again
            results |= found
    lock.close()
    seconds = time.monotonic() - started

    states = {name: state for name, (state, _) in results.items()}
    logs = {name: output for name, (state, output) in results.items() if state == "failed"}
    failures = [explain(name, output) for name, output in logs.items()]
    notes = ["passed only when run again, alone: " + ", ".join(unsteady)] if unsteady else []
    if failures:
        notes.append("logs/ has all requests of each failed test")
    sys.exit(report("official", options, states, area, failures, seconds, notes, logs))


if __name__ == "__main__":
    main()
