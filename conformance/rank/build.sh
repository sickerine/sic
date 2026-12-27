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
sed 's/^Package {/Package { entry: "sic.rank.main",/' rank/package.blood > "$out/rank/package.blood"
cp workspace.blood package.lock "$out/"
cd "$out"
blood build --release sic.rank.main -o ./compare
