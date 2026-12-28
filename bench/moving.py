#!/usr/bin/env python3
"""Measures moving from Meilisearch to sic: a start from a dump, in both, and sending sic the same documents instead.

    moving.py MEILISEARCH SIC DATA DUMP [--files N] [--rounds N] [--only WAY...] [--folder DIR] [--out FILE]

DATA is the folder with the files of the set `openalex` in bench.py. If there's no DUMP yet, Meilisearch gets the
documents and makes it, which is measured too. The ways take turns. Time counts until the first answer, for documents
that are sent until the last can be found, and `settled` until nothing is left to merge. Memory is the most held at once,
with and without parts of files, and disk the most taken at once, with what is unpacked but without the dump.
"""
import argparse, glob, json, os, shutil, statistics, tempfile, threading, time

import bench


class Watch:
    """The most memory and disk that a server has taken."""

    def __init__(self, folder, sample=None):
        self.sample = sample
        self.folder, self.process, self.own, self.memory, self.disk, self.over = folder, None, 0, 0, 0, False
        self.thread = threading.Thread(target=self.look, daemon=True)
        self.thread.start()

    def look(self):
        while not self.over:
            own = memory = 0
            for pid in bench.processes(self.process) if self.process else []:
                try:
                    with open(f"/proc/{pid}/status") as f:
                        held = dict(line.split(":", 1) for line in f)
                    own, memory = own + int(held["RssAnon"].split()[0]) * 1024, memory + int(held["VmRSS"].split()[0]) * 1024
                except (OSError, KeyError):
                    pass
            self.own, self.memory = max(self.own, own), max(self.memory, memory)
            self.disk = max(self.disk, taken(self.folder))
            if self.sample:
                self.sample()
            time.sleep(0.1)

    def end(self):
        self.over = True
        self.thread.join()


def taken(folder):
    total = 0
    for at, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.stat(os.path.join(at, name)).st_blocks * 512
            except FileNotFoundError:
                pass
    return total


def run(server, folder, files, dump, make=None):
    """One start in an empty folder, from the dump or with the documents sent to it. Can `make` a dump at its end."""
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder + "/tmp")
    os.environ["TMPDIR"] = folder + "/tmp"
    popen, watch = bench.subprocess.Popen, Watch(folder)

    def started(*args, **more):
        watch.process = popen(*args, **more)
        return watch.process

    # The first look at a start from a dump has to come before it answers.
    bench.subprocess.Popen = started
    began = bench.clock()
    try:
        process, client, _ = bench.start(server, folder, *(["--import-dump", dump] if dump else []))
    finally:
        bench.subprocess.Popen = popen
    if not dump:
        bench.create(client, bench.SETS["openalex"]["settings"])
        began = bench.clock()
        for file in files:
            with open(file, "rb") as body:
                last = client.ask("POST", "/indexes/docs/documents", body, "application/x-ndjson")
        client.wait(last["taskUid"])
    found = {"seconds": round(bench.clock() - began, 2)}
    found["settled"] = round(max(bench.settle(process, client) - began, found["seconds"]), 2)
    watch.end()
    found |= {"documents": client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"], "cpu": round(bench.used(process), 1),
              "memory": watch.memory, "own": watch.own, "disk": watch.disk, "after": bench.disk(folder)}
    if make:
        began = bench.clock()
        client.wait(client.ask("POST", "/dumps")["taskUid"])
        found["dump_seconds"] = round(bench.clock() - began, 2)
        shutil.move(glob.glob(folder + "/dumps/*.dump")[0], make)
        found["dump"] = os.path.getsize(make)
    bench.stop(process)
    shutil.rmtree(folder)
    return found


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("meilisearch", type=os.path.abspath), p.add_argument("sic", type=os.path.abspath), p.add_argument("data"), p.add_argument("dump", type=os.path.abspath)
    p.add_argument("--files", type=int, default=10), p.add_argument("--rounds", type=int, default=3), p.add_argument("--only", nargs="*")
    p.add_argument("--folder"), p.add_argument("--out")
    a = p.parse_args()
    files, folder = sorted(glob.glob(a.data + "/*.ndjson"))[: a.files], tempfile.mkdtemp(dir=a.folder)

    def note(way, found):
        print(way, json.dumps(found), flush=True)
        if a.out:
            with open(a.out, "a") as f:
                f.write(json.dumps({"way": way, **found}) + "\n")

    try:
        if not os.path.exists(a.dump):
            note("Meilisearch, sent", run(a.meilisearch, folder + "/it", files, None, a.dump))
        ways = {"sic, from the dump": (a.sic, a.dump), "sic, sent": (a.sic, None), "Meilisearch, from the dump": (a.meilisearch, a.dump)}
        every = {way: [] for way in ways if not a.only or way in a.only}
        for _ in range(a.rounds):
            for way, rounds in every.items():
                rounds.append(run(ways[way][0], folder + "/it", files, ways[way][1]))
                note(way, rounds[-1])
        for way, rounds in every.items():
            if rounds:
                print(f"{way}, the middle of {len(rounds)}:", json.dumps({k: statistics.median(x[k] for x in rounds) for k in rounds[0]}))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
