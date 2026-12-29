"""How to load and ask each engine. Settings follow what its documentation recommends for speed and size.

An engine starts with `start`, takes a file of flat.py with `load`, has everything searchable after `refresh` and nothing
left to merge after `settle`. Once it runs, `version` is what it says it is, for whoever keeps a result: `marked` writes it down. `ask` gives (keys, count or None, milliseconds or None for the caller to time).
"""
import http.client, json, os, re, shutil, signal, socket, subprocess, sys, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from questions import SETS
import machine
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from bench import free_port, named, to_merge

APPS = os.environ.get("ENGINES", os.path.expanduser("~/.cache/sic/work/engines/app"))
PORTS = int(os.environ.get("PORTS", 0))  # added to all ports but those of Vespa, to run beside others who use this


class Http:
    def __init__(self, port, headers={}):
        self.port, self.headers, self.connection = port, headers, None

    def raw(self, method, path, body=None, kind="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        for attempt in (0, 1):
            try:
                if not self.connection:
                    self.connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=14400, blocksize=1 << 20)
                    self.connection.connect()
                    self.connection.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.connection.request(method, path, body, {"Content-Type": kind, **self.headers} if body is not None else self.headers)
                answer = self.connection.getresponse()
                return answer.status, answer.read()
            except (ConnectionError, http.client.HTTPException, OSError):
                self.connection = None
                if attempt:
                    raise

    def ask(self, method, path, body=None, kind="application/json"):
        status, data = self.raw(method, path, body, kind)
        if status >= 400:
            raise SystemExit(f"{method} {path}: {status} {data[:800]!r}")
        return json.loads(data) if data[:1] in (b"{", b"[") else data


def batches(file, size):
    """Whole lines, about `size` bytes at a time."""
    with open(file, "rb") as f:
        while part := f.readlines(size):
            yield part


def marked(side, what):
    """The results in `what`, each with the version that gave it."""
    return {k: {**v, "version": side.version} if isinstance(v, dict) else v for k, v in what.items()}


class Engine:
    command, port, ready, able = None, 7900, "/", set()
    version, tells = None, ("/version", "")  # where it says its version, and how
    headers = {}
    cold = True  # whether its files are taken out of the cache before it starts

    def __init__(self, name, folder):
        self.set, self.plan, self.folder, self.data = name, SETS.get(name), folder, folder + "/data"
        self.process = self.group = None
        if self.port:
            self.port += PORTS

    def run(self, command, **how):
        """Starts a process in a group of its own."""
        os.makedirs(self.data, exist_ok=True)
        if self.cold:
            machine.evict(self.data)
        self.group = machine.Group(os.path.basename(self.folder))
        return subprocess.Popen(command, preexec_fn=self.group.enter, cwd=self.folder, env={**os.environ, **self.env()}, **how)

    def start(self):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", self.port)) == 0:
                raise SystemExit(f"something else answers at port {self.port}")
        log = open(self.folder + "/log", "a")
        self.http = Http(self.port, self.headers)
        if self.up():
            raise SystemExit(f"something else answers on port {self.port}")
        self.process = self.run(self.command, stdout=log, stderr=log)
        began = machine.now()  # its program has just begun to run
        while not self.up():
            if self.process.poll() is not None:
                raise SystemExit(open(self.folder + "/log").read()[-3000:])
            if machine.now() - began > 300:
                self.stop()
                raise SystemExit(f"{type(self).__name__} doesn't answer at port {self.port} after five minutes")
            time.sleep(0.001)
        self.took = machine.now() - began
        self.version = self.says()

    def says(self):
        """Its version, as the running server says it."""
        path, how = self.tells
        status, data = self.http.raw("GET", path)
        if status != 200 or not (found := re.search(how, data.decode())):
            self.stop()
            raise SystemExit(f"{type(self).__name__} doesn't say its version: {status} {data[:300]!r}")
        return found[1]

    def env(self):
        return {}

    def up(self):
        try:
            return self.http.raw("GET", self.ready)[0] == 200
        except OSError:
            return False

    def stop(self):
        if not self.group:
            return
        used = self.group.result()
        if self.process:
            self.process.send_signal(signal.SIGTERM)
            self.process.wait()
        self.group.close()
        self.process = self.group = None
        return used

    def whole(self, command, **how):
        """Runs a program to its end. Returns what it said and what it used."""
        process = self.run(command, stdout=subprocess.PIPE, text=True, **how)
        said = process.communicate()[0]
        if process.returncode:
            raise SystemExit(said[-3000:] or "failed")
        used = self.group.result()
        self.stop()
        return said, used

    def floor(self):
        """The shortest an answer can take: a request that does nothing."""
        self.http.raw("GET", self.ready)

    def spread(self, file, size, send, threads):
        """Sends a file in parts over several connections."""
        local = threading.local()

        def one(part):
            if not hasattr(local, "http"):
                local.http = Http(self.port, self.headers)
            send(local.http, part)
        with ThreadPoolExecutor(threads) as pool:
            running = set()
            for part in batches(file, size):
                running.add(pool.submit(one, part))
                while len(running) > threads * 2:
                    done = [r for r in running if r.done()]
                    [r.result() for r in done]
                    running -= set(done)
                    time.sleep(0.001)
            [r.result() for r in running]

    def files(self):
        return machine.files(self.data)

    def evict(self):
        return machine.evict(self.data, self.group)

    def read(self):
        return self.group.read()

    def documents_bytes(self, sizes):
        return None

    def refresh(self):
        pass

    def settle(self):
        pass

    def rest(self):
        """Gives it time to clear away files before they are measured."""
        time.sleep(2)

    def setup(self):
        pass


ALL = {"word", "documents", "all", "any", "phrase", "prefix", "misspelled", "filter", "sort", "facets"}


class Elasticsearch(Engine):
    port, able, home = 7901, ALL, f"{APPS}/es/elasticsearch-9.5.5"
    tells = "/", r'"number"\s*:\s*"([^"]+)"'

    def __init__(self, *a):
        super().__init__(*a)
        # It refuses to run as root.
        root = os.geteuid() == 0
        self.command = [*(["setpriv", "--reuid", "engines", "--regid", "engines", "--clear-groups"] if root else []), self.home + "/bin/elasticsearch"]
        config = self.folder + "/config"
        if not os.path.exists(config):
            shutil.copytree(self.home + "/config", config)
            open(config + "/jvm.options.d/heap.options", "w").write("-Xms2g\n-Xmx2g\n")
            open(config + "/elasticsearch.yml", "w").write(
                f"discovery.type: single-node\nhttp.port: {self.port}\ntransport.port: {self.port + 12000}-{self.port + 12049}\npath.data: {self.data}\npath.logs: {self.folder}/logs\n"
                "xpack.security.enabled: false\nxpack.ml.enabled: false\ningest.geoip.downloader.enabled: false\n"
                "cluster.routing.allocation.disk.threshold_enabled: false\nhttp.max_content_length: 200mb\n")
        os.makedirs(self.data, exist_ok=True)
        if root:
            subprocess.run(["chown", "-R", "engines:engines", self.folder], check=True)

    def env(self):
        # Without the last one it asks Amazon's cloud at every start where it is, and waits seven seconds for no answer.
        return {"ES_PATH_CONF": self.folder + "/config", "ES_JAVA_HOME": self.home + "/jdk", "AWS_EC2_METADATA_DISABLED": "true"}

    def up(self):
        try:
            status, data = self.http.raw("GET", "/_cluster/health?wait_for_status=yellow&timeout=30s")
            return status == 200 and not json.loads(data)["timed_out"]
        except OSError:
            return False

    def setup(self):
        p = {"id": {"type": "keyword", "index": False, "doc_values": False}, "source": {"type": "keyword", "index": False, "doc_values": False},
             "text": {"type": "text", "analyzer": "whitespace", "position_increment_gap": 1}}
        p |= {f: {"type": "long"} for f in self.plan["numbers"]} | {f: {"type": "boolean"} for f in self.plan["flags"]}
        p |= {f: {"type": "keyword"} for f in self.plan["names"] + self.plan["lists"]}
        self.http.ask("PUT", "/docs", {
            "settings": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "-1", "codec": "best_compression",
                         "translog.durability": "async", "translog.flush_threshold_size": "2gb"},
            "mappings": {"dynamic": "strict", "_source": {"includes": ["id", "source"]}, "properties": p}})

    def load(self, file):
        def send(http, part):
            body = b"".join(b'{"index":{"_id":"' + line[7:line.index(b'"', 7)] + b'"}}\n' + line for line in part)
            answer = http.raw("POST", "/docs/_bulk?filter_path=errors", body, "application/x-ndjson")
            if answer != (200, b'{"errors":false}'):
                raise SystemExit(answer)
        self.spread(file, 8 << 20, send, 8)

    def refresh(self):
        self.http.ask("POST", "/docs/_refresh")

    def settle(self):
        self.http.ask("POST", "/docs/_forcemerge?max_num_segments=1&wait_for_completion=true")
        self.http.ask("POST", "/docs/_flush?force=true&wait_if_ongoing=true")

    def rest(self):
        """The log of writes is only cut at what was known to be safe, which is written down every five seconds."""
        time.sleep(8)
        self.http.ask("POST", "/docs/_flush?force=true&wait_if_ongoing=true")
        time.sleep(2)

    def files(self):
        return [f for f in machine.files(self.data) if "/indices/" in f]

    def documents_bytes(self, sizes):
        use = self.http.ask("POST", "/docs/_disk_usage?run_expensive_tasks=true")["docs"]
        json.dump(use, open(self.folder + "/usage.json", "w"), indent=1)
        return use["all_fields"]["stored_fields_in_bytes"]

    def ask(self, q, count=False):
        w = q["words"]
        term = lambda t: {"fuzzy": {"text": {"value": t, "fuzziness": 1, "transpositions": False, "max_expansions": 1000}}} \
            if q.get("fuzzy") and len(t) >= 5 else {"term": {"text": t}}
        if q.get("phrase"):
            parts = [{"match_phrase": {"text": " ".join(w)}}]
        else:
            parts = [term(t) for t in (w[:-1] if q.get("prefix") else w)] + ([{"prefix": {"text": w[-1]}}] if q.get("prefix") else [])
        make = {"range": lambda f, v: {"range": {f: {"gte": v}}}, "is": lambda f, v: {"term": {f: v}}}
        filters = [make["range" if op == ">=" else "is"](f, v) for f, op, v in q.get("filter", [])]
        body = {"query": {"bool": {"should" if q.get("any") else "must": parts, "filter": filters}}, "size": 10, "track_total_hits": count}
        if "sort" in q:
            body["sort"] = [{q["sort"]: "desc"}]
        if "facets" in q:
            body["aggs"] = {f: {"terms": {"field": f, "size": 100}} for f in q["facets"]}
        if not q.get("docs"):
            body["_source"] = False
        a = self.http.ask("POST", "/docs/_search?request_cache=false&filter_path=hits,aggregations", body)
        return [h["_id"] for h in a["hits"].get("hits", [])], a["hits"]["total"]["value"] if count else None, None


class Tantivy(Engine):
    able, program = ALL, f"{APPS}/tantivy/release/tantivy-bench"

    def start(self):
        began = machine.now()
        self.process = self.run([self.program, "serve", self.data], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.process.stdout.readline()
        self.took = machine.now() - began
        self.version = subprocess.run([self.program, "version"], capture_output=True, text=True, check=True).stdout.strip()

    def bulk(self, files):
        said, used = self.whole([self.program, "load", self.data, *files])
        return {**json.loads(said), **used}

    def floor(self):
        pass

    def documents_bytes(self, sizes):
        return sum(s for f, s in sizes.items() if f.endswith(".store"))

    def ask(self, q, count=False):
        self.process.stdin.write(json.dumps({**q, "count": count}) + "\n")
        self.process.stdin.flush()
        a = json.loads(self.process.stdout.readline())
        return a["hits"], a["count"], a["took"]


class Quickwit(Engine):
    port, able, ready, home = 7902, ALL - {"misspelled"}, "/health/readyz", f"{APPS}/quickwit/quickwit-v0.9.3"
    tells = "/api/v1/version", r'"version"\s*:\s*"v?([^"]+)"'

    def __init__(self, *a):
        super().__init__(*a)
        self.config = self.folder + "/node.yaml"
        os.makedirs(self.data, exist_ok=True)
        open(self.config, "w").write(
            f"version: 0.8\nlisten_address: 127.0.0.1\nrest:\n  listen_port: {self.port}\ngrpc_listen_port: {self.port + 50}\ngossip_listen_port: {self.port + 60}\ndata_dir: {self.data}\n"
            "searcher:\n  partial_request_cache_capacity: 0\n")
        self.command = [self.home + "/quickwit", "run", "--config", self.config]

    def env(self):
        return {"QW_DISABLE_TELEMETRY": "1", "NO_COLOR": "1"}

    def up(self):
        if not os.path.exists(self.data + "/indexes/docs"):
            return super().up()
        try:
            return self.http.raw("POST", "/api/v1/_elastic/docs/_search", {"query": {"match_all": {}}, "size": 0})[0] == 200
        except OSError:
            return False

    def setup(self):
        fields = [{"name": "id", "type": "text", "tokenizer": "raw"}, {"name": "source", "type": "text", "indexed": False, "stored": True},
                  {"name": "text", "type": "array<text>", "tokenizer": "whitespace", "record": "position", "fieldnorms": True, "stored": False}]
        fields += [{"name": f, "type": "i64", "fast": True, "stored": False} for f in self.plan["numbers"]]
        fields += [{"name": f, "type": "bool", "fast": True, "stored": False} for f in self.plan["flags"]]
        fields += [{"name": f, "type": "text", "tokenizer": "raw", "fast": True, "stored": False} for f in self.plan["names"]]
        fields += [{"name": f, "type": "array<text>", "tokenizer": "raw", "fast": True, "stored": False} for f in self.plan["lists"]]
        self.http.ask("POST", "/api/v1/indexes", {
            "version": "0.8", "index_id": "docs", "doc_mapping": {"mode": "strict", "field_mappings": fields},
            "indexing_settings": {"commit_timeout_secs": 3600, "split_num_docs_target": 10_000_000}, "search_settings": {"default_search_fields": ["text"]}})

    def bulk(self, files):
        self.start()
        self.setup()
        self.stop()
        began = machine.now()
        feed = "cat " + " ".join(files) + f" | {self.home}/quickwit tool local-ingest --index docs --config {self.config}"
        _, used = self.whole(["bash", "-c", "set -o pipefail; " + feed], stderr=subprocess.STDOUT)
        took = machine.now() - began
        return {"searchable": took, "settled": took, **used}

    def files(self):
        return [f for f in machine.files(self.data) if f.endswith(".split")]

    def ask(self, q, count=False):
        w = q["words"]
        term = lambda t: {"term": {"text": {"value": t}}}
        if q.get("phrase"):
            parts = [{"match_phrase": {"text": {"query": " ".join(w)}}}]
        else:
            parts = [term(t) for t in (w[:-1] if q.get("prefix") else w)] + ([{"wildcard": {"text": {"value": w[-1] + "*"}}}] if q.get("prefix") else [])
        filters = [{"range": {f: {"gte": v}}} if op == ">=" else {"term": {f: {"value": v}}} for f, op, v in q.get("filter", [])]
        body = {"query": {"bool": {"should" if q.get("any") else "must": parts, "filter": filters}}, "size": 10, "track_total_hits": count,
                "sort": [{q["sort"]: {"order": "desc"}}] if "sort" in q else [{"_score": {"order": "desc"}}]}
        if "facets" in q:
            body["aggs"] = {f: {"terms": {"field": f, "size": 100}} for f in q["facets"]}
        a = self.http.ask("POST", "/api/v1/_elastic/docs/_search", body)
        return [h["_source"]["id"] for h in a["hits"]["hits"]], a["hits"]["total"]["value"] if count else None, None


class Typesense(Engine):
    port, able, ready = 7903, ALL - {"any"}, "/health"
    tells = "/debug", r'"version"\s*:\s*"([^"]+)"'
    headers = {"X-TYPESENSE-API-KEY": "k"}

    def __init__(self, *a):
        super().__init__(*a)
        self.command = [f"{APPS}/typesense/typesense-server", "--data-dir", self.data, "--api-key", "k", "--api-address", "127.0.0.1",
                        "--api-port", str(self.port), "--peering-address", "127.0.0.1", "--peering-port", str(self.port + 50),
                        "--snapshot-interval-seconds", "20"]

    def setup(self):
        fields = [{"name": "text", "type": "string[]"}, {"name": "source", "type": "string", "index": False, "optional": True}]
        fields += [{"name": f, "type": "int64", "sort": True, "facet": f in self.plan["facets"]} for f in self.plan["numbers"]]
        fields += [{"name": f, "type": "bool"} for f in self.plan["flags"]]
        fields += [{"name": f, "type": "string", "facet": True} for f in self.plan["names"]]
        fields += [{"name": f, "type": "string[]", "facet": True} for f in self.plan["lists"]]
        self.http.ask("POST", "/collections", {"name": "docs", "fields": fields})

    def load(self, file):
        def send(http, part):
            status, data = http.raw("POST", "/collections/docs/documents/import?action=upsert&return_doc=false", b"".join(part), "text/plain")
            if status != 200 or b'"success":false' in data:
                raise SystemExit([l for l in data.splitlines() if b'"success":false' in l][:3] or data)
        self.spread(file, 16 << 20, send, 4)

    def settle(self):
        # The log of writes holds every document once more until the next snapshot, which comes every 20 seconds.
        done = lambda: {f for f in machine.files(self.data + "/state/snapshot") if f.endswith("_meta")}
        before, until = done(), time.time() + 60
        while time.time() < until and done() == before:
            time.sleep(0.2)
        self.http.ask("POST", "/operations/db/compact")

    def ask(self, q, count=False):
        w, p = q["words"], {"query_by": "text", "per_page": 10, "prefix": "true" if q.get("prefix") else "false", "drop_tokens_threshold": 0,
                            "num_typos": 1 if q.get("fuzzy") else 0, "typo_tokens_threshold": 10 if q.get("fuzzy") else 0, "highlight_fields": "none",
                            "highlight_full_fields": "none", "enable_highlight_v1": "false", "min_len_1typo": 5, "min_len_2typo": 100, "max_candidates": 10000}
        p["q"] = '"' + " ".join(w) + '"' if q.get("phrase") else " ".join(w)
        if not q.get("docs"):
            p["include_fields"] = "id"
        if "filter" in q:
            p["filter_by"] = " && ".join(f"{f}:{'>=' if op == '>=' else '='}{json.dumps(v)}" for f, op, v in q["filter"]).replace('"', "")
        if "sort" in q:
            p["sort_by"] = q["sort"] + ":desc"
        if "facets" in q:
            p |= {"facet_by": ",".join(q["facets"]), "max_facet_values": 100}
        a = self.http.ask("GET", "/collections/docs/documents/search?" + urllib.parse.urlencode(p))
        return [h["document"]["id"] for h in a["hits"]], a["found"], None


class Manticore(Engine):
    port, able = 7904, ALL - {"misspelled"}

    def says(self):
        return re.search(r"\d+\.\d+\.\d+", json.dumps(self.sql("SHOW STATUS LIKE 'version'")))[0]

    def __init__(self, *a):
        super().__init__(*a)
        config = self.folder + "/manticore.conf"
        os.makedirs(self.data, exist_ok=True)
        open(config, "w").write(
            f"searchd {{\n listen = 127.0.0.1:{self.port}:http\n log = {self.folder}/searchd.log\n pid_file = {self.folder}/pid\n data_dir = {self.data}\n"
            " binlog_path = " + self.data + "\n buddy_path =\n qcache_max_bytes = 0\n max_packet_size = 128M\n}\n")
        self.command = ["searchd", "--config", config, "--nodetach"]

    def up(self):
        try:
            return self.http.raw("POST", "/sql?mode=raw", "query=" + urllib.parse.quote("SHOW TABLES"), "application/x-www-form-urlencoded")[0] == 200
        except OSError:
            return False

    def floor(self):
        self.up()

    def sql(self, text):
        a = self.http.ask("POST", "/sql?mode=raw", "query=" + urllib.parse.quote(text), "application/x-www-form-urlencoded")
        for part in a:
            if part["error"]:
                raise SystemExit(f"{text}: {part['error']}")
        return a

    def setup(self):
        columns = ["`text` text indexed", "`source` string stored"]
        columns += [f"`{f}` bigint" for f in self.plan["numbers"]] + [f"`{f}` bool" for f in self.plan["flags"]]
        columns += [f"`{f}` string" for f in self.plan["names"]] + [f"`{f}` json" for f in self.plan["lists"]]
        self.sql(f"CREATE TABLE docs ({', '.join(columns)}) rt_mem_limit='1G' min_prefix_len='2' charset_table='non_cjk' docstore_compression='lz4hc'")

    def convert(self, d):
        d["text"] = " ".join(d["text"])
        return {"replace": {"table": "docs", "id": int(d.pop("id").lstrip("W")), "doc": d}}

    def load(self, file):
        def send(http, part):
            status, data = http.raw("POST", "/bulk", b"".join(part), "application/x-ndjson")
            if status != 200 or b'"errors":false' not in data:
                raise SystemExit(data[:500])
        self.spread(file, 8 << 20, send, 4)

    def settle(self):
        self.sql("FLUSH RAMCHUNK docs")
        self.sql("OPTIMIZE TABLE docs OPTION sync=1, cutoff=1")

    def documents_bytes(self, sizes):
        return sum(s for f, s in sizes.items() if f.endswith(".spds"))

    def ask(self, q, count=False):
        w = q["words"][:]
        if q.get("prefix"):
            w[-1] += "*"
        match = '"' + " ".join(w) + '"' if q.get("phrase") else ("|" if q.get("any") else " ").join(w)
        lists = [(f, v) for f, op, v in q.get("filter", []) if f in self.plan["lists"]]
        where = "".join(f" AND `{f}`{op}{json.dumps(v)}" for f, op, v in q.get("filter", []) if f not in self.plan["lists"]).replace('"', "'")
        text = "SELECT id" + ", source" * bool(q.get("docs")) + "".join(f", ANY(x='{v}' FOR x IN `{f}`) AS has{i}" for i, (f, v) in enumerate(lists))
        text += f" FROM docs WHERE MATCH('{match}'){where}" + "".join(f" AND has{i}=1" for i in range(len(lists)))
        text += f" ORDER BY {q['sort']} DESC" if "sort" in q else ""
        text += " LIMIT 10 OPTION ranker=bm25" + "".join(f" FACET `{f}` LIMIT 100" for f in q.get("facets", []))
        a = self.sql(text + "; SHOW META LIKE 'total_found'" * count)
        return [str(r["id"]) for r in a[0]["data"]], int(a[-1]["data"][0]["Value"]) if count else None, None


class Vespa(Engine):
    """Its build for Linux wants the system it's made for, so it runs inside the unpacked files of its image."""
    port, able, ready, root = 8080 - PORTS, ALL - {"prefix", "misspelled"}, False, f"{APPS}/vespa/root"
    tells = "/state/v1/version", r'"version"\s*:\s*"([^"]+)"'

    def start(self):
        new = not os.path.exists(self.data)
        if new:
            os.makedirs(self.data)
            subprocess.run(["cp", "-a", self.root + "/opt/vespa/var/.", self.data], check=True)
        open(self.root + "/etc/hosts", "w").write("127.0.0.1 vespa localhost\n")
        settings = 'PATH=/opt/vespa/bin:/opt/vespa-deps/bin:/usr/bin:/bin VESPA_CLI_HOME=/tmp/.vespa VESPA_CONFIGSERVER_JVMARGS="-Xms32M -Xmx192M" VESPA_CONFIGPROXY_JVMARGS="-Xms32M -Xmx32M"'
        began = machine.now()
        self.process = self.run(["unshare", "--mount", "--uts", "--pid", "--fork", "--kill-child=TERM", "bash", "-c", f"""
            hostname vespa; cd {self.root}; mount --bind {self.data} opt/vespa/var; mount -t proc proc proc; mount --rbind /dev dev; mount --rbind /sys sys
            exec chroot --userspec=vespa:vespa . env -i {settings} /usr/local/bin/start-container.sh"""], stdout=open(self.folder + "/log", "a"), stderr=subprocess.STDOUT)
        self.http = Http(self.port)
        if new:
            admin = Http(19071)
            while True:
                try:
                    if admin.raw("GET", "/state/v1/health")[0] == 200:
                        break
                except OSError:
                    time.sleep(0.5)
            self.deploy()
        while not self.up():
            time.sleep(0.05)
        self.ready = True
        self.took = machine.now() - began
        self.version = self.says()

    def inside(self, *command, **how):
        """Runs one of its own programs next to it."""
        first = open(f"/proc/{self.process.pid}/task/{self.process.pid}/children").read().split()[0]
        done = subprocess.run(["nsenter", "-t", first, "-m", "-u", "-p", "-r", "-w", "env", "PATH=/opt/vespa/bin:/opt/vespa-deps/bin:/usr/bin:/bin", "HOME=/tmp", *command],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **{"stdin": subprocess.DEVNULL, **how})
        if done.returncode:
            raise SystemExit(done.stdout.decode()[-3000:])
        return done.stdout

    def up(self):
        try:
            status, data = self.http.raw("GET", "/search/?yql=select%20*%20from%20doc%20where%20true%20limit%200&timeout=20s")
            return status == 200 and json.loads(data)["root"].get("coverage", {}).get("full", False)
        except (OSError, ValueError):
            return False

    def floor(self):
        self.http.raw("GET", "/state/v1/health")

    def schema(self):
        def field(name, kind, *lines):
            return f"field {name} type {kind} {{\n" + "\n".join(lines) + "\n}\n"
        quick = ("indexing: summary | attribute", "attribute: fast-search", "rank: filter")
        fields = field("id", "string", "indexing: summary | attribute") + field("source", "string", "indexing: summary")
        fields += field("text", "string", "indexing: index", "index: enable-bm25", "stemming: none", "normalizing: none")
        fields += "".join(field(f, "long", *quick) for f in self.plan["numbers"]) + "".join(field(f, "bool", quick[0]) for f in self.plan["flags"])
        fields += "".join(field(f + "_", "string", *quick) for f in self.plan["names"]) + "".join(field(f, "array<string>", *quick) for f in self.plan["lists"])
        return f"""schema doc {{\ndocument doc {{\n{fields}}}
            rank-profile plain {{\nfirst-phase {{\nexpression: bm25(text)\n}}\n}}
            document-summary key {{\nsummary id {{}}\n}}
            document-summary whole {{\nsummary id {{}}\nsummary source {{}}\n}}\n}}"""

    def deploy(self):
        services = """<services version="1.0"><container id="default" version="1.0"><search/><document-api/><nodes><jvm options="-Xms512M -Xmx512M"/><node hostalias="node1"/></nodes></container>
            <content id="docs" version="1.0"><redundancy>1</redundancy><documents><document type="doc" mode="index"/></documents><nodes><node hostalias="node1" distribution-key="0"/></nodes>
            <engine><proton><tuning><searchnode><summary><store><logstore><chunk><compression><type>zstd</type><level>9</level></compression></chunk></logstore></store></summary></searchnode></tuning></proton></engine></content></services>"""
        app = self.root + "/tmp/app"
        os.makedirs(app + "/schemas", exist_ok=True)
        for path, text in {"schemas/doc.sd": self.schema(), "services.xml": services, "hosts.xml": '<hosts><host name="vespa"><alias>node1</alias></host></hosts>'}.items():
            open(f"{app}/{path}", "w").write(text)
        self.inside("vespa", "deploy", "--wait", "120", "/tmp/app")

    def stop(self):
        if self.group and self.process:
            used = self.group.result()
            if self.ready:
                self.inside("vespa-proton-cmd", "--local", "prepareRestart2")
            self.process.kill()
            self.process.wait()
            until = time.time() + 60
            while self.group.processes() and time.time() < until:
                time.sleep(0.05)
            self.process = None
            super().stop()
            return used
        return super().stop()

    def convert(self, d):
        d["text"] = " ".join(d["text"])
        for n in self.plan["names"]:
            d[n + "_"] = d.pop(n)
        return {"put": "id:docs:doc::" + d["id"], "fields": d}

    def load(self, file):
        self.inside("vespa", "feed", "-", stdin=open(file, "rb"))

    def settle(self):
        self.inside("vespa-proton-cmd", "--local", "triggerFlush")

    def files(self):
        return machine.files(self.data + "/db/vespa/search")

    def documents_bytes(self, sizes):
        return sum(s for f, s in sizes.items() if "/summary/" in f)

    def ask(self, q, count=False):
        w = q["words"]
        has = lambda t: f'text contains "{t}"'
        if q.get("phrase"):
            where = f'text contains phrase({", ".join(json.dumps(t) for t in w)})'
        elif q.get("any"):
            where = "(" + " or ".join(map(has, w)) + ")" if count else f'({{targetHits:10}}weakAnd({", ".join(map(has, w))}))'
        else:
            where = " and ".join(map(has, w))
        names = self.plan["names"]
        for f, op, v in q.get("filter", []):
            where += f" and {f} >= {v}" if op == ">=" else f" and {f} = {json.dumps(v)}" if isinstance(v, bool) else f" and {f + '_' * (f in names)} contains {json.dumps(v)}"
        yql = f"select * from doc where {where}" + (f" order by {q['sort']} desc" if "sort" in q else "") + " limit 10"
        if "facets" in q:
            yql += " | all(" + " ".join(f"all(group({f + '_' * (f in names)}) max(100) each(output(count())))" for f in q["facets"]) + ")"
        body = {"yql": yql, "ranking": "plain", "presentation.summary": "whole" if q.get("docs") else "key", "timeout": "60s", "ranking.softtimeout.enable": False}
        a = self.http.ask("POST", "/search/", body)["root"]
        return [h["fields"]["id"] for h in a.get("children", []) if "fields" in h and "id" in h["fields"]], a["fields"]["totalCount"], None


class Meilisearch(Engine):
    """Takes the original documents. Always looks for typos, and the last word is always the start of one."""
    port, able, ready, raw = 7906, ALL, "/health", True
    tells = "/version", r'"pkgVersion"\s*:\s*"([^"]+)"'
    program = f"{APPS}/meilisearch/meilisearch"
    names = {"openalex": {"year": "publication_year", "cited": "cited_by_count", "oa": "open_access.is_oa", "field": "primary_topic.field.display_name"},
             "movies": {"date": "release_date"}, "hackernews": {}}
    searchable = {"movies": ["title", "overview"], "hackernews": ["title"], "openalex": ["title", "abstract", "authorships.author.display_name"]}

    def __init__(self, *a):
        super().__init__(*a)
        self.port = self.port or free_port()
        self.command = [self.program, "--db-path", self.data, "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics", "--http-payload-size-limit", "100GiB"]

    def field(self, f):
        return self.names[self.set].get(f, f)

    def wait(self, answer):
        while (state := self.http.ask("GET", f"/tasks/{answer['taskUid']}"))["status"] in ("enqueued", "processing"):
            time.sleep(0.02)
        if state["status"] != "succeeded":
            raise SystemExit(state)

    def setup(self):
        p = self.plan
        self.wait(self.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        self.wait(self.http.ask("PATCH", "/indexes/docs/settings", {
            "searchableAttributes": self.searchable[self.set], "sortableAttributes": [self.field(p["sort"])],
            "filterableAttributes": [self.field(f) for f in p["numbers"] + p["names"] + p["lists"] + p["flags"]]}))

    def load(self, file):
        self.wait(self.http.ask("POST", "/indexes/docs/documents", open(file, "rb").read(), "application/json" if file.endswith(".json") else "application/x-ndjson"))

    def ask(self, q, count=False):
        body = {"q": '"' + " ".join(q["words"]) + '"' if q.get("phrase") else " ".join(q["words"]), "limit": 10, "matchingStrategy": "last" if q.get("any") else "all"}
        if not q.get("docs"):
            body["attributesToRetrieve"] = ["id"]
        if "filter" in q:
            body["filter"] = " AND ".join(f"{self.field(f)} {op} {json.dumps(v)}" for f, op, v in q["filter"])
        if "sort" in q:
            body["sort"] = [self.field(q["sort"]) + ":desc"]
        if "facets" in q:
            body["facets"] = [self.field(f) for f in q["facets"]]
        a = self.http.ask("POST", "/indexes/docs/search", body)
        return [str(h["id"]) for h in a["hits"]], a["estimatedTotalHits"], None


class Sic(Meilisearch):
    port, program = None, f"{APPS}/sic/sic"  # a free port, so that several can be measured at once

    def says(self):
        """The program says it. SIC_NAME is for one from before they had names."""
        return os.environ.get("SIC_NAME") or named(self.program)

    def settle(self, limit=600):
        """Waits until the server has done next to nothing for two seconds, and returns the moment that began. It can pause before it
        merges what is left, which its stats tell. Without room on the disk that never happens, so `limit` seconds of rest are the end."""
        idle, before = machine.now(), self.group.cpu()
        while True:
            time.sleep(2)
            if self.group.cpu() - before >= 0.02:
                idle = machine.now()
            elif machine.now() - idle > limit or not to_merge(self.http):
                return idle
            before = self.group.cpu()


ENGINES = {c.__name__.lower(): c for c in (Elasticsearch, Tantivy, Quickwit, Typesense, Manticore, Vespa, Meilisearch, Sic)}
