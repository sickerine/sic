#!/bin/sh
# Run in a fresh directory so the benchmark entry point stays out of the server.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
mkdir -p "$out"
for p in */package.blood; do cp -R "${p%/*}" "$out/"; done
cp workspace.blood package.lock "$out/"
case "${2:-measure}" in
    measure) entry=bench/ask/measure.blood ;;
    lucene) entry=bench/bm25/main.blood ;;
    *) exit 2 ;;
esac
cp "$entry" "$out/bm25/main.blood"
sed '/name: "sic.bm25"/a\
    entry: "sic.bm25.main"
' bm25/package.blood > "$out/bm25/package.blood"
cd "$out"
blood build --release sic.bm25.main -o "./${2:-measure}"
