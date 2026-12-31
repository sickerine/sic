#!/bin/bash
#SBATCH --job-name=sic-survey93 --nodes=1 --ntasks=1 --cpus-per-task=8 --mem=48G --time=01:45:00 --no-requeue --signal=B:TERM@120
# 4-survey93.sh NEW BASE
#   Decides     which kind of search is mended next, and whether something that's fine at 10 million papers has to come out again because it's dearer at 93
#   Does        5,427 searches of 71 kinds with both builds, in the 93 million papers and in 10.3 million: counts, and whole replies compared
#   Needs       8 cores, 48 GB, 1.75 hours, 90 GB on the node's own disk. At most 18.4 SU, likely 11
#   Before      ./fetch.sh NEW BASE. Of BASE's format, the stores finished last are taken, and copied to the node: those of 3-load93.sh and 1-check.sh, or what stores.sh marks. Both builds have to read it
#   When        once a day, only if a search changed since the last time
#   Comes back  result.txt, at most 50 lines, printed too, and dearest.tsv with the 100 dearest. All else stays in $SHARE/sic-batch/results/survey-NEW-BASE
#   Ends with   0 all asked, 1 a reply differs, 2 searches are missing: the same command goes on
new=${1:?NEW} base=${2:?BASE}; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}; . "$batch/node.sh" "survey-${new:0:8}-${base:0:8}"
room "${ROOM:-90}"; links; program "$base"; program "$new"; mkdir "$here/work"; minutes=$((90 - SECONDS / 60)); [ $minutes -le 75 ] || minutes=75; cp "$to/counts.json" "$here/work/" 2>/dev/null
results() { cp "$here"/work/{result.txt,dearest.tsv,dearer.tsv,counts.json} "$here/log.txt" "$to/" 2>/dev/null; }
run $((minutes + 10)) python3 "$tools/bench/survey.py" "$here/work" "$built/$base" "$built/$new" "$sic/stores93" "$tools/bench/questions/survey.json" --small "$sic/stores" --cores "$cores" --minutes "${MINUTES:-$minutes}" ${FIRST:+--first "$FIRST"} > "$here/log.txt" 2>&1
s=$?; [ -s "$here/work/result.txt" ] && cat "$here/work/result.txt" || { echo "NO ANSWER, ended with $s"; tail -20 "$here/log.txt" | cut -c1-200; s=2; }; exit $s
