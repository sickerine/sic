#!/bin/bash
#SBATCH --job-name=sic-oa-first --nodes=1 --ntasks=1 --cpus-per-task=8 --mem=48G --time=02:30:00 --no-requeue --signal=B:TERM@180
# 5-first465.sh NEW BASE STORE
#   Decides     which searches among all 464,765,468 papers miss 50 ms, measured instead of reckoned, and what joining the segments changes
#   Does        copies the store to the node and only searches the copy: 200 searches. The first 40 counted with both builds, 4 to 13 cold with both, all timed on 4 cores with NEW,
#               38 to 40 on 8 cores too, then 41 to 200 counted. sic's limit of 1.5 s is lifted. It joins nothing
#   Needs       8 cores, 48 GB, 2.5 hours, the store's size and 10 GB more on the node's own disk. At most 26.2 SU, likely 13. From the 1,000 for all papers
#   Before      ./fetch.sh NEW BASE. STORE is a whole path of a folder with data/, of the load's WORK/store or what keep.sh made of it. Both builds have to read its format.
#               No sic may run on STORE while it's copied: the job notices that and ends with 2
#   Copying     290 GB take 13 minutes at 370 MB/s. After the first minute the job knows the speed, and ends with 2 if it would take over 55, which is below 90 MB/s
#   When        twice: once before the segments are joined, once after
#   Comes back  result.txt, at most 50 lines, printed too. All counts and times, and in replies.ndjson the whole replies that tell the places of the words, stay in $SHARE/sic-batch/results/first465-NEW-SEGMENTS
#   Ends with   0 all asked, 1 a reply differs between the builds, 2 no answer or something is missing: then the same command goes on
new=${1:?NEW} base=${2:?BASE} store=${3:?STORE}; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}
segments=$(ls "$store"/data/indexes/*/*.seg 2>/dev/null | wc -l); [ "$segments" -gt 0 ] || { echo "NOT STARTED: no store in $store"; exit 2; }
. "$batch/node.sh" "first465-${new:0:8}-$segments"; asked=$batch/searches/first-200.json b=$tools/bench began=$SECONDS
left() { local n=$((${MINUTES:-140} - (SECONDS - began) / 60)); echo $((n > $1 ? $1 : n > 1 ? n : 1)); }
BUILT=${BUILT:-download}; builds "$base" "$new"; work=$here/work; mkdir -p "$work" "$here/small" "$here/cold-base" "$here/cold-new"; cp "$to"/{counts,time-4,time-all}.json "$work/" 2>/dev/null
result() { python3 "$batch/first465_result.py" "$work" "$batch/searches/first-200.tsv" > "$here/result.txt" 2>> "$here/log.txt"; }
results() { result; cp "$here/result.txt" "$here/log.txt" "$work"/*.json "$work/replies.ndjson" "$work/dearer.tsv" "$to/" 2>/dev/null; }
links; run 65 python3 "$b/bring.py" "$store" "$here/store" --minutes 55 --servers $((cores * 2 + 1)) > "$here/log.txt" 2>&1 || { tail -3 "$here/log.txt"; echo "NO ANSWER: not copied"; exit 2; }
cp "$here/store/at-rest.json" "$work/store.json"
# Before a join sic takes the room for it on the disk with the file data/room. A folder there can't be that file, so sic takes it for a full disk, begins no join and
# tries again a minute later. It may learn a new model first, each time in vain, which would be counted. The file `joining` says that this broke off three times, so it doesn't.
# Each server gets a copy of both. Less memory for joins would do too, but searches share an eighth of that, and some half-typed ones would take three to four times
# as long as anybody's. The result says so if segments are joined all the same.
apart() { mkdir -p "$here/store/data/room" && touch "$here/store/data/room/none" && for i in "$here"/store/data/indexes/*/; do echo '{"now":[],"broken":[0],"tries":3}' > "$i/joining" || return; done; }
apart || { echo "NO ANSWER: the segments can't be kept apart"; exit 2; }
unset MEILI_MAX_INDEXING_MEMORY
survey() { run "$(left "$1")" python3 "$b/survey.py" "$work" "${programs[@]}" "$here/store" "$asked" --cores "$cores" --minutes "$(left $(($1 - 5)))" "${@:2}" >> "$here/log.txt" 2>&1; }
survey 50 --first 40; s=$?
python3 -c 'import json, sys; json.dump([body for _, body in json.load(open(sys.argv[1]))["searches"] if _ == "segments and cold"], open(sys.argv[2], "w"))' "$asked" "$here/ten.json"
wide=$(python3 -c 'import json, sys; n = [i for i, (kind, _) in enumerate(json.load(open(sys.argv[1]))["searches"], 1) if kind == "cores"]; print(f"{n[0]}-{n[-1]}")' "$asked")
for one in base new; do
  h=${programs[0]}; [ $one = base ] || h=${programs[1]}; ln -sfn "$here/store" "$here/cold-$one/store"
  run "$(left 25)" python3 "$b/few_searches.py" "$here/cold-$one" "$h" "$here" "$here/ten.json" --rounds 3 --apart >> "$here/log.txt" 2>&1; cp "$here/cold-$one"/few-*.json "$work/cold-$one.json" 2>/dev/null
done
run "$(left 45)" python3 "$b/timed.py" "$work/time-4.json" "${programs[1]}" "$here/store" "$here/small" "$asked" --cores 4 --minutes "$(left 35)" >> "$here/log.txt" 2>&1
run "$(left 10)" python3 "$b/timed.py" "$work/time-all.json" "${programs[1]}" "$here/store" "$here/small" "$asked" --cores "$cores" --only "$wide" >> "$here/log.txt" 2>&1
run "$(left 15)" python3 "$batch/first465_replies.py" "$b" "${programs[1]}" "$here/store" "$here/small" "$asked" "$work/replies.ndjson" >> "$here/log.txt" 2>&1
survey 50; s=$?
result; cat "$here/result.txt"; [ $s = 1 ] && exit 1; grep -q '^MISSING\|^NO ANSWER' "$here/result.txt" && exit 2; exit $s
