#!/usr/bin/env python3
"""Lists the functions that are on their own in one build of sic and weren't in an older one, by what loads and searches spend in them.

    inlined.py BEFORE AFTER DATA

The compiler may stop building a function into its callers though nobody touched either. If one that takes much is listed
here and isn't new, `@inline(always)` brings it back, and count.py tells what that's worth. One that was on its own already
and is now called from more places isn't listed. DATA is as for count.py, whose searches it asks. Both builds need their
symbols. It needs Linux and perf, which can also be named by the variable PERF.
"""
import argparse, collections, json, os, re, subprocess, tempfile, time
from bench import create, processes, start, stop
from count import YEARS, prepared

# One sample for so many instructions. Linux drops samples if there are too many in a second.
EACH = 4_000_037
SECONDS = 1.5
PERF = os.environ.get("PERF", "perf")


def short(symbol):
    """A function's name without what differs between builds."""
    name = re.sub(r"_[0-9a-f]{20,}(?=\$|$)", "", re.sub(r"\$[0-9a-f]{20,}$", "", symbol))
    return re.sub(r"^blood\$(?:([\w.]+?)_(?=\1))?", "", name)


def functions(build):
    """The size of each function."""
    lines = subprocess.run(["nm", "-S", "--defined-only", build], capture_output=True, text=True, check=True).stdout.splitlines()
    return {short(p[3]): int(p[1], 16) for p in map(str.split, lines) if len(p) == 4 and p[2] in "tT"}


def spent(server, name, data):
    """How many samples of the load and of each kind of search fell into each function."""
    plan, files, asked = prepared(name, data)
    every = os.sched_getaffinity(0)
    with tempfile.TemporaryDirectory() as folder:
        os.sched_setaffinity(0, {max(every)})
        process, client, _ = start(server, folder)
        os.sched_setaffinity(0, every - {max(every)} or every)
        create(client, plan["settings"])
        perf = subprocess.Popen([PERF, "record", "-q", "-k", "CLOCK_MONOTONIC", "-e", "instructions:u", "-c", str(EACH), "-o", folder + "/perf", "-p", str(processes(process)[-1])],
                                stderr=subprocess.DEVNULL)
        time.sleep(1)
        for file in files:
            with open(file, "rb") as body:
                task = client.ask("POST", "/indexes/docs/documents" + ("/delete-batch" if file.endswith(".delete.json") else ""), body,
                                  "application/json" if file.endswith(".json") else "application/x-ndjson")
        client.wait(task["taskUid"])
        # Joining goes on after the last task.
        time.sleep(3)
        ends = [(time.monotonic(), "load")]
        for kind, bodies in asked.items():
            route = "/indexes/docs/ask" if kind.startswith("ask") else "/indexes/docs/search"
            until = time.monotonic() + SECONDS
            while time.monotonic() < until:
                for body in bodies:
                    client.send("POST", route, json.dumps(body))
            ends.append((time.monotonic(), kind))
        perf.send_signal(2), perf.wait(), stop(process)
        lines = subprocess.run([PERF, "script", "-i", folder + "/perf", "-F", "time,ip,sym"], capture_output=True, text=True).stdout.splitlines()
    os.sched_setaffinity(0, every)
    found = {kind: collections.Counter() for _, kind in ends}
    for at, _, symbol in (line.split(None, 2) for line in lines if len(line.split(None, 2)) == 3):
        kind = next((k for end, k in ends if float(at.rstrip(":")) < end), None)
        if kind:
            found[kind][short(symbol)] += 1
    return found


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("before"), p.add_argument("after"), p.add_argument("data")
    a = p.parse_args()
    os.environ["MEILI_EXPERIMENTAL_ASK"] = "true"
    before, after = functions(a.before), functions(a.after)
    alone = after.keys() - before.keys()
    shares = collections.defaultdict(dict)
    for name in YEARS:
        for kind, samples in spent(os.path.abspath(a.after), name, a.data).items():
            total = sum(samples.values())
            print(f"{name} {kind}: {total} samples, {100 * sum(samples[f] for f in alone) / max(total, 1):.1f}% in functions that weren't on their own", flush=True)
            for f in alone & samples.keys():
                shares[f][f"{kind} ({name})"] = 100 * samples[f] / total
    print(f"{len(alone)} functions weren't on their own before. Of these, most is spent in:")
    for f, kinds in sorted(shares.items(), key=lambda x: -sum(x[1].values()))[:30]:
        most = sorted(kinds.items(), key=lambda x: -x[1])[:3]
        print(f"{max(kinds.values()):5.1f}% {after[f]:7} bytes  {f[:90]}: " + ", ".join(f"{k} {s:.1f}%" for k, s in most))


if __name__ == "__main__":
    main()
