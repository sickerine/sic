#!/usr/bin/env python3
"""Measures a server that speaks Meilisearch's API: load time, memory, disk and search times.

    bench.py SERVER SET DATA [--keep DIR] [--files N] [--searches N] [--seed N] [--out FILE] [--answers]

SERVER is a Meilisearch or sic binary, SET one of the names in SETS, DATA the folder with its files.
The database goes in a temporary folder, or in DIR, where a database that's already there is only searched.
--answers also puts what was found in FILE, with scores, to compare two servers. The sets of shapes.py have to be written first.
"""
import argparse, collections, ctypes, glob, gzip, hashlib, http.client, itertools, json, os, random, re, resource, shutil, signal, subprocess, sys, tempfile, time

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "conformance"))
from engine import free_port

LIBC = ctypes.CDLL(None)
SETS = {
    "movies": {
        "files": "movies.json", "text": "title",
        "settings": {"searchableAttributes": ["title", "overview"], "filterableAttributes": ["genres", "release_date"],
                     "sortableAttributes": ["release_date"]},
        "filters": ["genres IN [action, comedy, adventure] AND release_date > 233366400", "genres = Family OR release_date >= 1054252800"],
        "sort": "release_date:desc", "facets": ["genres"],
    },
    "hackernews": {
        "files": "hackernews/*.ndjson", "text": "title",
        "settings": {"displayedAttributes": ["title", "by", "score", "time"], "searchableAttributes": ["title"],
                     "filterableAttributes": ["by"], "sortableAttributes": ["score", "time"]},
        "filters": ["by = pg", "by IN [pg, dang, patio11, tptacek]"],
        "sort": "score:desc", "facets": ["by"],
    },
    "openalex": {
        "files": "openalex/*.ndjson", "text": "title",
        "settings": {"searchableAttributes": ["title", "abstract", "authorships.author.display_name"],
                     "filterableAttributes": ["publication_year", "type", "language", "open_access.is_oa", "cited_by_count",
                                              "primary_topic.field.display_name", "doi"],
                     "sortableAttributes": ["publication_year", "cited_by_count"]},
        "filters": ["publication_year >= 2015 AND type = article", "open_access.is_oa = true AND language = en AND cited_by_count > 10"],
        "sort": "cited_by_count:desc", "facets": ["type", "publication_year", "language"],
    },
    **{name: {
        "files": f"shapes/{name}/*json", "text": "text",
        "settings": {"filterableAttributes": ["year"], "sortableAttributes": ["n"],
                     "searchableAttributes": [f"text{k or ''}" for k in range(10 if name == "spread" else 1)]},
        "filters": ["year = 2001", "year >= 2000 AND year < 2010"],
        "sort": "n:desc", "facets": ["year"],
    } for name in ("deep", "spread", "twins", "every", "changes", "huge")},
}


def clock():
    """Seconds by the processor's own clock. The usual ones can be set to run faster for a while, to catch up."""
    return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)


def named(program):
    """Which sic a program is, as it says itself, such as 0.1.0-nightly.12+abc1234. Without that nobody can tell later what was measured."""
    said = subprocess.run([program, "--version"], capture_output=True, text=True, check=True).stdout
    if name := re.match(r"sic (\d\S*(-nightly\.|\+)\S+)\n", said):
        return name[1]
    raise SystemExit(f"{program} doesn't say which sic it is: build it through version.sh")


class Client:
    def __init__(self, port):
        self.port, self.connection = port, None

    def ask(self, *request):
        return json.loads(self.send(*request))

    def send(self, method, path, body=None, kind="application/json", packing=None):
        """The reply's bytes, for timing the server without Python's reading of the JSON. A body can be packed, as with gzip."""
        for attempt in (0, 1):
            try:
                if not self.connection:
                    self.connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3600)
                size = {"Content-Length": str(os.fstat(body.fileno()).st_size)} if hasattr(body, "fileno") else {}
                self.connection.request(method, path, body, {"Content-Type": kind, **({"Content-Encoding": packing} if packing else {}), **size} if body is not None else {})
                answer = self.connection.getresponse()
                data = answer.read()
                break
            except (ConnectionError, http.client.HTTPException):
                self.connection = None
                if attempt or hasattr(body, "fileno"):
                    raise
        if answer.status >= 400:
            raise SystemExit(f"{method} {path}: {answer.status} {data[:500]!r}")
        return data

    def wait(self, task):
        while (state := self.ask("GET", f"/tasks/{task}"))["status"] in ("enqueued", "processing"):
            time.sleep(0.01)
        if state["status"] != "succeeded":
            raise SystemExit(f"task failed: {state['error']}")


def create(client, settings, name="docs"):
    """Makes the index that every measurement here uses, or another one."""
    client.wait(client.ask("POST", "/indexes", json.dumps({"uid": name, "primaryKey": "id"}))["taskUid"])
    client.wait(client.ask("PATCH", f"/indexes/{name}/settings", json.dumps(settings))["taskUid"])


def end_with(parent):
    """Has Linux kill this process once the thread that began it ends, however that comes. `parent` is the number of that thread's process."""
    LIBC.prctl(1, signal.SIGKILL)
    if os.getppid() != parent:
        os._exit(1)


def start(server, folder, *options, tied=False):
    """Starts a server and waits until it answers. One that's `tied` ends with this script, also if that is killed. That needs Linux, and it has to
    be started from the main thread, for it ends with the thread that did it."""
    us = os.getpid()
    port = free_port()
    began = clock()
    process = subprocess.Popen([server, "--db-path", folder + "/data", "--http-addr", f"127.0.0.1:{port}", "--no-analytics",
                                "--http-payload-size-limit", "100GiB", *options], cwd=folder, stdout=subprocess.DEVNULL,
                               stderr=open(folder + "/log", "w"), preexec_fn=(lambda: end_with(us)) if tied else None)
    client = Client(port)
    while True:
        try:
            client.ask("GET", "/health")
            return process, client, clock() - began
        except OSError:
            if process.poll() is not None:
                raise SystemExit(open(folder + "/log").read())
            time.sleep(0.002)


def stop(process):
    """Ends the server and returns the processor time it used and the most memory it held."""
    process.terminate()
    _, _, used = os.wait4(process.pid, 0)
    return used.ru_utime + used.ru_stime, used.ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def processes(process):
    """The numbers of a server's processes on Linux. sic does its work in a child of the process started here."""
    # Linux keeps a list for each thread of the children that this thread started.
    pids = [str(process.pid)]
    for file in glob.glob(f"/proc/{process.pid}/task/*/children"):
        with open(file) as f:
            pids += f.read().split()
    return pids


def used(process):
    """The processor time a running server has used, in seconds."""
    if sys.platform == "darwin":
        rows = [row.split() for row in subprocess.check_output(["ps", "-Ao", "pid=,ppid=,time="], text=True).splitlines()]
        times = [time.split(":")[-2:] for pid, parent, time in rows if str(process.pid) in (pid, parent)]
        return sum(int(minutes) * 60 + float(seconds) for minutes, seconds in times)
    total = 0
    for pid in processes(process):
        with open(f"/proc/{pid}/stat") as f:
            total += sum(map(int, f.read().rsplit(")", 1)[1].split()[11:13]))
    return total / os.sysconf("SC_CLK_TCK")


def to_merge(client):
    """How many bytes sic merges next, 0 once nothing is left. Meilisearch, which always has a part `main`, never merges.
    Fails when a server doesn't say, since what it still has to do would be missed."""
    parts = client.ask("GET", "/indexes/docs/stats?showInternalDatabaseSizes=true")["internalDatabaseSizes"]
    return 0 if "main" in parts else parts["segmentsToMerge"]


class NotAtRest(SystemExit):
    pass


def settle(process, client=None, limit=1800):
    """Waits until a server has done nothing for three seconds, and returns the moment it finished working. sic can pause before
    it merges what is left: its stats say how many bytes that will be, if there is a client to ask with. It may never happen when
    the disk has no room, so after `limit` seconds without any work a pending join fails the run."""
    quiet, before, asked, left = clock(), used(process), 0, 0
    while clock() - quiet < (limit if left else 3):
        time.sleep(0.1)
        now = used(process)
        if now - before > 0.02:
            quiet, before = clock(), now
        elif client and clock() - asked > 1:
            left = to_merge(client)
            # Being asked is work too.
            asked, before = clock(), used(process)
    if client and (left := to_merge(client)):
        raise NotAtRest(f"not at rest: {left} bytes still to merge")
    return quiet


def check_count(client, expected):
    count = client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]
    if count != expected:
        raise SystemExit(f"expected {expected:,} documents, found {count:,}")
    return count


def documents(files, changes=False):
    """Count input records outside the timing. Only shapes.py's changes set replaces and deletes ids."""
    total, ids = 0, set()
    for file in files:
        with (gzip.open if str(file).endswith(".gz") else open)(file, "rb") as source:
            if changes:
                if str(file).endswith(".delete.json"):
                    ids.difference_update(json.load(source))
                else:
                    ids.update(json.loads(line)["id"] for line in source)
            else:
                total += sum(1 for line in source if not line.isspace())
    return len(ids) if changes else total


def disk(folder):
    """Bytes on disk, also while the server makes and removes files."""
    total = 0
    for path in (os.path.join(d, f) for d, _, fs in os.walk(folder + "/data") for f in fs):
        try:
            total += os.stat(path).st_blocks * 512
        except FileNotFoundError:
            pass
    return total


def summary(took):
    """The middle, the 95th of 100 and the longest of some times."""
    took = sorted(took)
    return {"p50": round(took[len(took) // 2], 3), "p95": round(took[len(took) * 95 // 100], 3), "max": round(took[-1], 3)}


def titles(files, field):
    """A few thousand values of a field, from all files."""
    found, each = [], max(1, 4000 // len(files))

    def note(line):
        try:
            title = json.loads(line.strip().rstrip(b","))[field]
        except (ValueError, KeyError):
            return
        if title:
            found.append(title)

    for file in files:
        if file.endswith(".gz"):
            # Going to a place in a packed file means unpacking all before it, so these are from the beginning.
            with gzip.open(file) as f:
                for line in itertools.islice(f, 0, each * 10, 10):
                    note(line)
            continue
        size = os.path.getsize(file)
        with open(file, "rb") as f:
            for i in range(each):
                f.seek(size * i // each)
                f.readline()
                note(f.readline())
    return found


def questions(plan, files, count, seed=1):
    """Kinds of searches, each with as many questions as asked for. Another seed gives other questions."""
    chance = random.Random(seed)
    texts = [re.findall(r"\w+", t) for t in titles([f for f in files if not f.endswith(".delete.json")], plan["text"])]
    texts = [t for t in texts if len(t) > 2]

    def words(n):
        text = chance.choice(texts)
        at = chance.randrange(max(1, len(text) - n + 1))
        return text[at:at + n]

    def misspelled():
        out = words(3)
        i = max(range(len(out)), key=lambda i: len(out[i]))
        w, at = out[i], chance.randrange(1, max(2, len(out[i]) - 1))
        out[i] = w[:at] + chance.choice("abcdefghijklmnopqrstuvwxyz") + w[at + 1:]
        return " ".join(out)

    def typed():
        out = words(chance.randint(1, 3))
        out[-1] = out[-1][:chance.randint(1, max(1, len(out[-1]) - 1))]
        return " ".join(out)

    counts = collections.Counter(w.lower() for t in texts for w in t)
    most = [w for w, _ in counts.most_common(20)]

    def common():
        return " ".join([*words(chance.randint(0, 1)), chance.choice(most)])

    # New kinds go last: the ones before keep their questions.
    kinds = {
        "empty": lambda: {"q": ""},
        "word": lambda: {"q": words(1)[0]},
        "typing": lambda: {"q": typed()},
        "words": lambda: {"q": " ".join(words(chance.randint(2, 4)))},
        "misspelled": lambda: {"q": misspelled()},
        "title": lambda: {"q": " ".join(chance.choice(texts)[:10])},
        "phrase": lambda: {"q": '"' + " ".join(words(2)) + '"'},
        "filter": lambda: {"q": typed(), "filter": chance.choice(plan["filters"])},
        "sort": lambda: {"q": typed(), "sort": [plan["sort"]]},
        "facets": lambda: {"q": typed(), "facets": plan["facets"]},
        "browse": lambda: {"q": "", "filter": chance.choice(plan["filters"]), "sort": [plan["sort"]], "facets": plan["facets"]},
        "common": lambda: {"q": common()},
        "common_sort": lambda: {"q": common(), "sort": [plan["sort"]]},
        "common_facets": lambda: {"q": common(), "facets": plan["facets"]},
    }
    asked = {name: [make() for _ in range(count)] for name, make in kinds.items()}
    for name in ("common", "common_sort", "words", "title"):
        asked[name + "_all"] = [{**q, "matchingStrategy": "all"} for q in asked[name]]
    return asked


def key(hit):
    """What tells a document from the others. Hacker News doesn't show its ids."""
    return hit.get("id", hit.get("title"))


def answer(client, body):
    """What a search finds: the documents with their scores, the total and the counts of facets."""
    found = client.ask("POST", "/indexes/docs/search", json.dumps({**body, "showRankingScore": True}))
    return [[key(h), h["_rankingScore"]] for h in found["hits"]], found["estimatedTotalHits"], found.get("facetDistribution")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("server"), p.add_argument("set", choices=SETS), p.add_argument("data")
    p.add_argument("--keep"), p.add_argument("--searches", type=int, default=200), p.add_argument("--out")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--files", type=int, help="load only the first of the files")
    p.add_argument("--answers", action="store_true")
    a, began_at = p.parse_args(), time.time()
    plan = SETS[a.set]
    files = sorted(glob.glob(os.path.join(a.data, plan["files"])), key=lambda f: int(re.sub(r"\D", "", os.path.basename(f)) or 0))[:a.files]
    if not files:
        raise SystemExit(f"no {plan['files']} in {a.data}")
    if a.files is not None and len(files) != a.files:
        p.error(f"expected {a.files} files, found {len(files)}")
    folder = os.path.abspath(a.keep) if a.keep else tempfile.mkdtemp()
    result = {"set": a.set, "input_bytes": sum(map(os.path.getsize, files))}
    if not os.path.exists(folder + "/data"):
        os.makedirs(folder, exist_ok=True)
        if a.set == "movies":
            with open(files[0]) as source:
                expected = len(json.load(source))
        else:
            expected = documents(files, a.set == "changes")
        process, client, _ = start(os.path.abspath(a.server), folder)
        try:
            create(client, plan["settings"])
            began, tasks = clock(), []
            for file in files:
                with open(file, "rb") as body:
                    reply = client.ask("POST", "/indexes/docs/documents" + ("/delete-batch" if file.endswith(".delete.json") else ""), body,
                                       "application/json" if file.endswith(".json") else "application/x-ndjson")
                tasks.append(reply["taskUid"])
            result["received_seconds"] = round(clock() - began, 3)
            for uid in tasks:
                client.wait(uid)
            result["load_seconds"] = round(clock() - began, 3)
            result["settled_seconds"] = round(max(settle(process, client) - began, result["load_seconds"]), 3)
            check_count(client, expected)
        finally:
            result["load_cpu_seconds"], result["load_memory_bytes"] = stop(process)
    process, client, result["start_seconds"] = start(os.path.abspath(a.server), folder)
    result["documents"] = client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]
    result["disk_bytes"] = disk(folder)
    result["searches"] = {}
    asked = questions(plan, files, a.searches, a.seed)
    for kind, bodies in asked.items():
        took, replies = [], []
        try:
            for body in bodies:
                if sum(t for t, _ in took) > 20_000:
                    print(f"{kind}: stopped after {len(took)} of {len(bodies)} questions")
                    break
                body = json.dumps(body)
                began = clock()
                reply = client.send("POST", "/indexes/docs/search", body)
                took.append(((clock() - began) * 1000, body))
                replies.append(reply)
        except SystemExit as refusal:
            print(f"{kind}: left out, {refusal}")
            continue
        if not took:
            continue
        # Only the times of the same searches can be compared, so it's kept how many of them were asked and what they found.
        found = [[key(hit) for hit in json.loads(reply)["hits"]] for reply in replies]
        result["searches"][kind] = {"first": round(took[0][0], 3), **summary([t for t, _ in took]), "slowest": max(took)[1], "asked": len(took), "of": len(bodies),
                                    "found": hashlib.sha256(json.dumps(found).encode()).hexdigest()[:16]}
    result["search_cpu_seconds"], result["search_memory_bytes"] = stop(process)
    if a.answers:
        process, client, _ = start(os.path.abspath(a.server), folder)
        result["answers"] = {kind: [[body, *answer(client, body)] for body in bodies] for kind, bodies in asked.items()}
        stop(process)
    if not a.keep:
        shutil.rmtree(folder)
    for name, value in result.items():
        if name not in ("searches", "answers"):
            print(f"{name:20} {value / 1e6:.1f} MB" if name.endswith("bytes") else f"{name:20} {value}")
    print(f"{'milliseconds':20} {'first':>9} {'p50':>9} {'p95':>9} {'max':>9}  slowest")
    for kind, t in result["searches"].items():
        print(f"{kind:20} {t['first']:9.2f} {t['p50']:9.2f} {t['p95']:9.2f} {t['max']:9.2f}  {t['slowest']}")
    if a.out:
        json.dump({**result, "from": began_at, "to": time.time()}, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
