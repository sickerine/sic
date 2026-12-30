"""Starts a throwaway Meilisearch 1.60.2 and talks to it."""
import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from engine import free_port  # noqa: E402

KEY = "a-key-for-nothing-else"


class Reference:
    def __init__(self, binary, work=None, threads=2):
        self.dir = tempfile.mkdtemp(prefix="reference-", dir=work)
        self.port = free_port()
        self.process = subprocess.Popen(
            [binary, "--db-path", self.dir + "/data", "--dump-dir", self.dir + "/dumps", "--snapshot-dir", self.dir + "/snapshots",
             "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics", "--master-key", KEY, "--max-indexing-threads", str(threads), "--experimental-allowed-ip-networks", "any"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.http = http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
        for _ in range(200):
            try:
                if self.call("GET", "/health")[0] == 200:
                    break
            except OSError:
                self.http.close()
                time.sleep(.05)
        assert self.call("GET", "/version")[1]["pkgVersion"] == "1.60.2"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.http.close()
        self.process.terminate()
        self.process.wait()
        shutil.rmtree(self.dir, ignore_errors=True)

    def call(self, method, path, body=None, exact=False):
        """The status and the answer. With `exact`, objects are lists of names and values, and floats are as they're written."""
        data = body if body is None or isinstance(body, (bytes, str)) else json.dumps(body)
        if isinstance(data, str):
            data = data.encode()
        self.http.request(method, path, data, {"Content-Type": "application/json", "Authorization": "Bearer " + KEY})
        r = self.http.getresponse()
        text = r.read()
        if not text:
            return r.status, None
        return r.status, json.loads(text, object_pairs_hook=list, parse_float=str) if exact else json.loads(text)

    def write(self, method, path, body=None):
        """Sends a change and waits until it's done."""
        status, task = self.call(method, path, body)
        assert status < 300, task
        if "taskUid" not in task:
            return task
        while True:
            task = self.call("GET", f"/tasks/{task.get('taskUid', task.get('uid'))}")[1]
            if task["status"] in ("succeeded", "failed", "canceled"):
                assert task["status"] == "succeeded", task
                return task
            time.sleep(.01)
