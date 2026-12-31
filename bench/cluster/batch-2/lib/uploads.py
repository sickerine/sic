#!/usr/bin/env python3
"""What small uploads cost: papers with an abstract sent a few at a time to sic, Elasticsearch and Meilisearch.

    uploads.py papers PAPERS COUNT FILE...              writes the first COUNT papers that have an abstract
    uploads.py measure PAPERS OUT WORK CASE... --minutes M     a CASE is WAY,SIZE,CLIENTS or the same with ,2 for a second round
    uploads.py show OUT...

`seen`: a client sends its next upload once the last one can be searched (refresh=true in Elasticsearch, a finished task in the others).
`default`: it sends the next one once the last is answered, and at the end it's waited until all can be searched.

The three engines take turns within a case, each with a new server and an empty index. What counts is what the server had the processor
do and wrote to the disk, for each paper: neither depends on how fast the machine is. A run that reaches its limit of time stops
sending, and engines are compared at the largest count of papers that all three have passed. All cases of a job end within M minutes.
"""
import itertools, json, multiprocessing, os, shutil, subprocess, sys, threading, time
from engines import ALL, Http, cut, now, within

MARKS = [1000, 2500, 5000, 10_000, 25_000, 50_000, 75_000, 100_000]
WAIT = float(os.environ.get("WAIT", 300))  # seconds that an engine may take at the end until all papers can be searched
REST = float(os.environ.get("REST", 10))  # and that it's watched afterwards

LATE = float(os.environ.get("LATE", 90))


def client(engine, port, papers, places, size, which, clients, way, limit, ready, sent, out):
    """One client, in a process of its own."""
    try:
        http, took, last, mine = Http(port), [], 0, 0
        http.raw("GET", "/")
        with open(papers, "rb") as f:
            ready.wait()
            start = now()
            for at in range(which * size, len(places) - 1, clients * size):
                if now() - start > limit:
                    break
                end = min(at + size, len(places) - 1)
                f.seek(places[at])
                lines = f.read(places[end] - places[at]).splitlines(keepends=True)
                began = now()
                last = ALL[engine].send(http, lines, way) or 0
                took.append(now() - began)
                mine += len(lines)
                with sent.get_lock():
                    sent.value += len(lines)
        out.put((start, now(), took, last, mine))
    except BaseException as e:
        out.put(repr(e))


def run(name, folder, papers, places, way, size, clients, limit, over_at):
    engine = ALL[name](folder)
    spawn = multiprocessing.get_context("spawn")
    people, over = [], threading.Event()
    # Its own time, or what it takes at most, and a little for the start and for those who are late.
    within(min(over_at - now(), limit + WAIT) + REST + LATE)
    try:
        engine.start().setup()
        ready, out, sent = spawn.Barrier(clients + 1), spawn.Queue(), spawn.Value("q", 0)
        people = [spawn.Process(target=client, args=(name, engine.port, papers, places, size, i, clients, way, limit, ready, sent, out)) for i in range(clients)]
        [p.start() for p in people]
        ready.wait(120)
        before, marks = engine.look(), {}
        spent = lambda x: {k: x[k] - before[k] for k in ("instructions", "written", "cpu") if k in x} | {"disk": x["disk"]}

        def follow():
            left = MARKS[:]
            while left and not over.wait(0.05):
                if (n := sent.value) >= left[0]:
                    x = spent(engine.look())
                    while left and n >= left[0]:
                        marks[left.pop(0)] = {"papers": n, **x}
        watcher = threading.Thread(target=follow)
        watcher.start()
        told = [out.get() for _ in people]
        if wrong := [t for t in told if isinstance(t, str)]:
            raise RuntimeError(wrong[0])
        count, began = sum(t[4] for t in told), min(t[0] for t in told)
        done = engine.finish(max(t[3] for t in told), count, min(now() + WAIT, over_at))
        end = now()
        over.set(), watcher.join()
        x = spent(engine.look())
        took = sorted(ms * 1000 for t in told for ms in t[2])
        result = {"papers": count, "whole": count == len(places) - 1, "seconds": round(end - began, 1), "answered": round(max(t[1] for t in told) - began, 1),
                  "ms": [round(took[int(len(took) * q)], 2) for q in (0.5, 0.95)], **x, "marks": marks, "found": engine.found(), "done": done}
        time.sleep(REST)
        x = engine.look()
        return {**result, "rest": spent(x), **{"most_" + k: v for k, v in engine.most.items()}, "version": engine.version, "estimated": engine.shared}
    finally:
        within(0)
        over.set(), [p.kill() for p in people if p.is_alive()]
        engine.stop()


def measure(papers, out, work, cases, minutes):
    end, places = now() + minutes * 60, [0]
    with open(papers, "rb") as f:
        for line in f:
            places.append(places[-1] + len(line))
    kept = json.load(open(out)) if os.path.exists(out) else {}
    todo = []
    for n, case in enumerate(cases):
        way, size, clients, *again = case.split(",")
        names = list(ALL)
        # Who goes first changes from case to case.
        for name in names[n % 3:] + names[:n % 3]:
            todo.append((name, way, int(size), int(clients), f"{name} {way} {size} {clients}" + " again" * bool(again)))
    # Written before anything runs, so that what never ran is missed.
    kept["plan"] = [t[4] for t in todo]

    def keep():
        with open(out + ".new", "w") as f:
            json.dump(kept, f, indent=1)
        os.replace(out + ".new", out)
    keep()
    todo = [t for t in todo if "papers" not in kept.get(t[4], {})]
    print(HEAD, flush=True)
    # Two minutes are kept for each run that's still to come, or half of what each would have if that's less.
    spare, kept_free = min(60, minutes * 6), min(120, minutes * 30 / max(1, len(todo)))
    for i, (name, way, size, clients, key) in enumerate(todo):
        # A run may take what's left without that, and at most LIMIT.
        left = end - now() - kept_free * (len(todo) - i - 1) - spare
        if left < kept_free / 2:
            print(f"{key:34} NOT RUN: no time left", flush=True)
            continue
        folder = os.path.join(os.path.abspath(work), key.replace(" ", "-"))
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        try:
            kept[key] = run(name, folder, papers, places, way, size, clients, min(LIMIT, left * 0.8), now() + left)
        except Exception as e:
            kept[key] = {"failed": cut(repr(e), 1500)}
        shutil.rmtree(folder, ignore_errors=True)
        keep()
        print(row(key, kept[key]), flush=True)


LIMIT = float(os.environ.get("LIMIT", 900))
HEAD = f"{'':34}{'papers':>8}{'seconds':>9}{'ms':>8}{'M instr.':>10}{'KB wrote':>10}{'MB disk':>9}{'most':>7}{'MB mem.':>9}   (instructions and KB: for each paper, once all can be searched)"


def row(key, r):
    if "failed" in r:
        return f"{key:34} FAILED: {cut(r['failed'], 300)}"
    n = r["papers"]
    return f"{key:34}{n:8}{r['seconds']:9.1f}{r['ms'][0]:8.1f}{r.get('instructions', 0) / n / 1e6:10.2f}{r['written'] / n / 1e3:10.1f}{r['disk'] / 1e6:9.0f}{r['most_disk'] / 1e6:7.0f}{r['most_memory'] / 1e6:9.0f}" \
           + ("" if r["whole"] else "  stopped by time") + ("" if r["done"] else "  NOT ALL SEARCHABLE")


def show(files):
    runs, plan = {}, []
    for file in filter(os.path.exists, files):
        some = json.load(open(file))
        plan += some.pop("plan", [])
        runs |= some
    missing = [k for k in plan if k not in runs]
    # Of one job they stand above already, as each ended.
    if len(files) > 1:
        print(HEAD, *(row(k, r) for k, r in sorted(runs.items(), key=lambda kr: kr[0].split()[1:] + [kr[0]])), sep="\n")
    wrong, late, table, won = [] if runs else ["nothing was measured"], [], [], {"instructions": [0, 0], "written": [0, 0]}
    for key, r in runs.items():
        if "failed" in r:
            wrong.append(f"{key} failed")
        elif not r["done"]:
            late.append(f"{key} (sent {r['papers']:,}, finds {r['found']:,})")
        elif r["found"] != r["papers"]:
            wrong.append(f"{key} finds {r['found']} of {r['papers']} papers")
        if r.get("estimated") or "failed" not in r and not r.get("instructions"):
            wrong.append(f"{key}: instructions not counted throughout")
    versions = {e: sorted({r["version"] for k, r in runs.items() if k.split()[0] == e and "version" in r}) for e in ALL}
    wrong += [f"{e} in more than one version" for e, v in versions.items() if len(v) > 1]
    later, turned = {"instructions": [0, 0], "written": [0, 0]}, []
    for case in dict.fromkeys(k.split(" ", 1)[1] for k in runs):
        three = {e: runs.get(f"{e} {case}", {}) for e in ALL}
        if not all("papers" in r for r in three.values()):
            continue
        if all(r["whole"] and r["done"] for r in three.values()):
            at, by = three["sic"]["papers"], three
        elif case.startswith("seen") and (common := [m for m in map(str, MARKS) if all(m in r["marks"] for r in three.values())]):
            at, by = int(common[-1]), {e: r["marks"][common[-1]] for e, r in three.items()}
        else:
            # What was sent isn't what was worked off with `default`, so there's no fair count to compare at.
            at, by = "each its own", three
        cost = lambda e, what: by[e].get(what, 0) / by[e]["papers"]
        cells = []
        for what, unit in ("instructions", 1e6), ("written", 1e3):
            cells += [cost(e, what) / unit for e in ALL]
            for i, other in enumerate(("elasticsearch", "meilisearch")):
                ahead = isinstance(at, int) and cost("sic", what) < 0.9 * cost(other, what)
                won[what][i] += ahead
                # What an engine puts off is work too. Only where all took every paper: there both counts are of the same papers.
                if by is three and isinstance(at, int):
                    a, b = (three[e]["rest"].get(what, 0) / three[e]["papers"] for e in ("sic", other))
                    later[what][i] += a < 0.9 * b
                    if ahead != (a < 0.9 * b):
                        turned.append(f"{case} against {other}, {what}: {cost('sic', what) / unit:.2f} to {cost(other, what) / unit:.2f} at first, then {a / unit:.2f} to {b / unit:.2f}")
        table.append(f"{case:24}{at:>13}  " + "".join(f"{c:9.2f}" for c in cells[:3]) + "  " + "".join(f"{c:9.1f}" for c in cells[3:]))
    print(f"\nFor each paper, at the same count. Million instructions, then KB written:\n{'':24}{'at papers':>13}  " + (f"{'sic':>9}{'Elastic':>9}{'Meili':>9}  ") * 2, *table, sep="\n")
    fair, all_took = sum("each its own" not in line for line in table), sum(all(runs.get(f"{e} {c}", {}).get("whole") and runs[f"{e} {c}"]["done"] for e in ALL) for c in dict.fromkeys(k.split(" ", 1)[1] for k in runs))
    for what, (elastic, meili) in won.items():
        print(f"sic needs under 90% of the {what} of Elasticsearch in {elastic} of {fair} cases, of Meilisearch in {meili}")
    print(f"Counted {REST:.0f} s later, with what was put off, in the {all_took} cases where all took every paper: " + "; ".join(f"{what} {e} and {m}" for what, (e, m) in later.items()))
    if turned:
        print("THAT CHANGES WHO IS AHEAD: " + "; ".join(turned))
    print("Versions: " + ", ".join(f"{e} {' and '.join(v)}" for e, v in versions.items() if v))
    spread = [(abs(r[what] / r["papers"] / (a[what] / a["papers"]) - 1), key, what) for key, r in runs.items() if key + " again" in runs and "papers" in r
              for a in [runs[key + " again"]] if "papers" in a and a["whole"] == r["whole"] for what in ("instructions", "written") if r.get(what) and what in a]
    if spread:
        print("Second rounds differ by at most {:.1%} ({} {})".format(*max(spread)))
    if late:
        print("NOT FINISHED IN THE TIME: " + "; ".join(late))
    if missing:
        print("INCOMPLETE, these never ran to their end: " + "; ".join(missing))
    if wrong:
        print("WRONG: " + "; ".join(wrong))
    elif not missing:
        print("RIGHT: every engine that finished found all papers it was sent")
    sys.exit(1 if wrong else 3 if missing else 0)


def papers(out, count, files):
    def lines():
        for file in files:
            unpack = {"gz": ["gzip", "-dc"], "zst": ["zstd", "-dc"]}.get(file.rsplit(".", 1)[1], ["cat"])
            # From its input, since neither unpacks a link by name.
            with open(file, "rb") as packed, subprocess.Popen(unpack, stdin=packed, stdout=subprocess.PIPE) as p:
                yield from p.stdout
                p.kill()
    n = 0
    with open(out + ".part", "wb") as f:
        for line in itertools.islice((x for x in lines() if json.loads(x).get("abstract")), count):
            f.write(line)
            n += 1
    if n < count:
        raise SystemExit(f"only {n} papers with an abstract in {len(files)} files")
    os.replace(out + ".part", out)


def main(do, *rest):
    if do == "papers":
        papers(rest[0], int(rest[1]), rest[2:])
    elif do == "show":
        show(rest)
    else:
        at = rest.index("--minutes")
        measure(*rest[:3], rest[3:at], float(rest[at + 1]))


if __name__ == "__main__":
    main(*sys.argv[1:])
