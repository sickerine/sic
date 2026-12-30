# . node.sh NAME   What all jobs of this folder begin with. It makes a folder on the node's own disk that's gone in the end, however the job ends.
#   SHARE    lasting storage; fetch.sh has filled $SHARE/sic-batch
#   NODE     the node's own disk, else $SLURM_TMPDIR or $TMPDIR
set -uo pipefail; export LC_ALL=C PYTHONDONTWRITEBYTECODE=1 BLOOD_TOOLCHAIN_AUTO=1; . "$batch/tools-hash"
sic=${SHARE:?say where the lasting storage is}/sic-batch tools=$sic/source/$T cores=${SLURM_CPUS_PER_TASK:-$(nproc)} child=
[ -d "$tools" ] || { echo "NOT STARTED: run fetch.sh first" >&2; exit 2; }
here=$(mktemp -d "${NODE:-${SLURM_TMPDIR:-${TMPDIR:-/tmp}}}/sic-XXXXXX") || exit 2; to=$sic/results/$1; mkdir -p "$to"
finish() { [ -z "$child" ] || { kill "$child" 2>/dev/null; wait "$child"; }; declare -F results > /dev/null && results; rm -rf "$here"; }
trap finish EXIT; trap 'echo "ended from outside"; exit 143' TERM INT
# run MINUTES COMMAND...: with an end, and so that this script still hears when the job is ended. timeout passes the end on to all that the command started.
run() { timeout -k 30 "$1m" "${@:2}" & child=$!; wait "$child"; local s=$?; child=; return $s; }
room() { [ "$(df -B1 --output=avail "$here" | tail -1)" -ge $(($1 * 1000000000)) ] || { echo "NOT STARTED: less than $1 GB free on the node" >&2; exit 2; }; }
# Many servers search one copy of a store at once, each with links to its segments.
links() { : > "$here/a"; ln "$here/a" "$here/b" 2>/dev/null || { echo "NOT STARTED: the node's disk can't link files, so each server would need a copy of the store" >&2; exit 2; }; }
# program HASH: builds it unless that was done before. The packages are copied, since Blood takes none that belong to somebody else.
program() {
  [ -x "$sic/programs/$1" ] && return
  [ -d "$sic/source/$1" ] || { echo "NOT STARTED: run fetch.sh $1 first" >&2; exit 2; }
  [ -d "$here/blood" ] || cp -r "$sic/blood" "$here/blood" || exit 2
  cp -r "$sic/source/$1" "$here/source" && (cd "$here/source" && BLOOD_CACHE_DIR=$here/blood run 30 blood build --release "${2:-sic.server.main}" -o "$here/built") > "$here/build.txt" 2>&1 ||
    { tail -15 "$here/build.txt"; echo "NOT BUILT: $1"; exit 2; }
  mv "$here/built" "$sic/programs/$1.$$" && mv "$sic/programs/$1.$$" "$sic/programs/$1"; rm -rf "$here/source"
}
