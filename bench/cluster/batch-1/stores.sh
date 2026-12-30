#!/bin/bash
# stores.sh   Which finished stores lie under $SHARE, whoever loaded them: format, papers, folder. Those of 10.3 and 93 million papers are linked where the jobs look for them.
#   Starts nothing and copies nothing. Look here before anything is loaded again.
set -uo pipefail; sic=${SHARE:?say where the lasting storage is}/sic-batch; mkdir -p "$sic/stores" "$sic/stores93"; n=0
while IFS= read -r version; do
  store=${version%/data/VERSION}; load=${store%/store}; [ -e "$store/at-rest.json" ] && [ "$load" != "$store" ] || continue
  papers=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["documents"])' "$store/at-rest.json" 2>/dev/null) || continue; n=$((n + 1))
  case $papers in 10300310) at=$sic/stores;; 93036792) at=$sic/stores93;; *) at=;; esac
  echo "$(cat "$version"), $papers papers: $load"
  [ -z "$at" ] || [[ $load = "$at"/* ]] || ln -sfn "$load" "$at/linked-$(basename "$load")"
done < <(find "$SHARE" -path "$sic/source" -prune -o -path '*/store/data/VERSION' -print 2>/dev/null)
echo "$n stores"
