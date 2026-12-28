"""What both jobs share: building programs, asking a server, and one summary that's always up to date."""

import argparse
import collections
import concurrent.futures
import hashlib
import http.client
import json
import os
import platform
import re
import secrets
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
    p.add_argument("old", help="a commit of this repository, a folder with a commit checked out, or the path of a server program, whose name may be its commit")
    p.add_argument("new", help="the same for the version that's looked at")
    p.add_argument("work", type=Path, help="a folder for programs, stores and the summary; what's there already is used again")
    p.add_argument("--seeds", type=seeds, default=seeds("1-16"), help="FIRST-LAST, 1-16 if left out")
    p.add_argument("--jobs", type=int, default=max(1, len(os.sched_getaffinity(0)) // 2), help="how many seeds at a time, half the cores if left out")
    p.add_argument("--prepare", action="store_true", help="only does what needs git or the network, builds, and ends")
    p.add_argument("--fetch", action="store_true", help="the same without building, for a machine that isn't the one to build on")
    return p


def run(*command, cwd=None, **env):
    print("$", *command, flush=True)
    subprocess.run([str(c) for c in command], cwd=cwd, check=True, env={**os.environ, "BLOOD_TOOLCHAIN_AUTO": "1", **env})


def fetched(work, commit):
    """Blood's cache with all that this commit is built with, if it was fetched before."""
    cache = work.resolve() / "blood"
    if not (cache / f"has-{commit}").exists():
        return None
    if cache.stat().st_uid != os.geteuid():
        # Blood takes no cache that belongs to somebody else, as it may in a container.
        own = cache.with_name("blood-own")
        if not (own / f"has-{commit}").exists():
            shutil.copytree(cache, own, symlinks=True, dirs_exist_ok=True)
        cache = own
    return cache


def program(name, work, only_fetch=False):
    """The server built from a commit, or the one at a path. Returns its path and what the summary says of it. With `only_fetch` it isn't
    built yet, but everything is put into WORK/blood that needs git or the network, and nothing is returned."""
    if os.path.isfile(name):
        path = Path(name).resolve()
        commit = path.name if re.fullmatch("[0-9a-f]{40}", path.name) else None
    else:
        # A folder is built as it is, which needs no git.
        folder = Path(name).resolve() if os.path.isdir(name) else None
        commit = ((folder / ".git/HEAD").read_text() if folder else
                  subprocess.run(["git", "rev-parse", "--verify", name + "^{commit}"], cwd=SIC, check=True, capture_output=True, text=True).stdout).strip()
        if not re.fullmatch("[0-9a-f]{40}", commit):
            raise SystemExit(f"{name} is on a branch: check out a commit there")
        path = work.resolve() / "programs" / commit
        if not path.exists() and not (only_fetch and fetched(work, commit)):
            source = folder or work.resolve() / "source" / commit
            if not folder:
                shutil.rmtree(source, ignore_errors=True)
                source.mkdir(parents=True)
                archive = subprocess.run(["git", "archive", commit], cwd=SIC, check=True, capture_output=True).stdout
                subprocess.run(["tar", "-x"], cwd=source, input=archive, check=True)
            cache = work.resolve() / "blood" if only_fetch else fetched(work, commit)
            env = {"BLOOD_CACHE_DIR": str(cache)} if cache else {}
            if only_fetch:
                cache.mkdir(parents=True, exist_ok=True)
            if only_fetch or not cache:
                run("blood", "pkg", "fetch", cwd=source, **env)
            if only_fetch:
                (cache / f"has-{commit}").touch()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                run("blood", "build", "--release", "sic.server.main", "-o", f"{path}.new", cwd=source, **env)
                os.replace(f"{path}.new", path)
            if not folder:
                shutil.rmtree(source)
    if only_fetch:
        return None
    return str(path), {"commit": commit, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def short(about):
    """A version's name in names of files."""
    return (about["commit"] or about["sha256"])[:8]


def copy(store, to):
    """A copy that a server may start on. Segments and models never change, so they're linked, and other files copied."""
    shutil.rmtree(to, ignore_errors=True)
    link = lambda a, b: os.link(a, b) if a.endswith((".seg", ".part")) else shutil.copy2(a, b)
    shutil.copytree(store, to, copy_function=link)


def gone(processes, patience=30):
    """Waits until these have ended with all their threads. One that was killed can still write to its folder for a moment."""
    until = time.monotonic() + patience
    for pid in processes:
        while time.monotonic() < until:
            try:
                state = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
            except OSError:
                break
            # Nobody may ask how it ended, but then it has let go of everything.
            if state[0] in "ZX" and int(state[17]) <= 1:
                break
            time.sleep(0.01)


class Server(Engine):
    """A server that's asked over one connection."""

    def __init__(self, binary, folder, patience=60):
        # Only our own server knows this key, so another one that got its port can't be taken for it.
        self.key = secrets.token_hex(16)
        super().__init__(binary, str(folder), "--master-key", self.key, *OPTIONS)
        self.patience, self.link = patience, None

    def ask(self, method, path, body=None):
        """Status and answer. A connection that the server closed is opened again; what it doesn't answer in time raises TimeoutError."""
        data = None if body is None else json.dumps(body).encode()
        self.link = self.link or http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.patience)
        try:
            self.link.request(method, path, data, {"Authorization": f"Bearer {self.key}", **({"Content-Type": "application/json"} if data else {})})
            reply = self.link.getresponse()
            raw = reply.read()
        except BaseException:
            self.link.close()
            self.link = None
            raise
        if reply.status == 403 and b'"invalid_api_key"' in raw:
            raise SystemExit(f"another server answers on port {self.port}")
        try:
            return reply.status, json.loads(raw)
        except ValueError:
            return reply.status, raw.decode(errors="replace")

    def wait_for(self, seconds):
        """How long an answer may take from now on."""
        self.patience = seconds
        if self.link:
            self.link.close()
            self.link = None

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
        below = collections.defaultdict(list)
        for stat in Path("/proc").glob("[0-9]*/stat"):
            try:
                below[int(stat.read_text().rpartition(")")[2].split()[1])].append(int(stat.parent.name))
            except OSError:
                pass
        found = [self.process.pid]
        for pid in found:
            found += below[pid]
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
        """What stopped a thread, each with the functions that led there."""
        found = []
        for line in self.log().splitlines():
            if called := re.match(r"\s+#\d+ (\S+)", line):
                if found and len(found[-1]) < 900:
                    found[-1] += " < " + called[1].rpartition("_sic.")[2]
            elif "trap" in line or "panic" in line:
                found.append(line.strip()[:300])
        return found

    def kill(self):
        works = self.works()
        for pid in works:
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
        self.process.wait()
        gone(works)

    def stop(self):
        works = self.works()
        super().stop()
        gone(works)


def small(value, most=600):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= most else f"{text[:most]}… ({len(text):,} characters)"


def told(summary):
    """The summary in less than 6,000 characters: what was counted, and each kind of fault with its first example."""
    kinds = collections.defaultdict(list)
    for fault in summary["faults"]:
        # Boolean searches, distinct and thresholds go ways of their own.
        ways = [k for k in ("boolean", "distinct", "rankingScoreThreshold") if k in fault.get("search", {})]
        kinds[", ".join([*([fault["what"]] if isinstance(fault["what"], str) else fault["what"]), *(f"with {k}" for k in ways)])].append(fault)
    lines = [f"{part}: {small(summary[part], 200)}" for part in summary if part not in ("counts", "faults", "notes", "rounds")]
    counts = summary["counts"]
    lines += [f"{n:>9,}  {what}" for what, n in sorted(counts.items()) if not what.startswith("ms ")]
    lines += [f"{n:>9,}  {what}, {counts[what.replace(' old ', ' new ')]:,} of the new" for what, n in sorted(counts.items()) if what.startswith("ms of the old")]
    lines.append(f"{len(summary['faults'])} FAULTS" if summary["faults"] else "no faults")
    for what, faults in sorted(kinds.items(), key=lambda kind: -len(kind[1])):
        lines.append(f"{len(faults):>9,}  {what[:200]}\n           {small({k: v for k, v in faults[0].items() if k not in ('what', 'settings')}, 500)}")
    text = "\n".join(lines)
    return text if len(text) < 5900 else text[:5850] + "\n… the rest is in the .json"


def work_through(args, name, head, tasks, one):
    """Runs one(*task) for all, some at a time, and writes WORK/NAME-OLD-NEW.json and the same as a short .txt anew after each, so that a
    job which is cut short leaves what it has, and goes on there when it's started again. A result has `counts`, `faults` and `notes`,
    and may have `lines`, which are added to a .jsonl."""
    out, began = args.work / f"{name}-{short(head['old'])}-{short(head['new'])}", time.time()
    summary = {**head, "rounds": [], "done": "", "seconds": 0, "counts": {}, "faults": [], "notes": []}
    if Path(f"{out}.json").exists():
        was = json.loads(Path(f"{out}.json").read_text())
        if any(was.get(k) != v for k, v in head.items()):
            raise SystemExit(f"{out}.json is of a run with other options: move it away first")
        summary, began = was, began - was["seconds"]
    summary["machine"] = {"system": platform.platform(), "cores": len(os.sched_getaffinity(0)), "jobs": args.jobs}

    def label(task):
        return " ".join(str(part) for part in task if isinstance(part, (int, str)) and "/" not in str(part))

    def write():
        summary["done"], summary["seconds"] = f"{len(summary['rounds'])} rounds", round(time.time() - began)
        for end, text in (("json", json.dumps(summary, ensure_ascii=False, indent=1)), ("txt", told(summary))):
            Path(f"{out}.new").write_text(text + "\n")
            os.replace(f"{out}.new", f"{out}.{end}")

    write()
    left = [task for task in tasks if label(task) not in summary["rounds"]]
    with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
        waits = {pool.submit(one, *task): label(task) for task in left}
        for n, job in enumerate(concurrent.futures.as_completed(waits), 1):
            try:
                got = job.result()
            except (Exception, SystemExit) as error:
                # The job's own mistakes are told too, or a round that never ran would look like one without faults.
                got = {"counts": {"rounds that broke off": 1}, "faults": [{"round": waits[job], "what": "broke off", "error": small(repr(error), 3000)}], "notes": []}
            for key, value in got["counts"].items():
                most = key.startswith("most ")
                summary["counts"][key] = max(summary["counts"].get(key, 0), value) if most else summary["counts"].get(key, 0) + value
            summary["faults"] += got["faults"]
            summary["notes"] += got["notes"]
            if got.get("lines"):
                with open(f"{out}.jsonl", "a") as f:
                    f.writelines(json.dumps(line, ensure_ascii=False) + "\n" for line in got["lines"])
            summary["rounds"].append(waits[job])
            write()
            print(f"{n} of {len(left)}: {waits[job]}, {len(got['faults'])} faults", flush=True)
    print(told(summary))
    print(f"{out}.json")
    sys.exit(bool(summary["faults"]))
