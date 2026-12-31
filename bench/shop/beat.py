"""Whole-product publication on a fresh copy of the shop for each schedule."""
import array, pickle, concurrent.futures as cf, json, math, os, random, signal, sys, threading, time
import race
from pathlib import Path
from race import Http, make, now, quiet, say, start, wait_until, Watch
name, store, data, out = sys.argv[1:]; N = int(os.getenv("PRODUCTS", 2_000_000)); SECONDS = int(os.getenv("SECONDS", 60)); DRAIN = int(os.getenv("DRAIN", 90)); SIZE = int(os.getenv("SIZE", 300))
RATE, SLOWER = int(os.getenv("RATE", 2000)), int(os.getenv("SLOWER", 500)); KINDS = os.getenv("KINDS", "price label text field whole delete").split()
AGAIN = int(os.getenv("AGAIN", 0))  # which time this is on a store that an earlier run has loaded: other products, and none that was looked for before
KEPT = min(20_000, N // 5); engine = make(name, store); local = threading.local(); r = random.Random(50 + AGAIN)
ids, at_byte, price, over = [], array.array("Q"), array.array("d"), {}; marks = 0; offered, gone, priced, where = [], set(), [], {}; marks = 1000 * AGAIN; file = open(f"{data}/products-{N}.ndjson", "rb")
def client():
    if not hasattr(local, "http"): local.http = Http(engine.port, engine.headers)
    return local.http
def at(s, p): return round(1000 * s[min(len(s) - 1, math.ceil(p * len(s)) - 1)], 1) if s else None
def times(xs): s = sorted(xs); return dict(n=len(s), p50=at(s, .5), p99=at(s, .99), longest=at(s, 1))
def found(term): return [h["id"] for h in client().ask("POST", "/indexes/docs/search", {"q": f'"{term}"', "matchingStrategy": "all", "limit": 2, "attributesToRetrieve": ["id"]})["hits"]]
def both(): return [time.clock_gettime(time.CLOCK_MONOTONIC_RAW), time.clock_gettime(time.CLOCK_MONOTONIC), time.time()]
def old(k): file.seek(at_byte[k]); return json.loads(file.readline())
def product(k): d = old(k); d["id"] = ids[k]; d["price"] = price[k]; d.update(over.get(k, {})); return d
def files_of(kind,n,every):
    # Match the original shop's random draws, including selection of the probed row.
    global marks
    files,probes=[],[]
    for i in range(n):
        x=r.sample(range(N-KEPT),1)[0]
        if i%every==0:
            marks+=1
            x=N-marks
            r.randrange(1)
        changed.setdefault(x,price[x])
        if i%every==0:
            price[x]=1_100_000_000+marks+.25
            probes.append(dict(file=i,row=x,id=ids[x],term=price[x],vanish=False))
        else:
            price[x]=round(max(.49,price[x]*r.uniform(.8,1.25)),2)
        files.append(json.dumps(product(x),ensure_ascii=False).encode())
    return files,probes
changed={}
class TimedWatch(Watch):
    def look(self,files=False,*,pages=False):
        t=time.monotonic_ns()
        result=super().look(files,pages=pages)
        with open(out+(".watch" if pages else ".status"),"a") as f:
            print(t,time.monotonic_ns(),file=f)
        return result
def step(kind, rate, questions, pages):
    n = max(1, SECONDS * rate // SIZE); files, probes = files_of(kind, n, max(1, math.ceil(rate / SIZE / 20)))
    # A separate generator preserves the product sequence.
    jitter=random.Random(124587)
    times_due=[(i+(jitter.random() if os.getenv("UNEVEN")=="1" else 0))*SIZE/rate for i in range(n)]
    for p in probes: p["due"] = times_due[p["file"]]
    quiet(engine, 60); sent, looked = [], []; watch = TimedWatch(engine); clocks = [both()]
    def send(j):
        for u in range(j, n, 64):
            due = times_due[u]; wait_until(origin + due); a = now() - origin
            uid = client().ask("POST", "/indexes/docs/documents", files[u], "application/x-ndjson")["taskUid"]
            sent.append((u, due, a, now() - origin, uid))
    def search(j):
        for i in range(j, SECONDS * 100, 8):
            wait_until(origin + i / 100); a = now() - origin; engine.search(client(), questions[i % len(questions)]); looked.append((i / 100, a, now() - origin))
    def follow():
        for p in probes:
            wait_until(origin + p["due"])
            p["asked"] = now() - origin
            while bool(got := found(p["term"])) == p["vanish"]:
                p["asked"] = now() - origin
                p["miss"] = now() - origin
                if p["miss"] > SECONDS + DRAIN: return
            p["seen"] = now() - origin; assert got == ([] if p["vanish"] else [p["id"]]), (p, got)
    import hashlib
    Path(out+".body-hash").write_text(hashlib.sha256(b"\n".join(files)).hexdigest())
    if pages.mode=="base" and "01-even" in out:
        import re,csv
        with open(out+".sizes","w") as z:
            writer=csv.writer(z)
            writer.writerow(["file","size","terms","distinct","locale"])
            for i,body in enumerate(files):
                doc=json.loads(body)
                words=re.findall(r"\w+", " ".join(v for v in doc.values() if type(v)==str).casefold())
                writer.writerow([i,len(body),len(words),len(set(words)),doc["locale"]])
    origin = now() + 2; kids = []
    for c in range(4):
        path = f"{out}.sent-{rate}-{c}"; pid = os.fork()
        if pid == 0:
            code = 1
            try:
                with cf.ThreadPoolExecutor(16) as pool:
                    for j in [pool.submit(send, c + 4 * i) for i in range(16)]: j.result()
                with open(path, "wb") as f: pickle.dump(sent, f)
                code = 0
            except BaseException as e: print("sender", repr(e), file=sys.stderr, flush=True)
            os._exit(code)
        kids.append((pid, path))
    looks = f"{out}.looks-{rate}"; looker = os.fork()
    if looker == 0:
        code = 1
        try:
            local.__dict__.clear(); follow()
            with open(looks, "wb") as f: pickle.dump(probes, f)
            code = 0
        except BaseException as e: print("looker", repr(e), file=sys.stderr, flush=True)
        os._exit(code)
    from beat_sample import sample_worker
    stop_sampling=sample_worker(engine.folder,out)
    observe=pages.time_it(origin,now,engine.folder)
    import beat_usage as usage
    finish_usage=usage.begin(engine.process.pid,out)
    with cf.ThreadPoolExecutor(13) as pool:
        jobs = [pool.submit(search, j) for j in range(8)]
        wait_until(origin + SECONDS); left = engine.waiting(client())
        for j in jobs: j.result()
    assert os.waitpid(looker, 0)[1] == 0, "the looker failed"; probes[:] = pickle.load(open(looks, "rb"))
    for pid, path in kids: assert os.waitpid(pid, 0)[1] == 0, "a sender failed"; sent += pickle.load(open(path, "rb"))
    assert len(sent)==n and len(looked)==n
    while engine.waiting(engine.http) and now() - origin < SECONDS + DRAIN: time.sleep(.02)
    observe.join()
    stop_sampling()
    finish_usage()
    clocks.append(both()); through = now() - origin; left_over = engine.waiting(engine.http); used = watch.result(); a, b = sum(map(len, files)) if kind != "delete" else 0, len(probes) // 3
    took = [p["seen"] - p["due"] for p in probes if "seen" in p]
    say(kind=kind, rate=rate, file=SIZE, visible_ms=times(took), over_50=sum(1 for p in probes if p.get("seen", math.inf) - p["due"] > .05), never=len(probes) - len(took), first_third_ms=times(took[:b]), last_third_ms=times(took[-b:]),
        vanished_ms=times(p["seen"] - p["due"] for p in probes if p["vanish"] and "seen" in p), tasks_left_at_end=left, through_s=round(through, 1), of_s=SECONDS, sent_late_ms=times(x[2] - x[1] for x in sent), answered_ms=times(x[3] - x[2] for x in sent),
        search_ms=times(x[2] - x[1] for x in looked), search_late=sum(x[1] - x[0] > .02 for x in looked), bytes_a_product=round(a / n / SIZE), used=used)
    with open(f"{out}.{kind}-{rate}.json", "w") as f: json.dump(dict(origin=origin, clocks=clocks,  sent=sorted(sent), looked=sorted(looked), probes=probes), f)
    if left_over: raise ValueError(f"{kind}: not through in time")
    # What some of the products looked for are now, as documents.
    for p in r.sample(probes, min(100, len(probes))):
        k = p["row"]; x = client().ask("POST", "/indexes/docs/documents/fetch", {"ids": [p["id"]], "limit": 1})["results"]
        if k in gone: assert x == [], p
        else: want = product(k); assert x and all(x[0].get(f) == v for f, v in want.items()), (p, x, want)
    return through - SECONDS < 3
def serial():
    # Report polling latency separately. A task-by-task sender supplies no second upload while the end waits.
    samples=[]
    for x in range(40):
        obj=product(x)
        obj["price"]=1_200_000_000+x+.25
        body=json.dumps(obj,ensure_ascii=False).encode()
        start_ns=time.monotonic_ns()
        uid=client().ask("POST","/indexes/docs/documents",body,"application/x-ndjson")["taskUid"]
        while True:
            t=client().ask("GET",f"/tasks/{uid}")
            if t["status"]=="succeeded":break
            assert t["status"] in ("processing","enqueued"), t
            assert time.monotonic_ns()-start_ns < 3_000_000_000
            time.sleep(.0005)
        samples.append([uid,start_ns,time.monotonic_ns()])
    Path(out+".serial").write_text(json.dumps(samples))
def main():
    import shutil
    global engine,local,out
    start_path=out
    b = 0
    for l in file: d = json.loads(l); ids.append(d["id"]); price.append(d["price"] or 9.99); at_byte.append(b); b += len(l)
    questions = [{"text": q["text"], "kind": "plain"} for q in json.load(open(f"{data}/questions-{N}.json"))]
    server,clients=race.cores()
    for k,cores in (("SERVER_CORES",server),("CLIENT_CORES",clients)):
        os.environ[k]=",".join(map(str,sorted(cores)))
    print("server",server,"clients",clients,flush=True)
    start(engine); say(version=engine.version, products=N, at=time.strftime("%F %T UTC", time.gmtime()), cores=len(os.sched_getaffinity(engine.process.pid)))
    if not AGAIN: engine.wait(engine.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"})); t = now(); engine.fill(f"{data}/products-{N}.ndjson"); say(load_s=round(now() - t, 1)); engine.open_up()
    engine.settle(60)
    engine.stop()
    # All runs restart from copies of the same completed load, with identical file, offer and query sequences.
    from beat_pages import Pages
    first=None
    plans=[(number,schedule,mode) for number in range(1,6)
        for schedule in (("even","uneven") if number%2 else ("uneven","even"))
        for mode in (("base","owned") if number%2 else ("owned","base"))]
    for number,schedule,mode in plans:
        label=f"{number:02}-{schedule}-{mode}"
        dest=Path(store)/label
        dest.mkdir()
        shutil.copytree(Path(store)/"data",dest/"data")
        race.Own.program=os.environ["SIC"]=os.path.join(os.environ["RUNNER_TEMP"],mode)
        engine=make(name,str(dest))
        assert engine.command[0]==engine.program
        local=threading.local()
        out=os.path.join(os.path.dirname(start_path),label,"shop")
        os.makedirs(os.path.dirname(out),exist_ok=True)
        os.environ["SIC_SHARE_END"]="0"
        os.environ["UNEVEN"]=str(int(schedule=="uneven"))
        pages=Pages(dest,mode,out)
        # Run the usual eviction once here, so it cannot discard advice issued before exec.
        assert engine.cold
        left=race.machine.evict(engine.data)
        engine.cold=False
        pages.event("cache_left",left)
        pages.observe("evicted")
        entered=time.monotonic_ns()
        up=engine.up
        first_answer=[]
        def answering():
            ok=up()
            if ok and not first_answer:first_answer.append(time.monotonic_ns())
            return ok
        engine.up=answering
        start(engine)
        try:
            def open_segments():
                files = []
                for fd in Path(f"/proc/{engine.process.pid}/fd").iterdir():
                    try:
                        name = os.readlink(fd)
                    except FileNotFoundError:
                        continue
                    if name.endswith((".seg", ".seg (deleted)")):
                        files.append(Path(name).name)
                return sorted(files)
            pages.event("fd_before", open_segments())
            say(arm=label,program=engine.version)
            pages.event("answer",[entered,engine.took,first_answer[0]])
            assert not left
            for q in questions[-500:]:engine.search(client(),q)
            # Reload price changes from the immutable source before generating the second request stream.
            for k,v in changed.items():price[k]=v
            global marks
            marks=0;priced.clear();r.seed(50)
            step("whole",int(os.environ["RATES"]),questions,pages)
            serial()
            # Compare stable answers separately, outside the timed traffic.
            check=[]
            for q in questions[:40]:
                response=client().ask("POST","/indexes/docs/search",{"q":q["text"],"hitsPerPage":20,"page":1,"matchingStrategy":"all","attributesToRetrieve":["id"],"showRankingScore":True})
                check.append([response["totalHits"],[[hit["id"],hit["_rankingScore"]] for hit in response["hits"]]])
            Path(out+".answers.json").write_text(json.dumps(check))
            t=engine.http.ask("GET", "/tasks?limit=1&statuses=failed,canceled");assert t["total"]==0,t
            assert engine.http.ask("GET","/indexes/docs/stats")["numberOfDocuments"]==N
            pages.event("fd_after", open_segments())
        finally:
            engine.stop()
            if (dest/"phases").exists(): shutil.copyfile(dest/"phases",Path(out).parent/"phases")
            with open(dest/"log") as log,open(Path(out).parent/"marks","w") as wr:
                for l in log:
                    if "TRIAL " in l:wr.write(l)
        assert (Path(out).parent/"marks").stat().st_size>0
        import subprocess
        subprocess.run([sys.executable,str(Path(__file__).with_name("beat_report.py")),str(Path(out).parent)],check=True)
        current=Path(out+".body-hash").read_text()
        if first is None:first=current
        assert first==current
        shutil.rmtree(dest)
        say(complete=True,mode=label,at=time.strftime("%F %T UTC",time.gmtime()))
def stop(*_):
    if engine.process and engine.process.poll() is None: os.killpg(engine.process.pid, signal.SIGKILL); engine.process.wait()
    os._exit(3)
signal.signal(signal.SIGTERM, stop)
if __name__ == "__main__":
    try: main()
    finally: engine.stop()
