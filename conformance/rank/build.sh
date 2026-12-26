#!/bin/sh
# Build a disposable workspace with the test reader and the comparison entry point.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
mkdir -p "$out/rank" "$out/index"
cp rank/*.blood conformance/rank/main.blood "$out/rank/"
mv "$out/rank/memory_tests.blood" "$out/rank/memory.blood"
cp index/*.blood "$out/index/"
printf '%s\n' 'Workspace { members: ["index", "rank"], toolchain: "0.0.23" }' > "$out/workspace.blood"
cd "$out"
blood build --release sic.rank.main -o ./compare
