#!/bin/sh
# Run in a fresh directory so the benchmark entry point stays out of the server.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
mkdir -p "$out"
for p in */package.blood; do cp -R "${p%/*}" "$out/"; done
cp workspace.blood package.lock "$out/"
cp bench/ask/measure.blood "$out/bm25/"
sed '/name: "sic.bm25"/a\
    entry: "sic.bm25.main"
' bm25/package.blood > "$out/bm25/package.blood"
cd "$out"
blood build --release sic.bm25.main -o ./measure
