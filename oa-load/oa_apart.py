"""What 43-oa-apart.sbatch and 44-oa-rest.sbatch need besides the loader.
    segments WORK                     what the manifest of the store says of each segment
    marks WORK SORTED                 the notes of the load, and whether the marks that were set before hold
    kill PID WORK TO                  kills the loader as soon as another upload comes and two or more wait, and notes which were there
    batches BENCH SIC WORK KILLED     whether sic took these one by one, by its own tasks
    rest BENCH SIC STORE MEMORY [M]   joins at rest with so much memory, or until a join has over M million papers, and writes at-rest.json
    asleep BENCH SIC STORE MEMORY     whether sic leaves every segment as it is with so much memory, as the searches need it. If not, at-rest.json has the new state, and it ends with 4"""
import calendar, glob, json, os, re, subprocess, sys, threading, time, urllib.request
from pathlib import Path
what, *given = sys.argv[1:]
def size(n): return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"
def joins(store):
    """What sic joins right now by its own notes, and how many papers the manifest gives each segment."""
    for note in glob.glob(f"{store}/data/indexes/*/joining"):
        try: now = json.loads(Path(note).read_text())["now"]; pieces = json.loads((Path(note).parent / "manifest").read_bytes()[:-8])["pieces"]
        except (OSError, ValueError, KeyError): continue
        if now and 0 not in now: yield tuple(now), {p["id"]: p["docs"] for p in pieces}
class Most(threading.Thread):
    """Looks five times a second how much memory sic holds besides files, as the loader does, and how much disk space its own folder takes, in all and in each join."""
    def __init__(self, process, store):
        super().__init__(daemon=True); from grow import Run
        self.run_, self.store, self.over, self.disk, self.joins = Run("/nowhere"), store, threading.Event(), 0, {}; self.run_.process = process; self.start()
    def folder(self):
        total = 0
        for path in (os.path.join(d, f) for d, _, fs in os.walk(f"{self.store}/data") for f in fs if f != "room"):  # With this one sic only asks for room.
            try: total += os.stat(path).st_blocks * 512
            except FileNotFoundError: pass
        return total
    def run(self):
        ended = False
        while not ended:  # At least once, however soon a join is stopped.
            try: self.run_.look()
            except OSError: pass
            held = self.folder(); self.disk = max(self.disk, held)
            for now, known in joins(self.store):
                if not set(now) <= known.keys(): continue  # It may just have ended.
                one = self.joins.setdefault(now, {"segments": len(now), "papers": sum(known[i] for i in now), "disk_bytes_before": held, "most_disk_bytes": 0}); one["most_disk_bytes"] = max(one["most_disk_bytes"], held)
            ended = self.over.wait(0.2)
    def found(self):
        self.over.set(); self.join(); memory = self.run_.high.get("memory_bytes", 0)
        if not memory or not self.disk: sys.exit("nobody saw how much memory and disk space sic took")
        return {"memory_bytes": memory, "disk_bytes": self.disk, "joins": [*self.joins.values()]}
if what == "segments":
    for path in glob.glob(f"{given[0]}/store/data/indexes/*/manifest"):
        m = json.loads(Path(path).read_bytes()[:-8]); pieces = m["pieces"]
        print(f"{m['docs']:,} papers in {len(pieces)} segments, as papers/model/learned from:", " ".join(f"{p['docs'] / 1e6:.2f}M/{p['model']}/{p.get('fitted', 0) / 1e6:.1f}" for p in pieces))
elif what == "marks":
    marks = json.loads((Path(given[0]) / "store/grow.json").read_text())["marks"]; cut = json.loads((Path(given[1]) / "plan.json").read_text())
    # As sort.py reckons: 3 million papers come first, or a quarter. Their files have more papers than any other can, but for the last.
    counts = [f["meta"]["record_count"] for f in cut["files"]]; total = sum(counts); first = -(-total // max(4, total // 3_000_000)); large = sum(n for n in counts if n > 40_000)
    before, bad, also = 0, [], []
    if not first - 40_000 <= large <= first: bad.append(f"the plan has {large / 1e6:.2f}M papers in files of more than 40,000, so it isn't the one that was meant")
    print(f"{first / 1e6:.2f}M papers come first\n  papers   cpu s  since  segments models  without  last taken at  tried of large    known  start  idle  longest  what")
    for m in marks:
        n = m["documents"]; line = f"{n / 1e6:7.2f}M {m['cpu_seconds']:7,.0f} {m['cpu_seconds'] - before:6,.0f} {m['segments']:9} "; before = m["cpu_seconds"]
        if m["what"] in ("at rest", "not at rest"): print(line + " " * 73 + m["what"]); continue
        print(line + f"{m['models']:6} {m['without_model'] / 1e6:7.2f}M {m['trained_for'] / 1e6:13.2f}M {m['tried'] / 1e6:6.2f} of {m['in_large'] / 1e6:5.2f}M {m['as_of'] / 1e6:6.2f}M {m['starts']:5} "
              f"{m['idle_seconds']:>6} {m['longest_idle']:>7}  {m['what']}" + (f", papers gathered in {m['gathered_seconds']} s" if "gathered_seconds" in m else ""))
        # The first model comes with the first upload, the second one before all mixed papers are there. After that there should be no other.
        # What was packed with the first one may stay that way, if its segment is too large for the joins that follow. Both are from papers of all kinds.
        if m["trained_for"] > first: bad.append(f"at {n / 1e6:.1f}M the last model was taken at {m['trained_for'] / 1e6:.2f}M")
        if m["as_of"] > first and not m["models"]: bad.append(f"no model at {n / 1e6:.1f}M")
        if m["as_of"] > first and m["models"] > 1: also.append(f"{m['models']} at {n / 1e6:.1f}M")
        if m["as_of"] > first and m["without_model"]: bad.append(f"{m['without_model']:,} papers without a model at {n / 1e6:.1f}M")
        if m["tried"] > first: bad.append(f"learned from {m['tried'] / 1e6:.2f}M at {n / 1e6:.1f}M")
    ready = next(m for m in reversed(marks) if m["what"] == "all can be searched"); idle = sum(m.get("idle_seconds", 0) for m in marks); late = max(m["documents"] - m["as_of"] for m in marks if "as_of" in m)
    print("NO MODEL TAKEN AFTER THE FIRST PAPERS, until all can be searched: " + (f"yes; the last one at {ready['trained_for'] / 1e6:.2f}M" if not bad else "NO: " + "; ".join(bad)))
    print("AT MOST ONE MODEL AT EVERY NOTE after the first papers: " + ("yes" if not also else f"no, but that's no fault as long as the line above says yes: {', '.join(also)}. Some papers kept the first one of all kinds"))
    print(f"the notes go by the store's manifest, which was at most {late:,} papers behind")
    print(f"processor time until all can be searched: {ready['cpu_seconds']:,.0f} s, {ready['cpu_seconds'] / ready['documents'] * 1e6:.0f} a million papers; the first try took 19,962 for 90.4 million, 221 a million, and about 128 is expected of 93 million in one pass. Each kill hides up to 2 s")
    most = json.loads((Path(given[0]) / "store/grow.json").read_text())["most"]
    print(f"the most until all can be searched: {size(most['memory_bytes'])} of memory besides files, {size(most['disk_bytes'])} in sic's folder, {most['segments']} segments")
    print("the most in sic's folder up to each note: " + ", ".join(f"{m['documents'] / 1e6:.2f}M {size(m['most'].get('disk_bytes', 0))}" for m in marks))
    print(f"nothing to do for {idle:.0f} of {ready['seconds']:,.0f} s, at most {max(m.get('longest_idle', 0) for m in marks):.1f} s at once, without what a kill -9 cut off; the 93M before had 877 of 4,406 s and 185 a million")
    sys.exit(bool(bad))
elif what == "kill":
    pid, work, to = int(given[0]), str(Path(given[1]).resolve()), given[2]; end, before, port = time.time() + 300, None, None
    while time.time() < end:
        if not Path(f"/proc/{pid}").exists(): sys.exit("the loader ended by itself before the kill")
        try:
            port = port or next(int(c[c.index("--http-addr") + 1].rsplit(":", 1)[1]) for f in glob.glob("/proc/[0-9]*/cmdline") for c in [Path(f).read_bytes().decode(errors="replace").split("\0")] if f"{work}/store/data" in c and "--http-addr" in c)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/tasks?statuses=enqueued,processing&types=documentAdditionOrUpdate&limit=5", timeout=5) as f: open_ones = json.load(f)["results"]
        except (OSError, StopIteration, ValueError, IndexError): continue
        # Right when another one has come, so that none is about to end.
        there = sorted((t["uid"], t["customMetadata"], t["status"]) for t in open_ones)
        if len(there) > 2 and there[0][2] == "processing" and before is not None and len(there) > len(before):
            os.kill(pid, 9); Path(to).write_text(json.dumps({"at": time.time(), "names": [t[1] for t in there]})); print("killed while sic worked on", there[0][1], "and these waited:", *[t[1] for t in there[1:]]); sys.exit()
        before = there; time.sleep(0.01)
    sys.exit("never saw two uploads wait behind another")
elif what == "batches":
    bench, server, work, killed = given; sys.path.insert(0, bench); from bench import start, stop
    # With so little memory sic finds hardly anything to join. The store was copied before.
    killed = json.loads(Path(killed).read_text()); process, client, _ = start(server, f"{work}/store", "--max-indexing-memory", "256MiB")
    try: tasks = client.ask("GET", "/tasks?indexUids=docs&types=documentAdditionOrUpdate&limit=1000000")["results"]
    finally: stop(process)
    since = lambda t: calendar.timegm(time.strptime(t[:19], "%Y-%m-%dT%H:%M:%S")) + float("0" + t[19:].rstrip("Z")) - killed["at"]; there = [t for n in killed["names"] for t in tasks if t["customMetadata"] == n]; bad = []
    names, batches = [t["customMetadata"] for t in tasks], {t["batchUid"] for t in tasks}
    if len(set(names)) != len(names): bad.append(f"{len(names) - len(set(names))} uploads were sent twice")
    if len(batches) != len(tasks): bad.append(f"{len(tasks)} uploads in only {len(batches)} batches")
    for t in there: print(f"{t['customMetadata']} came {since(t['enqueuedAt']):.2f} s from the kill, was begun at {since(t['startedAt']):.2f} and done at {since(t['finishedAt']):.2f}")
    # sic writes down no beginning, so one that was begun before the kill was done before sic ended too.
    there = [t for t in there if since(t["startedAt"]) > 0 > since(t["enqueuedAt"])]
    if len(there) < 2: bad.append("fewer than two were waiting when sic started again, so this kill proves nothing")
    print("those that waited when sic started again:", ", ".join(f"{t['customMetadata']} with {t['details']['indexedDocuments']:,} papers in batch {t['batchUid']}" for t in there))
    print(f"THE {len(there)} THAT WAITED ARE {len(there)} BATCHES: " + (f"yes, and all {len(tasks):,} uploads have one of their own" if not bad else "NO: " + "; ".join(bad))); sys.exit(bool(bad))
elif what in ("rest", "asleep"):
    bench, server, store, memory = given[:4]; most = float(given[4]) * 1e6 if len(given) > 4 else 0; sys.path.insert(0, bench); from all_papers import in_manifest; from bench import disk, settle, start, stop, to_merge
    began, stopped = time.time(), ""; process, client, _ = start(server, store, "--max-indexing-memory", memory); high = Most(process, store)
    try:
        if what == "asleep":
            settle(process, client); left = to_merge(client)
        elif not most: settle(process, client); left = to_merge(client)
        else:
            # sic notes which segments it's joining. The first joins are of neighbours up to the memory's limit; what comes after them has five times as many papers.
            seen, unknown, asked, left = {}, {}, time.time(), 0
            while not stopped:
                time.sleep(0.01)
                if process.poll() is not None: sys.exit("sic ended by itself")
                if time.time() - asked > 5:
                    asked = time.time()
                    if not to_merge(client): sys.exit(f"at rest without a large join, after joins of {list(seen.values())} papers")
                for now, known in joins(store):
                    if not set(now) <= known.keys():  # The join may just have ended.
                        if time.time() - unknown.setdefault(now, time.time()) > 20: sys.exit("the manifest doesn't know what is joined, so nobody can tell how large it is")
                        continue
                    papers = sum(known[i] for i in now); seen[now] = papers
                    if papers > most: stopped = f"stopped before a join of {papers / 1e6:.1f}M papers and after {len(seen) - 1} others of at most {max([*seen.values()][:-1], default=0) / 1e6:.1f}M"
        count = client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"]; high = high.found()
    finally: stop(process)
    if left: sys.exit(f"{left} bytes are still to be joined with {memory}")
    known = in_manifest(Path(store)); files = sorted(os.path.basename(f) for f in glob.glob(f"{store}/data/indexes/*/*.seg")); segments = len(files)
    print(f"{what} with {memory}: {segments} segments, {count:,} papers, {size(disk(store))}, {known['models']} models, the last one taken at {known['trained_for'] / 1e6:.2f}M, after {time.time() - began:.0f} s {stopped}")
    print(f"the most while sic {'joined' if what == 'rest' else 'ran'}: {size(high['memory_bytes'])} of memory besides files, {size(high['disk_bytes'])} in its folder")
    for j in sorted(high["joins"], key=lambda j: -j["papers"])[:12]: print(f"  a join of {j['papers'] / 1e6:.2f}M papers from {j['segments']} segments: {size(j['disk_bytes_before'])} in the folder when it was first seen, at most {size(j['most_disk_bytes'])}")
    # What sic learns at rest has all papers. A model from between is one of a few subjects, taken in the last uploads, which no note of the load has.
    if 3_100_000 < known["trained_for"] < count: print(f"NO: THE LAST MODEL WAS TAKEN AFTER THE FIRST PAPERS, at {known['trained_for'] / 1e6:.2f}M")
    now = {"documents": count, "segments": segments, "bytes": disk(store), "written by": Path(server).name, "files": files, **known}; saved = Path(store, "at-rest.json")
    if what == "rest": saved.write_text(json.dumps({**now, "most": high})); sys.exit()
    if not saved.exists(): print("there's no at-rest.json, so nobody knows how it was"); sys.exit(3)
    before = json.loads(saved.read_text())
    if before.get("files") != files: saved.write_text(json.dumps({**before, **now})); print(f"sic wrote segments anew: there were {before['segments']}, now there are {segments}"); sys.exit(4)
