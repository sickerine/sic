# Every job begins with this: a folder of its own on the node's disk with the programs in it. However the job ends, what it found is kept, and
# its folder and all it started are gone.
# BATCH is this folder (else the one the job was sent from), SHARE lasting shared storage, NODE the disk of the node (else SLURM_TMPDIR or TMPDIR), ROOM the GB it needs.
set -uo pipefail; export LC_ALL=C PYTHONDONTWRITEBYTECODE=1
BATCH=$(readlink -f "${BATCH:-${SLURM_SUBMIT_DIR:-.}}"); KEEP=${SHARE:?say where the lasting storage is}/batch-2/results; ID=${SLURM_JOB_ID:-$(date -u +%m%dT%H%M%S)}
[ -f "$BATCH/lib/engines.py" ] || { echo "NOT STARTED: BATCH isn't the folder of this batch: $BATCH"; exit 2; }
mkdir -p "$KEEP" && HERE=$(mktemp -d "$(readlink -f "${NODE:-${SLURM_TMPDIR:-${TMPDIR:?NODE has to be the disk of the node}}}")/$JOB-XXXXXX") && chmod 755 "$HERE" && cd "$HERE" || exit 2
# What's kept names no folder and no machine: a program that doesn't start tells both in its log.
names=(); for n in HERE BATCH SHARE OPENALEX PAPERS LIBRARIES HOME; do [[ "${!n:-/}" == / ]] || names+=(-e "s|${!n%/}|$n|g" -e "s|$(readlink -m "${!n}")|$n|g"); done
h=$(uname -n); names+=(-e "s|\b$h\b|NODE|g" -e "s|\b${h%%.*}\b|NODE|g")
keep() { for end in txt json; do [ ! -s "$HERE/$JOB.$end" ] || { sed "${names[@]}" "$HERE/$JOB.$end" > "$KEEP/$JOB-$ID.$end.new" && mv "$KEEP/$JOB-$ID.$end.new" "$KEEP/$JOB-$ID.$end"; }; done; }
# Everything the job started works in its folder, servers too, which have a session of their own.
ours() { local p; for p in /proc/[0-9]*; do [[ "$(readlink "$p/cwd" 2> /dev/null)/" == "$HERE"/* ]] && echo "${p#/proc/}"; done; }
stop() {
  trap '' TERM INT; cd /; local i left
  for i in {1..15}; do left=$(ours); [ -n "$left" ] || return 0; [ $i -gt 1 ] || kill $left 2> /dev/null; sleep 1; done
  left=$(ours); [ -z "$left" ] || { kill -9 $left 2> /dev/null; sleep 1; }
}
trap 'stop; keep; rm -rf "$HERE"; echo "kept as $KEEP/$JOB-$ID"' EXIT; trap 'echo "ENDED FROM OUTSIDE"; exit 143' TERM INT
free=$(($(df -B1 --output=avail . | tail -1) / 1000000000)); [ $free -ge "$ROOM" ] || { echo "NOT STARTED: $free GB free on the node, and it needs $ROOM"; exit 2; }
( while sleep 120; do keep; done ) > /dev/null 2>&1 &
# The job's work runs beside this script, so that it hears at once when it's ended from outside.
go() { : > "$JOB.txt"; work >> "$JOB.txt" 2>&1 & local job=$!; tail -n +1 -f --pid=$job "$JOB.txt" & local shown=$!; wait $job; local s=$?; wait $shown; exit $s; }
export PROGRAMS=$HERE/programs TMPDIR=$HERE/tmp; mkdir -p tmp programs/sic programs/elasticsearch; chmod 1777 tmp
from=$SHARE/batch-2/programs sic=sic-0.1.0-nightly.$NIGHTLY-linux-x86_64.tar.gz
(cd "$from" && [ -s $sic ] && sha256sum --quiet --ignore-missing -c sums-$NIGHTLY) && tar -xzf "$from/$sic" -C programs/sic --strip-components=1 \
  && tar -xzf "$from/elasticsearch-9.5.5-linux-x86_64.tar.gz" -C programs/elasticsearch --strip-components=1 \
  && cp "$from/meilisearch" programs/ && chmod +x programs/meilisearch || { echo "NOT STARTED: the programs aren't there: fetch.sh $NIGHTLY first"; exit 2; }
# Meilisearch's program needs glibc 2.39. LIBRARIES is a folder with those of Ubuntu 24.04, for nodes with an older one.
starts() { "$@" > /dev/null 2>&1; }
if ! starts programs/meilisearch --version && [ -n "${LIBRARIES:-}" ]; then
  mv programs/meilisearch programs/meilisearch.program; l=$(readlink -f "$LIBRARIES")
  printf '#!/bin/sh\nexec "%s/ld-linux-x86-64.so.2" --library-path "%s" "$0.program" "$@"\n' "$l" "$l" > programs/meilisearch; chmod +x programs/meilisearch
fi
starts programs/meilisearch --version || { echo "NOT STARTED: Meilisearch can't start here, it needs glibc 2.39: see LIBRARIES in the README"; exit 2; }
starts programs/sic/sic --version || { echo "NOT STARTED: sic can't start here: $(programs/sic/sic --version 2>&1 | tail -1)"; exit 2; }
starts programs/elasticsearch/jdk/bin/java -XX:-UsePerfData -version || { echo "NOT STARTED: Elasticsearch's Java can't start here"; exit 2; }
starts python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "NOT STARTED: it needs Python 3.9 or newer"; exit 2; }
echo "$JOB: $(nproc) processors, $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2-), $free GB free"
