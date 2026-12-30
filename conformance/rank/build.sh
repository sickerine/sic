#!/bin/sh
# Build a disposable workspace with the comparison entry point.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
for manifest in */package.blood; do
    package=${manifest%/*}
    mkdir -p "$out/$package"
    cp "$package"/*.blood "$out/$package/"
done
cp "conformance/rank/${2:-main}.blood" "$out/rank/main.blood"
cp workspace.blood package.lock "$out/"
# Others need this package, so its program can only be started if the whole says so.
echo 'Package { name: "sic", entry: "sic.rank.main" }' > "$out/package.blood"
cd "$out"
blood build --release sic.rank.main -o ./compare
