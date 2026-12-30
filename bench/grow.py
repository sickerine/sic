#!/usr/bin/env python3
"""Loads a folder of files into sic and notes how it grows, then how fast it opens and answers. For many millions of documents.

    grow.py SERVER FOLDER FILES PLAN [--files N] [--questions FILE] [--searches N] [--clients N] [--every N] [--seconds N]
            [--name NAME] [--documents N] [-- OPTIONS]

SERVER is a sic binary and FOLDER where its data goes, on a disk of this computer. FILES is a folder with one JSON document per line
in .gz or plain files, each with an `id`. They are sent whole, in the order of the numbers in their names, one ahead of the one
that's being worked on. PLAN is a small file like papers.json: the settings of the index, the field that questions are made from,
and what they filter, sort and count by. What follows `--` goes to the server, such as `--max-indexing-memory 4GiB`.
The sic has to say which one it is, or --name does. See version.sh.
Each document has a different id. Give the exact total with --documents to skip counting lines before timing.

FOLDER/grow.json always has all that's known so far. If the script, the server or the computer stops, the same command goes on after the last file
that sic took. The same command with more files, or a larger --files, goes on from there too, and measures again at the end.

Every 5 million documents (--every), and when all are loaded, `marks` gets a line: seconds and processor seconds of loading so far, bytes on disk and
segments, and the most of these and of memory since the line before. Memory is what the server's processes hold besides files.
Seconds count while the script runs, also those for work that has to be done again after a stop.

Then the server starts anew, and FOLDER/questions.json is asked kind by kind: by one client, by the same one again, and by 16 at once. If it isn't
there, it's made from words of the titles, always the same: 56 questions (--searches) of each of 18 kinds. Each of these ends after 60 seconds (--seconds), and `asked` says how far it got.
The first start finds the files in memory that loading left there: nothing is taken out of the cache.
`hits` adds up what the questions found, each up to 1,000 unless the settings have `"pagination": {"maxTotalHits": ...}`.
Of the computer grow.json says the model of the processor, the cores and the memory this may use, and nothing else. It needs Linux and Python 3.8.
"""
import argparse, glob, http.client, json, multiprocessing, os, platform, re, signal, sys, threading, time
from pathlib import Path
from bench import Client, NotAtRest, check_count, clock, create, disk, documents, named, processes, questions, settle, start, stop, summary, used

# What is the most since the last mark, besides what is so now.
MOST = ("memory_bytes", "disk_bytes", "segments")


def numbered(path):
    """For sorting: 10 comes after 9."""
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(path))]


def of_groups(name, old_name):
    """What a file of this process's control group says, then that of the one above it and so on. In version 1 of control groups it has the old name."""
    with open("/proc/self/cgroup") as f:
        groups = [line.rstrip("\n").split(":", 2) for line in f]
    for _, kinds, path in groups:
        if kinds and "memory" not in kinds.split(","):
            continue
        top, file = ("/sys/fs/cgroup/memory", old_name) if kinds else ("/sys/fs/cgroup", name)
        while True:
            try:
                with open(f"{top}{path.rstrip('/')}/{file}") as f:
                    yield f.read()
            except OSError:
                pass
            if path in ("/", ""):
                break
            path = os.path.dirname(path)


def memory_limit():
    """The most memory this process may use: that of the computer, or what its control group or one above it is given."""
    with open("/proc/meminfo") as f:
        least = int(re.search(r"MemTotal: +(\d+)", f.read())[1]) * 1024
    return min([least] + [int(given) for given in of_groups("memory.max", "memory.limit_in_bytes") if given.strip().isdigit()])


def processor():
    with open("/proc/cpuinfo") as f:
        found = re.search(r"model name\s*: (.+)", f.read())
    return found[1] if found else platform.machine()


def write(path, text):
    """Makes both the file and its name safe before the next step can depend on them."""
    path = Path(path)
    with open(f"{path}.new", "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f"{path}.new", path)
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


class Run:
    """What's known so far, in a file, and what watches the server while it loads."""

    def __init__(self, folder):
        self.folder, self.file = folder, folder + "/grow.json"
        self.state = {"documents": 0, "seconds": 0, "cpu_seconds": 0, "crashes": 0, "most": {}, "sessions": [], "marks": [], "results": []}
        if os.path.exists(self.file):
            with open(self.file) as f:
                try:
                    self.state = json.load(f)
                except ValueError:
                    raise SystemExit(f"{self.file} is damaged, so nobody knows what was loaded: begin in a new folder")
        self.lock, self.over, self.high = threading.Lock(), threading.Event(), {}
        self.thread = None

    def save(self):
        write(self.file, json.dumps(self.state, indent=1))

    def watch(self, process, port, every):
        self.process, self.every, self.client, self.over = process, every, Client(port), threading.Event()
        self.began, self.before = clock(), (self.state["seconds"], self.state["cpu_seconds"])
        self.workers, self.cpu, self.lost, self.crashed = processes(process)[1:], 0, 0, False
        self.thread = threading.Thread(target=self.follow, daemon=True)
        self.thread.start()

    def follow(self):
        turn = 0
        while not self.over.wait(0.25):
            try:
                with self.lock:
                    self.look()
                    if turn % 8 == 0:
                        self.measure()
                        if self.state["documents"] // self.every > max((m["documents"] for m in self.state["marks"]), default=0) // self.every:
                            self.mark()
                        # If this is killed, what came after this is in no sum.
                        self.save()
            except (OSError, ValueError, SystemExit):
                pass  # The server ended, or is being started again. Whoever sends to it notices.
            turn += 1

    def look(self):
        """Memory is only known for this moment, so it's looked at often."""
        held = 0
        for pid in processes(self.process):
            with open(f"/proc/{pid}/status") as f:
                # A process that's just ending has no such line any more.
                held += sum(map(int, re.findall(r"RssAnon:\s+(\d+)", f.read()))) * 1024
        self.high["memory_bytes"] = max(self.high.get("memory_bytes", 0), held)

    def measure(self):
        """The rest, which takes longer to find out."""
        state, workers, spent = self.state, processes(self.process)[1:], used(self.process)
        if not workers:
            return  # It crashed and isn't back yet.
        if workers != self.workers:
            # What it had used went away with the process that crashed.
            state["crashes"] += 1
            self.crashed = True
            self.lost, self.workers = self.lost + self.cpu, workers
        self.cpu = spent
        state["seconds"] = round(self.before[0] + clock() - self.began, 1)
        state["cpu_seconds"] = round(self.before[1] + self.lost + self.cpu, 1)
        state["disk_bytes"], state["segments"] = disk(self.folder), len(glob.glob(self.folder + "/data/indexes/*/*.seg"))
        for name in MOST[1:]:
            self.high[name] = max(self.high.get(name, 0), state[name])
        for name in MOST:
            state["most"][name] = max(state["most"].get(name, 0), self.high.get(name, 0))
        state["documents"] = self.client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]

    def mark(self, **more):
        names = ("documents", "seconds", "cpu_seconds", "disk_bytes", "segments")
        line = {**{name: self.state[name] for name in names}, "most": dict(self.high), **more}
        self.state["marks"].append(line)
        self.high = {}
        self.save()
        print(json.dumps(line), flush=True)

    def note(self, what, moment=None, **more):
        """A mark for right now, or for a moment since which nothing happened."""
        with self.lock:
            self.look()
            self.measure()
            if what == "at rest" and self.crashed:
                self.mark(what="not at rest")
                raise NotAtRest("not at rest: restart after a crash to retry skipped joins")
            if moment:
                self.state["seconds"] = round(self.before[0] + moment - self.began, 1)
            self.mark(what=what, **more)

    def rest(self, process, client, expected):
        try:
            moment = settle(process, client)
            count = check_count(client, expected)
        except SystemExit:
            self.note("not at rest")
            raise
        self.note("at rest", moment)
        return count

    def end(self):
        self.over.set()
        if self.thread:
            self.thread.join()


def taken(client, limit=1000000):
    """The names of the files that sic has taken in and whether that went well. Each task carries the name of its file."""
    tasks = client.ask("GET", f"/tasks?indexUids=docs&types=documentAdditionOrUpdate&limit={limit}")["results"]
    # The newest is first. A file that failed can be sent again.
    return {t["customMetadata"]: t for t in reversed(tasks) if t.get("customMetadata")}


def load(process, client, files, tasks=None, done=lambda name: None):
    """Sends what sic doesn't have yet and waits until all of it can be searched. Each file is only asked for when it's its turn, so those that follow
    may still be on their way. `done` hears the name of each once sic has it, and only after another was sent, so that sic needn't wait for what it does."""
    def patiently(what, *given):
        """After a crash sic starts its worker again, which goes on with its tasks. Asks until it's there."""
        end = clock() + 600
        while True:
            try:
                return what(*given)
            except (ConnectionError, http.client.HTTPException):
                if process.poll() is not None or clock() > end:
                    raise
                time.sleep(0.5)

    def follow(drain=False):
        # Keep one upload ahead of the worker. A task found on restart can still fail.
        while pending:
            for name in list(pending):
                task = tasks[name] = patiently(client.ask, "GET", f"/tasks/{pending[name]}")
                if task["status"] == "succeeded":
                    del pending[name]
                    ended.append(name)
                elif task["status"] not in ("processing", "enqueued"):
                    raise SystemExit(f"{name}: {task['status']} {task.get('error')}")
            if not drain and all(tasks[name]["status"] == "processing" for name in pending):
                return
            if pending:
                time.sleep(0.1)

    def tell():
        while ended:
            done(ended.pop(0))

    if tasks is None:
        tasks = patiently(taken, client)
    pending, ended, names, sent_now = {}, [], set(), 0
    for file in files:
        name = os.path.basename(file)
        if name in names:
            raise SystemExit("each upload needs a different file name")
        names.add(name)
        task = tasks.get(name)
        if task and task["status"] == "succeeded":
            ended.append(name)
            tell()
            continue
        if task and task["status"] not in ("failed", "canceled"):
            pending[name] = task["uid"]
            continue
        follow()
        sent_now += 1
        end = clock() + 600
        while True:
            try:
                with open(file, "rb") as body:
                    sent = client.ask("POST", f"/indexes/docs/documents?customMetadata={name}", body, "application/x-ndjson",
                                      {".gz": "gzip", ".zst": "zstd"}.get(os.path.splitext(name)[1]))
                pending[name] = sent["taskUid"]
                break
            except (ConnectionError, http.client.HTTPException):
                # Only this loader writes. If the reply was lost, its task is the newest.
                last = patiently(taken, client, 1).get(name)
                if last and last["uid"] != tasks.get(name, {}).get("uid"):
                    tasks[name] = last
                    pending[name] = last["uid"]
                    break
                if process.poll() is not None or clock() > end:
                    raise
                time.sleep(0.5)
        tell()
    follow(True)
    tell()
    print(f"{len(names)} files, {sent_now} of them sent now", flush=True)


def ask(port, bodies, seconds, gate, results, place):
    """One client: how long each question took, and what it found."""
    took, hits, refused = [], [], None
    try:
        client = Client(port)
        client.ask("GET", "/health")
        gate.wait()
        end = clock() + seconds
        for body in bodies:
            text = json.dumps(body)
            began = clock()
            if began > end:
                break
            data = client.send("POST", f"/indexes/docs/{place}", text)
            took.append(((clock() - began) * 1000, text))
            hits.append(json.loads(data).get("estimatedTotalHits", 0))
    except (SystemExit, Exception) as e:
        refused = str(e) or type(e).__name__
        gate.abort()
    results.put((took, hits, refused))


def together(port, bodies, clients, seconds, place="search"):
    """The questions, shared out between so many clients that all begin at once. `place` can be `ask` instead."""
    clients = min(clients, len(bodies))
    gate, results = multiprocessing.Barrier(clients), multiprocessing.Queue()
    running = [multiprocessing.Process(target=ask, args=(port, bodies[i::clients], seconds, gate, results, place)) for i in range(clients)]
    [c.start() for c in running]
    found = [results.get() for _ in running]
    [c.join() for c in running]
    took, hits = [t for f in found for t in f[0]], [h for f in found for h in f[1]]
    out = {"asked": len(took), "hits": sum(hits), "without_hits": hits.count(0)}
    if took:
        out.update(summary([t for t, _ in took]), slowest=max(took)[1])
    if refused := next((f[2] for f in found if f[2]), None):
        out["refused"] = refused
    return out


def search(server, folder, options, asked, clients, seconds):
    """How long it takes to open, to answer first, and to answer each kind of question."""
    process, client, opening = start(server, folder, *options)
    try:
        began = clock()
        client.send("POST", "/indexes/docs/search", json.dumps(asked["words"][0] if "words" in asked else next(iter(asked.values()))[0]))
        result = {"open_seconds": round(opening, 3), "first_search_ms": round((clock() - began) * 1000, 3), "searches": {}}
        settle(process, client)  # In case the start found something to do.
        print(json.dumps(result), flush=True)
        for kind, bodies in asked.items():
            turns = ("first", 1), ("again", 1), (f"{clients} clients", clients)
            result["searches"][kind] = found = {name: together(client.port, bodies, n, seconds) for name, n in turns}
            print(f"{kind:20}" + "".join(f" | {name}: {t.get('p50', '-')} {t.get('p95', '-')} {t.get('max', '-')}" for name, t in found.items())
                  + f" ms | {found['first']['hits']} hits" + "".join(f" | {t['refused']}" for t in found.values() if "refused" in t), flush=True)
            client.ask("GET", "/health")
        return result
    finally:
        stop(process)


def main():
    at = sys.argv.index("--") if "--" in sys.argv else len(sys.argv)
    own, options = sys.argv[1:at], sys.argv[at + 1:]
    p = argparse.ArgumentParser(usage=__doc__.split("\n\n")[1].strip())
    p.add_argument("server"), p.add_argument("folder"), p.add_argument("source", metavar="FILES"), p.add_argument("plan")
    p.add_argument("--files", type=int, help="load only the first of the files")
    p.add_argument("--documents", type=int, help="exact number of documents in the chosen files")
    p.add_argument("--questions"), p.add_argument("--searches", type=int, default=56), p.add_argument("--clients", type=int, default=16)
    p.add_argument("--name", help="which sic it is, if it doesn't say so itself")
    p.add_argument("--every", type=int, default=5_000_000), p.add_argument("--seconds", type=float, default=60)
    a = p.parse_args(own)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("ended from outside; the same command goes on"))
    server, folder = os.path.abspath(a.server), os.path.abspath(a.folder)
    files = sorted((f for f in glob.glob(os.path.join(a.source, "*")) if re.search(r"\.(json|jsonl|ndjson)(\.gz)?$|\.gz$", f)), key=numbered)[:a.files]
    for name in map(os.path.basename, files):
        if not re.fullmatch(r"[\w.-]+", name):
            raise SystemExit(f"{name}: only letters, digits, dots, - and _ in names of files")
    if not files:
        raise SystemExit(f"no .gz, .jsonl, .ndjson or .json files in {a.source}")
    if a.files is not None and len(files) != a.files:
        p.error(f"expected {a.files} files, found {len(files)}")
    expected = documents(files) if a.documents is None else a.documents
    with open(a.plan) as f:
        plan = json.load(f)
    os.makedirs(folder, exist_ok=True)
    run = Run(folder)
    name = a.name or named(server)
    process, client, _ = start(server, folder, *options)
    try:
        run.state["sessions"].append({
            "sic": name, "options": options, "from_documents": run.state["documents"],
            "processor": processor(), "cores": len(os.sched_getaffinity(0)), "memory_limit_bytes": memory_limit()})
        if not client.ask("GET", "/indexes")["total"]:
            create(client, plan["settings"])
        elif run.state.get("settings") != plan["settings"]:
            client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(plan["settings"]))["taskUid"])
        run.state["settings"] = plan["settings"]
        run.save()
        run.watch(process, client.port, a.every)
        load(process, client, files)
        run.note("all can be searched")
        try:
            run.rest(process, client, expected)
        except NotAtRest:
            if not run.crashed:
                raise
            # After a crash sic skips the segments it was merging until it's started again.
            run.end()
            stop(process)
            process, client, _ = start(server, folder, *options)
            run.watch(process, client.port, a.every)
            load(process, client, files)
            run.rest(process, client, expected)
        run.end()
        if run.state["results"] and run.state["results"][-1]["files"] == len(files):
            run.state["results"].pop()
        run.state["results"].append({"files": len(files), "input_bytes": sum(map(os.path.getsize, files)), "documents": expected})
        run.save()
    except (OSError, http.client.HTTPException) as e:
        with open(folder + "/log") as f:
            raise SystemExit(f"the server ended: {e}\n{f.read()[-2000:]}\nThe same command goes on.")
    finally:
        run.end()
        stop(process)
    kept = a.questions or folder + "/questions.json"
    if not os.path.exists(kept):
        with open(kept, "w") as f:
            json.dump(questions(plan, files, a.searches), f, indent=1)
    with open(kept) as f:
        asked = json.load(f)
    run.state["results"][-1].update(search(server, folder, options, asked, a.clients, a.seconds))
    run.save()
    print(run.file)


if __name__ == "__main__":
    main()
