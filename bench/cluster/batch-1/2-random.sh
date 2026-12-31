#!/bin/bash
#SBATCH --job-name=sic-random --nodes=1 --ntasks=1 --cpus-per-task=8 --mem=20G --time=01:15:00 --no-requeue --signal=B:TERM@90
# 2-random.sh HASH SEED [random|large|wider]
#   Decides     does this nightly answer anything differently from Meilisearch 1.60.2 that we don't know of. RIGHT: nothing to do. WRONG: each case is mended first
#   Does        one hour of random comparisons, `wider` unless said otherwise: networks, beginnings that 100 words have, long texts, many languages at once,
#               the same searches around changes of settings, vectors, pages with facets, sort and distinct, 10,000 documents, real papers
#   Needs       8 cores, 20 GB, 1.25 hours, 30 GB on the node's own disk. At most 8.2 SU, likely 7
#   Before      ./fetch.sh HASH, and glibc 2.39 for Meilisearch's program, see the README. Another SEED for each run: the same one asks the same again
#   Comes back  result.txt, at most 50 lines, printed too. Each difference, made as small as it gets, is a file in $SHARE/sic-batch/results/JOB-HASH-SEED/new
#   Ends with   0 RIGHT, 1 WRONG, 2 no answer
hash=${1:?HASH} seed=${2:?SEED} job=${3:-wider}; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}; . "$batch/node.sh" "$job-${hash:0:8}-$seed"
"$sic/programs/meilisearch-1.60.2" --version > /dev/null 2>&1 || { echo "NOT STARTED: Meilisearch 1.60.2 can't start on this node. It needs glibc 2.39: see the README, 'Before'" >&2; exit 2; }
BUILT=${BUILT:-download}; room 30; mkdir "$here/tmp" "$here/random"; builds "$hash"; out=$here/random/$job-$seed-${hash:0:12}
results() { cp -r "$out/new" "$out/done" "$out/summary.txt" "$here/result.txt" "$to/" 2>/dev/null; }
zcat "$(ls "${OPENALEX:?}"/*.ndjson.gz | head -1)" 2>/dev/null | head -3000 > "$here/papers"
export TMPDIR=$here/tmp COMMIT=$hash SIC_BINARY=${programs[0]} MEILISEARCH_BINARY=$sic/programs/meilisearch-1.60.2 RESULTS=$here/random CORES=$cores MINUTES=${MINUTES:-60} PAPERS=$here/papers
run $((MINUTES + 8)) bash "$tools/conformance/batch.sh" "$job" "$seed" > "$here/log.txt" 2>&1; s=$?
python3 "$batch/random_result.py" "$out" > "$here/result.txt" || { echo "NO ANSWER, ended with $s"; tail -20 "$here/log.txt" | cut -c1-200; exit 2; }
cat "$here/result.txt"; exit $s
