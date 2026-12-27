"""Starting and stopping a search server."""

import http.client
import os
import socket
import subprocess
import time

# The server ends when our end of the pipe closes, however we end.
WATCHED = 'exec 3<&0; (exec >/dev/null 2>&1; read x <&3; kill -9 $$) & exec "$@" 3<&- </dev/null'


def free_port():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


def spawn(command, **options):
    return subprocess.Popen(["/bin/sh", "-c", WATCHED, "sh", *command], stdin=subprocess.PIPE, **options)


class Engine:
    """A server of its own in `folder`, listening once this returns."""

    def __init__(self, binary, folder, *options, threads=2):
        self.port = free_port()
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        command = [str(binary), "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics"]
        command += ["--db-path", f"{folder}/data", "--dump-dir", f"{folder}/dumps", "--snapshot-dir", f"{folder}/snapshots"]
        command += ["--max-indexing-threads", str(threads), *options]
        with open(f"{folder}/log", "ab") as log:
            self.process = spawn(command, stdout=log, stderr=log)
        until = time.monotonic() + 20
        while not self.healthy():
            if self.process.poll() is not None or time.monotonic() > until:
                self.stop()
                raise SystemExit(f"{binary} didn't start; {folder}/log ends with:\n" + self.log()[-2000:])
            time.sleep(0.02)

    def healthy(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            connection.request("GET", "/health")
            return connection.getresponse().status == 200
        except (OSError, http.client.HTTPException):
            return False
        finally:
            connection.close()

    def log(self):
        with open(f"{self.folder}/log", errors="replace") as log:
            return log.read()

    def stop(self):
        self.process.stdin.close()
        self.process.wait()
