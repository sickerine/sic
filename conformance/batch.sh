#!/bin/bash
# Compares sic with Meilisearch 1.60.2 on a machine of its own, such as a node of a cluster, and only counts what's right and wrong.
#
#   batch.sh random [SEED]    random settings, documents and searches: everything, marks, federated, chosen fields, fields inside others, stop words, distinct values that documents share, whole lives,
#                             and searches with little time or none of their files in memory
#   batch.sh large [SEED]     sorts, distinct values and changes of settings in indexes of 200,000 documents
#   batch.sh wider [SEED]     what `random` hardly asks for: networks, beginnings that 100 words have, long texts, many languages at once, the same searches
#                             around changes of settings, vectors, pages with facets, sort and distinct, 10,000 documents, and with PAPERS real papers
#
# Goes on with SEED, SEED + 1, … until $MINUTES are over (60), prints a summary and ends with 1 if something new differs. The same
# command again goes on where the last one stopped, and once the time is over it only takes the summary from what's there.
#
#   RESULTS                       where the programs and the results stay, a few files: sic-conformance/batch in ~/.cache
#   TMPDIR                        for databases, which are gone afterwards: a disk of the machine itself
#   CORES                         how many cores to use, otherwise all. Each needs 1 to 2 GB of memory
#   KINDS                         only these of the comparisons, such as "rivals fields"
#   CASES                         how many cases a round of `random` has, 100. Fewer end sooner, for a trial
#   PAPERS                        for `wider`: a file with a paper of OpenAlex per line, some thousand of them
#   MEILISEARCH_BINARY, SIC_BINARY    programs to take. Otherwise it downloads Meilisearch, and builds sic
#   COMMIT                        which one this is, if there's neither git nor a commit that's checked out by its number
#
# The machine may be held still for a while, as for something more urgent. What differs in a round that this happened to is asked again.
#
# Needs x86-64 with AVX2, Python 3.9, curl and a glibc that Meilisearch's program starts with, which is 2.39. Building sic takes the Blood
# in the PATH if it's the version that sic is built with, and otherwise downloads it.
set -euo pipefail
cd "$(dirname "$0")/.."
job=${1:-help} seed=${2:-1} began=$SECONDS
case $job in random) kinds="everything marks federated fields nested changes stop-words rivals lives long-lives hurried";; large) kinds="sorts distinct";;
  wider) kinds="network beginnings long-texts languages repeats vectors pages thousands"; [ -z "${PAPERS:-}" ] || { kinds="$kinds papers"; PAPERS=$(realpath -e "$PAPERS"); export PAPERS; };;
  *) sed -n '2,26p' "$0"; exit 2;; esac
kinds=${KINDS:-$kinds}
results=${RESULTS:-${XDG_CACHE_HOME:-$HOME/.cache}/sic-conformance/batch}; mkdir -p "$results"; results=$(cd "$results" && pwd)
commit=${COMMIT:-$(git rev-parse HEAD 2>/dev/null || grep -xE '[0-9a-f]{40}' .git/HEAD)} || { echo "say with COMMIT which commit this is" >&2; exit 2; }
real=${MEILISEARCH_BINARY:-$results/meilisearch-1.60.2} sic=${SIC_BINARY:-$results/sic-$commit}
cores=${CORES:-$(nproc)} out=$results/$job-$seed-${commit:0:12}
mkdir -p "$out/new"; touch "$out/done" "$out/known"
TMPDIR=$(mktemp -d); trap 'rm -rf "$TMPDIR"' EXIT; trap 'exit 143' INT TERM
# Neither program should take all threads and most of the memory of a large machine.
export TMPDIR SIC_CONFORMANCE_DIR=$TMPDIR PYTHONDONTWRITEBYTECODE=1 MEILI_MAX_INDEXING_THREADS=2 MEILI_MAX_INDEXING_MEMORY=1GiB sic real out

if [ ! -x "$real" ]; then
  curl -fsSL --retry 3 -o "$TMPDIR/real" https://github.com/meilisearch/meilisearch/releases/download/v1.60.2/meilisearch-linux-amd64
  chmod +x "$TMPDIR/real"; mv "$TMPDIR/real" "$real"
fi
[ "$("$real" --version)" = "meilisearch 1.60.2" ] || { echo "$real isn't a Meilisearch 1.60.2 that starts here" >&2; exit 2; }
if [ ! -x "$sic" ]; then
  version=$(grep -oP 'toolchain: "\K[^"]+' workspace.blood)
  if [[ $(blood --version 2>/dev/null) != "blood $version"* ]]; then
    curl -fsSL --retry 3 -o "$TMPDIR/blood.tar.gz" "https://github.com/anomalyco/blood/releases/download/v$version/blood-$version-linux-x86_64.tar.gz"
    # The checksum that the checks on GitHub use.
    echo "$(grep -oP "BLOOD_SHA256:.*\|\| '\K[0-9a-f]{64}" .github/workflows/checks.yml)  $TMPDIR/blood.tar.gz" | sha256sum -c >&2
    mkdir "$TMPDIR/blood"; tar -C "$TMPDIR/blood" -xzf "$TMPDIR/blood.tar.gz"; PATH=$TMPDIR/blood:$PATH
  fi
  { BLOOD_CACHE_DIR=$TMPDIR/cache blood pkg fetch && BLOOD_CACHE_DIR=$TMPDIR/cache sh version.sh -- blood build --release sic.server.main -o "$TMPDIR/sic"; } >&2
  mv "$TMPDIR/sic" "$sic"; rm -rf "$TMPDIR/cache"
fi

if [ -n "${PAPERS:-}" ]; then
  # Meilisearch reads some numbers of 16 or 17 digits with a mistake in the last one, see not-tested.md.
  python3 -c 'import json, sys
for line in sys.stdin: print(json.dumps(json.loads(line, parse_float=lambda n: float(f"{float(n):.14g}")), ensure_ascii=False))' < "$PAPERS" > "$TMPDIR/papers"
  PAPERS=$TMPDIR/papers
fi

"$sic" --version > /dev/null || { echo "$sic doesn't start here" >&2; exit 2; }

# Notes each second in $1 that it still goes on, and in $1.held if there was a gap.
beat() {
  local last=$SECONDS
  while echo $SECONDS > "$1.new" && mv "$1.new" "$1"; do [ $((SECONDS - last)) -lt 5 ] || touch "$1.held"; last=$SECONDS; sleep 1; done
}

# One comparison, such as marks-7. It's one line of `done` in the end, and leaves files only if something new differs.
compare() {
  local kind=${1%-*} number=${1##*-} far=german,chinese,japanese,korean,thai,arabic,hebrew more=() cases=${CASES:-100} log=$TMPDIR/$1.txt found=$TMPDIR/$1.found beat=$TMPDIR/$1.beat code asked new try pulse
  grep -q "^$1 " "$out/done" && return
  case $kind in
    everything) more=(--skip german);;
    marks) more=(--often attributesToHighlight,attributesToCrop,showMatchesPosition --skip german,_geojson);;
    federated) more=(--often federation,facetsByIndex,rankingScoreThreshold --skip $far);;
    # Each has some thousand documents, so making a failure small takes long. The others are counted.
    nested) more=(--nested --failures 8 --shrink 5) cases=$((cases / 5 + 1));;
    changes) more=(--changes --shrink 5) cases=$((cases / 5 + 1));;
    fields) more=(--often attributesToSearchOn,matchingStrategy --skip $far);;
    # Each case has four servers.
    network) more=(--network both --often useNetwork,federation,queryPosition --skip $far) cases=$((cases / 4 + 1));;
    beginnings) more=(--often beginnings,prefixSearch --skip $far);;
    long-texts) more=(--often far,attributesToCrop --skip $far);;
    languages) more=(--often languages,localizedAttributes,locales --skip german);;
    repeats) more=(--often settings,synonyms,typoTolerance --skip $far);;
    vectors) more=(--often embedders,retrieveVectors --skip $far);;
    pages) more=(--often page,hitsPerPage,facets,sort,distinct,rankingScoreThreshold --skip $far);;
    thousands) more=(--large 10000 --failures 8 --shrink 20 --skip $far) cases=$((cases / 25 + 1));;
    papers) more=(--documents "$PAPERS" --skip german) cases=$((cases / 4 + 1));;
    stop-words) more=(--often stopWords,separatorTokens,nonSeparatorTokens,dictionary --skip $far);;
  esac
  for try in 1 2 3; do
    rm -rf "$found" "$beat"*; mkdir "$found"; code=0 SECONDS=0; echo 0 > "$beat"
    beat "$beat" & pulse=$!
    case $kind in
      sorts) python3 conformance/large.py "$sic" "$real" --seed "$number" --out "$found/differences.json";;
      # Without Meilisearch: whether the server stays there, and whether it answers from the disk as it does from memory.
      hurried) python3 conformance/hurried.py "$sic" --seed "$number" --seconds 120 --clients 4 --out "$found";;
      distinct) python3 conformance/filter/distinct.py "$sic" "$real" 1 200000 300 "$number";;
      rivals) python3 conformance/aimed.py rivals "$real" "$sic" --seed "$number" --seconds 60;;
      lives) python3 conformance/lives.py "$real" "$sic" --seed "$number" --lives "${LIVES:-25}" --jobs 1 --each 99 --failures 99 --out "$found";;
      long-lives) python3 conformance/lives.py "$real" "$sic" --seed "$number" --lives 1 --long 800 --jobs 1 --each 99 --failures 99 --out "$found";;
      *) python3 conformance/compare.py "$sic" --real "$real" --seed "$1" --cases $cases --jobs 2 --each 99 --failures 99 --any-time --out "$found" "${more[@]}";;
    esac > "$log" 2>&1 || code=$?
    # How many were asked and how many differ in a new way, from the last lines of each program.
    case $kind in
      sorts) read -r asked new <<< "$(sed -nE 's/^seed [0-9]+: ([0-9]+) searches.* hits, ([0-9]+) differ;.*/\1 \2/p' "$log")";;
      distinct|hurried) read -r asked new <<< "$(sed -nE 's/^([0-9]+) questions on .*, ([0-9]+) differ$/\1 \2/p' "$log")";;
      rivals) asked=$(sed -nE 's/^rivals, seed [0-9]+: ([0-9]+) rounds$/\1/p' "$log"); new=$(sed -nE 's/^different: .* ([0-9]+)$/\1/p' "$log");;
      *) asked=$(sed -nE 's/^seed .* (cases|lives) with ([0-9]+) (requests|steps) .*/\2/p' "$log"); new=$(sed -nE 's/^ *([0-9]+)  new$/\1/p' "$log");;
    esac
    if [ -z "$asked" ] || [ -z "$new" ]; then asked=0 new=broken; fi
    # A server that broke down, though its answers were right.
    [ $code = 0 ] || [ $new != 0 ] || new=broken
    kill $pulse; wait $pulse 2>/dev/null || true
    [ $((SECONDS - $(cat "$beat"))) -lt 5 ] || touch "$beat.held"
    [ $new != 0 ] && [ -e "$beat.held" ] || break
    sed -i "1i The machine was held still while this ran." "$log"
  done
  sed -nE "s/^ *([0-9]+)  known: /\1 $kind /p" "$log" >> "$out/known"
  # The first answer that Meilisearch itself corrects after a start from a dump.
  compgen -G "$out/kept-*" > /dev/null || cp "$found"/kept-* "$out" 2> /dev/null || true
  if [ $new != 0 ]; then mkdir -p "$out/new/$1"; cp -r "$log" "$found/." "$out/new/$1"; fi
  echo "$1 $asked $new" >> "$out/done"; rm -rf "$log" "$found" "$beat"*
}
export -f beat compare

# One of `random` or `wider` keeps about a core busy or less, and one of `large` about two while it loads.
at_once=$cores; [ $job != large ] || at_once=$((cores > 3 ? cores / 2 : 1))
# A comparison that's cut off starts again next time.
left=$((${MINUTES:-60} * 60 - (SECONDS - began)))
[ $left -lt 1 ] || for ((i = seed; i < seed + 10000; i++)); do for kind in $kinds; do echo "$kind-$i"; done; done |
  timeout -k 20 $left xargs -P $at_once -I{} bash -c 'compare {}' 2>> "$TMPDIR/stopped" || true

{
  echo "$job from seed $seed: sic $commit, $("$real" --version), $cores cores"
  echo
  awk -v kinds="$kinds" '{ k = $1; sub(/-[0-9]+$/, "", k); runs[k]++; asked[k] += $2; if ($3 == "broken") broken[k]++; else new[k] += $3 }
    FILENAME == ARGV[1] { next }
    END { printf "%-12s %8s %12s %6s %12s\n", "kind", "rounds", "replies", "new", "did not run"; n = split(kinds, order, " ")
      for (i = 1; i <= n; i++) { k = order[i]; printf "%-12s %8d %12d %6d %12d\n", k, runs[k], asked[k], new[k], broken[k] } }' /dev/null "$out/done"
  if [ -s "$out/known" ]; then
    printf '\nKnown differences, which are no failures:\n'
    awk '{ n = $1; $1 = $2 = ""; sub(/^ +/, ""); known[$0] += n } END { for (k in known) printf "%6d  %s\n", known[k], substr(k, 1, 110) }' "$out/known" | sort -rn | head -n 15
  fi
  if grep -qv ' 0$' "$out/done"; then
    printf '\nWhat differs in a new way, all of it in %s:\n' "$out/new"
    for one in $(grep -v ' 0$' "$out/done" | cut -d ' ' -f 1 | head -n 8); do echo "== $one"; head -n 12 "$out/new/$one/$one.txt" | cut -c 1-240; done
  fi
} > "$out/summary.txt"
head -c 5600 "$out/summary.txt"
failed=$(awk '$3 != 0' "$out/done" | wc -l)
[ -s "$out/done" ] || { echo "NOTHING RAN"; exit 2; }
if [ "$failed" = 0 ]; then echo; echo "RIGHT: nothing new differs"; else echo; echo "WRONG: $failed rounds have something new or did not run"; exit 1; fi
