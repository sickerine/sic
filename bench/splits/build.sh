#!/bin/sh
# Builds `cut` in a fresh folder, as a program of the package that joins segments.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
mkdir -p "$out"
for p in */package.blood; do cp -R "${p%/*}" "$out/"; done
cp workspace.blood package.lock "$out/"
cp bench/splits/cut.blood "$out/index/main.blood"
# The join itself is only for its own file.
sed -i 's/^priv fn Generation.combine(/fn Generation.combine(/' "$out/index/merge.blood"
grep -q '^fn Generation.combine(' "$out/index/merge.blood" || { echo "merge.blood has no Generation.combine any more"; exit 1; }
# Others need this package, so its program can only be started if the whole says so.
echo 'Package { name: "sic", entry: "sic.index.main" }' > "$out/package.blood"
cd "$out"
${BLOOD:-blood build --release} sic.index.main -o ./cut
