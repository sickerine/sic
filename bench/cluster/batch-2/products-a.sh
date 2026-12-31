#!/bin/bash
#SBATCH --job-name=sic-products-a --ntasks=1 --cpus-per-task=8 --mem=16G --time=04:00:00 --no-requeue --signal=B:TERM@120
# products-a: how many changes a second sic, Elasticsearch and Meilisearch each keep up with in a shop of 2 million products, for six kinds of change,
#   from 500 to 10,000 a second, while 100 people a second search.
# Decides: at which rate each kind is compared in products-c, and which of Elasticsearch's two ways to refresh goes into the README's table.
# 8 cores, 16 GB, 4 hours at most, 24 SU at most, likely 16. The node's disk: 90 GB at once.
# Needs `fetch.sh 33` and `products-fetch.sh`. No internet, no special rights. The repository has to be whole, as it takes bench/shop with it.
# Comes back: $SHARE/batch-2/results/products-a-NUMBER.txt, at most 50 lines, and .json. The text ends with RIGHT, WRONG or INCOMPLETE, and the job with 0, 1 or 3.
# Sent again it goes on after the last whole round. All that was measured lies in $SHARE/batch-2/products-33-2000000.
JOB=products-a STEP=a ROOM=${ROOM:-90} NIGHTLY=${NIGHTLY:-33}; . "${BATCH:-${SLURM_SUBMIT_DIR:-.}}/lib/begin.sh"; . "$BATCH/lib/products.sh"
go
