#!/bin/bash
# waits.sh STORE QUESTIONS NAME=HASH...: where the time of single searches goes: instructions, cycles, wrongly guessed branches, misses of the second cache and loads that memory had to answer. The programs, built --lto alone before, take turns on one core, each with a server of its own.
store=$1 questions=$2; shift 2; batch=${BATCH:?}; . "$batch/node.sh" "waits-${SLURM_JOB_ID:-x}"; room 15; links
results() { cp "$here"/waits.json "$to/" 2>/dev/null; }
cp -r "$sic/stores/$store/store/data" "$here/data"; echo "the store is here after $SECONDS s"; list=(); n=0
for x; do n=$((n + 1)); from=$sic/plain/${x#*=}; [ -x "$from" ] || from=$sic/nightly/${x#*=}; cp "$from" "$here/p$n" || exit 2; list+=("${x%%=*}=$here/p$n"); done
run 40 python3 -B "$batch/waits.py" "$tools/bench" "$here/data" "$batch/$questions" "$here/work" "$here/waits.json" "${list[@]}"; s=$?; echo "ended with $s after $SECONDS s"; exit $s
