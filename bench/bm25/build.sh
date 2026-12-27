#!/bin/sh
# Builds the program that answers questions the way Lucene does over an index of sic, in a workspace of its own:
#   build.sh FOLDER     makes FOLDER/lucene
# The scoring and the search are those of `bm25/`; `word_rows.blood` and `segment_rows.blood` join the packages whose insides they read.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
[ ! -e index/word_rows.blood ] && [ ! -e filter/segment_rows.blood ]
for p in text geo documents vector index filter; do mkdir -p "$out/$p"; cp $p/*.blood "$out/$p/"; done
mkdir -p "$out/bm25"
cp bm25/bm25.blood bm25/search.blood bench/bm25/cursor.blood bench/bm25/source.blood bench/bm25/totals.blood bench/bm25/main.blood "$out/bm25/"
cp bench/bm25/word_rows.blood "$out/index/"
cp bench/bm25/segment_rows.blood "$out/filter/"
cat > "$out/bm25/package.blood" <<'END'
Package {
    name: "sic.bm25"
    entry: "sic.bm25.main"
    deps: [Dep { name: "sic.index" }, Dep { name: "sic.filter" }, Dep { name: "sic.text" }]
}
END
printf '%s\n' 'Workspace { members: ["text", "geo", "documents", "vector", "index", "filter", "bm25"], toolchain: "0.0.24" }' > "$out/workspace.blood"
cd "$out"
blood build --release sic.bm25.main -o ./lucene
