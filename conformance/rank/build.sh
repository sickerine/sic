#!/bin/sh
# Build a disposable workspace with the comparison entry point.
set -eu
cd "$(dirname "$0")/../.."
out=${1:?pass a scratch directory}
mkdir -p "$out/filter" "$out/documents" "$out/rank" "$out/index" "$out/text" "$out/vector" "$out/geo"
cp rank/*.blood "$out/rank/"
cp "conformance/rank/${2:-main}.blood" "$out/rank/main.blood"
cp filter/*.blood "$out/filter/"
perl -pi -e 's/deps: \[/deps: [Dep { name: "sic.filter" }, /' "$out/rank/package.blood"
cp documents/*.blood "$out/documents/"
cp text/*.blood "$out/text/"
cp index/*.blood "$out/index/"
cp vector/*.blood "$out/vector/"
cp geo/*.blood "$out/geo/"
printf '%s\n' 'Workspace { members: ["index", "rank", "text", "documents", "filter", "vector", "geo"], toolchain: "0.0.24" }' > "$out/workspace.blood"
cd "$out"
blood build --release sic.rank.main -o ./compare
