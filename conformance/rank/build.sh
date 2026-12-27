#!/bin/sh
# Build a disposable workspace with the comparison entry point.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
members=
for name in packed index rank text documents filter vector geo dictionaries; do
    mkdir -p "$out/$name"
    cp $name/*.blood "$out/$name/"
    members="$members\"$name\", "
done
cp "conformance/rank/${2:-main}.blood" "$out/rank/main.blood"
printf '%s\n' "Workspace { members: [${members%, }], toolchain: \"0.0.24\" }" > "$out/workspace.blood"
cd "$out"
blood build --release sic.rank.main -o ./compare
