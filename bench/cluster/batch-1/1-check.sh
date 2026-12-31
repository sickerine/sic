#!/bin/bash
#SBATCH --job-name=sic-check --nodes=1 --ntasks=1 --cpus-per-task=8 --mem=20G --time=01:30:00 --no-requeue --signal=B:TERM@90
# [SEARCHES=FILE] 1-check.sh NEW BASE [--load]
#   Decides     may this commit go into the next nightly. GOOD: it's merged. NOT GOOD: it goes back with the searches that got dearer
#   Does        builds both, loads 10.3 million papers with BASE, unless a store of BASE or at least of its format is kept, and with NEW too if it writes another format, can't open that one, or with --load.
#               Then 560 searches with counts and whole replies compared, the 100 half-typed ones of searches/half-typed-fields.json, a few minutes, with a line of their own,
#               and 81 cold ones with bytes and rounds of the disk
#   Needs       8 cores, 20 GB, 1.5 hours, 60 GB on the node's own disk. At most 9.8 SU, likely 3, with two loads 6. With BUILT=download each profile that isn't made yet is 0.7 more
#   Built       both with --lto alone, so that only the change shows. BUILT=download, the last check before a release: each as people download it, with its own profile if it can make one.
#               BUILT=both 1-check.sh NEW NEW --load: what NEW's profile alone does. node.sh says more
#   Before      ./fetch.sh NEW BASE. OPENALEX is the folder with 0000.ndjson.gz to 0102.ndjson.gz, only read
#               SEARCHES, a file here or a whole path, needs --load: both builds are then also asked these, in the store that NEW loaded, for a change that only a new load shows.
#               That's a second result below the first, some 10 minutes and 1 SU more
#   Comes back  result.txt, at most 50 lines, printed too, with the papers that each segment of both stores holds at its end. result.json stays in $SHARE/sic-batch/results/check-NEW-BASE, with …-alike, …-download or …-both behind it, as BUILT says.
#               Each store stays in $SHARE/sic-batch/stores under its format and the commit that wrote it, the five that were used last
#   Ends with   0 GOOD, 1 NOT GOOD, 2 no answer
new=${1:?NEW} base=${2:?BASE}; shift 2; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}; . "$batch/node.sh" "check-${new:0:8}-${base:0:8}"
room 60; links; results() { cp "$here"/work/result.* "$here/log.txt" "$to/" 2>/dev/null; cp "$here/own/result.txt" "$to/own-store.txt" 2>/dev/null; cp "$here/own/counts.json" "$to/own-store.json" 2>/dev/null; }
own=${SEARCHES:-}; [ -z "$own" ] || { [[ $own = /* ]] || own=$batch/$own; [ -s "$own" ] && [[ " $* " = *" --load "* ]] || { echo "NOT STARTED: SEARCHES needs a file that's there, and --load"; exit 2; }; }
RECORDS=${RECORDS-10300310} papers=${OPENALEX:?} stores=(--stores "$sic/stores")
# TRY=yes: two files of papers, nothing kept. With the same commit twice it has to say GOOD.
[ -z "${TRY:-}" ] || { mkdir "$here/papers"; ln -s "$OPENALEX"/000[01].ndjson.gz "$here/papers/"; papers=$here/papers stores=() FILES=2 RECORDS=; }
files=$(ls "$papers"/*.ndjson.gz | wc -l); [ "$files" = "${FILES:-103}" ] || { echo "NOT STARTED: $files files of papers"; exit 2; }
also=searches/half-typed-fields.json; [ -s "$batch/$also" ] || { echo "NOT ASKED: $also is missing, so nothing could be GOOD. NOT STARTED"; exit 2; }
builds "$base" "$new"
# What building took is gone, and what comes after needs its part.
minutes=$((80 - SECONDS / 60)); [ -z "$own" ] || minutes=$((minutes - 15)); [ $minutes -le 70 ] || minutes=70
run $((minutes + 7)) python3 "$tools/bench/candidate.py" "$here/work" "${programs[@]}" "$papers" --also "$batch/$also" "${stores[@]}" ${RECORDS:+--records "$RECORDS"} --cores "$cores" --minutes $minutes "$@" 2> "$here/log.txt" > "$here/out.txt"
s=$?; [ ! -s "$here/work/result.txt" ] || for x in base new; do [ ! -d "$here/work/$x/store" ] || python3 "$batch/rows.py" "$here/work/$x/store" >> "$here/work/result.txt" 2>> "$here/log.txt"; done
[ -s "$here/work/result.txt" ] && cat "$here/work/result.txt" || { echo "NO ANSWER, ended with $s"; tail -20 "$here/log.txt" | cut -c1-200; s=2; }
if [ -n "$own" ] && [ $s != 2 ]; then
  echo; echo "$(basename "$own") in the store that ${new:0:8} loaded:"
  run 14 python3 "$tools/bench/survey.py" "$here/own" "${programs[@]}" "$here/work/new/store" "$own" --rounds 4 --cores "$cores" --minutes 10 >> "$here/log.txt" 2>&1; o=$?
  cat "$here/own/result.txt" 2>/dev/null || { echo "NO ANSWER, ended with $o"; tail -5 "$here/log.txt" | cut -c1-200; o=2; }; [ $o = 0 ] || s=$o
fi; exit $s
