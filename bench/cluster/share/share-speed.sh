#!/bin/bash
#SBATCH --job-name=sic-share --cpus-per-task=2 --mem=4G --time=00:05:00 --no-requeue --signal=B:TERM@30 --output=share-%A-%a.txt
# sbatch --array=0-3 share-speed.sh, read it, then --array=0-15, and --array=0-59 only if that one says so
#   Decides     whether 60 jobs can fill slices of OpenAlex from SHARE, or have to read OpenAlex's own files from outside, for all of it in ten minutes
#   Does        all jobs of a step start together, read packed files for 15 seconds, then write at most 512 MB each and take it away again.
#               The first job of a step of 4 then reads 300 MB of one public file of OpenAlex from outside, and nothing else does
#   Needs       2 cores, 4 GB, 5 minutes at most for each job:   4 jobs at most 0.5 SU, likely 0.2 | 16: at most 2, likely 0.7 | 60: at most 7.5, likely 2.5
#   Strains     SHARE for about a minute a step. Writes there 2, 8 and 31 GB, for less than a minute
#   Before      SHARE is lasting storage. FILES has OpenAlex's files, else $SHARE/sic-oa/files. Best not read for some hours. No fetch.sh, no sic
#   Comes back  the output of job 0 of each step (share-…-0.txt), some 8 lines
#   Ends with   0 if all jobs of the step were there and nothing failed. Nothing stays but the numbers in $SHARE/sic-batch/results/share
set -uo pipefail; export LC_ALL=C
: "${SHARE:?say where the lasting storage is}"; to=$SHARE/sic-batch/results/share; mkdir -p "$to" || exit 2
exec python3 -I - "$SHARE" "${FILES:-$SHARE/sic-oa/files}" "$to" "${SLURM_ARRAY_TASK_ID:?start it with --array}" "${SLURM_ARRAY_TASK_COUNT:?}" "${SLURM_ARRAY_JOB_ID:?}" <<'P'
import json, os, random, signal, sys, threading, time, urllib.request
share, files, to, me, n, job = *sys.argv[1:4], *map(int, sys.argv[4:7])
SECONDS, BLOCK, MOST_READ, MOST_WRITTEN, OUTSIDE = 15, 4 << 20, 8 << 30, 512 << 20, 300_000_000
STEPS = {4: 0, 16: 4, 60: 20}   # the first of the 80 parts of the files that a step reads, so none reads what another has just read
if n not in STEPS or not 0 <= me < n: sys.exit("NOT STARTED: a step has 4, 16 or 60 jobs")
place, out = f"{to}/{job}", f"{share}/sic-speed-{job}-{me}"
signal.signal(signal.SIGTERM, lambda *_: sys.exit("ended from outside"))

def note(kind, text):
    with open(f"{place}/{kind}-{me}.new", "w") as f: f.write(text)
    os.rename(f"{place}/{kind}-{me}.new", f"{place}/{kind}-{me}")
def there(kind): return [x for x in os.listdir(place) if x.startswith(kind + "-") and not x.endswith(".new")]
def wait(kind, seconds):
    end = time.time() + seconds
    while len(there(kind)) < n:
        if time.time() > end: return False
        time.sleep(0.5)
    return True

def read(mine):
    start, got = time.time(), 0
    for path in mine:
        fd = os.open(path, os.O_RDONLY)
        try:
            while time.time() < start + SECONDS and got < MOST_READ:
                some = os.read(fd, BLOCK)
                if not some: break
                got += len(some)
        finally: os.close(fd)
        if time.time() >= start + SECONDS or got >= MOST_READ: break
    return start, time.time(), got

def write():
    some, start, put = os.urandom(BLOCK), time.time(), 0
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        while time.time() < start + SECONDS and put < MOST_WRITTEN:
            put += os.write(fd, some[put // BLOCK % 4096:] + some[:put // BLOCK % 4096])
        os.fsync(fd)
    finally: os.close(fd)
    end = time.time(); os.remove(out)
    return start, end, put

def outside():
    # One file of OpenAlex, first over one connection, then over eight. Public data, and no more than 300 MB of it.
    known = json.load(open(f"{share}/sic-oa/manifest.json"))["files"]
    url = next(x["url"] for x in known if x["meta"]["content_length"] >= OUTSIDE).replace("s3://openalex/", "https://openalex.s3.amazonaws.com/")
    def take(start, size, into):
        ask = urllib.request.Request(url, headers={"Range": f"bytes={start}-{start + size - 1}"})
        try:
            with urllib.request.urlopen(ask, timeout=10) as r:
                if r.status != 206: raise OSError(f"answered {r.status}")
                end = time.time() + 20
                while time.time() < end and (some := r.read(1 << 20)): into.append(len(some))
        except Exception as e: into.append(0); print(f"outside: {type(e).__name__} {e}"[:200])
    for many, start, size in ((1, 0, 100_000_000), (8, 100_000_000, 200_000_000)):
        got, began = [], time.time()
        them = [threading.Thread(target=take, args=(start + i * (size // many), size // many, got)) for i in range(many)]
        for t in them: t.start()
        for t in them: t.join()
        if not sum(got): print("OUTSIDE: this node can't read OpenAlex's public files itself"); return
        print(f"outside, {many} at once: {sum(got) / (time.time() - began) / 1e6:.0f} MB/s, {sum(got) / 1e6:.0f} MB")

def together(kind):
    all_ = [json.load(open(f"{place}/{x}")) for x in there(kind)]
    start, end = min(x[0] for x in all_), max(x[1] for x in all_)
    # While all were at it: what each did a second, added up, is too much if some were done sooner. Bytes over the whole time is too little.
    return sum(x[2] for x in all_) / (end - start) / 1e6, sum(x[2] / (x[1] - x[0]) for x in all_) / 1e6

os.makedirs(place, exist_ok=True)
mine = []
for folder, _, names in os.walk(files): mine += [os.path.join(folder, x) for x in names]
mine = sorted(x for x in mine if os.path.getsize(x) > 50_000_000)
random.Random(1).shuffle(mine)
mine = mine[STEPS[n] + me::80]
if not mine: sys.exit(f"NOT STARTED: no file for this job in {files}")
try:
    note("ready", "")
    if not wait("ready", 150): sys.exit("NOT STARTED: the other jobs of this step weren't there within 150 seconds")
    note("read", json.dumps(read(mine)))
    if not wait("read", 60): sys.exit("MISSING: another job has not read")
    note("wrote", json.dumps(write()))
    if me: sys.exit(0)
    if not wait("wrote", 60): sys.exit("MISSING: another job has not written")
finally:
    if os.path.exists(out): os.remove(out)
new = {"jobs": n, "read": together("read"), "wrote": together("wrote")}
for kind in ("read", "wrote"): print(f"{n} jobs {kind} {new[kind][0]:.0f} MB/s together ({new[kind][1]:.0f} while each was at it)")
json.dump(new, open(f"{to}/step-{n}.json", "w"))
if n == 4: outside(); print("Now the step of 16, once somebody has read this")
if n == 16:
    try: old = json.load(open(f"{to}/step-4.json"))
    except OSError: sys.exit("The step of 4 is missing, so nobody can say whether 60 are worth it")
    more = [new[k][0] / old[k][0] for k in ("read", "wrote")]
    print(f"Times what 4 did: read {more[0]:.1f}, wrote {more[1]:.1f}. " + ("It still grows: the step of 60 is worth it" if max(more) >= 1.5 else "It doesn't grow any more: NO step of 60"))
P
