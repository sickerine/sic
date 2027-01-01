#!/bin/bash
#SBATCH --job-name=sic-uploads-6 --ntasks=1 --cpus-per-task=8 --mem=16G --time=01:00:00 --no-requeue --signal=B:TERM@120
# uploads-6, one of six that can run side by side. A hundred and a thousand at a time, one case twice. The first that runs: see the README.
# Decides: what the README may say about small uploads. A case counts as won if sic needs under 90% of the other engine's instructions, or
#   bytes written, for each paper at the same number of papers. Every case is published, lost ones too. Bytes are where we expect to lose.
# 8 cores, 16 GB, 60 minutes at most, 6 SU at most. The node's disk: 20 GB at once, some 60 GB written.
# Needs `fetch.sh 35`, and OPENALEX: the folder with 0000.ndjson.gz to 0102.ndjson.gz. No internet, no special rights.
# Comes back: $SHARE/batch-2/results/uploads-6-NUMBER.txt and .json, together under 200 KB. The text ends with RIGHT, WRONG or INCOMPLETE, and the job with 0, 1 or 3.
JOB=uploads-6 ROOM=${ROOM:-20} NIGHTLY=${NIGHTLY:-35}; . "${BATCH:-${SLURM_SUBMIT_DIR:-.}}/lib/begin.sh"; export MEMORY_GB=${MEMORY_GB:-16}
work() {
  python3 "$BATCH/lib/uploads.py" papers papers.ndjson ${PAPERS_SENT:-100000} "$OPENALEX"/000[0-9].ndjson.* && echo "papers: $(sha256sum < papers.ndjson | cut -c1-16)" \
  && python3 "$BATCH/lib/uploads.py" measure papers.ndjson $JOB.json work ${CASES:-default,1000,8 default,1000,1 default,100,1 default,100,8 seen,1000,1 seen,1000,8 default,1000,8,2} --minutes ${MINUTES:-52}
  local s=$?
  python3 "$BATCH/lib/uploads.py" show $JOB.json || return
  return $s
}
go
