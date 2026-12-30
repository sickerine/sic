"""Run the release binary on loopback with a fresh disposable database."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error

sys.path.append(str(Path(__file__).resolve().parent.parent))
from engine import free_port  # noqa: E402


@contextmanager
def server(binary, work, *, allow_loopback=False):
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        addr = "127.0.0.1:%d" % free_port()
        with open(Path(tmp)/"log", "w") as log:
            proc = subprocess.Popen([binary, "--http-addr", addr, "--no-analytics",
                                     "--db-path", "db", "--max-indexing-threads", "4",
                                     "--max-indexing-memory", "2GiB",
                                     *(["--experimental-allowed-ip-networks", "127.0.0.1/32"] if allow_loopback else [])], cwd=tmp, stdout=log, stderr=log)
            def call(route, body=None, method=None):
                req = urllib.request.Request("http://"+addr+route,
                    body if isinstance(body, bytes) else None if body is None else json.dumps(body).encode(),
                    {"Content-Type": "application/json"}, method=method)
                try:
                    with urllib.request.urlopen(req, timeout=60) as resp:
                        return json.load(resp)
                except urllib.error.HTTPError as error:
                    return json.load(error)
            def task(*args):
                result = call(*args)
                if "taskUid" not in result:
                    return result
                route = "/tasks/%d" % result["taskUid"]
                while True:
                    result = call(route)
                    if result["status"] not in ("enqueued", "processing"):
                        return result
                    time.sleep(.01)
            try:
                for _ in range(200):
                    if proc.poll() is not None:
                        raise RuntimeError((Path(tmp)/"log").read_text())
                    try:
                        call("/health")
                        break
                    except OSError:
                        time.sleep(.05)
                assert call("/version")["pkgVersion"] == "1.60.2"
                yield call, task, Path(tmp)/"db"
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait()
