#!/bin/bash
#SBATCH --job-name=sic-products-c --ntasks=1 --cpus-per-task=8 --mem=16G --time=06:00:00 --no-requeue --signal=B:TERM@120
# products-c: six kinds of change to a shop of 2 million products, five rounds in turns with four texts searched, then three with all fields.
# Decides: the README's rows on changing products, whoever wins. Needs what products-a found.
# 8 cores, 16 GB, 6 hours at most, 36 SU at most, likely 28. The node's disk: 90 GB at once.
# Needs `fetch.sh 35` and `products-fetch.sh`. No internet, no special rights. The repository has to be whole, as it takes bench/shop with it.
# Comes back: $SHARE/batch-2/results/products-c-NUMBER.txt, at most 50 lines, and .json. The text ends with RIGHT, WRONG or INCOMPLETE, and the job with 0, 1 or 3.
# Sent again it goes on after the last whole round. All that was measured lies in $SHARE/batch-2/products-35-2000000.
JOB=products-c STEP=c ROOM=${ROOM:-90} NIGHTLY=${NIGHTLY:-35}; . "${BATCH:-${SLURM_SUBMIT_DIR:-.}}/lib/begin.sh"; . "$BATCH/lib/products.sh"
go
