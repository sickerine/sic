#!/bin/bash
# fetch.sh HASH...   Where there's internet and git, before a job: the tools once, and the source of each commit with all it's built with. Builds nothing, counts nothing.
#   Needs SHARE, a folder on lasting storage. Everything of these jobs is in $SHARE/sic-batch. A commit that's there already isn't fetched again.
set -euo pipefail; cd "$(dirname "$0")"; . ./tools-hash; sic=${SHARE:?say where the lasting storage is}/sic-batch; from=https://github.com/sickerine/sic
mkdir -p "$sic"/{source,programs,results}; export BLOOD_TOOLCHAIN_AUTO=1 BLOOD_CACHE_DIR=$sic/blood
[ -d "$sic/repo.git" ] || { git clone -q --bare "$from" "$sic/repo.new" && mv "$sic/repo.new" "$sic/repo.git"; }
for h in "$T" "$@"; do
  [[ $h =~ ^[0-9a-f]{40}$ ]] || { echo "NOT FETCHED: $h isn't a whole commit" >&2; exit 2; }
  [ -d "$sic/source/$h" ] && continue
  git -C "$sic/repo.git" cat-file -e "$h^{commit}" 2>/dev/null || git -C "$sic/repo.git" fetch -q "$from" "$h" || { echo "NOT FETCHED: $h isn't on GitHub" >&2; exit 2; }
  new=$sic/source/$h.new; rm -rf "$new"; mkdir "$new"; git -C "$sic/repo.git" archive "$h" | tar -x -C "$new"
  (cd "$new" && blood pkg fetch) && mv "$new" "$sic/source/$h" || { echo "NOT FETCHED: packages of $h" >&2; exit 2; }
done
m=$sic/programs/meilisearch-1.60.2
[ -x "$m" ] || { curl -fsSL --retry 3 -o "$m.new" https://github.com/meilisearch/meilisearch/releases/download/v1.60.2/meilisearch-linux-amd64 && chmod +x "$m.new" && mv "$m.new" "$m"; }
"$m" --version > /dev/null 2>&1 || echo "NOTE: Meilisearch 1.60.2 can't start here, as it needs glibc 2.39. Only 2-random.sh needs it: see the README, 'Before'"
[ -d "$sic/numpy" ] || { python3 -m pip install -q --target "$sic/numpy.new" numpy && mv "$sic/numpy.new" "$sic/numpy"; }
echo "fetched: $*"
