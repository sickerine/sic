#!/bin/bash
#SBATCH --job-name=sic-products-b --ntasks=1 --cpus-per-task=8 --mem=16G --time=02:45:00 --no-requeue --signal=B:TERM@120
# products-b: ten minutes of 2,000 new prices a second in a shop of 2 million products, once for sic, Meilisearch and Elasticsearch with both its ways to refresh.
# Decides: whether anybody gets slower with time, and how long a new price takes to be found. By itself it's one round: the README's row needs the five of products-c.
# 8 cores, 16 GB, 2 3/4 hours at most, 16.5 SU at most, likely 10. The node's disk: 90 GB at once.
# Needs `fetch.sh 31` and `products-fetch.sh`. No internet, no special rights. The repository has to be whole, as it takes bench/shop with it.
# Comes back: $SHARE/batch-2/results/products-b-NUMBER.txt, at most 50 lines, and .json. The text ends with RIGHT, WRONG or INCOMPLETE, and the job with 0, 1 or 3.
# Sent again it goes on after the last whole round. All that was measured lies in $SHARE/batch-2/products-31-2000000.
JOB=products-b STEP=b ROOM=${ROOM:-90} NIGHTLY=${NIGHTLY:-31}; . "${BATCH:-${SLURM_SUBMIT_DIR:-.}}/lib/begin.sh"; . "$BATCH/lib/products.sh"
go
