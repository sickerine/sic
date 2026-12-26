#!/bin/sh
# Build a disposable workspace with the test reader and the comparison entry point.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
mkdir -p "$out/vector" "$out/filter" "$out/documents" "$out/rank" "$out/index" "$out/text"
cp rank/*.blood "$out/rank/"
cp "conformance/rank/${2:-main}.blood" "$out/rank/main.blood"
mv "$out/rank/memory_tests.blood" "$out/rank/memory.blood"
cp vector/*.blood "$out/vector/"
cp filter/*.blood "$out/filter/"
perl -pi -e 's/deps: \[/deps: [Dep { name: "sic.filter" }, /' "$out/rank/package.blood"
cp documents/*.blood "$out/documents/"
cp text/*.blood "$out/text/"
cp index/*.blood "$out/index/"
printf '%s\n' 'Workspace { members: ["index", "rank", "text", "documents", "filter", "vector"], toolchain: "0.0.23" }' > "$out/workspace.blood"
cd "$out"
blood build --release sic.rank.main -o ./compare
