#!/bin/sh
# Builds the program that answers questions the way Lucene does over an index of sic, in a copy of the workspace:
#   build.sh FOLDER     makes FOLDER/lucene
# The scoring and the search are those of `bm25/`; `ask_rows.blood`, `word_rows.blood` and
# `segment_rows.blood` join the packages whose insides they read.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
[ ! -e index/ask_rows.blood ] && [ ! -e index/word_rows.blood ] && [ ! -e filter/segment_rows.blood ]
for p in */package.blood; do cp -R "${p%/*}" "$out/"; done
cp workspace.blood package.lock "$out/"
rm "$out"/bm25/*
cp bm25/bm25.blood bm25/search.blood bench/bm25/*.blood "$out/bm25/"
mv "$out/bm25/ask_rows.blood" "$out/bm25/word_rows.blood" "$out/index/"
mv "$out/bm25/segment_rows.blood" "$out/filter/"
cat > "$out/bm25/package.blood" <<'END'
Package {
    name: "sic.bm25"
    entry: "sic.bm25.main"
    deps: [Dep { name: "sic.index" }, Dep { name: "sic.filter" }, Dep { name: "sic.text" }]
}
END
cd "$out"
blood build --release sic.bm25.main -o ./lucene
