"""Instructions of each pasted address and where they go: pasted.py DATA NAME..."""
import collections, json, os, random, re, statistics, struct, subprocess, sys, tempfile, time
import count
from bench import create, start, stop


def leaves(value, path=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from leaves(v, f"{path}.{k}" if path else k)
    elif isinstance(value, list):
        for v in value:
            yield from leaves(v, path)
    elif value is not None:
        yield path, re.findall(r"[a-z0-9]+", str(value).lower())


def told(some, bodies):
    rows = []
    for one in some:
        places = collections.defaultdict(collections.Counter)
        for path, words in leaves(one):
            for word in words:
                places[word][path] += 1
        rows.append(places)
    for body in bodies[:4]:
        words = re.findall(r"[a-z0-9]+", body["q"].lower())[:10]
        for n in range(len(words), 1, -1):
            have = [r for r in rows if all(w in r for w in words[:n])]
            if len(have) >= 100:
                break
        print("ROWS", body["q"][:60], n, "words in", len(have), [(w, round(statistics.mean(sum(r[w].values()) for r in have), 1), round(statistics.mean(len(r[w]) for r in have), 1)) for w in words[:n]])


def main():
    data, *names = sys.argv[1:]
    print("thousands of instructions", *names)
    plan, files, asked = count.prepared("openalex", data)
    some, late = count.others("openalex", files, asked, random.Random(2))
    bodies = late["whole_pasted"][2]
    told(some, bodies)
    costs = {}
    for name in names:
        with tempfile.TemporaryDirectory() as folder:
            counter = count.opened(0 + 1, True)
            process, client, _ = start(os.path.abspath(name), folder)
            create(client, {"filterableAttributes": ["_geo"], "sortableAttributes": ["_geo"]}, "whole")
            client.wait(client.ask("POST", "/indexes/whole/documents", json.dumps(some))["taskUid"])
            time.sleep(6)
            read = lambda: struct.unpack("Q", os.read(counter, 8))[0]
            for body in bodies:
                best = None
                for _ in range(3):
                    before = read()
                    for _ in range(5):
                        client.send("POST", "/indexes/whole/search", json.dumps(body))
                    time.sleep(.1)
                    n = (read() - before) / 5000
                    best = n if best is None else min(best, n)
                costs.setdefault(body["q"], []).append(best)
            if True:
                stop(process); os.close(counter); continue
            pids, new = [process.pid], [process.pid]
            while new:
                new = [int(x) for p in new for x in subprocess.run(["pgrep", "-P", str(p)], capture_output=True, text=True).stdout.split()]
                pids += new
            perf = subprocess.Popen(["perf", "record", "-q", "-e", "instructions:u", "-c", "200000", "-o", "perf.data", "-p", ",".join(map(str, pids)), "--", "sleep", "3"])
            end = time.time() + 3
            while time.time() < end:
                for body in bodies:
                    client.send("POST", "/indexes/whole/search", json.dumps(body))
            perf.wait()
            out = subprocess.run(["perf", "report", "-i", "perf.data", "--stdio", "--no-children", "--percent-limit", "1"], capture_output=True, text=True).stdout
            print("PROFILE", name)
            print("\n".join([re.sub(r"_?[0-9a-f$]{20,}", "", l)[:150] for l in out.splitlines() if l.strip() and l[0] != "#"][:24]), flush=True)
            stop(process)
            os.close(counter)
    for q, found in costs.items():
        print("COST", "".join(f"{n:10,.0f}" for n in found), q[:70])
    print("MEAN", "".join(f"{statistics.mean(f[i] for f in costs.values()):10,.0f}" for i in range(len(names))), *names)
    print("More than that wasn't asked.")


main()
