# Every job begins with this: a folder of its own on the node's disk with the programs in it, and what it found is kept however it ends.
# BATCH is this folder (else the one the job was sent from), SHARE lasting shared storage, NODE the disk of the node (else SLURM_TMPDIR or TMPDIR).
set -uo pipefail; export LC_ALL=C PYTHONDONTWRITEBYTECODE=1
BATCH=$(readlink -f "${BATCH:-${SLURM_SUBMIT_DIR:-.}}"); HERE=$(readlink -f "${NODE:-${SLURM_TMPDIR:-${TMPDIR:?NODE has to be the disk of the node}}}")/$JOB-$$; KEEP=${SHARE:?}/batch-2/results
[ -f "$BATCH/lib/engines.py" ] || { echo "BATCH isn't the folder of this batch: $BATCH"; exit 2; }
mkdir -p "$HERE" "$KEEP" && cd "$HERE" || exit 2
keep() { cp -f "$HERE/$JOB.json" "$HERE/$JOB.txt" "$KEEP/" 2> /dev/null; }
trap 'keep; kill $keeper 2> /dev/null; cd /; rm -rf "$HERE"; echo "kept in $KEEP"' EXIT; trap 'exit 143' TERM INT
( while sleep 120; do keep; done ) > /dev/null 2>&1 & keeper=$!
export PROGRAMS=$HERE/programs; mkdir -p programs/sic programs/elasticsearch
from=$SHARE/batch-2/programs sic=sic-0.1.0-nightly.$NIGHTLY-linux-x86_64.tar.gz
(cd "$from" && [ -s $sic ] && sha256sum --quiet --ignore-missing -c sums-$NIGHTLY) && tar -xzf "$from/$sic" -C programs/sic --strip-components=1 \
  && tar -xzf "$from/elasticsearch-9.5.5-linux-x86_64.tar.gz" -C programs/elasticsearch --strip-components=1 \
  && cp "$from/meilisearch" programs/ && chmod +x programs/meilisearch || { echo "the programs aren't there: fetch.sh $NIGHTLY first"; exit 2; }
echo "$JOB: $(nproc) processors, $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2-), $(df -h --output=avail . | tail -1) free"
