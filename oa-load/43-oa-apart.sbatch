#!/bin/bash
#SBATCH --job-name=sic-oa-apart
#SBATCH --account=ACCOUNT
#SBATCH --partition=PARTITION
#SBATCH --qos=QOS
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=32G
#SBATCH --time=02:15:00
#SBATCH --no-requeue
#SBATCH --signal=B:TERM@150
#SBATCH --output=LOGS/%x-%j.out
# What many segments cost the searches, in three kinds of jobs. The server is the published nightly.29, which this job
# fetches: B is its commit, and SUM the SHA-256 of its archive for Linux on x86-64, as the page of the release shows it. T is the commit of the loader, whose
# scripts are oa-apart/scripts-T.tar.
#
# 1. This one: the 93.0 million sorted papers of oa-pass/sic-oa/sorted-5 once more, with 2 GiB, a kill in the 10th of 18 groups, and the end right when all can
#    be searched. It keeps the store as it is then, with some 100 segments. At most 28.3 SU, about 18 expected. It gives the bytes and the times of
#    the new version, and with a loader that keeps three uploads waiting it decides whether that saves the pauses, which were 877 of 4,406 s.
#      sbatch 43-oa-apart.sbatch B T SUM
# 2. The joins at rest, each on a copy, with 4 cores, for they use little more than one. At most 2.9 SU each, 1.3 to 2 expected.
#      sbatch 44-oa-rest.sbatch some      with 512 MiB to the end: 13 to 17 segments
#      sbatch 44-oa-rest.sbatch many      with 2 GiB until the first join of more than 10M papers: 23 to 31 segments
#      sbatch --time=25 44-oa-rest.sbatch apart     with 256 MiB: 92 to 97 segments. Whatever the memory, sic joins the last few small ones as soon as it's
#                                         started, some 0.1M papers, so nobody can search the store exactly as 1 left it. At most 1.3 SU, 0.5 expected.
# 3. The ten and the fifty searches in each of these, cold and warm. At most 3.1 SU each, 1.6 expected. They decide what one more segment costs, and so
#    how much memory all 465 million papers are loaded with.
#      sbatch 45-oa-many.sbatch some      (or many, or apart)
# Together at most 44.8 SU, about 27 expected. 2 waits for 1, and each of 3 for its own of 2: sbatch -d afterok:JOB ...
# `whole` is left out, the joins with 2 GiB to the end: 5 or 6 segments, for 6.0 SU with its searches. So the bytes at rest are those with 512 MiB.
. $W/jobs/env.sh
V=0.1.0-nightly.29 B=$1 T=$2 SUM=$3 MEMORY=2GiB KILL=9 S=$W/oa-pass/sic-oa/sorted-5 SHARE=$W/oa-apart FROM=$W/oa/sic-oa; [ ${#B} = 40 ] && [ ${#T} = 40 ] && [ ${#SUM} = 64 ] || { say "which server, which loader and which sum?"; exit 2; }; X=$SHARE/scripts-$T.tar
LOCAL=$NODE_DISK/sic-$SLURM_JOB_ID; mkdir -p $LOCAL/{tmp,job/programs,job/oa}; export LOCAL SHARE KILL B MEMORY S FROM TMPDIR=$LOCAL/tmp
N=$LOCAL/trial R=$SHARE/sic-oa/trial-$B; mkdir -p $R
results() { cp $N/store/grow.json $LOCAL/job/oa-*.txt $LOCAL/job/oa-kill.json $R/ 2>/dev/null; }
finish() { [ -n "$saving" ] && kill $saving 2>/dev/null; [ -n "$running" ] && kill -TERM -- -$running 2>/dev/null && wait $running; results; say "results in $R"; rm -rf $LOCAL; }
trap finish EXIT; trap 'say "time is nearly over"; exit 9' TERM
say "$(hostname),$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2), $SLURM_CPUS_PER_TASK CPUs, local: $(df -h --output=avail $LOCAL | tail -1)"
[ $(df --output=avail -B1G $LOCAL | tail -1) -ge 160 ] || { say "too little room on this node"; exit 3; }
[ -s $X ] && [ "$(git get-tar-commit-id < $X)" = $T ] && [ -s $S/plan.json ] || { say "no scripts or no sorted papers"; exit 3; }
[ ! -e $SHARE/ready ] || [ "$(cat $SHARE/ready/oa-hashes)" = "export T=$T B=$B" ] || { say "$SHARE/ready is of another version: move it away first"; exit 3; }
for f in $R/apart $R/apart.part; do [ ! -e $f ] || { say "$f is there already: move it away first"; exit 3; }; done
# The published program, as everybody gets it. It's started where it will run, and has to say of itself which one it is.
A=sic-$V-linux-x86_64; (cd $LOCAL/tmp && curl -fsSL --retry 3 --max-time 120 -O https://github.com/sickerine/sic/releases/download/v$V/$A.tar.gz && echo "$SUM  $A.tar.gz" | sha256sum -c - &&
  tar -xzf $A.tar.gz $A/sic && mv $A/sic $LOCAL/job/programs/$B) || { say "the published program couldn't be fetched, or its sum is another"; exit 3; }
said=$(contained /work/job/programs/$B --version); say "$said"; [ "$(head -1 <<< "$said")" = "sic $V" ] && grep -q "$B" <<< "$said" || { say "THE PROGRAM ISN'T $V OF $B"; exit 3; }
tar -xf $X -C $LOCAL/job/oa && cp $W/jobs/{oa-apart.sh,oa_apart.py} $LOCAL/job/ &&
  echo "export T=$T B=$B" > $LOCAL/job/oa-hashes || exit 4
say "ready: $(cat $LOCAL/job/oa-hashes)"
inside() { contained bash -c ". $W/jobs/env.sh; mkdir -p /work/bin; ln -sf $PY /work/bin/python3; export PATH=/work/bin:\$PATH NODE=/work TMPDIR=/work/tmp PYTHONDONTWRITEBYTECODE=1; ulimit -n \$(ulimit -Hn); cd /work/job && exec bash oa-apart.sh $1"; }
set -m
inside & running=$!
( while sleep 60; do results; done ) & saving=$!
wait $running; r=$?; running=; results
# 7 says that all is loaded but the marks don't hold. The store is kept then too.
[ $r = 0 ] || [ $r = 7 ] || { say "the load ended with $r"; exit 5; }
say "loaded after $SECONDS s, $([ $r = 0 ] && echo "and the marks hold" || echo "BUT THE MARKS DON'T HOLD")"
mkdir -p $R/apart.part/store && cp -r $N/store/data $N/store/grow.json $R/apart.part/store/ && cp -r $N/sample $N/manifest.json $R/apart.part/ || { say "THE STORE COULDN'T BE KEPT"; exit 6; }
sizes() { (cd $1/store/data && find . -type f -printf '%P %s\n' | sort | sha256sum); }
[ "$(sizes $N)" = "$(sizes $R/apart.part)" ] && mv $R/apart.part $R/apart || { say "THE KEPT STORE ISN'T THE SAME, it stays in apart.part"; exit 6; }
[ -e $SHARE/ready ] || { mkdir -p $SHARE/ready.part && cp -r $LOCAL/job/{oa,programs,oa-hashes} $SHARE/ready.part/ && mv $SHARE/ready.part $SHARE/ready; } || { say "WHAT THE NEXT JOBS NEED COULDN'T BE KEPT"; exit 6; }
say "kept after $SECONDS s: $(du -sh $R/apart/store | cut -f1)"
inside batches > $LOCAL/job/oa-batches.txt 2>&1 || r=7; cat $LOCAL/job/oa-batches.txt; exit $r
