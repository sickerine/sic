#!/bin/bash
#SBATCH --job-name=sic-oa-many
#SBATCH --account=ACCOUNT
#SBATCH --partition=PARTITION
#SBATCH --qos=QOS
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=00:30:00
#SBATCH --no-requeue
#SBATCH --signal=B:TERM@60
#SBATCH --output=LOGS/%x-%j.out
# The ten searches in five rounds and the fifty in one, each cold and then warm, in a store of 44-oa-rest.sbatch: some, many, apart or whole. See 43-oa-apart.sbatch.
# sic gets as little memory for joins as leaves the store as it is. The results are ten-32GB.txt and fifty-32GB.txt beside the store, with a .json each.
. $W/jobs/env.sh
SHARE=$W/oa-apart-$1; LOCAL=$NODE_DISK/sic-$SLURM_JOB_ID; mkdir -p $LOCAL/{tmp,job,near}; export LOCAL TMPDIR=$LOCAL/tmp PYTHONDONTWRITEBYTECODE=1
. $SHARE/ready/oa-hashes; R=$SHARE/sic-oa/trial-$B; trap 'rm -rf $LOCAL' EXIT; trap 'say "time is nearly over"; exit 9' TERM
[ -e $R/store/at-rest.json ] && [ -s $SHARE/memory ] || { say "no store"; exit 3; }
export MEILI_MAX_INDEXING_MEMORY=$(cat $SHARE/memory)
say "$(hostname),$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2), $SLURM_CPUS_PER_TASK CPUs, local: $(df -h --output=avail $LOCAL | tail -1), joins with $MEILI_MAX_INDEXING_MEMORY"
cp -r $SHARE/ready/. $LOCAL/job/ && cp $W/jobs/oa_apart.py $LOCAL/job/ || exit 4; ulimit -n $(ulimit -Hn); bench=/work/job/oa/bench sic=/work/job/programs/$B
contained $PY -c 'import json, sys; json.dump([{"q": q, "limit": 10, "attributesToRetrieve": ["id", "title"]} for q in json.load(open(sys.argv[1]))], open(sys.argv[2], "w"))' $bench/questions/cold_openalex.json /work/job/fifty.json || exit 4
for some in "ten 5 $bench/questions/first_ten.json" "fifty 1 /work/job/fifty.json"; do
  set -- $some; contained $PY $bench/few_searches.py $R $sic /work/near $3 --rounds $2 --within 32 & wait $!; r=$?
  for end in txt json; do [ -e $R/few-32GB.$end ] && mv $R/few-32GB.$end $R/$1-32GB.$end; done; [ $r = 0 ] || { say "the $1 ended with $r"; exit 5; }; say "the $1 are done after $SECONDS s"
done
contained $PY /work/job/oa_apart.py asleep $bench $sic /work/near/store $MEILI_MAX_INDEXING_MEMORY || { say "THE STORE ISN'T AS IT WAS"; exit 5; }
