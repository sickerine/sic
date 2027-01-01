#!/usr/bin/env python3
"""How many papers and how many searches a second one machine serves with sic, Elasticsearch and Meilisearch.

    capacity.py run OUT WORK PAPERS ENGINE,... --papers N --turns N --minutes M [--load-minutes M]
    capacity.py show OUT...

PAPERS is the folder with papers-000.jsonl.gz and so on. Each engine loads the same first N papers alone, with a server of its own. It stops
taking papers after --load-minutes or when the disk has no room, and is then asked with what it has. Afterwards the engines take turns: a
server is started, its files are read into memory if they fit, it's asked for a while to warm up, and then the highest rate is looked for at which
95 of 100 answers come within 200 ms, 99 of 100 within a second, and none fails. Rates are 1.25 times apart.

The server has three quarters of the processors, those who ask have the others. What is asked, 20,000 pieces of 2 to 5 words from titles:
  typos   all words, small spelling mistakes allowed, the last word may be unfinished; every match counted
  exact   all words as they are; every match counted
  usual   as each engine answers when nobody sets anything. Not the same work: Elasticsearch takes papers with any of the words, the
          others drop words from the end until they have enough, and none counts everything
"""
import json, math, multiprocessing, os, random, re, shutil, statistics, subprocess, sys, threading, time
import engines, people
from engines import ALL, Http, now

SEARCHED = ["title", "abstract", "authors"]
FILTERED = ["year", "venue", "fields", "open_access", "citations", "authors", "doi"]
SORTED = ["year", "citations"]
KINDS = {"year": "integer", "citations": "integer", "open_access": "boolean"}
ASKED = ("typos", "exact", "usual")
UPLOAD, BULK = 95_000_000, 10_000_000  # sic and Meilisearch take at most 100 MB at once unless told otherwise
STEP, WITHIN, WORST = 1.25, 200, 1000
ROOM = float(os.environ.get("ROOM_GB", 30)) * 1e9
WARM, LEVEL = float(os.environ.get("WARM", 30)), float(os.environ.get("LEVEL", 15))
SPAWN = multiprocessing.get_context("spawn")


def cores():
    """Those for the server and those for the people. Two that share a core stay on one side."""
    ours, whole = os.sched_getaffinity(0), {}
    for c in sorted(ours):
        try:
            with open(f"/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list") as f:
                key = f.read().strip()
        except OSError:
            key = c
        whole.setdefault(key, []).append(c)
    whole = list(whole.values())
    cut = max(1, len(whole) * 3 // 4)
    return set(sum(whole[:cut], [])), set(sum(whole[cut:], [])) or ours


def worked(processors):
    """Seconds that these processors have been busy with anything, and all seconds."""
    busy = whole = 0
    with open("/proc/stat") as f:
        for line in f:
            name, *t = line.split()
            if name[:3] == "cpu" and name[3:].isdigit() and int(name[3:]) in processors:
                t = [int(x) for x in t[:8]]
                busy, whole = busy + sum(t) - t[3] - t[4], whole + sum(t)
    return busy, whole


def lines(folder, most):
    n = 0
    for file in sorted(f for f in os.listdir(folder) if re.fullmatch(r"papers-\d+\.jsonl\.gz", f)):
        with open(f"{folder}/{file}", "rb") as packed, subprocess.Popen(["gzip", "-dc"], stdin=packed, stdout=subprocess.PIPE, bufsize=1 << 20) as p:
            while part := p.stdout.readlines(1 << 20):
                part = part[:most - n]
                n += len(part)
                yield part
                if n >= most:
                    p.kill()
                    return


def parts(folder, most, size):
    """Whole lines, about `size` bytes at a time, and how many."""
    kept, n, count = [], 0, 0
    for some in lines(folder, most):
        for line in some:
            if n + len(line) > size and kept:
                yield b"".join(kept), count
                kept, n, count = [], 0, 0
            kept.append(line)
            n += len(line)
            count += 1
    if kept:
        yield b"".join(kept), count


def sender(port, todo, done):
    """Sends bulk requests to Elasticsearch."""
    http = Http(port)
    while part := todo.get():
        try:
            body = b"".join(b'{"index":{"_id":"%s"}}\n%s' % (line[6:line.index(b",", 6)], line) for line in part.splitlines(keepends=True))
            while True:
                status, data = http.raw("POST", "/docs/_bulk?filter_path=errors,items.*.error", body, "application/x-ndjson")
                if status != 429:
                    break
                time.sleep(0.2)
            done.put(None if status == 200 and b'"errors":false' in data else f"{status} {data[:500]!r}")
        except BaseException as e:
            done.put(repr(e))


class Elasticsearch(engines.Elasticsearch):
    """As its makers advise for a large load: no refresh meanwhile, several who send, one segment at the end, since nothing changes afterwards."""

    def setup(self):
        fields = {"text": {"type": "text"}}
        for f in dict.fromkeys(SEARCHED + FILTERED):
            fields[f] = {"type": KINDS.get(f, "keyword")} if f in FILTERED else {"type": "text", "index": False}
            if f in SEARCHED:
                fields[f] |= {"copy_to": "text"}
        # The three searched fields lie in one, which it advises: a search over several fields costs more.
        fields["authors"]["ignore_above"] = 8000
        self.http.ask("PUT", "/docs", {"settings": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "-1", "codec": "best_compression"},
                                       "mappings": {"dynamic": False, "properties": fields}})

    def load(self, folder, most, until):
        todo, done, senders = SPAWN.Queue(8), SPAWN.Queue(), []
        senders = [SPAWN.Process(target=sender, args=(self.port, todo, done), daemon=True) for _ in range(8)]
        [p.start() for p in senders]
        sent, taken, why = 0, 0, None
        try:
            for part, n in parts(folder, most, BULK):
                if why := self.full(until):
                    break
                while sent - taken >= 16:
                    if wrong := done.get(timeout=1800):
                        raise RuntimeError(wrong)
                    taken += 1
                todo.put(part)
                sent += 1
            while taken < sent:
                if wrong := done.get(timeout=1800):
                    raise RuntimeError(wrong)
                taken += 1
        finally:
            [p.kill() for p in senders]
        self.http.ask("POST", "/docs/_refresh")
        return why

    def settle(self, until):
        """One segment. It takes long, so it's given up when there's no time for it."""
        over = []

        def merge():
            try:
                self.http_merge = Http(self.port)
                self.http_merge.ask("POST", "/docs/_forcemerge?max_num_segments=1&wait_for_completion=true")
                over.append("one segment")
            except Exception as e:
                over.append(repr(e)[:300])
        threading.Thread(target=merge, daemon=True).start()
        while not over and now() < until:
            time.sleep(0.5)
        self.http.ask("PUT", "/docs/_settings", {"index": {"refresh_interval": None}})
        self.http.ask("POST", "/docs/_flush?force=true&wait_if_ongoing=true")
        segments = self.http.ask("GET", "/docs/_stats/segments")["_all"]["primaries"]["segments"]["count"]
        return {"merge": over[0] if over else "given up, no time", "segments": segments}

    def found(self):
        return self.http.ask("GET", "/docs/_count")["count"]

    def arrange(self, kind):
        pass

    def body(self, kind, words):
        body = {"size": 10, "_source": ["title"]}
        if kind == "usual":
            return {**body, "query": {"match": {"text": {"query": " ".join(words)}}}}
        if kind == "exact":
            return {**body, "track_total_hits": True, "query": {"match": {"text": {"query": " ".join(words), "operator": "and"}}}}
        fuzzy = [{"match": {"text": {"query": w, "fuzziness": "AUTO:5,9", "prefix_length": 1, "max_expansions": 150}}} for w in words]
        last = {"bool": {"should": [fuzzy[-1], {"prefix": {"text": {"value": words[-1]}}}]}}
        return {**body, "track_total_hits": True, "query": {"bool": {"must": fuzzy[:-1] + [last]}}}

    path = "/docs/_search?request_cache=false"

    @staticmethod
    def total(a):
        return a["hits"]["total"]["value"]


class Meilisearch(engines.Meilisearch):
    trouble = None

    def over_with(self, task, until):
        """Waits for an upload. One that fails since the disk is full ends the load, and what was taken before counts. Any other failure is one."""
        try:
            return engines.follow(self.http, task, until)
        except RuntimeError as e:
            if shutil.disk_usage(self.data).free > ROOM and not re.search("no space|MDB_MAP_FULL", str(e), re.I):
                raise
            self.trouble = "the disk is full"

    def setup(self):
        self.task(self.http.ask("POST", "/indexes", {"uid": "docs", "primaryKey": "id"}))
        self.task(self.http.ask("PATCH", "/indexes/docs/settings", {"searchableAttributes": SEARCHED, "filterableAttributes": FILTERED, "sortableAttributes": SORTED}))

    def load(self, folder, most, until):
        tasks, why = [], None
        for part, n in parts(folder, most, UPLOAD):
            if why := self.trouble or self.full(until):
                break
            tasks.append(self.http.ask("POST", "/indexes/docs/documents", part, "application/x-ndjson")["taskUid"])
            # Six uploads may wait: enough to put several into one batch, and not more on the disk than that.
            if len(tasks) > 6:
                self.over_with(tasks[-7], self.until)
        if tasks and not self.trouble and not self.over_with(tasks[-1], self.until) and not self.trouble:
            # It isn't waited for any longer: what still waits is taken back, and it's asked with what it has.
            why = "no time left"
            self.over_with(self.http.ask("POST", "/tasks/cancel?statuses=enqueued,processing")["taskUid"], now() + 600)
        return self.trouble or why

    def settle(self, until):
        return {}

    def arrange(self, kind):
        """A search counts every match and isn't cut off, but for the kind that's asked as it comes."""
        whole = kind != "usual"
        self.task(self.http.ask("PATCH", "/indexes/docs/settings", {"pagination": {"maxTotalHits": 1 << 30} if whole else None, "searchCutoffMs": 60_000 if whole else None}))

    def body(self, kind, words):
        body = {"q": " ".join(f'"{w}"' if kind == "exact" else w for w in words), "attributesToRetrieve": ["title"]}
        return {**body, "limit": 10} if kind == "usual" else {**body, "matchingStrategy": "all", "page": 1, "hitsPerPage": 10}

    path = "/indexes/docs/search"

    @staticmethod
    def total(a):
        return a.get("totalHits", a.get("estimatedTotalHits"))


class Sic(engines.Sic, Meilisearch):
    def settle(self, until):
        """It joins what's left once nobody asks for a while."""
        quiet, before = now(), self.look(False)["cpu"]
        while now() < until and now() - quiet < 3:
            time.sleep(0.5)
            cpu = self.look(False)["cpu"]
            if cpu - before > 0.05 or self.http.ask("GET", "/indexes/docs/stats?showInternalDatabaseSizes=true")["internalDatabaseSizes"]["segmentsToMerge"]:
                quiet = now()
            before = cpu
        return {"segments": sum(f.endswith(".seg") for _, _, fs in os.walk(self.data) for f in fs)}


def full(self, until):
    """Why no more papers are sent, if so. A disk that's nearly full gets ten minutes, since merging gives room back."""
    began = now()
    while (free := shutil.disk_usage(self.data).free) < ROOM and now() - began < 600 and now() < until:
        time.sleep(1)
    return "the disk is full" if free < ROOM else "no time left" if now() > until else None


engines.Engine.full = full
SIDES = {"sic": Sic, "elasticsearch": Elasticsearch, "meilisearch": Meilisearch}


def on(side, server):
    """Starts a server on its processors only. A process gets those of whoever starts it."""
    ours = os.sched_getaffinity(0)
    os.sched_setaffinity(0, server)
    try:
        return side.start()
    finally:
        os.sched_setaffinity(0, ours)


def questions(folder, most):
    chance, out = random.Random(7), {}
    for some in lines(folder, min(most, 1_000_000)):
        for line in some:
            title = json.loads(line).get("title") or ""
            for run in re.findall(r"(?:\b[A-Za-z]{2,}\b ?){2,}", title)[:1]:
                words = run.lower().split()
                n = chance.randint(2, 5)
                at = chance.randrange(max(1, len(words) - n + 1))
                out[tuple(words[at:at + n])] = None
    return chance.sample(list(out), min(20_000, len(out)))


def load(name, folder, papers, most, server, until, settled):
    side = SIDES[name](folder)
    # Each step has its own end; this is for a server that doesn't answer at all.
    engines.within(max(0, settled - now()) + 2400)
    try:
        on(side, server).setup()
        before, began, side.until = side.look(), now(), settled
        why = side.load(papers, most, until)
        ready = now()
        a = side.look()
        rest = side.settle(settled)
        b = side.look()
        used = lambda x: {k: x[k] - before[k] for k in ("instructions", "cpu", "written") if k in x}
        return {"version": side.version, "papers": side.found(), "stopped": why, "searchable_seconds": round(ready - began), "settled_seconds": round(now() - began),
                "searchable": used(a), "settled": used(b), "disk": side.disk(), **{"most_" + k: v for k, v in side.most.items()}, **rest}
    finally:
        engines.within(0)
        side.stop()


def turn(name, folder, asked, server, people_, seed, until, kept, before):
    """Asks one engine all kinds, and notes each as soon as it's known. Each kind gets the same share of the time that's left, and may take a little more."""
    side = SIDES[name](folder)
    engines.within(max(0, until - now()) + 900)
    try:
        on(side, server)
        size = side.disk()
        if size < (engines.MEMORY - side.look()["memory"]) * 0.8:
            for d, _, files in os.walk(side.data):
                for f in files:
                    subprocess.run(["cat", os.path.join(d, f)], stdout=subprocess.DEVNULL)
        for i, kind in enumerate(ASKED):
            mine = now() + (until - now()) / (len(ASKED) - i)
            side.arrange(kind)
            bodies = [json.dumps(side.body(kind, q)).encode() for q in asked]
            requests = [b"POST %s HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s" % (side.path.encode(), len(b), b) for b in bodies]
            totals = [side.total(side.http.ask("POST", side.path, b)) for b in bodies[:100]]
            warm = people.warmed(side.port, requests, seed, WARM, people_)
            kept[kind] = {"totals": totals, "closed": round(warm, 1), **highest(side, requests, seed, warm, people_, min(mine + 90, until + 30), server, before.get((name, kind)))}
            before[name, kind] = kept[kind]["held"]
        return kept
    finally:
        engines.within(0)
        side.stop()


def highest(side, requests, seed, warm, people_, until, processors, before):
    """The highest rate that's held, on a ladder that's the same for all. It begins at what was held a turn before.
    One that the time ends without any rate held has no number, not 0."""
    tried = {}

    def holds(step):
        rate = STEP ** step
        # Rare questions need longer for a fair 95th of 100.
        seconds = min(60, max(LEVEL, 60 / rate))
        before, all_before = side.look(False), worked(processors)
        level = people.at_rate(side.port, requests, seed + step, rate, 3, seconds, people_)
        after, all_after = side.look(False), worked(processors)
        level |= {k: round((after[k] - before[k]) / max(1, rate * (seconds + 3)), 6) for k in ("instructions", "cpu", "read") if k in after}
        level["server_busy"] = round((after["cpu"] - before["cpu"]) / level["seconds"] / len(processors), 2)
        level["processors_busy"] = round((all_after[0] - all_before[0]) / max(1, all_after[1] - all_before[1]), 2)
        level["held"] = bool(level["asked"]) and not level["failed"] and level["p95"] <= WITHIN and level["p99"] <= WORST
        tried[step] = level
        # What's left of a rate that was too high must be over before the next.
        cpu, began = after["cpu"], now()
        while now() - began < 60:
            time.sleep(1)
            x = side.look(False)["cpu"]
            if x - cpu < 0.2:
                break
            cpu = x
        return level["held"]

    # Where 16 who ask all the time get so many answers, a little less is held or not.
    step = first = round(math.log(before or max(warm * 0.7, 0.1), STEP))
    up = holds(step)
    while now() < until and -10 <= step <= 60:
        step += 1 if up else -1
        if holds(step) != up:
            break
    held = [s for s, l in tried.items() if l["held"]]
    best = max(held) if held else None
    whole = best is not None and best + 1 in tried or best is None and step < -10
    return {"held": round(STEP ** best, 2) if held else 0 if whole else None, "whole": whole, "levels": [tried[s] for s in sorted(tried)]}


def run(out, work, papers, names, most, turns, minutes, loading):
    end, before, result = now() + minutes * 60, {}, {"asked for": most, "engines": names, "planned": turns, "memory": engines.MEMORY, "loads": {}, "turns": []}
    server, people_ = cores()
    # The engines shall see only the processors that they get.
    engines.CORES = len(server)
    result["processors"] = [len(server), len(people_)]
    print(f"{len(server)} processors for the server, {len(people_)} for those who ask, {engines.MEMORY >> 30} GB of memory, heap {engines.HEAP}", flush=True)

    def keep():
        with open(out + ".new", "w") as f:
            json.dump(result, f, indent=1)
        os.replace(out + ".new", out)
    asked = questions(papers, most)
    print(len(asked), "questions", flush=True)
    # So long is kept for the turns: about ten minutes for each engine and turn.
    serving = min(turns * len(names) * 10, minutes * 0.6) * 60
    for name in names:
        folder = os.path.join(os.path.abspath(work), name)
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        try:
            until = min(end - serving, now() + loading * 60)
            result["loads"][name] = load(name, folder, papers, most, server, until, min(end - serving, until + loading * 30))
        except Exception as e:
            result["loads"][name] = {"failed": engines.cut(repr(e), 1500)}
            shutil.rmtree(folder, ignore_errors=True)
        print("load", name, json.dumps(result["loads"][name]), flush=True)
        keep()
    # One that took none in the time has nothing to be asked for.
    names = [n for n in names if result["loads"][n].get("papers")]
    for t in range(turns):
        for i, name in enumerate(names[t % len(names):] + names[:t % len(names)] if names else []):
            left = (turns - t) * len(names) - i
            kept = {}
            result["turns"].append({"engine": name, "turn": t, "kinds": kept})
            try:
                turn(name, os.path.join(os.path.abspath(work), name), asked, server, people_, 1000 * t, now() + (end - now() - 60) / left, kept, before)
            except Exception as e:
                kept["failed"] = engines.cut(repr(e), 1500)
                print(name, "FAILED", engines.cut(kept["failed"], 300), flush=True)
            print(f"turn {t + 1} {name}:", ", ".join(f"{k} {rate(v)}" for k, v in kept.items() if k != "failed"), flush=True)
            keep()
    shutil.rmtree(work, ignore_errors=True)



def rate(k):
    """A turn's highest rate as it's shown. If the time ended first, it's at least this (+), or under the lowest that was tried."""
    return f"{k['held']:.1f}{'' if k['whole'] else '+'}" if k["held"] or k["whole"] else f"under {min(l['rate'] for l in k['levels']):.1f}"


def show(files):
    wrong, missing, versions = [], [], {}
    for file in files:
        if not os.path.exists(file):
            wrong.append("nothing was measured")
            continue
        r = json.load(open(file))
        print(f"\n{r['asked for']:,} papers asked for, {r['memory'] >> 30} GB, {r['processors'][0]} processors for the server")
        print(f"{'':15}{'papers':>12}{'searchable':>12}{'settled':>9}{'T instr.':>10}{'GB disk':>9}{'most':>7}{'GB mem.':>9}")
        missing += [f"the load of {name}" for name in r["engines"] if name not in r["loads"]]
        for name, l in r["loads"].items():
            if "failed" in l:
                wrong.append(f"{name} failed to load: {engines.cut(l['failed'], 200)}")
                continue
            print(f"{name:15}{l['papers']:12,}{l['searchable_seconds']:10} s{l['settled_seconds']:7} s{l['settled'].get('instructions', 0) / 1e12:10.2f}{l['disk'] / 1e9:9.1f}{l['most_disk'] / 1e9:7.1f}{l['most_memory'] / 1e9:9.1f}"
                  + (f"  stopped: {l['stopped']}" if l["stopped"] else "") + (f"  {l['merge']}" if l.get("merge", "one segment") != "one segment" else "") + f"  {l['version']}")
            if versions.setdefault(name, l["version"]) != l["version"]:
                wrong.append(f"{name} in more than one version")
            if not l["stopped"] and l["papers"] != r["asked for"]:
                wrong.append(f"{name} has {l['papers']:,} papers instead of {r['asked for']:,}")
        print(f"\nHighest rate held, searches a second (each turn), and beside it p95 and instructions of an answer at that rate\n{'':8}{'':15}{'middle':>9}  turns")
        for kind in ASKED:
            totals = {}
            for name in r["loads"]:
                got = [t["kinds"][kind] for t in r["turns"] if t["engine"] == name and "levels" in t["kinds"].get(kind, {})]
                if not got:
                    print(f"{kind:8}{name:15}  nothing")
                    missing.append(f"{kind} {name}")
                    continue
                if len(got) < r["planned"]:
                    missing.append(f"{kind} {name} in {r['planned'] - len(got)} of {r['planned']} turns")
                totals[name] = got[0]["totals"]
                best = [next((l for l in reversed(k["levels"]) if l["held"]), None) for k in got]
                best = [b for b in best if b]
                # Only a search that came to its end has a highest rate.
                over = [k["held"] for k in got if k["whole"]]
                if not over:
                    missing.append(f"the highest rate of {kind} {name}")
                print(f"{kind:8}{name:15}{f'{statistics.median(over):.1f}' if over else 'open':>9}  {' '.join(rate(k) for k in got):28}"
                      + (f"p95 {statistics.median(b['p95'] for b in best):6.1f} ms {statistics.median(b.get('instructions', 0) for b in best) / 1e6:9.1f} M" if best else "none held")
                      + ("  THE CLIENTS WERE THE LIMIT" if max(l["clients_busy"] for k in got for l in k["levels"]) > 0.85 else ""))
                # The first rate that wasn't held: were it the engine's processors that ran out, or those who ask?
                over = [next((l for l in k["levels"] if not l["held"] and l["rate"] > (k["held"] or 0)), None) for k in got]
                if over := [l for l in over if l]:
                    print(f"{'':23}  a step higher: p95 {statistics.median(l['p95'] for l in over):.0f} ms, {sum(l['failed'] for l in over)} failed, server {statistics.median(l['server_busy'] for l in over):.0%} of its processors, all together {statistics.median(l['processors_busy'] for l in over):.0%} busy, busiest client {max(l['clients_busy'] for l in over):.0%}")
            for a, b in (("sic", "elasticsearch"), ("sic", "meilisearch")):
                if a in totals and b in totals and r["loads"][a]["papers"] == r["loads"][b]["papers"]:
                    print(f"{'':8}{a} and {b} count the same for {sum(x == y for x, y in zip(totals[a], totals[b]))} of {len(totals[a])} questions, {sum(totals[a]):,} and {sum(totals[b]):,} papers in all")
        wrong += [f"{t['engine']} turn {t['turn'] + 1}: {engines.cut(t['kinds']['failed'], 200)}" for t in r["turns"] if "failed" in t["kinds"]]
    if missing:
        print("\nINCOMPLETE, not measured: " + ", ".join(missing))
    if wrong:
        print("\nWRONG: " + "; ".join(wrong))
    elif not missing:
        print("\nRIGHT")
    sys.exit(1 if wrong else 3 if missing else 0)


def main(do, *rest):
    if do == "show":
        return show(rest)
    out, work, papers, names, *options = rest
    o = dict(zip(options[::2], options[1::2]))
    run(out, work, papers, names.split(","), int(o["--papers"]), int(o["--turns"]), float(o["--minutes"]), float(o.get("--load-minutes", 1e6)))


if __name__ == "__main__":
    main(*sys.argv[1:])
