#!/bin/bash
#SBATCH --job-name=sic-slices --nodes=1 --ntasks=1 --cpus-per-task=8 --mem=24G --time=01:20:00 --no-requeue --signal=B:TERM@90
# 6-slices.sh HASH [--all] [--model]
#   Decides     whether an index put together from slices goes into nightly.32, and with it whether all of OpenAlex can be loaded in minutes by many small jobs
#   Does        loads 10.3 million papers as 6 slices and once more in one go, puts the slices together, and compares the whole replies of some 700 searches: at once,
#               and again after the background joins, whose time it takes. With --all: a million papers with every field searchable, vectors, places and shapes
#               With --model, once the proof is written: loads the first and the last slice again from a larger sample, which spares them learning to pack papers anew.
#               That's a second answer, which changes nothing in the proof: what a slice takes with each sample
#   Needs       8 cores, 24 GB, 80 minutes, 60 GB on the node's own disk. At most 9.5 SU, likely 5. With --all likely 2, with --model likely 6 for both answers, and never over the 9.5. TRY=yes: 200,000 papers in 2 slices, likely 1,
#               and 1 more for whichever comes first, as it builds the program
#   Before      ./fetch.sh HASH, and slices_proof.py and apart.sh beside this file. OPENALEX is the folder with 0000.ndjson.gz to 0102.ndjson.gz, only read
#   Comes back  proof.txt, at most 40 lines, printed too, and differ.json with the replies that differ, a few MB at most, and with --model model.txt, 5 lines. They lie in $SHARE/sic-batch/results/slices-HASH-alike, for a try in slices-HASH-try-alike
#   Ends with   0 RIGHT, 1 WRONG, 2 no answer
hash=${1:?HASH}; shift; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}; . "$batch/node.sh" "slices-${hash:0:8}${1:-}${TRY:+-try}"
# What an earlier run left there mustn't pass for this one's.
rm -f "${to%-lto}"-{lto,alike,download}/{proof.txt,differ.json,model.txt}; [ -d "${OPENALEX:?the folder with the files of papers}" ] || { echo "NOT STARTED: no folder $OPENALEX"; exit 2; }
room "${ROOM:-60}"
# Slices are put together by giving their files a second name in another folder. Not every disk can do that, and then they're copied.
mkdir "$here/a" "$here/b"; : > "$here/a/file"; ln "$here/a/file" "$here/b/file" 2> "$here/why" && echo "LINKS: the node's own disk gives files a second name in another folder" ||
  echo "NO LINKS on the node's own disk, so the slices will be copied: $(sed 's/.*: //' "$here/why")"
builds "$hash"; results() { cp "$here"/work/proof.txt "$here"/work/differ.json "$here"/work/model.txt "$here"/log.txt "$to/" 2>/dev/null; }
files=${FILES:-}; [ -z "${TRY:-}" ] || files=2 slices=2; [ -n "$files" ] || { [ "${1:-}" = --all ] && files=10; }
run $((75 - SECONDS / 60)) python3 -B "$batch/slices_proof.py" "$tools/bench" "$here/work" "${programs[0]}" "$OPENALEX" --cores "$cores" --slices "${slices:-6}" ${files:+--files "$files"} "$@" > "$here/log.txt" 2>&1
s=$?; [ -s "$here/work/proof.txt" ] && cat "$here/work/proof.txt" || { echo "NO ANSWER, ended with $s"; tail -30 "$here/log.txt" | cut -c1-300; s=2; }
# If the time is up after the proof, the proof still counts.
[[ " $* " != *" --model "* ]] || cat "$here/work/model.txt" 2>/dev/null || { echo "NO ANSWER about the larger sample"; tail -3 "$here/log.txt" | cut -c1-300; ! grep -q ^RIGHT "$here/work/proof.txt" 2>/dev/null || s=0; }
exit $s
