#!/bin/bash
#SBATCH --job-name=sic-products-try --ntasks=1 --cpus-per-task=8 --mem=16G --time=00:30:00 --no-requeue --signal=B:TERM@120
# products-try: products-b and products-c with 100,000 products, a few seconds each and nightly.30 or 31. It proves the scripts and says nothing about speed.
# Decides: whether the others are sent, and whether 60 seconds of warm-up are enough: the middle by ten seconds has to be level from the 60th on.
# 8 cores, 16 GB, 30 minutes at most, 3 SU at most, likely 2. The node's disk: 20 GB at once.
# Needs `fetch.sh 31` and `products-fetch.sh`. No internet, no special rights. The repository has to be whole, as it takes bench/shop with it.
# Comes back: $SHARE/batch-2/results/products-try-NUMBER.txt, at most 50 lines, and .json. The text ends with RIGHT, WRONG or INCOMPLETE, and the job with 0, 1 or 3.
# Sent again it goes on after the last whole round. All that was measured lies in $SHARE/batch-2/products-31-100000-try.
JOB=products-try STEP=try ROOM=${ROOM:-20} NIGHTLY=${NIGHTLY:-31} COUNT=100000 TRY=1; . "${BATCH:-${SLURM_SUBMIT_DIR:-.}}/lib/begin.sh"; . "$BATCH/lib/products.sh"
steps() { WARM=100 RATES=2000 SECONDS_EACH=30 "$HERE/tools/bench/shop/steps.sh" b; local s=$?; [ $s -le 1 ] || return $s; AT="100ms 1000:price,text,delete" WARM=5 SECONDS_EACH=4 FIVE=1 THREE=1 "$HERE/tools/bench/shop/steps.sh" c; local t=$?; return $((t > s ? t : s)); }
go
