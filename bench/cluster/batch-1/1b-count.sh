#!/bin/bash
#SBATCH --job-name=sic-count --nodes=1 --ntasks=1 --cpus-per-task=4 --mem=16G --time=00:45:00 --no-requeue --signal=B:TERM@90
# 1b-count.sh NEW BASE 10|93|STORE [SEARCHES]      BUILT=download: each as people download it. Else both with --lto alone, so that only the change shows
#   Decides     does this change make these searches cheaper or dearer in a store of 10.3 or 93 million papers, and are the replies the same
#   Does        copies a store of that size in BASE's format to the node, the one that BASE wrote, else NEW's, else the one that was finished last, asks both builds each search in turns, four rounds, and compares whole replies. It loads nothing
#   Needs       10: 4 cores, 16 GB, 0.75 hours, 15 GB on the node's own disk. At most 3.1 SU, likely 1. With BUILT=download each profile that isn't made yet takes 10 minutes and 0.7 SU more
#               93: sbatch --mem=32G --time=01:15:00, 80 GB on the node's own disk. At most 8 SU, likely 4
#   QUIET=yes   for a build that prepares something when it opens the store: each server first gets a few searches, and counting starts once it has had nothing to do for two seconds, after three
#               minutes at the latest. The result says how long that took. Likely 0.3 SU more
#   Before      ./fetch.sh NEW BASE, and ./stores.sh to see which stores there are. Both builds have to read the format
#               STORE, if it has to be this one, is a name in $SHARE/sic-batch/stores like sic-9-f52e0da2, or a whole path of a folder with data/ and at-rest.json. The result says which was asked and who wrote it
#               SEARCHES is a file here or a whole path: a list of [kind, body], {"settings": {"pagination": …}, "searches": that list}, or a search a line. Without it, the usual 560
#   Comes back  result.txt, at most 50 lines, printed too. counts.json, dearer.tsv and, of searches with showRankingScoreDetails, NEW's whole replies in replies.ndjson stay in $SHARE/sic-batch/results/count-NEW-BASE-SIZE-SEARCHES, with …-alike, …-download or …-both behind it, as BUILT says
#   Ends with   0 all asked, 1 a reply differs or only one build refuses a search, 2 no answer or searches are missing: then the same command goes on
new=${1:?NEW} base=${2:?BASE} size=${3:?10, 93 or a store} searches=${4:-}; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}
[[ $size = */* ]] || [ ! -d "${SHARE:-}/sic-batch/stores/$size/store" ] || { named=$size; size=$SHARE/sic-batch/stores/$size/store; }
name=$(basename "${searches:-usual}") which=$size; [[ $size != /* ]] || which=${named:-store$(cksum <<< "$size" | cut -c1-6)}
. "$batch/node.sh" "count-${new:0:8}-${base:0:8}-$which-${name%.*}${QUIET:+-quiet}"
case $size in 10) store=$sic/stores;; 93) store=$sic/stores93;; /*) store=$here/one; mkdir "$store" "$store/it"; ln -s "$size" "$store/it/store"; [ -e "$size/at-rest.json" ] && [ -e "$size/data/VERSION" ] || { echo "NOT STARTED: no store in $size"; exit 2; };; *) echo "NOT STARTED: $size is neither 10 nor 93 nor the name of a kept store nor a whole path"; exit 2;; esac
[ -n "$searches" ] || searches=$(ls -t "$sic"/stores/*/questions.json 2>/dev/null | head -1); [[ $searches = /* ]] || searches=$batch/$searches
[ -s "$searches" ] || { echo "NOT STARTED: no searches, or no store yet"; exit 2; }
[ "$size" = 10 ] || grep -q '"documents": 10300310[,}]' "$size/at-rest.json" 2>/dev/null && minutes=30 need=15 || minutes=50 need=80
room "${ROOM:-$need}"; links; builds "$base" "$new"; mkdir "$here/work"; left=$((minutes + 5 - SECONDS / 60)); [ $left -ge $minutes ] || minutes=$left; cp "$to/counts.json" "$here/work/" 2>/dev/null
results() { cp "$here"/work/{result.txt,dearest.tsv,dearer.tsv,counts.json,replies.ndjson} "$here/log.txt" "$to/" 2>/dev/null; }
run $((minutes + 5)) python3 "$tools/bench/survey.py" "$here/work" "${programs[@]}" "$store" "$searches" --rounds 4 ${QUIET:+--quiet} --cores "$cores" --minutes "${MINUTES:-$minutes}" > "$here/log.txt" 2>&1
s=$?; mkdir "$here/small"; [ ! -d "$here/work/large" ] || ! grep -q showRankingScoreDetails "$searches" || run 5 python3 "$batch/first465_replies.py" "$tools/bench" "${programs[1]}" "$here/work/large" "$here/small" "$searches" "$here/work/replies.ndjson" >> "$here/log.txt" 2>&1
[ -s "$here/work/result.txt" ] && cat "$here/work/result.txt" || { echo "NO ANSWER, ended with $s"; tail -20 "$here/log.txt" | cut -c1-200; s=2; }; exit $s
