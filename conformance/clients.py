#!/usr/bin/env python3
"""Runs the test suites of Meilisearch's other clients and integrations against a program.

    clients.py PATH_TO_BINARY [CLIENT ...] [--out FOLDER]
    clients.py --table FOLDER

Without a client it runs all of them, one after the other. Each has a server of its own on port 7700,
where some expect it, and runs in a container the way its authors run it, at a fixed commit. This
needs Docker: Docker Desktop, whose containers reach a server that listens on this machine only, or
Linux, where they share the machine's network. Sources
come from GitHub, and what they need from the package servers of each language, into
the folder that js.py uses and Docker volumes named sic-clients-*.

--table prints the table of conformance/README.md from what was written to FOLDER/meilisearch and FOLDER/sic, with
js.py's results in the folder javascript of each. The workflow clients.yml makes it for a nightly.
"""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from engine import Engine
from score import WORK, program, version

PORT, SECOND = 7700, 7701
LINUX = sys.platform == "linux"
NODE = {
    "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0", "COREPACK_HOME": "/cache/corepack", "CI": "1",
    "npm_config_store_dir": "/cache/store", "YARN_CACHE_FOLDER": "/cache/yarn",
}
COMPOSER = {"COMPOSER_CACHE_DIR": "/cache", "COMPOSER_ALLOW_SUPERUSER": "1"}
# Ruby's client waits a second for an answer, which a busy machine misses now and then: the failed
# ones get two more tries. A test that fails for a reason fails in all of them.
RSPEC = """bundle install --quiet && bundle exec rspec --no-color > /tmp/run; cat /tmp/run
for again in 1 2; do
  failed=$(sed -n 's/^rspec \\([^ ]*\\) #.*/\\1/p' /tmp/run | tr -d \"'\")
  [ -z "$failed" ] || { bundle exec rspec --no-color $failed > /tmp/run; echo AGAIN; cat /tmp/run; }
done"""
NGINX = "events {} http { server { listen 80; location /api/ { proxy_pass http://127.0.0.1:7701/; } client_max_body_size 100M; } }"

# Of each: where it is, at which commit, the image (none for the Dockerfile it brings), the command,
# its settings, and an image it needs beside it.
CLIENTS = {
    "python": (
        "meilisearch/meilisearch-python", "549a2569749fd2651d5129b11f3eaa5d18ddc854",
        "ghcr.io/astral-sh/uv:python3.10-trixie-slim", "uv run pytest tests -q -p no:cacheprovider --no-cov -rfE",
        {"UV_PROJECT_ENVIRONMENT": "/cache/venv", "UV_CACHE_DIR": "/cache/uv"}, None,
    ),
    "php": (
        "meilisearch/meilisearch-php", "ecb4fbc1336a630ba982afc2fc1fccb4ea981bd3", None,
        "composer install -q --no-interaction && vendor/bin/phpunit --colors=never", COMPOSER, None,
    ),
    "ruby": (
        "meilisearch/meilisearch-ruby", "92ac80e9b12dc419e7bff0438a00dda3a1edaced", "ruby:3.3",
        RSPEC, {"BUNDLE_PATH": "/cache"}, None,
    ),
    "go": (
        "meilisearch/meilisearch-go", "d9e809c1ab5de92f787f12ee4afb8d5eb8cd6bfa", "golang:1.27",
        "go test -v -gcflags=-l ./...", {"GOMODCACHE": "/cache/mod", "GOCACHE": "/cache/build"}, None,
    ),
    "java": (
        "meilisearch/meilisearch-java", "b4038d60e2527f922c2effb579df653b81379b42", "azul/zulu-openjdk-alpine:17",
        "apk add -q bash findutils git && ./gradlew --no-daemon --continue --rerun-tasks test integrationTest",
        {"GRADLE_USER_HOME": "/cache"}, None,
    ),
    "dotnet": (
        "meilisearch/meilisearch-dotnet", "54949fdc4ca6e27a8563c3864276124993b06b47",
        "mcr.microsoft.com/dotnet/sdk:8.0", "dotnet test --logger 'console;verbosity=normal'",
        {
            "NUGET_PACKAGES": "/cache", "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
            "MEILISEARCH_URL": "http://meilisearch:7700", "PROXIED_MEILISEARCH": "http://nginx/api/",
        },
        "nginx:1-alpine",
    ),
    "dart": (
        "meilisearch/meilisearch-dart", "1e78858df42d1b906198bce4eff36c814f5096aa", "dart:3.14",
        "dart pub get && dart pub get -C tool && dart run test --concurrency=2 --reporter expanded",
        {"PUB_CACHE": "/cache", "MEILISEARCH_URL": "http://meilisearch:7700"}, None,
    ),
    "rust": (
        "meilisearch/meilisearch-rust", "ef36c3399213fd928714b6fdc1b79b4c7d6dee7f", "rust:1",
        "cargo test -j 3 --no-fail-fast", {"CARGO_HOME": "/cache/cargo", "CARGO_TARGET_DIR": "/cache/target"}, None,
    ),
    "swift": (
        "meilisearch/meilisearch-swift", "ea5e50bc3f54815000b84f9ad1766d80daaf92f6", "swift:6.4",
        "swift test --scratch-path /cache", {"MEILISEARCH_URL": "http://meilisearch:7700"}, None,
    ),
    "cli": (
        "meilisearch/cli", "a63926dc0429ba7fcd4b873e5e03cd8216c5801a", "node:24",
        "corepack enable && pnpm install --frozen-lockfile && pnpm test:integration",
        {**NODE, "DO_NOT_TRACK": "1"}, None,
    ),
    "instantsearch": (
        "meilisearch/meilisearch-js-plugins", "6194179416b6e5bb6780c45995794249eea3e160", "node:22",
        "corepack enable && pnpm install --frozen-lockfile && pnpm build && pnpm test",
        {**NODE, "TURBO_TELEMETRY_DISABLED": "1"}, None,
    ),
    "rails": (
        "meilisearch/meilisearch-rails", "56d8b2620a3ec3aad095a1f0773ecd66e73e9b6c", None, RSPEC,
        {
            "BUNDLE_PATH": "/cache", "MEILISEARCH_HOST": "http://meilisearch:7700",
            "MONGODB_HOST": "127.0.0.1:27017", "DISABLE_COVERAGE": "1",
        },
        "mongo:7",
    ),
    "symfony": (
        "meilisearch/meilisearch-symfony", "d141411131e4f07c358db171a183661e4d7a7e5f", None,
        "composer install -q --no-interaction && vendor/bin/phpunit --use-baseline phpunit.baseline.xml --colors=never",
        COMPOSER, None,
    ),
    "laravel": (
        "laravel/scout", "5f169c5608433d96db5a41790cac1beb946d37a2", "sic-clients-php",
        "composer update -q --no-interaction --prefer-dist && vendor/bin/phpunit --no-configuration --no-coverage"
        " --colors=never --bootstrap vendor/autoload.php --group meilisearch tests/Integration",
        {
            **COMPOSER, "MEILISEARCH_HOST": "http://localhost:7700", "MEILISEARCH_KEY": "masterKey",
            "DB_CONNECTION": "testing",
        },
        None,
    ),
}


# In the order and with the names of conformance/README.md.
TITLES = {
    "javascript": "JavaScript", "python": "Python", "php": "PHP", "ruby": "Ruby", "go": "Go", "java": "Java", "dotnet": ".NET",
    "rust": "Rust", "swift": "Swift", "dart": "Dart", "cli": "command line", "instantsearch": "InstantSearch, autocomplete",
    "rails": "Rails", "laravel": "Laravel Scout", "symfony": "Symfony",
}


def count(text):
    """How many tests passed, failed and were skipped, from what the suite printed."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)

    def total(pattern, last=False):
        found = [int(number) for number in re.findall(pattern, text, re.M)]
        return sum(found[-1:] if last else found)

    if ran := re.search(r"^OK \((\d+) tests?,", text, re.M):  # PHPUnit
        return int(ran[1]), 0, 0
    if ran := total(r"^Tests: (\d+), Assertions"):
        failed, skipped = total(r"^Tests: .* Errors: (\d+)") + total(r"^Tests: .* Failures: (\d+)"), total(r"^Tests: .* Skipped: (\d+)")
        return ran - failed - skipped, failed, skipped
    if ran := re.search(r"^(\d+) examples?, \d+ failures?(?:, (\d+) pending)?", text, re.M):  # RSpec
        failed, skipped = total(r"^\d+ examples?, (\d+) failures?", last=True), int(ran[2] or 0)
        return int(ran[1]) - failed - skipped, failed, skipped
    if "--- PASS" in text:  # Go
        return total_of(text, "--- PASS"), total_of(text, "--- FAIL"), total_of(text, "--- SKIP")
    if "Total tests: " in text:  # .NET
        return total(r"^ +Passed: (\d+)"), total(r"^ +Failed: (\d+)"), total(r"^ +Skipped: (\d+)")
    if "test result: " in text:  # Rust
        return tuple(total(rf"^test result: .* (\d+) {state}") for state in ("passed", "failed", "ignored"))
    if ran := re.findall(r"^\d+:\d+ \+(\d+)(?: ~(\d+))?(?: -(\d+))?: ", text, re.M):  # Dart
        passed, skipped, failed = (int(number or 0) for number in ran[-1])
        return passed, failed, skipped
    if "Test Case '" in text:  # Swift
        return total_of(text, "' passed ("), total_of(text, "' failed ("), total_of(text, "' skipped (")
    if "> Task :test" in text:  # Gradle, which also says so of its own tasks and of the whole
        return tuple(len(re.findall(rf"^[^>\n]+ > .* {state}$", text, re.M)) for state in ("PASSED", "FAILED", "SKIPPED"))
    states = ("passed", "failed", "skipped")  # Vitest, then pytest
    lines = r"^(?:.*[: ])? +Tests  .*?" if re.search(r" Tests  ", text) else r"^(?:.*, )?"
    return tuple(total(rf"{lines}\b(\d+) {state}") for state in states)


def total_of(text, mark):
    return sum(1 for line in text.splitlines() if mark in line)


def docker(*arguments, **options):
    return subprocess.run(["docker", *arguments], check=True, **options)


def fetch(repository, commit):
    checkout = WORK / f"{repository.split('/')[1]}-{commit[:7]}"
    if not checkout.exists():
        new = checkout.with_suffix(".new")
        subprocess.run(["rm", "-rf", str(new)], check=True)
        subprocess.run(["git", "init", "-q", str(new)], check=True)
        source = f"https://github.com/{repository}"
        subprocess.run(["git", "-C", str(new), "fetch", "-q", "--depth", "1", source, commit], check=True)
        subprocess.run(["git", "-C", str(new), "checkout", "-q", commit], check=True)
        new.rename(checkout)
    return checkout


def run(binary, client, folder):
    """Runs one suite and returns what it printed."""
    repository, commit, image, command, settings, beside = CLIENTS[client]
    checkout = fetch(repository, commit)
    if image is None:
        image = f"sic-clients-{client}"
        docker("build", "-q", "-t", image, str(checkout), stdout=subprocess.DEVNULL)
    elif image == "sic-clients-php":
        docker("build", "-q", "-t", image, str(fetch(*CLIENTS["php"][:2])), stdout=subprocess.DEVNULL)
    name = f"sic-clients-{os.getpid()}"
    options = ["--master-key", "masterKey", "--experimental-allowed-ip-networks", "any"]
    engines = [Engine(binary, f"{folder}/server", *options, port=PORT)]
    ways = [(PORT, PORT)]
    try:
        if client == "dotnet":  # its second server, which nginx stands before
            engines.append(Engine(binary, f"{folder}/second", *options, port=SECOND if LINUX else None))
            ways.append((SECOND, engines[1].port))
        ways = [f"socat tcp-listen:{here},fork,reuseaddr tcp:host.docker.internal:{there}" for here, there in ways]
        hosts = ["--add-host", "meilisearch:127.0.0.1", "--add-host", "nginx:127.0.0.1"]
        network = ["--network", "host", *hosts] if LINUX else ["--network", f"container:{name}"]
        quiet = {"stdout": subprocess.DEVNULL}
        if not LINUX:
            docker("run", "-d", "--rm", "--name", name, *hosts, "--entrypoint", "sh", "alpine/socat", "-c", " & ".join([*ways, "wait"]), **quiet)
        if beside:
            (folder / "nginx.conf").write_text(NGINX)
            mount = ["-v", f"{folder}/nginx.conf:/etc/nginx/nginx.conf:ro"] if client == "dotnet" else []
            docker("run", "-d", "--rm", "--name", f"{name}-beside", *network, *mount, beside, **quiet)
        given = [part for key, value in settings.items() for part in ("-e", f"{key}={value}")]
        mounts = ["-v", f"{checkout}:/client", "-v", f"sic-clients-{client}:/cache", "-w", "/client"]
        whole = ["docker", "run", "--rm", "--name", f"{name}-run", *network, *mounts, *given, image, "sh", "-c", command]
        return subprocess.run(whole, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace").stdout
    finally:
        subprocess.run(["docker", "rm", "-f", f"{name}-run", f"{name}-beside", name], capture_output=True)
        for engine in engines:
            engine.stop()


def table(folder):
    """The table of conformance/README.md. Fails if a client wasn't tested with both servers, or with several versions of one."""
    found, versions, missing = {}, {"meilisearch": set(), "sic": set()}, []
    for client in TITLES:
        for server, said in versions.items():
            of = folder / server / ("javascript/results.json" if client == "javascript" else f"{client}.json")
            result = json.loads(of.read_text()) if of.exists() else {"passed": 0}
            if states := [*result.get("tests", {}).values()]:
                result |= {state: states.count(state) for state in ("passed", "failed", "skipped")}
            if not result["passed"]:
                missing.append(f"{TITLES[client]} with {server}")
                continue
            said.add(result["version"])
            found[client, server] = result
    print("| Client | tests | pass with Meilisearch | pass with sic |\n|---|---:|---:|---:|")
    for client, title in TITLES.items():
        theirs, ours = found.get((client, "meilisearch")), found.get((client, "sic"))
        tests = max((r["passed"] + r["failed"] for r in (theirs, ours) if r), default=0)
        mark = "**" if theirs and ours and ours["passed"] >= theirs["passed"] else ""
        print(f"| {title} | {tests:,} | {theirs['passed'] if theirs else 0:,} | {mark}{ours['passed'] if ours else 0:,}{mark} |")
    print("\nWith " + " and ".join(", ".join(sorted(said)) or f"no {server}" for server, said in versions.items()) + f", {time.strftime('%Y-%m-%d')}.")
    if missing:
        print("\nNo result: " + ", ".join(missing))
    sys.exit(bool(missing) or any(len(said) > 1 for said in versions.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("clients", nargs="*", metavar="CLIENT", help=", ".join(CLIENTS))
    parser.add_argument("--out", type=Path, help="where to write what the suites print")
    parser.add_argument("--table", type=Path, metavar="FOLDER", help="print the table of conformance/README.md instead")
    options = parser.parse_args()
    if options.table:
        table(options.table)
    if not options.binary:
        parser.error("which program?")
    if unknown := set(options.clients) - set(CLIENTS):
        parser.error(f"there's no {', '.join(sorted(unknown))}, only {', '.join(CLIENTS)}")
    binary = program(options.binary)
    with socket.socket() as other:
        if other.connect_ex(("127.0.0.1", PORT)) == 0:
            sys.exit(f"something else listens on port {PORT}, which these tests need")
    out = options.out or WORK / "runs" / f"{time.strftime('%m%d-%H%M%S')}-clients-{os.getpid()}"
    out.mkdir(parents=True, exist_ok=True)
    (WORK / "tmp").mkdir(parents=True, exist_ok=True)
    said = version(binary)
    print(said)
    print(f"{'':16}{'passed':>8}{'failed':>8}{'skipped':>8}{'seconds':>9}")
    broken = False
    for client in options.clients or CLIENTS:
        started = time.monotonic()
        with tempfile.TemporaryDirectory(dir=WORK / "tmp") as folder:
            printed = run(binary, client, Path(folder))
        (out / f"{client}.txt").write_text(printed)
        passed, failed, skipped = count(printed)
        broken |= failed > 0 or not passed
        result = {"version": said, "passed": passed, "failed": failed, "skipped": skipped}
        (out / f"{client}.json").write_text(json.dumps(result))
        print(f"{client:16}{passed:8}{failed:8}{skipped:8}{time.monotonic() - started:9.0f}", flush=True)
    print(f"\n{out} has what each of them printed.")
    sys.exit(broken)


if __name__ == "__main__":
    main()
