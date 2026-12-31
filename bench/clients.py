"""Answers a second with 1, 16, 64 and 256 clients: does a new program cost searches anything that its base doesn't?

    clients.py FOLDER BASE NEW [--papers 200000] [--turns 5] [--seconds 2]

Made-up papers, the same each time, loaded once by BASE. Clients ask for single papers by ID, the shortest answers there are, so what
each answer costs beside its work shows there most, and for searches of two words. Clients (crawl.c) and server have processors of
their own, and no core has threads of both. BASE runs twice each turn: how far it's from itself says what a difference is worth."""
import argparse, glob, json, os, random, statistics, struct, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, HERE + "/engines"]
import bench

CLIENTS, BAR = (1, 16, 64, 256), 1.0


def places():
    """The processors for the server and for the clients: a quarter of the cores, with all their threads, is the clients'."""
    cores = {}
    for n in sorted(os.sched_getaffinity(0)):
        try:
            with open(f"/sys/devices/system/cpu/cpu{n}/topology/thread_siblings_list") as f: core = f.read().strip()
        except OSError: core = str(n)
        cores.setdefault(core, []).append(n)
    cores = list(cores.values()); cut = len(cores) - max(1, len(cores) // 4)
    if not cut: raise SystemExit("NOT STARTED: this takes at least two cores")
    return sum(cores[:cut], []), sum(cores[cut:], []), len(cores)


def papers(file, count):
    """Writes the papers and returns what's asked: 2,000 of them, at random from all, and searches for two words of a title."""
    r = random.Random(1); parts = [a + b for a in "bdfgklmnprst" for b in "aeiou"]
    words = list(dict.fromkeys("".join(r.choices(parts, k=r.randint(1, 4))) for _ in range(60000)))
    often, total = [], 0
    for n in range(len(words)): total += 1 / (n + 3); often.append(total)
    picked, searches = set(r.sample(range(count), min(2000, count))), []
    with open(file, "w") as f:
        for n in range(count):
            some = r.choices(words, cum_weights=often, k=48)
            f.write(json.dumps({"id": n, "title": " ".join(some[:8]), "abstract": " ".join(some[8:]), "year": r.randint(1950, 2025)}) + "\n")
            if n in picked: searches.append(json.dumps({"q": " ".join(r.sample(some[:8], 2)), "limit": 10, "matchingStrategy": "all"}))
    return sorted(picked), searches


def wire(method, path, body=""):
    return f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n{body}".encode()


def on(cpus, work):
    """Does something whose processes are to stay on these processors."""
    had = os.sched_getaffinity(0); os.sched_setaffinity(0, cpus)
    try: return work()
    finally: os.sched_setaffinity(0, had)


def busy(pid):
    """Seconds that a process has had a processor."""
    total = 0
    for file in glob.glob(f"/proc/{pid}/task/*/schedstat"):
        try:
            with open(file) as f: total += int(f.read().split()[0])
        except (FileNotFoundError, ProcessLookupError): pass
    return total / 1e9


def drive(folder, client, port, pid, file, count, seconds):
    x = subprocess.Popen([folder + "/crawl", str(port), str(count), ",".join(map(str, client)), file, folder + "/pages", folder + "/replies"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    def line(word):
        got = x.stdout.readline().split()
        if not got or got[0] != word: raise SystemExit("NO ANSWER: the clients ended early")
        return [float(v) for v in got[1:]]
    line("ready"); x.stdin.write(f"run 0.5 {seconds}\n"); x.stdin.flush(); line("began"); time.sleep(0.6)
    before, at = busy(pid), time.monotonic(); time.sleep(seconds - 0.2); cores = (busy(pid) - before) / (time.monotonic() - at)
    start, end, answers, full = line("done"); x.stdin.close(); x.wait()
    rate = answers / (end - start)
    return {"rate": rate, "us": cores * 1e6 / rate, "clients busy": full}


def main():
    a = argparse.ArgumentParser(); a.add_argument("folder"); a.add_argument("base"); a.add_argument("new")
    a.add_argument("--papers", type=int, default=200000); a.add_argument("--turns", type=int, default=5); a.add_argument("--seconds", type=float, default=2)
    o = a.parse_args(); folder = os.path.abspath(o.folder); os.makedirs(folder + "/store")
    server, client, cores = places(); programs = {"base": o.base, "new": o.new, "base again": o.base}
    subprocess.run([os.environ.get("BLOOD_CC", "clang"), "-O2", "-pthread", "-o", folder + "/crawl", HERE + "/crawl.c"], check=True)
    picked, searches = papers(folder + "/papers", o.papers)
    asked = {"paper": [wire("GET", f"/indexes/docs/documents/{i}") for i in picked], "search": [wire("POST", "/indexes/docs/search", s) for s in searches]}
    for kind, wires in asked.items():
        with open(f"{folder}/{kind}", "wb") as f: f.write(struct.pack("<I", len(wires)) + b"".join(struct.pack("<II", 1, len(w)) + w for w in wires))
    print(f"{o.papers} made-up papers, {cores} cores: server on {server}, clients on {client}, {o.turns} turns of {o.seconds:g} s, load {os.getloadavg()[0]:.1f}", flush=True)
    p, c, _ = on(server, lambda: bench.start(os.path.abspath(o.base), folder + "/store"))
    try:
        bench.create(c, {"searchableAttributes": ["title", "abstract"]})
        with open(folder + "/papers", "rb") as f: c.wait(c.ask("POST", "/indexes/docs/documents", f, "application/x-ndjson")["taskUid"])
        bench.settle(p, c, 90)
    finally: bench.stop(p)
    rows, first, names = [], None, list(programs)
    for turn in range(o.turns):
        for name in names[turn % 3:] + names[:turn % 3]:
            p, c, _ = on(server, lambda: bench.start(os.path.abspath(programs[name]), folder + "/store"))
            try:
                some = [c.ask("GET", f"/indexes/docs/documents/{i}") for i in picked[:100]]
                found = [c.ask("POST", "/indexes/docs/search", s) for s in searches[:100]]; some += [(r["hits"], r["estimatedTotalHits"]) for r in found]
                first = first or some
                if some != first: raise SystemExit("NO ANSWER: the two programs answer differently")
                pid = bench.processes(p)[-1]
                for kind in asked:
                    drive(folder, client, c.port, pid, f"{folder}/{kind}", 16, 0.5)  # what's read first is read from the disk
                    for n in CLIENTS: rows.append({"turn": turn, "program": name, "kind": kind, "clients": n, **drive(folder, client, c.port, pid, f"{folder}/{kind}", n, o.seconds)})
            finally: bench.stop(p)
        with open(folder + "/rows.json", "w") as f: json.dump(rows, f)
    print(f"\n{'':18}{'base':>11}{'new':>11}{'new costs':>11}{'base again':>12}   us of processor: {'base':>7}{'new':>8}   clients busy")
    over, unsure = [], []
    for kind in asked:
        for n in CLIENTS:
            at = {name: [r for r in rows if (r["program"], r["kind"], r["clients"]) == (name, kind, n)] for name in programs}
            middle = lambda name, what: statistics.median(r[what] for r in at[name])
            full = max(middle(name, "clients busy") for name in programs)
            # When the clients have no time left, more answers a second don't show, only what each takes the server.
            cost = lambda name: 100 * (middle(name, "us") / middle("base", "us") - 1 if full > 0.9 else middle("base", "rate") / middle(name, "rate") - 1)
            new, again = cost("new"), cost("base again"); where = f"{kind}, {n}"
            if n > 1:
                if abs(again) > BAR: unsure.append(where)
                elif new > BAR: over.append(where)
            print(f"{where:18}{middle('base', 'rate'):11,.0f}{middle('new', 'rate'):11,.0f}{new:+10.2f}%{again:+11.2f}%   {'':17}{middle('base', 'us'):7.1f}{middle('new', 'us'):8.1f}   {full:.2f}{' (full, so by processor time)' if full > 0.9 else ''}")
    print(f"\nMedians of {o.turns} turns. The bar is {BAR:g}% with 16, 64 and 256 clients.")
    if over: print("OVER THE BAR: " + "; ".join(over))
    if unsure: print("CAN'T SAY, the base is over the bar against itself: " + "; ".join(unsure))
    if not over and not unsure: print("WITHIN THE BAR")
    return 1 if over else 2 if unsure else 0


if __name__ == "__main__": sys.exit(main())
