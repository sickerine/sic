"""What both jobs share: building programs, asking a server, and one summary that's always up to date."""

import argparse
import concurrent.futures
import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
SIC = HERE.parents[2]
sys.path.insert(0, str(HERE.parents[1]))

from engine import Engine  # noqa: E402

OPTIONS = ["--max-indexing-memory", "512MiB", "--log-level", "WARN"]


def seeds(text):
    first, _, last = text.partition("-")
    return range(int(first), int(last or first) + 1)


def options(description, epilog=None):
    p = argparse.ArgumentParser(description=description, epilog=epilog, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("old", help="a commit of this repository, or the path of a server program")
    p.add_argument("new", help="the same for the version that's looked at")
    p.add_argument("work", type=Path, help="a folder for programs, stores and the summary; what's there already is used again")
    p.add_argument("--seeds", type=seeds, default=seeds("1-16"), help="FIRST-LAST, 1-16 if left out")
    p.add_argument("--jobs", type=int, default=max(1, len(os.sched_getaffinity(0)) // 2), help="how many seeds at a time, half the cores if left out")
    p.add_argument("--prepare", action="store_true", help="only does what needs the network, and ends")
    return p


def run(*command, cwd=None):
    print("$", *command, flush=True)
    subprocess.run([str(c) for c in command], cwd=cwd, check=True, env={**os.environ, "BLOOD_TOOLCHAIN_AUTO": "1"})


def program(name, work):
    """The server built from a commit, or the one at a path. Returns its path and what the summary says of it."""
    if os.path.isfile(name):
        path, commit = Path(name).resolve(), None
    else:
        commit = subprocess.run(["git", "rev-parse", "--verify", name + "^{commit}"], cwd=SIC, check=True, capture_output=True, text=True).stdout.strip()
        path = work.resolve() / "programs" / commit
        if not path.exists():
            source = work.resolve() / "source" / commit
            shutil.rmtree(source, ignore_errors=True)
            source.mkdir(parents=True)
            path.parent.mkdir(exist_ok=True)
            archive = subprocess.run(["git", "archive", commit], cwd=SIC, check=True, capture_output=True).stdout
            subprocess.run(["tar", "-x"], cwd=source, input=archive, check=True)
            run("blood", "pkg", "fetch", cwd=source)
            run("blood", "build", "--release", "sic.server.main", "-o", f"{path}.new", cwd=source)
            os.replace(f"{path}.new", path)
            shutil.rmtree(source)
    return str(path), {"commit": commit, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def copy(store, to):
    """A copy that a server may start on. Segments and models never change, so they're linked, and other files copied."""
    shutil.rmtree(to, ignore_errors=True)
    link = lambda a, b: os.link(a, b) if a.endswith((".seg", ".part")) else shutil.copy2(a, b)
    shutil.copytree(store, to, copy_function=link)


class Server(Engine):
    """A server that's asked over one connection."""

    def __init__(self, binary, folder, patience=60):
        super().__init__(binary, str(folder), *OPTIONS)
        self.patience, self.link = patience, None

    def ask(self, method, path, body=None):
        """Status and answer. A connection that the server closed is opened again; what it doesn't answer in time raises TimeoutError."""
        data = None if body is None else json.dumps(body).encode()
        self.link = self.link or http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.patience)
        try:
            self.link.request(method, path, data, {"Content-Type": "application/json"} if data else {})
            reply = self.link.getresponse()
            raw = reply.read()
        except BaseException:
            self.link.close()
            self.link = None
            raise
        try:
            return reply.status, json.loads(raw)
        except ValueError:
            return reply.status, raw.decode(errors="replace")

    def do(self, method, path, body=None, patience=600):
        """Sends a task and waits until it's done. Returns it."""
        status, task = self.ask(method, path, body)
        assert status == 202, (method, path, status, task)
        until = time.monotonic() + patience
        while True:
            done = self.ask("GET", f"/tasks/{task['taskUid']}")[1]
            if done["status"] in ("succeeded", "failed", "canceled"):
                return done
            if time.monotonic() > until:
                raise TimeoutError(f"task {done['uid']} isn't done after {patience} s")
            time.sleep(0.02)

    def works(self):
        """The processes of the server: the one we started and all below it."""
        found = [self.process.pid]
        for pid in found:
            try:
                for thread in os.listdir(f"/proc/{pid}/task"):
                    found += map(int, Path(f"/proc/{pid}/task/{thread}/children").read_text().split())
            except OSError:
                pass
        return found

    def memory(self):
        """The most megabytes that one of its processes has had."""
        most = 0
        for pid in self.works():
            try:
                most = max(most, int(re.search(r"VmHWM:\s+(\d+)", Path(f"/proc/{pid}/status").read_text())[1]) // 1024)
            except (OSError, TypeError):
                pass
        return most

    def traps(self):
        return [line.strip()[:300] for line in self.log().splitlines() if "trap" in line or "panic" in line]

    def kill(self):
        for pid in reversed(self.works()):
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
        self.process.wait()


def small(value, most=600):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= most else f"{text[:most]}… ({len(text):,} characters)"


def work_through(args, name, head, tasks, one):
    """Runs one(*task) for all, some at a time, and writes WORK/NAME.json anew after each, so that a job which is cut short leaves
    what it has. A result has `counts`, `faults` and `notes`."""
    out, began = args.work / f"{name}.json", time.time()
    summary = {**head, "machine": {"system": platform.platform(), "cores": len(os.sched_getaffinity(0)), "jobs": args.jobs},
               "seeds": f"{args.seeds[0]}-{args.seeds[-1]}", "done": f"0 of {len(tasks)}", "seconds": 0, "counts": {}, "faults": [], "notes": []}

    def write():
        Path(f"{out}.new").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n")
        os.replace(f"{out}.new", out)

    write()
    with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
        waits = {pool.submit(one, *task): task for task in tasks}
        for n, job in enumerate(concurrent.futures.as_completed(waits), 1):
            label = " ".join(str(part) for part in waits[job] if isinstance(part, (int, str)) and "/" not in str(part))
            try:
                got = job.result()
            except (Exception, SystemExit) as error:
                # The job's own mistakes are told too, or a round that never ran would look like one without faults.
                got = {"counts": {"rounds that broke off": 1}, "faults": [{"round": label, "what": "broke off", "error": small(repr(error), 3000)}], "notes": []}
            for key, value in got["counts"].items():
                most = key.startswith("most ")
                summary["counts"][key] = max(summary["counts"].get(key, 0), value) if most else summary["counts"].get(key, 0) + value
            summary["faults"] += got["faults"]
            summary["notes"] += got["notes"]
            summary["done"], summary["seconds"] = f"{n} of {len(tasks)}", round(time.time() - began)
            write()
            print(f"{n} of {len(tasks)}: {label}, {len(got['faults'])} faults", flush=True)
    print(f"{len(summary['faults'])} faults, {len(summary['notes'])} notes: {out}")
    sys.exit(bool(summary["faults"]))
