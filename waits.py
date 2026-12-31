"""waits.py TOOLS DATA QUESTIONS WORK OUT NAME=PROGRAM...   ROUNDS (5) times each program in turns on the same core, for each pair of counters anew, as only few counters fit at once.
Every server is asked all searches once before anything is counted. Each count is of one search, without the client's own share."""
import ctypes, json, os, shutil, statistics, struct, sys, time
from pathlib import Path
tools, data, questions, work, out, *programs = sys.argv[1:]; sys.path[:0] = [tools, tools + "/engines"]
from bench import settle, start, stop
from cold_words import copy
from large import tied
# type and number: 0 is what every processor has, 4 what AMD calls LsDmndFillsFromSys: loads that the caches of a core didn't have, by who answered.
PAIRS = [{"instructions": (0, 1), "cycles": (0, 0)}, {"branch misses": (0, 5), "L2 misses": (0, 3)}, {"loads from L3": (4, 0x0243), "loads from memory": (4, 0x4843)}]
ROUNDS = int(os.environ.get("ROUNDS", 5)); libc = ctypes.CDLL(None, use_errno=True)
def opened(kind, event, children):
    a = struct.pack("IIQQQQQ", kind, 112, event, 0, 0, 0, children << 1 | 1 << 5 | 1 << 6) + bytes(64); c = libc.syscall(298, ctypes.create_string_buffer(a), 0, -1, -1, 0)
    if c < 0: raise OSError(ctypes.get_errno(), "no such counter")
    return c
programs = [p.split("=", 1) for p in programs]; searches = json.loads(Path(questions).read_text())["searches"]; bodies = [json.dumps(b) for _, b in searches]; work = Path(work); work.mkdir(parents=True)
os.sched_setaffinity(0, {sorted(os.sched_getaffinity(0))[0]}); read = lambda c: struct.unpack("Q", os.read(c, 8))[0]
found = {name: {e: [[] for _ in bodies] for pair in PAIRS for e in (*pair, "ms")} for name, _ in programs}; replies = {}; missing = set()
for turn in range(ROUNDS):
    for pair in PAIRS:
        for k in range(len(programs)):
            name, program = programs[(k + turn) % len(programs)]; place = work / f"{time.time_ns()}"; shutil.copytree(data, place / "data", copy_function=copy); counters = {}
            for e, (kind, event) in pair.items():
                try: counters[e] = opened(kind, event, True), opened(kind, event, False)
                except OSError: missing.add(e)
            process, client, _ = start(program, str(place), "--log-level", "ERROR"); guard = tied(process.pid); settle(process)
            try:
                for i, body in enumerate(bodies):
                    r = client.ask("POST", "/indexes/docs/search", body); r.pop("processingTimeMs", None), r.pop("requestUid", None)
                    if replies.setdefault(i, r) != r: print("ANOTHER REPLY", name, i, flush=True)
                for i in range(len(bodies))[:: -1 if turn % 2 else 1]:
                    before = {e: (read(a), read(b)) for e, (a, b) in counters.items()}; began = time.perf_counter(); client.send("POST", "/indexes/docs/search", bodies[i]); took = (time.perf_counter() - began) * 1000
                    for e, (a, b) in counters.items(): found[name][e][i].append(read(a) - before[e][0] - read(b) + before[e][1])
                    found[name]["ms"][i].append(took)
            finally: guard.kill(), guard.communicate(), stop(process), shutil.rmtree(place, ignore_errors=True); [os.close(c) for both in counters.values() for c in both]
    print(f"round {turn + 1} of {ROUNDS}", flush=True)
model = next(l.split(":")[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
Path(out).write_text(json.dumps({"processor": model, "searches": [b for _, b in searches], "programs": found}))
print(f"\n{model}, {len(bodies)} searches, {ROUNDS} rounds; not known here: {sorted(missing) or 'none'}\nsum over all searches in millions (ms: in all) by the lowest | by the median of the rounds, and against the first program")
for e in [e for pair in PAIRS for e in pair if e not in missing] + ["ms"]:
    first = None
    for name, _ in programs:
        v = [sum(f(x) for x in found[name][e]) / (1 if e == "ms" else 1e6) for f in (min, statistics.median)]; first = first or v
        print(f"{e:18} {name:12} {v[0]:12,.2f} {100 * (v[0] / first[0] - 1):+6.1f}%  | {v[1]:12,.2f} {100 * (v[1] / first[1] - 1):+6.1f}%", flush=True)
