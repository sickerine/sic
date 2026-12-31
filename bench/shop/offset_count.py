"""Count the uninstrumented index writer on copies of the same warm shop."""
import csv, itertools, json, os, shutil, statistics, struct, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from count import opened

root = Path(os.environ["RUNNER_TEMP"])
store, data, out = map(Path, sys.argv[1:])
parts = list((store / "data").rglob("*.seg"))
assert len(parts) == 1, parts
work = root / "warm"
work.mkdir()
with (data / "products-2000000.ndjson").open("rb") as f:
    lines = list(itertools.islice(f, 2048))
(work / "seed.ndjson").write_bytes(b"".join(lines))
(work / "original.ndjson").write_bytes(lines[0])
for i in range(41):
    row = json.loads(lines[47 * i])
    row["price"] = 1200000000.25 + i
    (work / f"{i}.ndjson").write_text(json.dumps(row, ensure_ascii=False) + "\n")
subprocess.run([root / "warm-base", "--warm", work / "small", "seed"], cwd=work, check=True)
pairs = []
for event in (1, 0, 5, 3):
    try:
        pairs.append((event, opened(event, True), opened(event, False)))
    except SystemExit:
        if event == 1:
            raise
        print("Unavailable event", event)

def now():
    def read(fd):
        return struct.unpack("Q", os.read(fd, 8))[0]
    return [read(all_tasks) - read(own) for _, all_tasks, own in pairs]

def measure(source, n, mode):
    with tempfile.TemporaryDirectory(dir=work) as temp:
        db = Path(temp) / "db"
        shutil.copytree(source, db)
        with subprocess.Popen([root / ("warm-" + mode), "--warm", db, str(n), json.loads(lines[0])["id"]], cwd=work,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
            assert p.stdout.readline().strip() == "ready"
            before = now()
            p.stdin.write("\n")
            p.stdin.flush()
            done = p.stdout.readline().strip()
            after = now()
            p.stdin.write("\n")
            p.stdin.flush()
            assert done == "done" and p.wait() == 0
            assert after[0] > before[0] + 40000
            return [(b - a) / 40 for a, b in zip(before, after)]

with out.open("w") as f:
    writer = csv.writer(f)
    writer.writerow(["size", "pair", "build"] + [{1:"instructions",0:"cycles",5:"branch_misses",3:"cache_misses"}[e] for e, _, _ in pairs])
    for n, source in [(2048, work / "small"), (2000000, parts[0].parent)]:
        counts = {"base": [], "owned": []}
        for j in range(1, 6):
            for mode in (("base", "owned") if j % 2 else ("owned", "base")):
                values = measure(source, n, mode)
                counts[mode].append(values[0])
                writer.writerow([n, j, mode, *values])
                f.flush()
        print(n, "warm user instructions per upload", counts, statistics.median(counts["owned"])/statistics.median(counts["base"]) - 1)
