#!/bin/bash
#SBATCH --job-name=sic-seekstorm --ntasks=1 --cpus-per-task=16 --mem=32G --time=03:15:00 --no-requeue --signal=B:TERM@120
# seekstorm: sic and SeekStorm 5.5.0 on the same words of 10.3 million papers, five turns. Last in the order.
# Decides: the SeekStorm rows of the README, every row, whoever wins. If totals differ, no time is published before the reason is known.
# 16 cores (12 for the server, 4 for those who ask), 32 GB, 3.25 hours at most, 39 SU at most. The node's disk: 80 GB.
# Needs `fetch.sh 35` and seekstorm-fetch.sh, clang 16 or newer with lld, and OPENALEX. No internet, no special rights.
# Comes back: $SHARE/batch-2/results/seekstorm-NUMBER.txt and .json, together under 400 KB. The text ends with RIGHT, WRONG or INCOMPLETE, and the job with 0, 1 or 3.
JOB=seekstorm ROOM=${ROOM:-80} NIGHTLY=${NIGHTLY:-35}; . "${BATCH:-${SLURM_SUBMIT_DIR:-.}}/lib/begin.sh"; export MEMORY_GB=${MEMORY_GB:-32} BLOOD_TOOLCHAIN_AUTO=1
from=$SHARE/batch-2/seekstorm; export RUSTUP_HOME=$from/rustup CARGO_HOME=$HERE/cargo CARGO_TARGET_DIR=$HERE/target; export PATH=$from/cargo/bin:$PATH
cp -r $from/cargo cargo; cp -r $from/storm $from/sic $from/blood .; export BLOOD_CACHE_DIR=$HERE/blood
work() {
# Built here, so that it's for exactly this processor.
(cd storm && RUSTFLAGS="-C target-cpu=native" timeout 20m cargo build -q --release --offline -p seekstorm_server) && cp target/release/seekstorm_server programs/ && rm -rf target cargo \
  && timeout 10m sh sic/bench/bm25/build.sh $PWD/split && cp split/lucene programs/words && cp storm/seekstorm/benches/test_data/search-benchmark-game-queries.txt programs/their-questions.txt \
  || { echo "WRONG: NOT BUILT"; return 1; }
  python3 "$BATCH/lib/seekstorm.py" run $JOB.json work ${TURNS:-5} 3 ${MINUTES:-165} "$OPENALEX"/*.ndjson.*
  local s=$?
  [ -s $JOB.json ] || { echo "WRONG: it ended before there was a result, see above"; return 1; }
  python3 "$BATCH/lib/seekstorm.py" show $JOB.json || return
  return $s
}
go
