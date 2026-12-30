#!/usr/bin/env python3
"""Starts Meilisearch and our server in every way the command line, the environment and the configuration file allow,
and compares what comes of it: whether it runs, what it ends with, what it answers and which files it leaves.

    start.py MEILISEARCH SIC [--only TEXT] [--show]

Each start has a folder of its own, which is also its working directory and its home. What isn't the
same is printed, Meilisearch's first, with what a program said that didn't start; with `--show` everything is.
`not-tested.md` says which differences there are to be.
"""

import argparse
import http.client
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import free_port  # noqa: E402

KEY = "a master key of some length"

TAKEN = socket.create_server(("127.0.0.1", 0))


@dataclass
class Start:
    name: str
    args: list = field(default_factory=list)
    env: dict = field(default_factory=dict)
    # What `config.toml` says, if there is one.
    file: str = None
    # Makes the folder ready, given the program and the folder.
    before: object = None
    ask: list = field(default_factory=list)
    end: int = signal.SIGTERM
    address: bool = True


def ask(port, method, path, body=None, key=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    try:
        connection.request(method, path, None if body is None else body if isinstance(body, str) else json.dumps(body), headers)
        answer = connection.getresponse()
        body = answer.read().decode(errors="replace")
        # Each has its own page to try searches in.
        return answer.status, "a page" if body.startswith("<!doctype html>") else body
    except (OSError, http.client.HTTPException) as e:
        return type(e).__name__, ""
    finally:
        connection.close()


def idle(port, key=None):
    """Waits for all tasks."""
    for _ in range(600):
        status, body = ask(port, "GET", "/tasks?statuses=enqueued,processing&limit=1", key=key)
        if status != 200 or json.loads(body)["total"] == 0:
            return
        time.sleep(0.02)


class Run:
    """A program that was started, and what's seen of it."""

    def __init__(self, program, folder, start, port=None):
        self.folder, self.port = Path(folder), port or free_port()
        env = {"PATH": os.environ["PATH"], "HOME": str(folder), "MEILI_NO_ANALYTICS": "true"}
        if start.address:
            env["MEILI_HTTP_ADDR"] = f"127.0.0.1:{self.port}"
        env |= {k: v.replace("PORT", str(self.port)) for k, v in start.env.items()}
        env = {k: v for k, v in env.items() if v != "UNSET"}
        args = [a.replace("PORT", str(self.port)) for a in start.args]
        self.out, self.err = tempfile.TemporaryFile(), tempfile.TemporaryFile()
        self.process = subprocess.Popen([program, *args], cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=self.out, stderr=self.err, start_new_session=True)

    def ready(self, seconds=20):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if self.process.poll() is not None:
                return False
            if ask(self.port, "GET", "/health")[0] == 200:
                return True
            time.sleep(0.02)
        return None

    def stop(self, how=signal.SIGTERM):
        if self.process.poll() is None:
            self.process.send_signal(how)
        try:
            return self.process.wait(10)
        except subprocess.TimeoutExpired:
            return f"goes on after {signal.Signals(how).name}"
        finally:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            self.process.wait()

    def said(self, file):
        file.flush()
        file.seek(0)
        text = file.read().decode(errors="replace").replace(str(self.folder), "DIR").replace(str(self.port), "PORT")
        text = re.sub(r"\x1b\[[0-9;]*m", "", text)
        text = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z", "TIME", text)
        return re.sub(r"(?<=master-key )[\w-]{43}(?= <<)", "KEY", text).replace("meilisearch", "PROGRAM").strip()


def first(program, folder, *requests, args=(), key=None):
    """Runs a server in the folder once, until these requests are done."""
    run = Run(program, folder, Start("", list(args)))
    assert run.ready(), run.said(run.err)
    for r in requests:
        ask(run.port, *r, key=key)
        idle(run.port, key)
    run.stop()


DOCUMENTS = ("POST", "/indexes/films/documents", [{"id": 1, "title": "Alien"}, {"id": 2, "title": "Brazil"}])


def data(*more, args=()):
    return lambda program, folder: first(program, folder, DOCUMENTS, *more, args=args)


def kept(kind):
    """A dump or a snapshot of some documents, named `kept`, and no data."""
    def make(program, folder):
        data(("POST", f"/{kind}s", None))(program, folder)
        made = next((folder / f"{kind}s").iterdir())
        made.rename(folder / "kept")
        for x in ("data.ms", f"{kind}s"):
            shutil.rmtree(folder / x)
    return make


def written(name, text):
    def make(_, folder):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return make


def both(*steps):
    def make(program, folder):
        for s in steps:
            left = s(program, folder)
        return left
    return make


def version(text):
    def make(program, folder):
        data()(program, folder)
        if text is None:
            (folder / "data.ms/VERSION").unlink(missing_ok=True)
        else:
            (folder / "data.ms/VERSION").write_text(text)
    return make


def folder(name, mode=0o755):
    def make(_, at):
        (at / name).mkdir(parents=True, exist_ok=True)
        (at / name).chmod(mode)
    return make


def locked(name="."):
    """Takes away the right to write in a folder. (It means nothing to root.)"""
    return folder(name, 0o555)


def running(program, folder):
    """Another server with the same data."""
    run = Run(program, folder, Start(""))
    assert run.ready(), run.said(run.err)
    return run


def of(program):
    """Data of this program, whichever is started."""
    return lambda _, folder: data()(program, folder)


FOUND = ("GET", "/indexes/films/documents")
FEATURES = ("GET", "/experimental-features")
SIZES = ["--http-payload-size-limit", "--max-indexing-memory", "--experimental-limit-batched-tasks-total-size"]
COUNTS = ["--max-indexing-threads", "--experimental-search-queue-size", "--experimental-drop-search-after", "--experimental-nb-searches-per-core", "--experimental-max-number-of-batched-tasks",
          "--experimental-embedding-cache-entries", "--schedule-snapshot"]
SWITCHES = ["--no-analytics", "--ssl-require-auth", "--ssl-resumption", "--ssl-tickets", "--experimental-contains-filter", "--experimental-enable-metrics", "--experimental-legacy-search-default",
            "--upgrade-db", "--experimental-enable-logs-route", "--experimental-enable-tasks-streaming-route", "--experimental-reduce-indexing-memory-usage"]
S3 = {"MEILI_S3_BUCKET_URL": "http://127.0.0.1:1", "MEILI_S3_BUCKET_REGION": "x", "MEILI_S3_BUCKET_NAME": "b", "MEILI_S3_SNAPSHOT_PREFIX": "p", "MEILI_S3_ACCESS_KEY": "k", "MEILI_S3_SECRET_KEY": "s"}


def starts(meilisearch):
    yield Start("nothing", ask=[("GET", "/version"), FEATURES, ("GET", "/keys")])
    for a in ["--help", "-h", "--version", "-V", "--foo", "--db-paht=x", "-x", "word", "--", "--db-path", "--master-key=", "--no-analytics=true", "--no-analytics=", "--env=test", "--env=Production"]:
        yield Start(a, [a])
    for many in [["--help", "--foo"], ["--foo", "--version"], ["--db-path", "a", "--db-path", "b"], ["--no-analytics", "--no-analytics"], ["--no-analytics", "true"], ["--master-key", "-abc"], ["--master-key", "--no-analytics"],
                 ["--db-path", "-"], ["--log-level", "warn", "--log-level", "info"], ["--schedule-snapshot", "3", "4"], ["--", "--help"]]:
        yield Start(" ".join(many), many)
    for flag in SIZES:
        for v in ["", "0", "1", "100", "10MB", "10 MB", "10 mib", "1.5GiB", "1e3", "-1", "+5", "much", "10 parsecs", "1 000", "0.5", "99999999999999999999999999", "10m", "10kb", "10 Kb"]:
            yield Start(f"{flag}={v}", [f"{flag}={v}"])
    for flag in COUNTS:
        for v in ["", "0", "1", "-1", "+5", "1.5", "two", "unlimited", "18446744073709551616", " 7"]:
            yield Start(f"{flag}={v}", [f"{flag}={v}"])
    for flag in SWITCHES:
        name = "MEILI_" + flag[2:].upper().replace("-", "_").replace("SEARCH_DEFAULT", "SEARCH")
        yield Start(flag, [flag], ask=[FEATURES])
        for v in ["true", "false", "1", "0", "yes", "TRUE", ""]:
            yield Start(f"{name}={v}", env={name: v}, ask=[FEATURES])
    for v in ["", "OFF", "error", "Warn", "INFO", "debug", "TRACE", " info ", "loud", "3", "info,milli=trace"]:
        yield Start(f"--log-level={v}", [f"--log-level={v}"], ask=[DOCUMENTS, ("GET", "/none"), ("POST", "/indexes/films/search", "{bad")])
    for v in ["", "human", "JSON", " json", "text"]:
        yield Start(f"--experimental-logs-mode={v}", [f"--experimental-logs-mode={v}"], ask=[("GET", "/none")])
    for v in ["", "any", "10.0.0.0/8", "10.0.0.0/8,any", "10.0.0.1/8", "10.0.0.0/33", "x", "10.0.0.0/8,", "::1", "10.0.0.0/8, 127.0.0.1"]:
        yield Start(f"--experimental-allowed-ip-networks={v}", [f"--experimental-allowed-ip-networks={v}"])
    for v in ["", "ignore_embedder_failures", "ignore_document_template_failures, ignore_embedder_failures", "all"]:
        yield Start(f"--experimental-config-embedder-failure-modes={v}", [f"--experimental-config-embedder-failure-modes={v}"])
    for v in ["", "http://127.0.0.1:1/x", "127.0.0.1", "file:///x", "ftp://a", "http://", "/x"]:
        yield Start(f"--task-webhook-url={v}", [f"--task-webhook-url={v}"], ask=[("GET", "/webhooks")])
    yield Start("webhook with authorization", ["--task-webhook-url=http://127.0.0.1:1/", "--task-webhook-authorization-header", "Bearer x"], ask=[("GET", "/webhooks")])
    yield Start("authorization without webhook", ["--task-webhook-authorization-header", "Bearer x"], ask=[("GET", "/webhooks")])
    for name in ["MEILI_ENV", "MEILI_MASTER_KEY", "MEILI_DB_PATH", "MEILI_HTTP_ADDR", "MEILI_DUMP_DIR", "MEILI_SNAPSHOT_DIR", "MEILI_IMPORT_DUMP", "MEILI_IMPORT_SNAPSHOT", "MEILI_CONFIG_FILE_PATH", "MEILI_SCHEDULE_SNAPSHOT",
                 "MEILI_MAX_INDEXING_MEMORY", "MEILI_MAX_INDEXING_THREADS", "MEILI_LOG_LEVEL", "MEILI_TASK_WEBHOOK_URL", "MEILI_SSL_CERT_PATH", "MEILI_EXPERIMENTAL_PERSONALIZATION_API_KEY", "MEILI_S3_BUCKET_URL"]:
        yield Start(f"{name} empty", env={name: ""}, ask=[("GET", "/keys")])
    yield Start("a variable nobody knows", env={"MEILI_NO_SUCH_THING": "1"})
    yield Start("a bad variable", env={"MEILI_LOG_LEVEL": "loud"})
    yield Start("a bad variable and a good flag", ["--log-level=warn"], env={"MEILI_LOG_LEVEL": "loud"})
    for name, most in [("MAX_COUNTED_WORDS", 255), ("WORD_FUEL", 2**32 - 1), ("MAX_ACTIVE_RULES", 2**32 - 1), ("MAX_PIN_ACTIONS", 2**32 - 1), ("MAX_SCALE_ACTIONS", 255), ("SCALE_FUEL", 255), ("FILTER_FUEL", 2**32 - 1),
                       ("FILTER_OR_FUEL", 65535), ("FILTER_AND_FUEL", 65535), ("FILTER_DEPTH_FUEL", 255)]:
        for v in ["0", str(most), str(most + 1)]:
            yield Start(f"rules' {name} {v}", env={f"MEILI_EXPERIMENTAL_DSR_FUEL_{name}": v})
    for v in ["", "+5", "-1", "ten", " 7"]:
        yield Start(f"rules' fuel {v!r}", env={"MEILI_EXPERIMENTAL_DSR_FUEL_WORD_FUEL": v})

    # Keys.
    for name, args in [("development without a key", []), ("development with a short key", ["--master-key=short"]), ("development with a long key", [f"--master-key={KEY}"]), ("production without a key", ["--env=production"]),
                       ("production with an empty key", ["--env=production", "--master-key="]), ("production with 15 bytes", ["--env=production", "--master-key=123456789012345"]), ("production with 16 bytes", ["--env=production", "--master-key=1234567890123456"]),
                       ("production with 8 letters of 2 bytes", ["--env=production", "--master-key=éééééééé"])]:
        yield Start(name, args, ask=[("GET", "/"), ("GET", "/keys"), ("GET", "/stats")])

    # Addresses.
    for v in ["127.0.0.1:PORT", "0.0.0.0:PORT", "localhost:PORT", "[::]:PORT", "[::1]:PORT", "127.0.0.1", "localhost", ":PORT", "127.0.0.1:99999", "127.0.0.1:x", "nowhere.invalid:PORT", "http://127.0.0.1:PORT", "8.8.8.8:PORT", "127.0.0.1:0"]:
        yield Start(f"--http-addr={v}", [f"--http-addr={v}"], address=False)

    yield Start("a port that's taken", [f"--http-addr=127.0.0.1:{TAKEN.getsockname()[1]}"], address=False)

    # The configuration file.
    for text in ["", "db_path = 'elsewhere'", "db-path = 'a'", "colour = 1", "db_path = 1", "db_path", "no_analytics = 'true'", "http_payload_size_limit = 100", "http_payload_size_limit = 'much'", "config_file_path = 'b'", "[s3]\nurl = 'a'",
                 "task_webhook_url = 'nowhere'", "experimental_allowed_ip_networks = 'any'", "experimental_allowed_ip_networks = ['any']", "experimental_max_number_of_batched_tasks = -1", "log_level = 'warn'", "log_level = 'LOUD'", "log_level = 'WARN'",
                 "experimental_logs_mode = 'json'", "experimental_logs_mode = 'JSON'", "max_indexing_memory = ''", "max_indexing_memory = '1 GiB'", "max_indexing_threads = '2'", "max_indexing_threads = 2", "experimental_drop_search_after = 0",
                 "env = 'test'", "env = 'production'", "schedule_snapshot = true", "schedule_snapshot = false", "schedule_snapshot = 5", "schedule_snapshot = '5'", "schedule_snapshot = -5", "import_dump = 'gone'", "import_snapshot = 'gone'", "ignore_missing_dump = true",
                 "ssl_require_auth = true", "ssl_cert_path = 'gone'", "ssl_cert_path = 'gone'\nssl_key_path = 'gone'", "s3_bucket_url = 'http://127.0.0.1:1'", "experimental_search_queue_size = 10", "http_addr = '127.0.0.1:1'", "master_key = 'x'\nmaster_key = 'y'", "experimental_contains_filter = true",
                 "experimental_legacy_search_default = true", "max_index_size = '1GB'", "http_payload_size_limit = '100 MB'\nlog_level = \"INFO\"\nignore_missing_dump = false\nignore_dump_if_db_exists = false\nssl_require_auth = false\nssl_resumption = false\nssl_tickets = false"]:
        yield Start(f"file: {text!r}", file=text, ask=[FEATURES])
    yield Start("a file that's named", ["--config-file-path=other.toml"], before=written("other.toml", "db_path = 'elsewhere'"))
    yield Start("a named file that's missing", ["--config-file-path=gone.toml"])
    yield Start("a named file that's a folder", ["--config-file-path=f"], before=folder("f"))
    yield Start("a file named in the environment", env={"MEILI_CONFIG_FILE_PATH": "other.toml"}, before=written("other.toml", "db_path = 'elsewhere'"))
    yield Start("a file that isn't text", before=lambda _, f: (f / "config.toml").write_bytes(b"db_path = '\xff'"))
    yield Start("flag before variable before file", ["--db-path=flag"], {"MEILI_DB_PATH": "variable", "MEILI_DUMP_DIR": "variable-dumps"}, "db_path = 'file'\ndump_dir = 'file-dumps'\nsnapshot_dir = 'file-snapshots'", ask=[("POST", "/dumps"), ("POST", "/snapshots")])
    yield Start("a file and a bad flag", ["--foo"], file="colour = 1")

    # TLS and S3.
    yield Start("a certificate without a key", ["--ssl-cert-path=gone"])
    yield Start("a key without a certificate", ["--ssl-key-path=gone"])
    yield Start("a certificate and a key that are missing", ["--ssl-cert-path=gone", "--ssl-key-path=gone"])
    yield Start("roots without a certificate", ["--ssl-auth-path=gone", "--ssl-require-auth", "--ssl-ocsp-path=gone"])
    yield Start("all of S3", env=S3)
    for left in S3:
        yield Start(f"S3 without {left}", env={k: v for k, v in S3.items() if k != left})
    yield Start("S3 with a key and a role", ["--experimental-s3-role-arn=x"], S3)
    yield Start("a role for S3 without its file", ["--experimental-s3-role-arn=x"])
    for flag, v in [("max-in-flight-parts", "3"), ("max-in-flight-parts", "0"), ("compression-level", "3"), ("signature-duration-seconds", "3"), ("multipart-part-size", "20MB")]:
        yield Start(f"--experimental-s3-{flag}={v}", [f"--experimental-s3-{flag}={v}"])

    # Data that's there already.
    yield Start("data", before=data(), ask=[FOUND, ("GET", "/tasks")])
    for v in [None, "1.59.3", "2.0.0", "1.60.2\n"]:
        for more in [[], ["--upgrade-db"]]:
            yield Start(f"data of version {v!r} {' '.join(more)}", more, before=version(v), ask=[FOUND])
    yield Start("--upgrade-db with data of now", ["--upgrade-db"], before=data(), ask=[FOUND])
    yield Start("a folder with something else in it", before=written("data.ms/letter.txt", "hello"))
    yield Start("a file in place of the data", before=written("data.ms", "hello"))
    yield Start("data in a folder within folders", ["--db-path=a/b/c"])
    yield Start("a file in place of the dumps", ["--dump-dir=x"], before=written("x", "hello"), ask=[("POST", "/dumps")])

    yield Start("data of Meilisearch", before=of(meilisearch), ask=[FOUND])
    yield Start("data of a server that's running", before=running)
    yield Start("a folder nobody may write in", before=locked())
    yield Start("data nobody may write", before=both(data(), locked("data.ms")), ask=[FOUND, DOCUMENTS])
    yield Start("dumps nobody may write", before=locked("dumps"), ask=[DOCUMENTS, ("POST", "/dumps"), ("GET", "/tasks?limit=1")])
    yield Start("snapshots nobody may write", before=locked("snapshots"), ask=[DOCUMENTS, ("POST", "/snapshots"), ("GET", "/tasks?limit=1")])

    # Dumps and snapshots.
    for kind in ["dump", "snapshot"]:
        there, gone = [f"--import-{kind}=kept"], [f"--import-{kind}=gone"]
        yield Start(f"from a {kind}", there, before=kept(kind), ask=[FOUND, ("GET", "/tasks"), ("GET", "/keys")])
        yield Start(f"from a {kind} with a key", [*there, f"--master-key={KEY}"], before=kept(kind), ask=[FOUND, ("GET", "/keys")])
        yield Start(f"from a {kind} that's gone", gone)
        yield Start(f"from a {kind} that's gone, which is fine", [*gone, f"--ignore-missing-{kind}"])
        yield Start(f"from a {kind} with data", there, before=both(kept(kind), data()))
        yield Start(f"from a {kind} with data, which is fine", [*there, f"--ignore-{kind}-if-db-exists"], before=both(kept(kind), data()), ask=[FOUND])
        yield Start(f"from a {kind} that's gone with data", gone, before=data())
        yield Start(f"from a {kind} that's gone with data, only the first fine", [*gone, f"--ignore-missing-{kind}"], before=data())
        yield Start(f"from a {kind} that's gone with data, only the second fine", [*gone, f"--ignore-{kind}-if-db-exists"], before=data())
        yield Start(f"from a {kind} into an empty folder", there, before=both(kept(kind), folder("data.ms")), ask=[FOUND])
        yield Start(f"from a {kind} that's broken", [f"--import-{kind}=bad"], before=written("bad", "hello"))
        yield Start(f"from a {kind} that's empty", [f"--import-{kind}=bad"], before=written("bad", ""))
        yield Start(f"from a {kind} that's a folder", [f"--import-{kind}=bad"], before=folder("bad"))
        yield Start(f"--ignore-missing-{kind} alone", [f"--ignore-missing-{kind}"])
        yield Start(f"--ignore-{kind}-if-db-exists alone", [f"--ignore-{kind}-if-db-exists"])
        yield Start(f"--ignore-missing-{kind} in the environment alone", env={f"MEILI_IGNORE_MISSING_{kind.upper()}": "true"})
        yield Start(f"--ignore-missing-{kind} false in the environment alone", env={f"MEILI_IGNORE_MISSING_{kind.upper()}": "false"})
        yield Start(f"{kind} into a folder", [f"--{kind}-dir=a/b"], ask=[DOCUMENTS, ("POST", f"/{kind}s")])
    yield Start("from a dump and a snapshot", ["--import-dump=a", "--import-snapshot=b"])
    yield Start("a snapshot every second", ["--schedule-snapshot=1"], ask=[DOCUMENTS, None, ("GET", "/tasks?types=snapshotCreation&limit=1")])
    yield Start("a snapshot now and then", ["--schedule-snapshot", "--no-analytics"])

    for s in [signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGUSR1, signal.SIGPIPE]:
        yield Start(f"ended by {s.name}", end=s, ask=[DOCUMENTS])


def files(folder):
    """The names of what's there, with those of dumps, indexes and the like made the same."""
    out = set()
    for p in sorted(folder.rglob("*")):
        name = re.sub(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", "UUID", str(p.relative_to(folder)))
        out.add(re.sub(r"\d{8}-\d{9}", "MOMENT", name) + ("/" if p.is_dir() else ""))
    return sorted(out)


CHANGING = re.compile(r'("(?:startedAt|enqueuedAt|finishedAt|createdAt|updatedAt|duration|commitSha|commitDate|key|uid|dumpUid)": ?)("[^"]*"|null)')


def outcome(program, start):
    with tempfile.TemporaryDirectory(prefix="start-") as at:
        at, beside = Path(at), None
        if start.before:
            beside = start.before(program, at)
        if start.file is not None:
            (at / "config.toml").write_text(start.file)
        run = Run(program, at, start)
        ready = run.ready(10)
        answers = []
        if ready:
            for r in start.ask:
                if r is None:
                    time.sleep(1.5)
                    continue
                key = next((a.split("=", 1)[1] for a in start.args if a.startswith("--master-key=")), None)
                status, body = ask(run.port, *r, key=key)
                idle(run.port, key)
                answers.append([" ".join(r[:2]), status, re.sub(r',"sicVersion":"[^"]*"', "", CHANGING.sub(r"\1…", body))[:1500]])
        ended = run.stop(start.end)
        if isinstance(beside, Run):
            beside.stop()
        for p in [at, *at.rglob("*")]:
            if p.is_dir():
                p.chmod(0o755)
        return {"runs": ready, "ends with": ended, "says": run.said(run.err), "prints": run.said(run.out), "answers": answers, "leaves": files(at)}


def told(run):
    """What has to be the same: whether it runs, how it ends, what it answers, and the files it leaves beside its data."""
    ended = run["ends with"]
    stores = [f[: -len("VERSION")] for f in run["leaves"] if f.endswith("/VERSION")]
    return {
        "runs": run["runs"],
        # We end a SIGTERM in good order, and tell other signals as a shell does.
        "ends with": ended if not isinstance(ended, int) or ended >= 0 else 0 if ended == -signal.SIGTERM else 128 - ended,
        "answers": [[r, status, re.sub(r'("\w*[dD]atabaseSize"):\d+', r"\1:…", body)] for r, status, body in run["answers"]],
        "leaves": [f for f in run["leaves"] if not any(f.startswith(d) and f != d for d in stores)],
    }


def main():
    o = argparse.ArgumentParser()
    o.add_argument("programs", nargs=2, metavar="PROGRAM")
    o.add_argument("--only", default="", help="starts with this in their name")
    o.add_argument("--show", action="store_true", help="print all that was seen")
    o = o.parse_args()
    programs = [str(Path(p).resolve()) for p in o.programs]
    chosen = [s for s in starts(programs[0]) if o.only in s.name]
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda s: [outcome(p, s) for p in programs], chosen))
    others = 0
    for start, (theirs, ours) in zip(chosen, results):
        a, b = told(theirs), told(ours)
        others += a != b
        if a == b and not o.show:
            continue
        print(f"## {start.name}")
        for k in a:
            if a[k] != b[k]:
                print(f"   {k}: {a[k]} / {b[k]}")
        for run in (theirs, ours):
            if o.show or not run["runs"]:
                print("   | " + "\n   | ".join((run["prints"] + "\n" + run["says"]).strip().splitlines()))
    print(f"{len(chosen) - others} of {len(chosen)} starts are the same")


if __name__ == "__main__":
    main()
