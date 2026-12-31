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
# builds HASH...: puts the servers of one comparison into programs=(...), and says first how they were built. What people download is built differently over time: up to
# nightly.30 with --lto alone, nightly.31 also with marks that build for size what seldom runs, from nightly.32 on with a profile, which marks too: what a program with
# counters did with made-up documents, counted anew for each commit. Each version.sh only knows its own way. So BUILT says what is compared:
#   alike      all with --lto alone, without profile and without marks: what a change does. It's what most jobs do by themselves
#   download   each like the program that people download, with its own profile if it can make one: what people get. For the last check before a release
#   both       one commit against itself, as the base like alike, as the new one with its profile
# Results of each lie in a folder of their own, since old counts are gone on with.
builds() {
  local h kind can=() not=() said how=${BUILT:-alike}; programs=()
  for h; do
    [ -d "$sic/source/$h" ] || { echo "NOT STARTED: run fetch.sh $h first" >&2; exit 2; }
    [[ " ${can[*]-} ${not[*]-} " != *" ${h:0:8} "* ]] || continue
    if knows "$h" '^train()'; then can+=("${h:0:8}"); else not+=("${h:0:8}"); fi
  done
  case $how in
  alike) said="BUILT ALIKE, without profile or marks for size: this says what the change does, not quite what people get";;
  download) said="BUILT LIKE THE DOWNLOADS: ${can:+${can[*]} with a profile of its own}${can:+${not:+, }}${not:+${not[*]} without a profile}"; [ ${#can[@]} != 0 ] || how=lto;;
  both) [ $# = 2 ] && [ "$1" = "$2" ] && [ ${#not[@]} = 0 ] || { echo "NOT STARTED: BUILT=both needs the same commit as NEW and as BASE, and one that can make a profile" >&2; exit 2; }
    said="ONE COMMIT TWICE, ${1:0:8}: as the base without its profile, as the new one with it, like the one people download";;
  *) echo "NOT STARTED: BUILT is alike, download or both" >&2; exit 2;; esac
  rmdir "$to" 2>/dev/null; to=${to%-lto}-$how; mkdir -p "$to"; echo "$said" | tee "$to/built.txt"
  for h; do
    kind=nightly
    if [ $how = both ] && [ ${#programs[@]} = 1 ]; then kind=profiled
    elif [ $how = download ] && knows "$h" '^train()'; then kind=profiled
    elif [ $how = alike ] && knows "$h" ') seldom &&'; then kind=plain; fi
    program "$h" $kind; programs+=("$made")
  done
}
knows() { grep -q -- "$2" "$sic/source/$1/version.sh"; }
# program HASH KIND: builds the server with version.sh and --lto, unless that was done before, and says in $made where it is. nightly: as version.sh does it by itself.
# plain: without the marks that it would make then. profiled: with a profile. The packages are copied, since Blood takes none that belong to somebody else.
# program HASH MAIN TARGET: another program, built without version.sh.
program() {
  local kind=$2 how=(sh version.sh -- blood build --release --lto thin sic.server.main) says='built with --lto thin$' profile= one
  [ $kind != profiled ] || says='built with --lto thin and profile [0-9a-f]\{12\}$' profile=$here/profile-${1:0:12}
  [ $# = 2 ] || kind= how=(blood build --release "$2") says=
  local target=${3:-$sic/$kind/$1}; made=$target
  if [ ! -x "$target" ]; then
    [ -d "$sic/source/$1" ] || { echo "NOT STARTED: run fetch.sh $1 first" >&2; exit 2; }
    for one in perl base64 ${profile:+shasum pgrep "$("${BLOOD_CC:-clang}" -print-prog-name=llvm-profdata)"}; do command -v "$one" > /dev/null || { echo "NOT STARTED: building needs $one" >&2; exit 2; }; done
    [ -z "$profile" ] || echo 'int main(void) { return 0; }' | "${BLOOD_CC:-clang}" -fprofile-generate -x c - -o "$here/counts" 2> "$here/build.txt" || { tail -3 "$here/build.txt" | cut -c1-300; echo "NOT STARTED: clang can't build a program with counters here" >&2; exit 2; }
    [ -d "$here/blood" ] || cp -r "$sic/blood" "$here/blood" || exit 2
    local source=$here/source-${1:0:12}${kind:+-$kind}; mkdir -p "$here/building" "${target%/*}"; [ -d "$source" ] || cp -r "$sic/source/$1" "$source" || exit 2
    # The one line that hands the build to the clang that marks. Without it version.sh goes on to the usual build in the next line.
    [ "$kind" != plain ] || { sed -i '/^ *case .*) seldom && .*esac$/d' "$source/version.sh"; ! grep -q ') seldom &&' "$source/version.sh"; } || { echo "NOT BUILT: $1 marks for size in a way that this job doesn't know"; exit 2; }
    # A profile is only taken for the version and the kind of machine it was made with.
    local with=(env -C "$source" SIC_VERSION="0.1.0-cluster+${1:0:7} $1" TMPDIR="$here/building" BLOOD_CACHE_DIR="$here/blood")
    [ -z "$profile" ] || run 30 "${with[@]}" sh version.sh train "$profile" > "$here/build.txt" 2>&1 || { tail -15 "$here/build.txt" | cut -c1-300; echo "NOT BUILT: $1 made no profile"; exit 2; }
    run 30 "${with[@]}" SIC_PROFILE="$profile" "${how[@]}" -o "$here/built" > "$here/build.txt" 2>&1 || { tail -15 "$here/build.txt" | cut -c1-300; echo "NOT BUILT: $1"; exit 2; }
    made=$here/built
  fi
  [ -z "$says" ] || "$made" --version | grep -q "$says" || { echo "NOT BUILT: $1 has to be built with --lto thin and $([ -z "$profile" ] && echo without a || echo with its) profile, but says: $("$made" --version | grep 'built with' || echo nothing)"; exit 2; }
  [ "$made" = "$target" ] || { mv "$made" "$target.$$" && mv "$target.$$" "$target" && made=$target; } || exit 2
}
