#!/bin/bash
#SBATCH --job-name=sic-capacity-2 --ntasks=1 --cpus-per-task=16 --mem=32G --time=05:45:00 --no-requeue --signal=B:TERM@120
# capacity-2: 10.3 million papers, all three engines. Only after capacity-1 has been read.
# Decides: what the README may say about how much one machine serves. An engine that doesn't take them all within 3 hours or on this disk is asked with what it has, and that number is its answer.
# 16 cores (12 for the server, 4 for those who ask), 32 GB, 5.75 hours at most, 69 SU at most. The node's disk: 300 GB.
# Needs `fetch.sh 35`, and PAPERS: the folder with Semantic Scholar's papers-000.jsonl.gz to papers-127.jsonl.gz, only read. No internet, no special rights.
# Comes back: $SHARE/batch-2/results/capacity-2-NUMBER.txt and .json, together under 200 KB. The text ends with RIGHT, WRONG or INCOMPLETE, and the job with 0, 1 or 3.
JOB=capacity-2 ROOM=${ROOM:-300} NIGHTLY=${NIGHTLY:-35}; . "${BATCH:-${SLURM_SUBMIT_DIR:-.}}/lib/begin.sh"; export MEMORY_GB=${MEMORY_GB:-32}
work() {
  python3 "$BATCH/lib/capacity.py" run $JOB.json work "$PAPERS" sic,elasticsearch,meilisearch --papers ${COUNT:-10300000} --turns ${TURNS:-3} --minutes ${MINUTES:-337} --load-minutes 180
  local s=$?
  python3 "$BATCH/lib/capacity.py" show $JOB.json || return
  return $s
}
go
