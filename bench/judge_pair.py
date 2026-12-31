#!/usr/bin/env python3
"""Compare two /ask walks on one EPYC core, same segments, one warm pass and six alternating rounds.
Usage: python3 judge-pair.py BASE TRIAL STORE OUT.json
The smoke option exercises both builds on a small PC store with portable counters only.
"""
import argparse, ctypes, hashlib, json, os, signal, struct, subprocess, sys, tempfile, time
from contextlib import ExitStack
from pathlib import Path
sys.path.insert(0,str(Path.cwd() / 'bench'))
from bench import processes, start, stop

sys.path.insert(0, str(Path.cwd() / "conformance/versions"))
from common import copy

# Linux perf amdzen3 and amdzen4, l2_cache_req_stat and ls_dmnd_fills_from_sys.
# 0243 includes other L2 in this CCX. 4843 includes near and far DRAM or MMIO.
CORE = {"instructions": (0, 1), "cycles": (0, 0), "branch misses": (0, 5)}
LOADS = {"cycles": CORE["cycles"], "local CCX fills": (4, 0x0243), "memory fills": (4, 0x4843)}
ASK = "/indexes/docs/ask"


def threads(process):
    return sorted(int(t) for pid in processes(process) for t in os.listdir(f"/proc/{pid}/task"))


def counters(stack, tids, events):
    """A user-mode counter group per server thread. Reject multiplexed counts."""
    libc = ctypes.CDLL(None, use_errno=True)
    groups = []
    for tid in tids:
        leader = -1
        for typ, code in events.values():
            # PERF_FORMAT_GROUP | TOTAL_TIME_ENABLED | TOTAL_TIME_RUNNING, exclude kernel and hypervisor.
            attr = struct.pack("IIQQQQQ", typ, 112, code, 0, 0, 11, 96) + bytes(64)
            fd = libc.syscall(298, ctypes.create_string_buffer(attr), tid, -1, leader, 0)
            if fd < 0:
                raise OSError(ctypes.get_errno(), f"perf_event_open tid {tid}, event {typ}/{code:#x}")
            stack.callback(os.close, fd)
            if leader < 0:
                leader = fd
                groups.append(fd)
    layout = struct.Struct("Q" * (3 + len(events)))

    def read():
        totals = [0] * len(events)
        for fd in groups:
            n, enabled, running, *values = layout.unpack(os.read(fd, layout.size))
            if n != len(events) or enabled != running:
                raise RuntimeError(f"counter group incomplete or multiplexed: {n} events, {running}/{enabled}")
            for i, x in enumerate(values):
                totals[i] += x
        return totals
    return read


def faults(process):
    return sum(int(Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[9]) for p in processes(process))


def digest(data):
    body = json.loads(data)
    if "hits" not in body or "estimatedTotalHits" not in body:
        sys.exit(f"Missing hits or total: {str(body)[:120]}")
    for key in ("processingTimeMs", "requestUid"):
        body.pop(key, None)
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def prepare(stack, server, store, core, smoke, directory):
    folder = stack.enter_context(tempfile.TemporaryDirectory(dir=directory))
    copy(store, folder + "/data")
    os.sched_setaffinity(0, {core})
    process, client, _ = start(str(server.resolve()), folder, "--experimental-ask", "--log-level", "ERROR")
    stack.callback(stop, process)
    settings = dict(searchCutoffMs=60000, pagination=None)
    client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(settings))["taskUid"])
    current = client.ask("GET", "/indexes/docs/settings")
    stats = client.ask("GET", "/indexes/docs/stats")
    if stats["isIndexing"] or current["pagination"]["maxTotalHits"] != 1000 or current["searchCutoffMs"] != 60000:
        sys.exit("Store busy or settings did not take")
    if not smoke and stats["numberOfDocuments"] != 10300310:
        sys.exit("Expected the 10,300,310-paper race store")
    info = dict(version=subprocess.check_output([str(server.resolve()), "--version"], text=True),
                papers=stats["numberOfDocuments"], fields=current["searchableAttributes"])
    return process, client, info


def cpu_ticks(process):
    ticks = 0
    for pid in processes(process):            # bench.processes: the server's pids
        try:
            fields = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
            ticks += int(fields[11]) + int(fields[12])   # utime + stime, all threads
        except (OSError, ValueError, IndexError):
            pass
    return ticks

def idle(process, most=90):
    began, quiet, last = time.time(), 0, cpu_ticks(process)
    while quiet < 3 and time.time() - began < most:
        time.sleep(1)
        now = cpu_ticks(process)
        quiet = quiet + 1 if now - last <= 2 else 0
        last = now
    return time.time() - began

def measure(args, store, stack):
    cpus = sorted(os.sched_getaffinity(0))
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    if os.uname().machine != "x86_64" or not args.smoke and "EPYC" not in cpu:
        sys.exit("Expected x86-64 EPYC")
    questions = json.loads(Path("bench/ask_judged.json").read_text())
    if len(questions) != 200:
        sys.exit("Need the 200 judged questions")
    directory = args.out.parent if args.smoke else store.parent
    clients = [prepare(stack, exe, store, cpus[0], args.smoke, directory) for exe in (args.base, args.trial)]
    os.sched_setaffinity(0, {cpus[-1]})
    data = dict(processor=cpu, server_cpu=cpus[0], client_cpu=cpus[-1], programs=[v for _, _, v in clients],
                questions=questions, rounds=[], reference={}, smoke=args.smoke)
    requests = {kind: [json.dumps(dict(q=q, wordForms=False, limit=10, **extra)) for q in questions]
                for kind, extra in [("full", {}), ("bare", dict(attributesToRetrieve=[])), ("scores", dict(showRankingScore=True))]}
    time.sleep(5)
    # Verify scores and the full records separately from the measured requests.
    for kind, bodies in requests.items():
        for side, (_, client, _) in enumerate(clients):
            answers = [digest(client.send("POST", ASK, body)) for body in bodies]
            if not side:
                data["reference"][kind] = answers
            elif answers != data["reference"][kind]:
                sys.exit(f"{kind} replies differ at {[i for i, a in enumerate(answers) if a != data['reference'][kind][i]]}")
    print("Equal warm replies", data["programs"], flush=True)
    for proc,_,_ in clients:
        if idle(proc) >= 90:
            sys.exit("Server still busy")
    # Leave a hardware slot spare for the watchdog. Count cycles in both passes.
    passes = [CORE] if args.smoke else [{**CORE, "L2 data misses": (4, 0x0864)}, LOADS]
    for bank, events in enumerate(passes):
        with ExitStack() as counters_open:
            readers = []
            for proc, _, _ in clients:
                tids = threads(proc)
                readers.append((tids, counters(counters_open, tids, events)))
            for turn in range(1 if args.smoke else 6):
                for variant in range(2):
                    kind = ("full", "bare")[(turn + variant) % 2]
                    for order in range(2):
                        side = (order + bank + turn) % 2
                        proc, client, _ = clients[side]
                        tids, read = readers[side]
                        values = {key: [] for key in events}
                        pages = faults(proc)
                        for i, body in enumerate(requests[kind]):
                            before = read()
                            reply = client.send("POST", ASK, body)
                            after = read()
                            for key, a, b in zip(events, before, after):
                                values[key].append(b - a)
                            if digest(reply) != data["reference"][kind][i]:
                                sys.exit(f"Reply changed at {bank}/{turn}/{kind}/{side}/{i}")
                        if threads(proc) != tids or not all(sum(col) > 0 for col in values.values()):
                            sys.exit("Thread set changed or counter inactive")
                        major = faults(proc) - pages
                        data["rounds"].append(dict(bank=bank, turn=turn, kind=kind, side=side, faults=major, counts=values))
                        temp = args.out.with_suffix(".partial")
                        temp.write_text(json.dumps(data))
                        temp.replace(args.out)
                        print(bank, turn, kind, side, "faults", major, {k: sum(v) for k, v in values.items()}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "trial", "store", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    store = args.store.resolve()
    if (store / "data").is_dir() and not (store / "VERSION").exists():
        store /= "data"
    if not (store / "indexes").is_dir():
        sys.exit("Supply the server database directory")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("Stopped"))
    signal.signal(signal.SIGALRM, lambda *_: sys.exit("Exceeded 18 minutes"))
    with ExitStack() as stack:
        signal.alarm(1080)
        try:
            measure(args, store, stack)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
