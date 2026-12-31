"""Starts sic, Meilisearch and Elasticsearch on Linux without special rights, and reads from outside what each has used.

Each engine is set up as its makers advise for a machine with MEMORY bytes and CORES processors. All three would otherwise look at the
whole node and not at the job's share of it:
- Elasticsearch: half of the memory as heap, which is its own rule. One shard, no copy, since there is one machine.
- Meilisearch: two thirds of the memory and half of the processors for indexing, which are its own defaults.
- sic: its defaults, which don't depend on the machine's memory.
Security and other services that take no part (machine learning, the download of places) are off in Elasticsearch, and nothing is sent to anybody.
"""
import ctypes, http.client, json, os, re, shutil, signal, socket, struct, subprocess, threading, time

PROGRAMS = os.environ.get("PROGRAMS", "programs")
MEMORY = int(os.environ.get("MEMORY_GB", 16)) << 30
CORES = len(os.sched_getaffinity(0))
HEAP = os.environ.get("HEAP", f"{min(MEMORY // 2 >> 20, 31 << 10)}m")
libc = ctypes.CDLL(None, use_errno=True)
SEARCHED = ["title", "abstract", "authorships.author.display_name"]
FILTERED = ["publication_year", "type", "language", "open_access.is_oa", "cited_by_count", "primary_topic.field.display_name", "doi"]
SORTED = ["publication_year", "cited_by_count"]
KINDS = {"publication_year": "integer", "cited_by_count": "integer", "open_access.is_oa": "boolean"}


def now():
    """Seconds by the processor's own clock, which nobody sets."""
    return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)


def counter(pid):
    """Counts the instructions of a process and of all it will start, outside of the kernel."""
    what = struct.pack("IIQQQQQ", 0, 112, 1, 0, 0, 3, 1 << 1 | 1 << 5 | 1 << 6) + bytes(64)
    f = libc.syscall({"x86_64": 298, "aarch64": 241}[os.uname().machine], ctypes.create_string_buffer(what), pid, -1, -1, 0)
    return f if f >= 0 else None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Late(Exception):
    """Somebody who was waited for didn't come back."""


def within(seconds):
    """Ends whatever is waited for after so many seconds, a client or a server, so that one that hangs costs one run and not the job. 0 takes it back."""
    def late(*_):
        raise Late(f"somebody didn't come back within {seconds:.0f} s")
    signal.signal(signal.SIGALRM, late)
    signal.setitimer(signal.ITIMER_REAL, seconds)


def cut(what, most):
    """The beginning of a text, whole words only: half of a folder's name wouldn't be recognised as one."""
    return what if len(what) <= most else what[:most].rpartition(" ")[0] + " ..."


class Http:
    def __init__(self, port):
        self.port, self.connection = port, None

    def raw(self, method, path, body=None, kind="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        for again in (0, 1):
            try:
                if not self.connection:
                    self.connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=14400, blocksize=1 << 20)
                    self.connection.connect()
                    self.connection.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.connection.request(method, path, body, {"Content-Type": kind} if body is not None else {})
                answer = self.connection.getresponse()
                return answer.status, answer.read()
            except (http.client.HTTPException, OSError):
                self.connection = None
                # An upload isn't sent twice, for nobody knows whether the first one arrived.
                if again or body is not None and method != "GET" and not path.split("?")[0].endswith("search"):
                    raise

    def ask(self, method, path, body=None, kind="application/json"):
        status, data = self.raw(method, path, body, kind)
        if status >= 400:
            raise RuntimeError(f"{method} {path}: {status} {data[:600]!r}")
        return json.loads(data) if data[:1] in (b"{", b"[") else data


class Engine:
    settings, tells = {}, ("/version", "")

    def __init__(self, folder):
        self.folder, self.data, self.process, self.most, self.over = folder, folder + "/data", None, {"memory": 0, "disk": 0}, False
        self.port, self.failed = free_port(), None
        os.makedirs(self.data, exist_ok=True)
        self.http = Http(self.port)

    def start(self):
        # It waits for a line before it becomes the server, so that the counter is there first.
        log = open(self.folder + "/log", "a")
        self.process = subprocess.Popen(["sh", "-c", 'read x; exec "$@"', "sh", *self.command()], stdin=subprocess.PIPE, stdout=log, stderr=log, cwd=self.folder,
                                        env={**os.environ, **self.env()}, start_new_session=True)
        self.counter = counter(self.process.pid)
        self.process.stdin.write(b"\n"), self.process.stdin.close()
        self.over, began = False, now()
        threading.Thread(target=self.follow, daemon=True).start()
        while not self.up():
            if self.process.poll() is not None or now() - began > 300:
                self.stop()
                raise RuntimeError(f"{self.name} doesn't start: " + " ".join(open(self.folder + "/log", errors="replace").read()[-2500:].split()[1:]))
            time.sleep(0.02)
        self.version = re.search(self.tells[1], self.http.raw("GET", self.tells[0])[1].decode())[1]
        return self

    def env(self):
        return {}

    def up(self):
        try:
            return self.http.raw("GET", "/health")[0] == 200
        except OSError:
            return False

    def processes(self):
        """What /proc says of each of its processes: number and processor seconds, with those of children that have ended."""
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                x = open(f"/proc/{pid}/stat").read().rpartition(")")[2].split()
                if int(x[3]) == self.process.pid and x[0] not in "ZX":
                    yield pid, sum(map(int, x[11:15])) / os.sysconf("SC_CLK_TCK")
            except OSError:
                pass

    def look(self, disk=True):
        out = {"cpu": 0, "written": 0, "read": 0, "memory": 0}
        for pid, cpu in self.processes():
            try:
                io = dict(line.split(": ") for line in open(f"/proc/{pid}/io").read().splitlines())
                out["memory"] += sum(int(line.split()[1]) << 10 for line in open(f"/proc/{pid}/status") if line.startswith(("RssAnon", "RssShmem")))
            except OSError:
                continue
            out["cpu"] += cpu
            # Files that are deleted before they reach the disk are counted as written at first, and then as cancelled.
            out["written"] += int(io["write_bytes"]) - int(io["cancelled_write_bytes"])
            out["read"] += int(io["read_bytes"])
        if self.counter:
            count, enabled, ran = struct.unpack("QQQ", os.read(self.counter, 24))
            out["instructions"] = count
            if ran < enabled * 0.99:
                out["instructions"], self.shared = round(count * enabled / max(ran, 1)), True
        if disk:
            out["disk"] = self.disk()
            self.most["disk"] = max(self.most["disk"], out["disk"])
        self.most["memory"] = max(self.most["memory"], out["memory"])
        return out

    shared = False  # whether the counter had to be shared with somebody else, which makes it an estimate

    def disk(self):
        """Bytes on the disk, files with several names once."""
        seen = {}
        for d, _, files in os.walk(self.data):
            for f in files:
                try:
                    s = os.lstat(os.path.join(d, f))
                    seen[s.st_ino] = s.st_blocks * 512
                except OSError:
                    pass
        return sum(seen.values())

    def follow(self):
        while not self.over:
            try:
                self.look()
            except (OSError, ValueError):
                pass
            time.sleep(1)

    def stop(self):
        self.over = True
        if not self.process:
            return
        self.process.terminate()
        try:
            self.process.wait(120)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait()
        if self.counter:
            os.close(self.counter)
        self.process = self.counter = None


class Meilisearch(Engine):
    name, tells = "meilisearch", ("/version", r'"pkgVersion"\s*:\s*"([^"]+)"')
    ways = "seen", "default"

    def command(self):
        return [PROGRAMS + "/meilisearch", *self.common(), "--max-indexing-memory", str(MEMORY * 2 // 3), "--max-indexing-threads", str(max(1, CORES // 2))]

    def common(self):
        return ["--db-path", self.data, "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics", "--http-payload-size-limit", "100GiB"]

    def task(self, answer, until=1e18):
        """Waits for a task and says whether it's over. It looks often at first and later less, never later than a tenth of what has passed."""
        return follow(self.http, answer["taskUid"], until)

    def setup(self):
        self.task(self.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        self.task(self.http.ask("PATCH", "/indexes/docs/settings", {"searchableAttributes": SEARCHED, "filterableAttributes": FILTERED, "sortableAttributes": SORTED, **self.settings}))

    def finish(self, last, count, until=1e18):
        return follow(self.http, last, until)

    def found(self):
        return self.http.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]

    @staticmethod
    def send(http, lines, way):
        task = http.ask("POST", "/indexes/docs/documents", b"".join(lines), "application/x-ndjson")["taskUid"]
        if way == "seen":
            follow(http, task)
        return task


class Sic(Meilisearch):
    name, tells = "sic", ("/version", r'"sicVersion"\s*:\s*"([^"]+)"')

    def command(self):
        return [PROGRAMS + "/sic/sic", *self.common()]


class Elasticsearch(Engine):
    name, tells = "elasticsearch", ("/", r'"number"\s*:\s*"([^"]+)"')
    ways = "seen", "default"

    def command(self):
        home, config = os.path.abspath(PROGRAMS + "/elasticsearch"), self.folder + "/config"
        if not os.path.exists(config):
            shutil.copytree(home + "/config", config)
            with open(config + "/jvm.options.d/heap.options", "w") as f:
                # Else Java leaves a folder in /tmp, whatever TMPDIR says.
                f.write(f"-Xms{HEAP}\n-Xmx{HEAP}\n-XX:-UsePerfData\n")
        with open(config + "/elasticsearch.yml", "w") as f:
            f.write(f"discovery.type: single-node\nhttp.port: {self.port}\ntransport.port: {free_port()}\npath.data: {self.data}\npath.logs: {self.folder}/logs\nnode.processors: {CORES}\n"
                    "xpack.security.enabled: false\nxpack.ml.enabled: false\ningest.geoip.downloader.enabled: false\n"
                    "cluster.routing.allocation.disk.threshold_enabled: false\nhttp.max_content_length: 200mb\n")
        os.makedirs(self.folder + "/tmp", exist_ok=True)
        if os.geteuid():
            return [home + "/bin/elasticsearch"]
        # It refuses to run as root.
        subprocess.run(["chown", "-R", "engines:engines", self.folder], check=True)
        return ["setpriv", "--reuid", "engines", "--regid", "engines", "--clear-groups", home + "/bin/elasticsearch"]

    def env(self):
        # It takes the Java that comes with it. If one is named, it's checked by a program that leaves a folder in /tmp.
        # Without AWS_EC2_METADATA_DISABLED it asks a cloud at every start where it is, and waits seven seconds for no answer.
        return {"ES_PATH_CONF": self.folder + "/config", "ES_JAVA_HOME": "", "ES_TMPDIR": self.folder + "/tmp", "AWS_EC2_METADATA_DISABLED": "true", "CLI_JAVA_OPTS": f"-XX:-UsePerfData -Djava.io.tmpdir={self.folder}/tmp"}

    def up(self):
        try:
            status, data = self.http.raw("GET", "/_cluster/health?wait_for_status=yellow&timeout=30s")
            return status == 200 and not json.loads(data)["timed_out"]
        except OSError:
            return False

    def setup(self):
        fields = {"properties": {}}
        for path, kind in {**dict.fromkeys(SEARCHED, "text"), **{f: KINDS.get(f, "keyword") for f in FILTERED}}.items():
            *above, last = path.split(".")
            at = fields["properties"]
            for name in above:
                at = at.setdefault(name, {"properties": {}})["properties"]
            at[last] = {"type": kind}
        self.http.ask("PUT", "/docs", {"settings": {"number_of_shards": 1, "number_of_replicas": 0, **self.settings}, "mappings": {"dynamic": False, **fields}})

    def finish(self, last, count, until=1e18):
        for pause in pauses():
            if self.found() >= count:
                return True
            if now() > until:
                return False
            time.sleep(pause)

    def found(self):
        return self.http.ask("POST", "/docs/_search", {"size": 0, "track_total_hits": True})["hits"]["total"]["value"]

    @staticmethod
    def send(http, lines, way):
        """`seen` is refresh=true: it answers once the papers can be searched."""
        ids, how = [json.loads(line)["id"] for line in lines], "?refresh=true" if way == "seen" else ""
        while True:
            if len(lines) == 1:
                status, data = http.raw("PUT", f"/docs/_doc/{ids[0]}{how}", lines[0])
            else:
                status, data = http.raw("POST", "/docs/_bulk" + how, b"".join(b'{"index":{"_id":"%s"}}\n%s' % (i.encode(), line) for i, line in zip(ids, lines)), "application/x-ndjson")
            if status != 429:
                break
            time.sleep(0.1)
        if status >= 300 or len(lines) > 1 and json.loads(data)["errors"]:
            raise RuntimeError(f"{status} {data[:600]!r}")
        return 0


def pauses():
    """How long to wait between two looks: a tenth of what has passed, and at most 50 ms."""
    pause = 0.001
    while True:
        yield pause
        pause = min(0.05, pause * 1.1)


def follow(http, task, until=1e18):
    for pause in pauses():
        state = http.ask("GET", f"/tasks/{task}")
        if state["status"] == "succeeded":
            return True
        if state["status"] not in ("enqueued", "processing"):
            raise RuntimeError(json.dumps(state)[:600])
        if now() > until:
            return False
        time.sleep(pause)


ALL = {c.name: c for c in (Sic, Elasticsearch, Meilisearch)}
