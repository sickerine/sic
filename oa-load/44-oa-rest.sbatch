#!/bin/bash
#SBATCH --job-name=sic-oa-rest
#SBATCH --account=ACCOUNT
#SBATCH --partition=PARTITION
#SBATCH --qos=QOS
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --time=00:55:00
#SBATCH --no-requeue
#SBATCH --signal=B:TERM@60
#SBATCH --output=LOGS/%x-%j.out
# Joins at rest what 43-oa-apart.sbatch kept, on a copy, and keeps the result in oa-apart-WAY for the searches: some, many, apart or whole. See there.
. $W/jobs/env.sh
WAY=$1; case $WAY in whole) MEMORY=2GiB MOST= ASLEEP=2GiB;; some) MEMORY=512MiB MOST= ASLEEP=512MiB;; many) MEMORY=2GiB MOST=10 ASLEEP=256MiB;; apart) MEMORY=256MiB MOST= ASLEEP=256MiB;; *) say "some, many, apart or whole"; exit 2;; esac
FROM=$W/oa-apart; . $FROM/ready/oa-hashes; R=$FROM/sic-oa/trial-$B/apart SHARE=$W/oa-apart-$WAY; O=$SHARE/sic-oa/trial-$B
LOCAL=$NODE_DISK/sic-$SLURM_JOB_ID; mkdir -p $LOCAL/{tmp,job,trial}; export LOCAL TMPDIR=$LOCAL/tmp PYTHONDONTWRITEBYTECODE=1
trap 'rm -rf $LOCAL' EXIT; trap 'say "time is nearly over"; tail -5 $LOCAL/rest.txt; exit 9' TERM
[ -e $R/store/grow.json ] || { say "no store"; exit 3; }; for f in $O/store $O/store.part; do [ ! -e $f ] || { say "$f is there already: move it away first"; exit 3; }; done
# A join needs as much again as it writes, and half of that for a while.
need=$(du -s -B1G $R/store/data | cut -f1) free=$(df --output=avail -B1G $LOCAL | tail -1); [ $free -gt $((need * 5 / 2)) ] || { say "too little room on this node: $free GB for $need"; exit 3; }
sizes() { (cd $1/data && find . -type f -printf '%P %s\n' | sort | sha256sum); }
cp -r $FROM/ready/. $LOCAL/job/ && cp $W/jobs/oa_apart.py $LOCAL/job/ && cp -r $R/. $LOCAL/trial/ && [ "$(sizes $R/store)" = "$(sizes $LOCAL/trial/store)" ] || { say "the store couldn't be copied"; exit 4; }
say "copied $need GB after $SECONDS s"; ulimit -n $(ulimit -Hn); tool="$PY /work/job/oa_apart.py"; sic=/work/job/programs/$B bench=/work/job/oa/bench
if [ $WAY = whole ]; then # The loader itself goes on, which counts everything and writes load.txt.
  contained $PY $bench/all_papers.py /work/trial $sic --every 5 --cores 4 --memory $MEMORY --sorted $W/oa-pass/sic-oa/sorted-5 > $LOCAL/rest.txt 2>&1 & wait $!; r=$?
else contained $tool rest $bench $sic /work/trial/store $MEMORY $MOST > $LOCAL/rest.txt 2>&1 & wait $!; r=$?; fi
tail -40 $LOCAL/rest.txt; [ $r = 0 ] && [ -s $LOCAL/trial/store/at-rest.json ] || { say "the joins ended with $r"; exit 5; }
# With other memory sic may still find something small to join. Then that's done now, and the second look has to find all as it was.
asleep() { contained $tool asleep $bench $sic /work/trial/store $ASLEEP & wait $!; }
asleep || asleep || { say "SIC WOULD GO ON JOINING WHILE IT'S SEARCHED"; exit 5; }; contained $tool segments /work/trial
say "joined after $SECONDS s"
mkdir -p $O/store.part && cp -r $LOCAL/trial/store/{data,at-rest.json,grow.json} $O/store.part/ && cp -r $LOCAL/trial/{sample,manifest.json} $LOCAL/rest.txt $O/ && cp $LOCAL/trial/load.txt $O/ 2>/dev/null; [ "$(sizes $LOCAL/trial/store)" = "$(sizes $O/store.part)" ] &&
  mv $O/store.part $O/store && ln -sfn $FROM/ready $SHARE/ready && echo $ASLEEP > $SHARE/memory || { say "THE STORE COULDN'T BE KEPT"; exit 6; }
say "kept after $SECONDS s: $(du -sh $O/store | cut -f1)"
