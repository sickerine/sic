"""Times changed settings of an index of papers, sic and Meilisearch in turns on one machine: settings_trial.py PAPERS ROUNDS GROUP PROGRAM...

Programs are named after their files. Meilisearch only takes part in the first round, as it takes so long."""
import collections, concurrent.futures, gzip, itertools, json, os, shutil, statistics, subprocess, sys, tempfile, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "bench"))
from bench import SETS, create, clock, disk, settle, start, stop, used
from openalex import document

PLACE = "https://openalex.s3.amazonaws.com/data/jsonl/works/updated_date=2025-10-10/part_%04d.gz"
PARTS, EACH = 4, 50_000
GROUPS = {"fields": ("same", "7 stop", "another", "a short", "a long", "a filter"), "words": ("same", "7 stop", "a language", "no language", "2 dict"), "cuts": ("same", "a non-", "a rare")}
TITLE, ABSTRACT, AUTHORS = "title", "abstract", "authorships.author.display_name"
FILTERS = sorted({*SETS["openalex"]["settings"]["filterableAttributes"]})
# Each is followed by the one that takes it back.
CHANGES = [
    ("same again", {"searchableAttributes": [TITLE, ABSTRACT, AUTHORS]}),
    ("another order", {"searchableAttributes": [ABSTRACT, TITLE, AUTHORS]}),
    ("another order", {"searchableAttributes": [TITLE, ABSTRACT, AUTHORS]}),
    ("a short field less", {"searchableAttributes": [TITLE, ABSTRACT]}),
    ("a short field more", {"searchableAttributes": [TITLE, ABSTRACT, AUTHORS]}),
    ("a long field less", {"searchableAttributes": [TITLE, AUTHORS]}),
    ("a long field more", {"searchableAttributes": [TITLE, ABSTRACT, AUTHORS]}),
    ("7 stop words more", {"stopWords": ["a", "an", "and", "in", "of", "on", "the"]}),
    ("7 stop words less", {"stopWords": []}),
    ("a non-separator more", {"nonSeparatorTokens": ["-"]}),
    ("a non-separator less", {"nonSeparatorTokens": []}),
    ("a rare separator more", {"separatorTokens": ["×"]}),
    ("a rare separator less", {"separatorTokens": []}),
    ("2 dictionary words more", {"dictionary": ["et al.", "J. R. R."]}),
    ("2 dictionary words less", {"dictionary": []}),
    ("a language named", {"localizedAttributes": [{"attributePatterns": ["*"], "locales": ["eng"]}]}),
    ("no language named", {"localizedAttributes": None}),
    ("a filter more", {"filterableAttributes": FILTERS + ["publication_date"]}),
    ("a filter less", {"filterableAttributes": FILTERS}),
]
ASKED = ["the", "The", "smith", "et al", "well-known", "results in"]


def note(*parts):
    print(f"{time.strftime('%H:%M:%S')}", *parts, flush=True)


def convert(k, papers):
    """The papers of one file of the snapshot, EACH to a file."""
    made = []
    with subprocess.Popen(["curl", "-fsSL", "--retry", "3", PLACE % k], stdout=subprocess.PIPE) as p:
        lines = gzip.open(p.stdout)
        for n in range(papers // PARTS // EACH):
            made.append(f"{n:03}-{k}.ndjson")
            with open(made[-1], "w") as f:
                f.writelines(map(document, itertools.islice(lines, EACH)))
        p.kill()
    return made


def main():
    papers, rounds, group = int(sys.argv[1]), int(sys.argv[2]), GROUPS[sys.argv[3]]
    programs = {os.path.basename(p): os.path.abspath(p) for p in sys.argv[4:] if os.path.exists(p)}
    changes = [c for c in CHANGES if c[0].startswith(group)]
    differ, free = [], [shutil.disk_usage(".").free]
    note("processors", os.cpu_count(), "free GB", shutil.disk_usage(".").free // 10**9, *(subprocess.check_output([p, "--version"], text=True).strip() for p in programs.values()))
    with concurrent.futures.ProcessPoolExecutor(PARTS) as pool:
        files = sorted(f for made in pool.map(convert, range(PARTS), [papers] * PARTS) for f in made)
    note("papers ready, free GB", shutil.disk_usage(".").free // 10**9)
    servers, loads = {}, {}
    try:
        for name, program in programs.items():
            folder = tempfile.mkdtemp(dir=".")
            process, client, _ = start(program, os.path.abspath(folder))
            servers[name] = (process, client, folder)
            create(client, SETS["openalex"]["settings"])
            began, before = clock(), used(process)
            for file in files:
                with open(file, "rb") as body:
                    client.wait(client.ask("POST", "/indexes/docs/documents", body, "application/x-ndjson")["taskUid"])
                free.append(shutil.disk_usage(".").free)
                if name == list(programs)[-1]:
                    os.unlink(file)
            ready = clock() - began
            rest = settle(process, client, 60) - began
            assert client.ask("GET", "/indexes/docs/stats")["numberOfDocuments"] == papers
            loads[name] = (ready, rest, used(process) - before, disk(folder))
            note("load", name, "ready %.1f s, at rest %.1f s, processor %.1f s, disk %d MB" % (*loads[name][:3], loads[name][3] / 1e6))
        def totals(client):
            return [client.ask("POST", "/indexes/docs/search", json.dumps({"q": q, "matchingStrategy": "all", "hitsPerPage": 1, "attributesToRetrieve": ["id"]}))["totalHits"] for q in ASKED]

        took = collections.defaultdict(list)
        began = clock()
        for r in range(rounds):
            if r and (clock() - began) / r * (r + 1) > float(os.environ.get("LIMIT", "6000")):
                note("no time for round", r)
                break
            for i, (what, change) in enumerate(changes):
                found = {}
                for name in list(servers)[::1 if (r + i) % 2 == 0 else -1]:
                    if r and name == "meilisearch":
                        continue
                    process, client, folder = servers[name]
                    before, at = used(process), clock()
                    client.wait(client.ask("PATCH", "/indexes/docs/settings", json.dumps(change))["taskUid"])
                    done = clock() - at
                    # Three seconds of rest are waited for, but don't count.
                    rest = max(done, settle(process, client, 60) - at)
                    spent = used(process) - before
                    took[what, name].append((done, rest, spent))
                    found[name] = totals(client)
                    note(r, what, name, "%.2f %.2f %.2f" % (done, rest, spent))
                if len(set(map(tuple, found.values()))) > 1:
                    note(r, what, "TOTALS DIFFER", found)
                    differ.append(f"totals differ, round {r}, {what}: {found}")
                free.append(shutil.disk_usage(".").free)
        print("thousands of instructions: none, these are seconds, middle of the rounds")
        for name, x in loads.items():
            print(f"load {name}: {papers} papers, ready {x[0]:.1f}, at rest {x[1]:.1f}, processor {x[2]:.1f}, disk {x[3] / 1e6:.0f} MB")
        print(f"{os.cpu_count()} processors, least free on the disk {min(free) / 1e9:.0f} GB, asked {ASKED}")
        print(f"{'change':26}" + "".join(f"{n[:9]:>9}{'at rest':>9}{'proc.':>8}   " for n in servers) + "lowest and highest of each")
        for what in dict.fromkeys(w for w, _ in changes):
            row = f"{what:26}"
            ends = []
            for name in servers:
                x = took[what, name]
                m = [statistics.median(c) for c in zip(*x)]
                row += f"{m[0]:9.2f}{m[1]:9.2f}{m[2]:8.2f}   "
                ends.append(f"{min(x)[0]:.2f}-{max(x)[0]:.2f} ({len(x)})")
            print(row + ", ".join(ends))
        for line in differ:
            print(line)
        print("! is more than nothing here")
        print("More than 2% worse: nothing")
    finally:
        for process, _, folder in servers.values():
            stop(process)
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
