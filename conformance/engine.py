"""Starting and stopping a search server."""

import functools
import http.client
import os
import random
import socket
import subprocess
import threading
import time

# The server ends when our end of the pipe closes, however we end.
WATCHED = 'exec 3<&0; (exec >/dev/null 2>&1; read x <&3; kill -9 $$) & exec "$@" 3<&- </dev/null'


# Ports below those that the system gives to connections, in blocks of a hundred. Each process holds one by its first port.
BLOCKS, BLOCK = range(10_000, 32_000, 100), 100
mine, taking = {}, threading.Lock()


def free_port():
    """A port that nobody else takes before the server does, or after it was killed: other processes that ask here have other blocks."""
    with taking:
        if mine.get("process") != os.getpid():
            for first in random.sample(BLOCKS, len(BLOCKS)):
                held = socket.socket()
                try:
                    held.bind(("127.0.0.1", first))
                    break
                except OSError:
                    held.close()
            else:
                raise SystemExit("no block of ports is free")
            mine.update(process=os.getpid(), held=held, first=first, last=0)
        for _ in range(1, BLOCK):
            mine["last"] = mine["last"] % (BLOCK - 1) + 1
            with socket.socket() as free:
                # Connections of a server that has ended don't matter, one that listens does.
                free.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    free.bind(("127.0.0.1", mine["first"] + mine["last"]))
                    return free.getsockname()[1]
                except OSError:
                    pass
        raise SystemExit("all ports of our block are taken")


@functools.lru_cache(None)
def matching(binary):
    """Run comparisons in Meilisearch mode when the binary offers it."""
    help_text = subprocess.run([str(binary), "--help"], capture_output=True, timeout=10).stdout
    return ["--search-mode=meilisearch"] if b"--search-mode" in help_text else []


def spawn(command, **options):
    return subprocess.Popen(["/bin/sh", "-c", WATCHED, "sh", command[0], *matching(command[0]), *command[1:]], stdin=subprocess.PIPE, **options)


def breakdown(log):
    """The part of a log about the last breakdown, or its end."""
    at = log.rfind("\n  #0 ")
    return log[max(0, at - 5000) : at + 4000] if at >= 0 else log[-2000:]


class Engine:
    """A server of its own in `folder`, listening once this returns."""

    # How many seconds a start may take.
    START = 20

    def __init__(self, binary, folder, *options, port=None):
        self.port = port or free_port()
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        command = [str(binary), "--http-addr", f"127.0.0.1:{self.port}", "--no-analytics"]
        command += ["--db-path", f"{folder}/data", "--dump-dir", f"{folder}/dumps", "--snapshot-dir", f"{folder}/snapshots"]
        # Two threads load, so that many servers can run side by side. Whoever measures loads has to say how many.
        command += [*([] if "--max-indexing-threads" in options else ["--max-indexing-threads", "2"]), *options]
        with open(f"{folder}/log", "ab") as log:
            self.process = spawn(command, stdout=log, stderr=log)
        until = time.monotonic() + self.START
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

    def breakdown(self):
        """What it wrote when it last broke down, or last of all."""
        return breakdown(self.log())

    def log(self):
        with open(f"{self.folder}/log", errors="replace") as log:
            return log.read()

    def stop(self):
        self.process.stdin.close()
        self.process.wait()
