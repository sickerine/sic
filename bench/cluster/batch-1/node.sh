# . node.sh NAME   What all jobs of this folder begin with. It makes a folder on the node's own disk that's gone in the end, however the job ends.
#   SHARE    lasting storage; fetch.sh has filled $SHARE/sic-batch
#   NODE     the node's own disk, else $SLURM_TMPDIR or $TMPDIR
set -uo pipefail; export LC_ALL=C PYTHONDONTWRITEBYTECODE=1 BLOOD_TOOLCHAIN_AUTO=1; . "$batch/tools-hash"
sic=${SHARE:?say where the lasting storage is}/sic-batch tools=$sic/source/$T cores=${SLURM_CPUS_PER_TASK:-$(nproc)} child=
[ -d "$tools" ] || { echo "NOT STARTED: run fetch.sh first" >&2; exit 2; }
here=$(mktemp -d "${NODE:-${SLURM_TMPDIR:-${TMPDIR:-/tmp}}}/sic-XXXXXX") || exit 2; to=$sic/results/$1-lto; mkdir -p "$to"
finish() { [ -z "$child" ] || { kill "$child" 2>/dev/null; wait "$child"; }; declare -F results > /dev/null && results; rm -rf "$here"; }
trap finish EXIT; trap 'echo "ended from outside"; exit 143' TERM INT
# run MINUTES COMMAND...: with an end, and so that this script still hears when the job is ended. timeout passes the end on to all that the command started.
run() { timeout -k 30 "$1m" "${@:2}" & child=$!; wait "$child"; local s=$?; child=; return $s; }
room() { [ "$(df -B1 --output=avail "$here" | tail -1)" -ge $(($1 * 1000000000)) ] || { echo "NOT STARTED: less than $1 GB free on the node" >&2; exit 2; }; }
# Many servers search one copy of a store at once, each with links to its segments.
links() { : > "$here/a"; ln "$here/a" "$here/b" 2>/dev/null || { echo "NOT STARTED: the node's disk can't link files, so each server would need a copy of the store" >&2; exit 2; }; }
# builds HASH...: puts the servers of one comparison into programs=(...), all made alike. People download ones that were built with a profile, if version.sh can make
# one (`train`, since nightly.32): what a program with counters did with made-up documents, counted anew for each commit. If all these commits can, all are built with
# theirs. If only some can, all are built without, and the first line says so. Results with a profile lie in a folder of their own, since old counts are gone on with.
# PROFILE=both: one commit against itself, as the base without its profile and as the new one with it.
builds() {
  local h can=() not=(); programs=()
  for h; do
    [ -d "$sic/source/$h" ] || { echo "NOT STARTED: run fetch.sh $h first" >&2; exit 2; }
    if grep -q '^train()' "$sic/source/$h/version.sh"; then can+=("${h:0:8}"); else not+=("${h:0:8}"); fi
  done
  if [ "${PROFILE:-}" = both ]; then
    [ $# = 2 ] && [ "$1" = "$2" ] && [ ${#not[@]} = 0 ] || { echo "NOT STARTED: PROFILE=both needs the same commit as NEW and as BASE, and one that can make a profile"; exit 2; }
    echo "ONE COMMIT TWICE, ${1:0:8}: as the base built without its profile, as the new one with it, like the one people download"
    into both; program "$1"; programs=("$made"); program "$1" profile; programs+=("$made"); return
  fi
  [ ${#not[@]} = 0 ] && into profile || [ ${#can[@]} = 0 ] || echo "ALL BUILT WITHOUT A PROFILE, since ${not[*]} can't make one. ${can[*]} can, and people download it with one: that isn't counted here"
  for h; do if [ ${#not[@]} = 0 ]; then program "$h" profile; else program "$h"; fi; programs+=("$made"); done
}
into() { rmdir "$to" 2>/dev/null; to=${to%-lto}-$1; mkdir -p "$to"; }
# program HASH [profile]: builds the server with version.sh and --lto, unless that was done before, and says in $made where it is. The packages are copied, since Blood
# takes none that belong to somebody else. program HASH MAIN TARGET: another program, built plainly.
program() {
  local kind=nightly how=(sh version.sh -- blood build --release --lto thin sic.server.main) says='built with --lto thin$' profile= one
  case $# in 2) kind=profiled says='built with --lto thin and profile [0-9a-f]\{12\}$' profile=$here/profile-${1:0:12};; 3) how=(blood build --release "$2") says=;; esac
  local target=${3:-$sic/$kind/$1}; made=$target
  if [ ! -x "$target" ]; then
    [ -d "$sic/source/$1" ] || { echo "NOT STARTED: run fetch.sh $1 first" >&2; exit 2; }
    for one in perl base64 ${profile:+shasum pgrep "$("${BLOOD_CC:-clang}" -print-prog-name=llvm-profdata)"}; do command -v "$one" > /dev/null || { echo "NOT STARTED: building needs $one" >&2; exit 2; }; done
    [ -z "$profile" ] || echo 'int main(void) { return 0; }' | "${BLOOD_CC:-clang}" -fprofile-generate -x c - -o "$here/counts" 2> "$here/build.txt" || { tail -3 "$here/build.txt" | cut -c1-300; echo "NOT STARTED: clang can't build a program with counters here" >&2; exit 2; }
    [ -d "$here/blood" ] || cp -r "$sic/blood" "$here/blood" || exit 2
    local source=$here/source-${1:0:12}; mkdir -p "$here/building" "$sic/$kind"; [ -d "$source" ] || cp -r "$sic/source/$1" "$source" || exit 2
    # A profile is only taken for the version and the kind of machine it was made with.
    local with=(env -C "$source" SIC_VERSION="0.1.0-cluster+${1:0:7} $1" TMPDIR="$here/building" BLOOD_CACHE_DIR="$here/blood")
    [ -z "$profile" ] || run 30 "${with[@]}" sh version.sh train "$profile" > "$here/build.txt" 2>&1 || { tail -15 "$here/build.txt" | cut -c1-300; echo "NOT BUILT: $1 made no profile"; exit 2; }
    run 30 "${with[@]}" SIC_PROFILE="$profile" "${how[@]}" -o "$here/built" > "$here/build.txt" 2>&1 || { tail -15 "$here/build.txt" | cut -c1-300; echo "NOT BUILT: $1"; exit 2; }
    made=$here/built
  fi
  [ -z "$says" ] || "$made" --version | grep -q "$says" || { echo "NOT BUILT: $1 has to be built with --lto thin and $([ -z "$profile" ] && echo without a || echo with its) profile, but says: $("$made" --version | grep 'built with' || echo nothing)"; exit 2; }
  [ "$made" = "$target" ] || { mv "$made" "$target.$$" && mv "$target.$$" "$target" && made=$target; } || exit 2
}
