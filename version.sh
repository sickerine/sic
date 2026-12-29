#!/bin/sh
# Names a build, so that every program, measurement and report can say which sic it was.
#   version.sh [COMMIT]        the name of a commit, or of this folder as it is
#   version.sh -- COMMAND...   runs a command that builds, so that the program says that name
#                              and whether it was built with --lto. Where Git can't tell it,
#                              SIC_VERSION does: `NAME HASH SECONDS`, the last two only if they're known
#   version.sh next            the tag for the next batch on main
#   version.sh list            every number with its commit, its time and what changed
# 0.1.0-nightly.12 is the commit with that tag. 0.1.0-nightly.12+abc1234 is commit abc1234, which comes after that one, and
# `.changed` at the end means that something wasn't committed.
next=0.1.0

name() {
  [ "$(git rev-parse --is-shallow-repository 2>/dev/null)" = false ] || { echo "version.sh: without sic's history this has no name" >&2; return 1; }
  if [ -n "$1" ]; then hash=$(git rev-parse --verify -q --short=7 "$1^{commit}") || { echo "version.sh: no commit $1" >&2; return 1; }
  else set -- --dirty; hash=$(git describe --always --exclude '*' --abbrev=7 --dirty); fi
  { git describe --tags --long --abbrev=7 --match 'v*-nightly.*' "$1" 2>/dev/null || echo "v$next-0-g$hash-"; } |
    sed 's/^v//; s/-0-g[0-9a-f]*$//; s/-[0-9]*-g\([0-9a-f]*\)/+\1/; s/-$//; s/-dirty/.changed/'
}

# Puts the way it's built, a name, its commit and that one's time into the source, or takes them out again.
write() { lto="$1" at="$2" sha="${3:-\$Format:%H\$}" seconds="${4:-\$Format:%ct\$}" perl -pi -e 's/ LTO: str = "\K[^"]*/$ENV{lto}/; s/ NAME: str = "\K[^"]*/$ENV{at}/; s/ COMMIT: str = r#"\K[^"]*/$ENV{sha}/; s/ SECONDS: str = r#"\K[^"]*/$ENV{seconds}/' "$file"; }

case $1 in
--)
  shift; file=$(dirname "$0")/server/version.blood
  write; trap write EXIT; trap 'exit 130' INT TERM HUP
  write "$(printf '%s ' "$@" | grep -o -e '--lto [a-z]*')" ${SIC_VERSION:-$(name && git show -s --format='%H %ct')}
  "$@";;
next) echo "v$next-nightly.$(($(git tag -l "v$next-nightly.*" | sed 's/.*\.//' | sort -n | tail -1) + 1))";;
list) TZ=UTC git for-each-ref --sort=-v:refname 'refs/tags/v*-nightly.*' --format='%(refname:short)  %(if)%(*objectname)%(then)%(*objectname:short=7)%(else)%(objectname:short=7)%(end)  %(creatordate:format-local:%Y-%m-%d %H:%M)  %(contents:subject)';;
*) name "$1";;
esac
