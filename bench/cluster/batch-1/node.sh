# . node.sh NAME   What all jobs of this folder begin with. It makes a folder on the node's own disk that's gone in the end, however the job ends.
#   SHARE    lasting storage; fetch.sh has filled $SHARE/sic-batch
#   NODE     the node's own disk, else $SLURM_TMPDIR or $TMPDIR
set -uo pipefail; export LC_ALL=C PYTHONDONTWRITEBYTECODE=1 BLOOD_TOOLCHAIN_AUTO=1; . "$batch/tools-hash"
sic=${SHARE:?say where the lasting storage is}/sic-batch tools=$sic/source/$T cores=${SLURM_CPUS_PER_TASK:-$(nproc)} child=
[ -d "$tools" ] || { echo "NOT STARTED: run fetch.sh first" >&2; exit 2; }
here=$(mktemp -d "${NODE:-${SLURM_TMPDIR:-${TMPDIR:-/tmp}}}/sic-XXXXXX") || exit 2; to=$sic/results/$1-lto built=$sic/nightly; mkdir -p "$to"
finish() { [ -z "$child" ] || { kill "$child" 2>/dev/null; wait "$child"; }; declare -F results > /dev/null && results; rm -rf "$here"; }
trap finish EXIT; trap 'echo "ended from outside"; exit 143' TERM INT
# run MINUTES COMMAND...: with an end, and so that this script still hears when the job is ended. timeout passes the end on to all that the command started.
run() { timeout -k 30 "$1m" "${@:2}" & child=$!; wait "$child"; local s=$?; child=; return $s; }
room() { [ "$(df -B1 --output=avail "$here" | tail -1)" -ge $(($1 * 1000000000)) ] || { echo "NOT STARTED: less than $1 GB free on the node" >&2; exit 2; }; }
# Many servers search one copy of a store at once, each with links to its segments.
links() { : > "$here/a"; ln "$here/a" "$here/b" 2>/dev/null || { echo "NOT STARTED: the node's disk can't link files, so each server would need a copy of the store" >&2; exit 2; }; }
# program HASH: builds the server like the ones people download, unless that was done before: version.sh with --lto, which also builds for size what seldom runs.
# The packages are copied, since Blood takes none that belong to somebody else. program HASH MAIN TARGET: another program, built plainly.
program() {
  local target=${3:-$built/$1} how=(sh version.sh -- blood build --release --lto thin sic.server.main); [ $# = 1 ] || how=(blood build --release "$2")
  [ -x "$target" ] && return
  [ -d "$sic/source/$1" ] || { echo "NOT STARTED: run fetch.sh $1 first" >&2; exit 2; }
  for one in perl base64; do command -v $one > /dev/null || { echo "NOT STARTED: building needs $one" >&2; exit 2; }; done
  [ -d "$here/blood" ] || cp -r "$sic/blood" "$here/blood" || exit 2
  local source=$here/source-${1:0:12}; mkdir -p "$here/building" "$built"; [ -d "$source" ] || cp -r "$sic/source/$1" "$source" || exit 2
  run 30 env -C "$source" SIC_VERSION="0.1.0-cluster+${1:0:7} $1" TMPDIR="$here/building" BLOOD_CACHE_DIR="$here/blood" "${how[@]}" -o "$here/built" > "$here/build.txt" 2>&1 ||
    { tail -15 "$here/build.txt" | cut -c1-300; echo "NOT BUILT: $1"; exit 2; }
  [ $# != 1 ] || "$here/built" --version | grep -q 'built with --lto thin' || { echo "NOT BUILT: $1 doesn't say that it was built with --lto thin"; exit 2; }
  mv "$here/built" "$target.$$" && mv "$target.$$" "$target"
}
