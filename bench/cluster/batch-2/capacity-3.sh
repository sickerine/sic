#!/bin/bash
#SBATCH --job-name=sic-capacity-3 --ntasks=1 --cpus-per-task=16 --mem=32G --time=06:45:00 --no-requeue --signal=B:TERM@120
# capacity-3: 50 million papers, sic and Elasticsearch. Only after capacity-2 has been read.
# Decides: what the README may say about how much one machine serves. More papers than fit into the memory of either.
# 16 cores (12 for the server, 4 for those who ask), 32 GB, 6.75 hours at most, 81 SU at most. The node's disk: 300 GB.
# Needs `fetch.sh 33`, and PAPERS: the folder with Semantic Scholar's papers-000.jsonl.gz to papers-127.jsonl.gz, only read. No internet, no special rights.
# Comes back: $SHARE/batch-2/results/capacity-3-NUMBER.txt and .json, together under 200 KB. The text ends with RIGHT, WRONG or INCOMPLETE, and the job with 0, 1 or 3.
JOB=capacity-3 ROOM=${ROOM:-300} NIGHTLY=${NIGHTLY:-33}; . "${BATCH:-${SLURM_SUBMIT_DIR:-.}}/lib/begin.sh"; export MEMORY_GB=${MEMORY_GB:-32}
work() {
  python3 "$BATCH/lib/capacity.py" run $JOB.json work "$PAPERS" sic,elasticsearch --papers ${COUNT:-50000000} --turns ${TURNS:-3} --minutes ${MINUTES:-397} --load-minutes 210
  local s=$?
  python3 "$BATCH/lib/capacity.py" show $JOB.json || return
  return $s
}
go
