#!/bin/bash
#SBATCH --job-name=sic-check --nodes=1 --ntasks=1 --cpus-per-task=8 --mem=20G --time=01:30:00 --no-requeue --signal=B:TERM@90
# 1-check.sh NEW BASE [--load]
#   Decides     may this commit go into the next nightly. GOOD: it's merged. NOT GOOD: it goes back with the searches that got dearer
#   Does        builds both, loads 10.3 million papers with BASE once, and with NEW too if it writes another format, can't open BASE's store, or with --load.
#               Then 560 searches with counts and whole replies compared, and 81 cold ones with bytes and rounds of the disk
#   Needs       8 cores, 20 GB, 1.5 hours, 60 GB on the node's own disk. At most 9.8 SU, likely 3, with two loads 6
#   Before      ./fetch.sh NEW BASE. OPENALEX is the folder with 0000.ndjson.gz to 0102.ndjson.gz, only read
#   Comes back  result.txt, at most 50 lines, printed too. result.json stays in $SHARE/sic-batch/results/check-NEW-BASE
#   Ends with   0 GOOD, 1 NOT GOOD, 2 no answer
new=${1:?NEW} base=${2:?BASE}; shift 2; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}; . "$batch/node.sh" "check-${new:0:8}-${base:0:8}"
room 60; links; results() { cp "$here"/work/result.* "$here/log.txt" "$to/" 2>/dev/null; }
RECORDS=${RECORDS-10300310} papers=${OPENALEX:?} stores=(--stores "$sic/stores")
# TRY=yes: two files of papers, nothing kept. With the same commit twice it has to say GOOD.
[ -z "${TRY:-}" ] || { mkdir "$here/papers"; ln -s "$OPENALEX"/000[01].ndjson.gz "$here/papers/"; papers=$here/papers stores=() FILES=2 RECORDS=; }
files=$(ls "$papers"/*.ndjson.gz | wc -l); [ "$files" = "${FILES:-103}" ] || { echo "NOT STARTED: $files files of papers"; exit 2; }
program "$base"; program "$new"
run 80 python3 "$tools/bench/candidate.py" "$here/work" "$sic/programs/$base" "$sic/programs/$new" "$papers" "${stores[@]}" ${RECORDS:+--records "$RECORDS"} --cores "$cores" --minutes 70 "$@" 2> "$here/log.txt" > "$here/out.txt"
s=$?; [ -s "$here/work/result.txt" ] && cat "$here/work/result.txt" || { echo "NO ANSWER, ended with $s"; tail -20 "$here/log.txt" | cut -c1-200; s=2; }; exit $s
