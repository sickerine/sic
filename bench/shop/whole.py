#!/usr/bin/env python3
"""The whole race on one machine: sic, Meilisearch and Elasticsearch in turns, and one summary.

    whole.py fetch FOLDER      needs the network and git: the engines, the products, the libraries sic is built with by the race
    whole.py race FOLDER       the race. Ends with the summary, which is also in FOLDER/summary.md

Linux on x86-64 with Python 3.11 or newer, and Blood with Clang 16 or newer and lld for building sic (or SIC=PROGRAM). The race needs no network, no git and no root. It's best
given a machine of its own. Started again it goes on after the last finished run, and repeats those that failed.
"""
import argparse, hashlib, json, os, pathlib, platform, re, shutil, signal, statistics, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SIC = os.path.dirname(os.path.dirname(HERE))
VERSION = "1.60.2"
MEILISEARCH = f"https://github.com/meilisearch/meilisearch/releases/download/v{VERSION}/meilisearch-linux-amd64"
MEILISEARCH_IS = "81c44a22db2181fe85df5374ebf3869dc48fc2d04783fae3d170b25d1fab9f0d"
ELASTICSEARCH = "https://artifacts.elastic.co/downloads/elasticsearch/elasticsearch-9.5.5-linux-x86_64.tar.gz"
# Engine, which fields are searched, how Elasticsearch refreshes, and what the summary calls it.
# An engine's runs follow each other, so that its stores can go before the next one's come.
RUNS = [
    ("sic", "all", None, "sic, all fields"),
    ("sic", "texts", None, "sic, the four texts"),
    ("elasticsearch", "texts", "asked", "Elasticsearch, the four texts, refresh each second and when asked"),
    ("elasticsearch", "texts", "100ms", "Elasticsearch, the four texts, refresh every 100 ms"),
    ("meilisearch", "all", None, "Meilisearch, all fields"),
    ("meilisearch", "texts", None, "Meilisearch, the four texts"),
]
# A round counts if the clients and what else ran on its cores stayed under these shares of the time in all its runs.
CLIENTS, OTHERS = 0.8, 0.05


def wanted(only, engine, searched, refresh=None):
    return not only or bool({engine, f"{engine}-{searched}", f"{engine}-{refresh}"} & {*only})


def versions():
    """What builds a version of sic for the jobs that compare two of them."""
    sys.path.insert(0, SIC + "/conformance/versions")
    import common
    return common


def matches(program):
    # Where the machine's own libraries are too old for it, `program` only starts it with others, and it lies beside that.
    program = os.path.realpath(program)
    return digest(program + ".program" if os.path.exists(program + ".program") else program, "sha256") == MEILISEARCH_IS


def digest(path, how):
    h = hashlib.new(how)
    with open(path, "rb") as f:
        while part := f.read(1 << 20):
            h.update(part)
    return h.hexdigest()


def fetch(a):
    os.makedirs(f"{a.folder}/app/es", exist_ok=True), os.makedirs(f"{a.folder}/shop", exist_ok=True)
    program = f"{a.folder}/app/meilisearch"
    if not os.path.exists(program) or not matches(program):
        urllib.request.urlretrieve(MEILISEARCH, program + ".part")
        if not matches(program + ".part"):
            raise SystemExit(f"expected Meilisearch {VERSION}")
        os.chmod(program + ".part", 0o755), os.rename(program + ".part", program)
    if not os.path.exists(f"{a.folder}/app/es/done"):
        packed = f"{a.folder}/app/es.tar.gz"
        urllib.request.urlretrieve(ELASTICSEARCH, packed)
        with urllib.request.urlopen(ELASTICSEARCH + ".sha512") as said:
            if digest(packed, "sha512") != said.read().split()[0].decode():
                raise SystemExit("Elasticsearch came damaged")
        subprocess.run(["tar", "-xzf", packed, "--no-same-owner", "-C", f"{a.folder}/app/es"], check=True)
        os.remove(packed), open(f"{a.folder}/app/es/done", "w").close()
    if not os.environ.get("SIC"):
        versions().program(SIC, pathlib.Path(a.folder), only_fetch=True)
    if not os.path.exists(f"{a.folder}/shop/questions-{a.products}.json"):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--target", f"{a.folder}/lib", "pyarrow"], check=True)
        subprocess.run([sys.executable, "-B", f"{HERE}/prepare.py", f"{a.folder}/shop", str(a.products)], check=True, env={**os.environ, "PYTHONPATH": f"{a.folder}/lib"})
    print("fetched")


def limited():
    """Whether control groups can be made here, which limit an engine's memory."""
    sys.path.insert(0, HERE + "/../engines")
    import machine
    try:
        machine.Group("try").close()
        return os.geteuid() == 0
    except OSError:
        return False


def syncs(folder):
    """Milliseconds until 4 KB more in a file are safe on the disk. Every change waits for this at least once."""
    times, path = [], f"{folder}/syncs"
    with open(path, "wb", buffering=0) as f:
        for _ in range(300):
            f.write(os.urandom(4096))
            began = time.perf_counter()
            os.fdatasync(f.fileno())
            times.append((time.perf_counter() - began) * 1000)
    os.remove(path)
    times.sort()
    return {"p50": round(times[150], 2), "p99": round(times[297], 2)}


def processor():
    names = re.findall(r"model name\s*: (.*)", open("/proc/cpuinfo").read())
    return names[0] if names else platform.machine()


def machine_facts(a, groups):
    memory = int(re.search(r"MemTotal:\s+(\d+)", open("/proc/meminfo").read())[1]) >> 20
    kind, longest = "?", ""
    for line in open("/proc/mounts"):
        _, at, k, *_ = line.split()
        if (a.folder + "/").startswith(at.rstrip("/") + "/") and len(at) >= len(longest):
            kind, longest = k, at
    return {"processor": processor(), "cores": len(os.sched_getaffinity(0)), "memory": f"{memory} GB", "system": platform.release(),
            "file system": kind, "a sync of 4 KB, ms": syncs(a.folder), "each engine's memory": "at most 8 GB, cached files included" if groups else "limited by nothing but its own setting"}


def last_line(text):
    return next((json.loads(line) for line in reversed(text.splitlines()) if line.startswith("{")), None)


def called(command, limit, env, log):
    """Runs one program to its end or for `limit` seconds. Returns how it ended and the last JSON it printed."""
    with open(log, "a") as errors:
        p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors, stdin=subprocess.DEVNULL, text=True, env=env)
        late = False
        try:
            said = p.communicate(timeout=limit)[0]
        except subprocess.TimeoutExpired:
            late = True
            p.send_signal(signal.SIGTERM)  # then it stops the engine and prints what it has
            try:
                said = p.communicate(timeout=120)[0]
            except subprocess.TimeoutExpired:
                p.kill()
                said = p.communicate()[0]
    return "too slow" if late else p.returncode, last_line(said)


def race(a):
    began = time.time()
    if sys.version_info < (3, 9):
        raise SystemExit("needs Python 3.9 or newer")
    program = os.environ.get("SIC")
    if program:
        about = {"commit": None}
    else:
        program, about = versions().program(SIC, pathlib.Path(a.folder))
    groups = limited()
    if any(wanted(a.only, "meilisearch", x) for x in ("all", "texts")) and not matches(f"{a.folder}/app/meilisearch"):
        raise SystemExit(f"fetch Meilisearch {VERSION} first")
    how = {"meilisearch": VERSION, "commit": about["commit"], "sic": hashlib.sha256(open(program, "rb").read()).hexdigest()[:16], "products": a.products, "seconds": a.seconds, "hold": a.hold, "kinds": a.kinds, "rates": a.rates, "warm": a.warm, "cores": a.cores, "only": a.only or ["sic", "elasticsearch", "meilisearch"], "limited": groups}
    path = f"{a.folder}/results.jsonl"
    lines = [json.loads(line) for line in open(path)] if os.path.exists(path) else []
    if not lines:
        lines = [{"how": how, "machine": machine_facts(a, groups)}]
        open(path, "w").write(json.dumps(lines[0]) + "\n")
    elif lines[0]["how"] != how:
        raise SystemExit(f"{path} is of a race with other options: move it away first")
    stores = f"{a.folder}/stores"
    os.makedirs(stores, exist_ok=True)
    env = {**os.environ, "SIC": program, "MEILISEARCH": f"{a.folder}/app/meilisearch", "ENGINES": f"{a.folder}/app", "MEMORY": str(8 << 30), "TMPDIR": f"{stores}/tmp"}
    os.makedirs(env["TMPDIR"], exist_ok=True), os.chmod(env["TMPDIR"], 0o1777)
    if a.cores:
        env["SERVER"], env["CLIENTS"] = map(str, a.cores)
    front = [sys.executable, "-B", f"{HERE}/race.py"]
    if not groups:
        env["LOOSE"] = "1"
        if os.geteuid() == 0:
            # Elasticsearch refuses to run as root, which is of no use here anyway: then whoever owns the folder runs it all, or nobody.
            of = os.stat(a.folder)
            user, group = (of.st_uid, of.st_gid) if of.st_uid else (65534, 65534)
            as_user = ["setpriv", "--reuid", str(user), "--regid", str(group), "--clear-groups"]
            for path_ in (f"{HERE}/race.py", program, f"{a.folder}/shop"):
                if subprocess.run([*as_user, "test", "-r", path_]).returncode:
                    raise SystemExit(f"user {user}, who runs the engines, may not read {path_}: put it where everybody may, or don't start this as root")
            front = [*as_user, *front]
            os.chown(stores, user, group)
    elif subprocess.run(["id", "engines"], capture_output=True).returncode:
        subprocess.run(["useradd", "--system", "engines"], check=True)
    # What failed is done again, but not what was too slow.
    lines = lines[:1] + [x for x in lines[1:] if x["ended"] in (0, "too slow")]
    with open(path, "w") as f:
        f.writelines(json.dumps(x) + "\n" for x in lines)
    if a.whole_rounds:
        names = {name for engine, searched, refresh, name in RUNS if wanted(a.only, engine, searched, refresh)}
        aside = f"{a.folder}/thrown-away.jsonl"
        half = {r for r in range(1, a.rounds + 1) if 0 < len({x["name"] for x in lines[1:] if x["round"] == r}) < len(names)}
        # A round that others disturbed is run again by all as well, but only once: on a machine that's never quiet it wouldn't end.
        again = {json.loads(x)["round"] for x in open(aside) if "disturbed" in json.loads(x)} if os.path.exists(aside) else set()
        disturbed = {x["round"] for x in lines[1:] if disturbed_by(x)} - half - again
        if half | disturbed:
            with open(aside, "a") as f:
                f.writelines(json.dumps({**x, **({"disturbed": disturbed_by(x)} if x["round"] in disturbed else {})}) + "\n" for x in lines[1:] if x["round"] in half | disturbed)
        if disturbed:
            print(f"round {', '.join(map(str, sorted(disturbed)))} didn't count: all engines run it again", flush=True)
            lines = lines[:1] + [x for x in lines[1:] if x["round"] not in disturbed]
            with open(path, "w") as f:
                f.writelines(json.dumps(x) + "\n" for x in lines)
        if half:
            lines = lines[:1] + [x for x in lines[1:] if x["round"] not in half]
            print(f"round {', '.join(map(str, sorted(half)))} was stopped in the middle: all engines run it again", flush=True)
            with open(path, "w") as f:
                f.writelines(json.dumps(x) + "\n" for x in lines)
    done = {(x["round"], x["name"]) for x in lines[1:]}

    def note(**x):
        lines.append(x)
        with open(path, "a") as f:
            f.write(json.dumps(x) + "\n")
        summary(a, lines)

    for r in range(1, a.rounds + 1):
        for engine, searched, refresh, name in RUNS:
            if (r, name) in done or not wanted(a.only, engine, searched, refresh):
                continue
            spent = time.time() - began
            if spent > a.hours * 3600 - a.limit - 120:
                print(f"no time for more after {spent / 3600:.1f} hours")
                return summary(a, lines, True)
            # Where it doesn't fit on the disk twice, all rounds go on with the same store, and with what the one before left in it. While one runs
            # it's called `now`, so that after a stop in the middle it's loaded anew.
            loaded, store, log = f"{stores}/{engine}-{searched}", f"{stores}/now", f"{a.folder}/log-{engine}"
            print(f"{time.strftime('%H:%M:%S')} round {r}: {name}", flush=True)
            # Unless it only has to be asked what it has, which takes a minute and not twenty.
            if os.path.exists(f"{store}/unfinished"):
                whose = f"{stores}/" + open(f"{store}/unfinished").read()
                if not os.path.exists(whose):
                    os.rename(store, whose)
            shutil.rmtree(store, ignore_errors=True)
            if not os.path.exists(loaded):
                ended, said = called([*front, "load", engine, store, f"{a.folder}/shop", str(a.products), "--searched", searched], a.limit * 3, env, log)
                if ended != 0:
                    note(round=r, name=name, ended=f"loading: {ended}", result=None)
                    continue
                with open(f"{a.folder}/loads.jsonl", "a") as f:
                    f.write(json.dumps(said) + "\n")
                os.rename(store, loaded)
            # Each run starts from the same store. The last one that needs it takes it, as two of Meilisearch's may not fit on the disk.
            # Elasticsearch's settings name the folder, so they're made anew.
            later = [x for x in RUNS[RUNS.index((engine, searched, refresh, name)) + 1 :] if x[:2] == (engine, searched) and (r, x[3]) not in done]
            size = sum(f.stat().st_blocks * 512 for f in pathlib.Path(loaded).rglob("*") if f.is_file())
            unfinished = os.path.exists(f"{loaded}/unfinished")
            once = unfinished or engine in a.one_store or os.path.exists(f"{loaded}/changed.json") or shutil.disk_usage(stores).free < size + (6 << 30)
            if once or r == a.rounds and not later and not a.keep:
                if once and engine != "elasticsearch":
                    with open(f"{loaded}/unfinished", "w") as f:
                        f.write(f"{engine}-{searched}")
                os.rename(loaded, store)
            else:
                subprocess.run(["cp", "-a", loaded, store], check=True)
            for x in ("config", "log", "logs"):
                shutil.rmtree(f"{store}/{x}", ignore_errors=True) if os.path.isdir(f"{store}/{x}") else os.path.exists(f"{store}/{x}") and os.remove(f"{store}/{x}")
            os.sync()
            s = a.seconds
            ended, said = called([*front, "run", engine, store, f"{a.folder}/shop", str(a.products), "--parts", *([] if a.no_most else ["most"]), "both", "--kinds", *a.kinds, "--most", str(max(3, min(60, s // 3))), "--hold", str(s if a.hold is None else a.hold),
                                  "--seconds", str(s), "--rates", *map(str, a.rates), "--batch", "100", "--senders", "4", "--connections", "4", "--window", "1000",
                                  "--warm", str(a.warm), *(["--times"] if a.times else []), *(["--refresh", refresh] if refresh else []), *(["--changed", f"{store}/changed.json"] if once else []), *(["--unfinished"] if unfinished else [])], a.limit, env, log)
            if os.path.exists(f"{store}/unfinished"):
                os.remove(f"{store}/unfinished")
            note(round=r, name=name, ended=ended, result=said, processor=processor())
            if once and ended == 0 and (a.keep or later or r < a.rounds):
                os.rename(store, loaded)
    shutil.rmtree(f"{stores}/now", ignore_errors=True)
    summary(a, lines, True)


def middle(values, form="{:,.0f}"):
    """The middle one of the rounds, and the lowest and highest if there are several."""
    values = [v for v in values if v is not None]
    if not values:
        return "–"
    text = form.format(statistics.median(values))
    return text if len(values) == 1 else f"{text} ({form.format(min(values))} to {form.format(max(values))})"


def against(x):
    """What speaks against a run, if anything. That an engine fell behind is a result."""
    r, out = x["result"], []
    if x["ended"] != 0 or not r:
        return [f"{x['name']}: ended with {x['ended']}"]
    if r.get("wrong") != 0 and not isinstance(r.get("wrong"), str):
        out.append(f"{x['name']}: {r.get('wrong', 'unknown')} wrong answers")
    return out + disturbed_by(x)


def disturbed_by(x):
    """What had nothing to do with the engine: clients that were too busy, and others on the same processors."""
    r, out = x["result"] or {}, []
    for p in [r.get("most", {}), *r.get("held", []), *r.get("both", [])]:
        c = p.get("clients")
        if c and max(c["busy"], c["busiest"]) >= CLIENTS:
            out.append(f"{x['name']}: the clients used {c['busy']:.0%} of their cores, one of them {c['busiest']:.0%} of a core")
    if (u := r.get("used")) and u["others"] + u["stolen"] + u.get("throttled", 0) >= OTHERS:
        out.append(f"{x['name']}: others had {u['others']:.1%} of the time of our cores, the host {u['stolen']:.1%}, and {u.get('throttled', 0):.1%} we were made to wait")
    return out


def seen(both, which, form):
    """How long until changes were seen. The race gives up on one after a minute."""
    values = [b["visible"].get(which) for b in both]
    return "over 60,000" if any(v and v >= 60000 for v in values) else middle(values, form)


def highest(result, rule):
    """The highest rate that was held by a rule, 0 if none of those tried was."""
    return max((x["a second"] for x in result.get("held", []) if x[rule]), default=0) if result.get("held") else None


def summary(a, lines, last=False):
    head, runs = lines[0], lines[1:]
    out = [f"# Price and stock changes on {head['how']['products']:,} products", "",
           f"{', '.join(dict.fromkeys(x['name'].split(',')[0] + ' ' + x['result']['version'] for x in runs if x['result'])) or 'Nothing yet'}, in turns on one machine, {max((x['round'] for x in runs), default=0)} rounds. "
           "The middle of the rounds, with the lowest and highest.", ""]
    out += [f"- {k}: {json.dumps(v) if isinstance(v, dict) else v}" for k, v in head["machine"].items()]
    by = {name: [x["result"] for x in runs if x["name"] == name and x["result"]] for *_, name in RUNS}
    behind, uncounted = [], False
    for kind, rate in [(kind, rate) for kind in head["how"]["kinds"] for rate in head["how"]["rates"]]:
        out += ["", f"## With {rate:,} changes{'' if kind == 'mix' else f' ({kind})'} and 100 searches a second, for {head['how']['seconds']} seconds", "",
                "| | done a second | visible, half within, ms | 99 of 100 within, ms | changes looked at | seconds behind at most | written per change, bytes | searches, 99 of 100 within, ms | most memory, MB |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for name, rs in by.items():
            both = [b for r in rs for b in r.get("both", []) if b["a second"] == rate and b["kind"] == kind]
            if not both:
                continue
            fell = [b["fell behind after"] for b in both if "fell behind after" in b]
            behind.extend(f"- {name}, {kind}, {rate:,} a second: ended after {t} seconds" for t in fell)
            out.append(f"| {name}{', fell behind' if fell else ', piles up' if any(b['piles up'] for b in both) else ''} | {middle([b['done a second'] for b in both])}{' or more' if any(b.get('still waiting') for b in both) else ''} | {seen(both, 'p50', '{:,.1f}')} | {seen(both, 'p99', '{:,.0f}')} | {sum(b['visible']['of'] for b in both):,} | {middle([b['most behind'] / rate for b in both], '{:,.1f}')} | "
                       f"{middle([b['written until done'] / b['changes'] for b in both])} | {middle([b['searches']['all'].get('p99') for b in both], '{:,.1f}')} | {middle([r['memory'] / 1e6 for r in rs if 'memory' in r])} |")
    if behind:
        out += ["", "Fell behind, by the rule in the README that was set before these runs. *Done a second* is what they reached until the last change that was done. A batch that was still in the works doesn't count, hence \"or more\":", "", *behind]
    out += ["", "*Visible* is from when a change was due until a search shows what's new. One that isn't seen within a minute counts as that. The memory is without cached files.", ""]
    if any("most" in r for rs in by.values() for r in rs):
        out += ["## Changes a second, without searches", "", "| | most | keeps up: never more than 5 s behind | keeps up by the rule before: at most 1 s behind at the end |", "|---|---:|---:|---:|"]
    for name, rs in by.items():
        if any("most" in r for r in rs):
            out.append(f"| {name} | {middle([r['most']['a second'] for r in rs if 'most' in r])} | {middle([highest(r, 'held') for r in rs])} | {middle([highest(r, 'one second at the end') for r in rs])} |")
    if any("held" in r for rs in by.values() for r in rs):
        out += ["", "Rates of 90, 70, 50 and 30% of the most were tried, from the highest down; 0 means that none of them was held. The rule with five seconds was chosen after first results had been seen: by the "
                "one before, Meilisearch, which does many changes together, held none of the rates tried on it. So both are here.", ""]
    clients = [(p["clients"], x["name"]) for x in runs if x["result"] for p in [x["result"].get("most", {}), *x["result"].get("held", []), *x["result"].get("both", [])] if "clients" in p]
    if clients:
        busy, busiest = max(clients, key=lambda c: c[0]["busy"]), max(clients, key=lambda c: c[0]["busiest"])
        out += [f"The clients had {busy[0]['cores']} cores and used at most {busy[0]['busy']:.0%} of them ({busy[1]}). The busiest of their processes used {busiest[0]['busiest']:.0%} of a core ({busiest[1]}). "
                f"They held at most {max(c['memory'] for c, _ in clients) / 1e9:.1f} GB, counted after each part.", ""]
    used = [(name, [r["used"] for r in rs if "used" in r]) for name, rs in by.items()]
    if any(u for _, u in used):
        out += ["## What they used", "", "| | larger share of memory before and after, MB (PSS) | most in memory, MB (VmHWM) | disk, GB | others on our cores | taken by the host | load of the machine, mean and most |", "|---|---:|---:|---:|---:|---:|---:|"]
        out += [f"| {name} | {middle([x['PSS'] / 1e6 for x in u])} | {middle([x['VmHWM'] / 1e6 for x in u])} | {middle([x['disk'] / 1e9 for x in u], '{:,.1f}')} | {middle([x['others'] * 100 for x in u], '{:.1f}%')} | "
                f"{middle([x['stolen'] * 100 for x in u], '{:.1f}%')} | {middle([x['load']['mean'] for x in u], '{:.1f}')}, {max(x['load']['most'] for x in u):.1f} |" for name, u in used if u]
        out += ["", "This is what was used, not a limit. PSS and VmHWM contain cached files that the engine has mapped. *Others* is the time that programs which aren't of this race ran on its cores.", ""]
    out += ["## Do the rounds count?", ""]
    for r in sorted({x["round"] for x in runs}):
        why = [w for x in runs if x["round"] == r for w in against(x)]
        missing = [name for engine, searched, refresh, name in RUNS if wanted(head["how"]["only"], engine, searched, refresh) and not any(x["name"] == name and x["round"] == r for x in runs)]
        why += [f"{name}: not run yet" for name in missing]
        out += [f"Round {r} " + ("counts." if not why else "doesn't count:")] + [f"- {w}" for w in why] + [""]
        uncounted = uncounted or bool(why)
    out += [f"It counts if every engine came to the end of its run or was stopped by the rule for falling behind, everything that was read back is right, the clients used under {CLIENTS:.0%} of their cores, "
            f"and other programs and the host took under {OTHERS:.0%} of the time of its cores, in each run.", "", "## Were they right?", ""]
    left = [x for x in runs if x["ended"] == 0 and x["result"] and isinstance(x["result"].get("wrong"), str)]
    out += [f"- {x['name']}, round {x['round']}: {x['result']['wrong']}, as it fell behind" for x in left]
    bad = [x for x in runs if x not in left and (x["ended"] != 0 or not x["result"] or x["result"].get("wrong") != 0)]
    out += [f"- {x['name']}, round {x['round']}: ended with {x['ended']}, wrong answers: {(x['result'] or {}).get('wrong', 'not compared')}" for x in bad]
    out.append(f"{len(runs) - len(bad)} of {len(runs)} runs ended well, {len(runs) - len(bad) - len(left)} of them with 0 wrong of 304 comparisons each.")
    text = "\n".join(out) + "\n"
    with open(f"{a.folder}/summary.new", "w") as f:
        f.write(text)
    os.replace(f"{a.folder}/summary.new", f"{a.folder}/summary.md")
    if last:
        print(text)
        sys.exit(bool(bad) or uncounted or not runs)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["fetch", "race"]), p.add_argument("folder", type=os.path.abspath)
    p.add_argument("--products", type=int, default=500_000), p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--seconds", type=int, default=60, help="how long each part lasts. Less than 60 is only good for trying")
    p.add_argument("--hold", type=int, help="seconds for each of the rates that are tried without searches, if not --seconds. 0 leaves them out")
    p.add_argument("--kinds", nargs="*", default=["mix"], help="what changes, as race.py has it: one part for each kind and rate")
    p.add_argument("--no-most", action="store_true", help="don't look for the most changes a second without searches")
    p.add_argument("--rates", type=int, nargs="*", default=[1000], help="changes a second beside the searches, one part for each")
    p.add_argument("--limit", type=int, default=900, help="seconds that one run may take, and a third of what a load may")
    p.add_argument("--hours", type=float, default=3.7, help="no run is begun that might not end within this")
    p.add_argument("--cores", type=int, nargs=2, metavar=("SERVER", "CLIENTS"), help="how many of the cores given each side gets, if not three quarters and the rest")
    p.add_argument("--whole-rounds", action="store_true", help="when started again after a stop in the middle of a round, all engines run that round again, not only those that were missing. So they do, once, with a round that others disturbed")
    p.add_argument("--warm", type=int, default=0, help="seconds of changes and searches before the first kind, which don't count")
    p.add_argument("--times", action="store_true", help="keep each search's and each looked-for change's time, as race.py says")
    p.add_argument("--keep", action="store_true", help="leave the stores, for a race in another folder that has the same `stores`")
    p.add_argument("--one-store", nargs="*", default=[], choices=["sic", "elasticsearch", "meilisearch"], help="who goes on with one store through all rounds, as if a second one didn't fit on the disk")
    p.add_argument("--only", nargs="*", choices=[*dict.fromkeys(x for e, f, how, _ in RUNS for x in (e, f"{e}-{f}", *([f"{e}-{how}"] if how else [])))])
    a = p.parse_args()
    fetch(a) if a.what == "fetch" else race(a)


if __name__ == "__main__":
    main()
