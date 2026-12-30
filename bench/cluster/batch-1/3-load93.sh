#!/bin/bash
#SBATCH --job-name=sic-load93 --nodes=1 --ntasks=1 --cpus-per-task=16 --mem=32G --time=02:30:00 --no-requeue --signal=B:TERM@300
# 3-load93.sh HASH
#   Decides     how large all of OpenAlex gets in the closed format, and makes the store that 4-survey93.sh asks each day. Over 691 bytes a paper: fields' marks come first
#   Does        loads every fifth file of the snapshot, 93,036,792 papers sorted by subject, on the node's own disk, then keeps the store on SHARE
#   Needs       16 cores, 32 GB, 2.5 hours, 170 GB on the node's own disk, 70 GB on SHARE. At most 31 SU, likely 20
#   Before      ./fetch.sh HASH. $SHARE/sic-oa has manifest.json, files/ and, if it's still there, sorted-5/ from the last load. Sorting again takes 8 minutes, 1.6 SU
#   When        once for a format, with the commit that closes it. Not before the lead names it
#   Comes back  load.txt, some 35 lines, printed too
#   Ends with   0 only if every upload succeeded, all papers are there and nothing is left to join
hash=${1:?HASH}; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}; . "$batch/node.sh" "load93-${hash:0:8}"
oa=${OA:-$SHARE/sic-oa} kept=$sic/stores93/$hash sorted=${OA:-$SHARE/sic-oa}/sorted-5; [ ! -d "$kept" ] || { cat "$kept/load.txt"; exit 0; }
room "${ROOM:-170}"; program "$hash"; work=$here/93; mkdir "$work"; cp "$oa/manifest.json" "$work/" || exit 2
results() { cp "$work"/load.txt "$work"/store/grow.json "$here"/*.txt "$to/" 2>/dev/null; rm -rf "$kept.new-$$"; }
if [ ! -e "$sorted/plan.json" ]; then
  [ -x "$sic/programs/subjects-$T" ] || { program "$T" sic.subjects.main && mv "$sic/programs/$T" "$sic/programs/subjects-$T"; } || exit 2
  PYTHONPATH=$sic/numpy run 30 python3 "$tools/bench/subject_order/sort.py" "$sic/programs/subjects-$T" "$work/manifest.json" "$oa/files" "$sorted" --every 5 --cores "$cores" > "$here/sort.txt" 2>&1 || { tail -20 "$here/sort.txt"; exit 2; }
fi
run 110 python3 "$tools/bench/all_papers.py" "$work" "$sic/programs/$hash" --every 5 --memory 4GiB --cores "$cores" --room "${FREE:-60}" --sorted "$sorted" > "$here/load-log.txt" 2>&1 || { tail -30 "$here/load-log.txt" | cut -c1-200; echo "NOT LOADED"; exit 1; }
mkdir -p "$sic/stores93" && cp -r "$work" "$kept.new-$$" && mv "$kept.new-$$" "$kept" || { echo "NOT KEPT"; exit 1; }
cat "$kept/load.txt"
