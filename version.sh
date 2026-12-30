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

# The server and its encoder may use different instructions on the very same processor.
tile() {
  how="$1" perl -pi -e 's/^(priv const BUILT_FOR: .*? = ).*/$1$ENV{how}/' "$(dirname "$0")/embed/rounded.blood"
}

# Blood takes just one CPU flag. Its native probe can resolve a CPU and features together.
# Ask clang for exactly what has_avx512_vnni checks, irrespective of the build machine.
encoder() {
  tmp=$(mktemp -d) || return 1
  cat > "$tmp/clang" <<'SH'
#!/bin/sh
if [ "$1" = -march=native ]; then
  shift
  set -- -march=x86-64-v4 -mavx512vnni "$@"
  : > "$(dirname "$0")/probed"
fi
exec "$SIC_CLANG" "$@"
SH
  tile '.Some(.Wide)' &&
    chmod +x "$tmp/clang" &&
    SIC_CLANG="${BLOOD_CC:-clang}" BLOOD_CC="$tmp/clang" BLOOD_CPU=native blood build --release $lto sic.programs.worker.main -o "$tmp/encoder" &&
    test -f "$tmp/probed" &&
    blood build sic.programs.pack.main -o "$tmp/pack" &&
    "$tmp/pack" "$tmp/encoder" "$tmp/bytes" &&
    bytes="$tmp/bytes" perl -pi -e 'if (/^const ENCODER: /) { open my $in, "<:raw", $ENV{bytes} or die $!; local $/; my $data = <$in> or die; my $n = length $data; $data =~ s/(.)/sprintf "\\x%02x", ord $1/ges; s/\[u8; 0\] = b""/[u8; $n] = b"$data"/ or die; }' "$file"
}

# What runs once per request or seldom is built for size. Blood has one level for a whole program, but it hands clang each
# package as LLVM's text, where every function can have its own. This writes a clang that marks these functions first.
# Only with --lto, as the downloads are built. Without it clang then also builds less into the fast functions beside them.
# TLS and other secrets stay out: for size a compiler may put branches where there were none.
# Blood compiles again when what's in this file changes, so all it depends on is written into it.
SELDOM='sic\.(tasks|server|embed|embedders|rhai|liquid|boolean|geo)|toml|http|brotli|std\.(compress|url|path)|std\.rt\.prof'
# But these take part in every search or load, each with at least a thousandth of the instructions of some kind that count.py asks.
# Renamed ones have to be renamed here too: `ci.sh --count` shows what got dearer.
OFTEN='Answer\.write|App\.(begin|done|end|log_request|open|put_down|serve|turn)|Blend\.(find|look)'
OFTEN="$OFTEN"'|Call\.(divide|goal|index|push_alone|push_names|search)|Catalog\.still_named|Chosen\.add|Early\.push'
OFTEN="$OFTEN"'|Engine\.(authorize|features|read_before_snapshot|rules_version)|Finding\.ranked|Mark\.set'
OFTEN="$OFTEN"'|Offers\.(choice|read)|Pick\.new|Reader\.words|Scan\.(string|value)|Scribe\.(push_line|tell)|Shelf\.take'
OFTEN="$OFTEN"'|Steps\.end|Subject\.(by_boolean|check_sort|push_hit|search)|Wish\.check_search'
OFTEN="$OFTEN"'|sic_filter_Documents_for_Chosen_\w+|check_object|check_range|check_style|check_value|find_place|header'
OFTEN="$OFTEN"'|joined_filters|need_json|parse_head|push_document|push_request|push_text|push_totals|read_body|say|whole_in'
OFTEN="$OFTEN"'|whole_number|write_change'

seldom() {
  tmp=${tmp:-$(mktemp -d)} && mkdir "$tmp/seldom" || return 1
  real=$(command -v "${BLOOD_CC:-clang}") || { echo "version.sh: no clang here" >&2; return 1; }
  cat > "$tmp/seldom/clang" <<SH
#!/bin/sh
for text in "\$@"; do :; done
case \$text in *.ll)
  perl -pi -e 'if (/^define .*?\@"?blood.($SELDOM)[._]/ && !/blood.\w+\.\w+_sic\.\w+\.($OFTEN)(_[0-9a-f]{10,})?\\$/ && !/ (alwaysinline|optnone|minsize) /) {
    s/ align 64(?= )//; s/((?: #\d+)?(?: !\w+ !\d+)*) \{$/ optsize minsize\$1 {/ }' "\$text" || exit 1;;
esac
exec "$real" "\$@"
SH
  chmod +x "$tmp/seldom/clang"
}

clean() {
  tile .None
  write
  if [ -n "$tmp" ]; then
    perl -pi -e 's/^const ENCODER: .*/const ENCODER: [u8; 0] = b""/' "$file"
    rm -f "$tmp/clang" "$tmp/encoder" "$tmp/probed" "$tmp/pack" "$tmp/bytes" "$tmp/seldom/clang"
    [ ! -d "$tmp/seldom" ] || rmdir "$tmp/seldom"
    rmdir "$tmp"
  fi
}

case $1 in
--)
  shift; file=$(dirname "$0")/server/version.blood
  tmp=; write; trap clean EXIT; trap 'exit 130' INT TERM HUP
  lto=$(printf '%s ' "$@" | grep -o -e '--lto [a-z]*')
  write "$lto" ${SIC_VERSION:-$(name && git show -s --format='%H %ct')}
  case "$(uname -sm) $* " in
    "Linux x86_64 blood build"*" --release "*"sic.server.main "*) encoder || exit 1;;
  esac
  case "${BLOOD_CPU:-default} $(uname -sm) $* " in
    *" --target"*) tile .None;;
    "default Linux x86_64 blood build "*) tile '.Some(.Pairs)';;
    "default Linux aarch64 blood build "*|"default Darwin arm64 blood build "*) tile '.Some(.Arm)';;
    *) tile .None;;
  esac || exit 1
  case "$* " in "blood build "*"--release "*"--lto "*) seldom && BLOOD_CC="$tmp/seldom/clang" "$@"; exit;; esac
  "$@";;
next) echo "v$next-nightly.$(($(git tag -l "v$next-nightly.*" | sed 's/.*\.//' | sort -n | tail -1) + 1))";;
list) TZ=UTC git for-each-ref --sort=-v:refname 'refs/tags/v*-nightly.*' --format='%(refname:short)  %(if)%(*objectname)%(then)%(*objectname:short=7)%(else)%(objectname:short=7)%(end)  %(creatordate:format-local:%Y-%m-%d %H:%M)  %(contents:subject)';;
*) name "$1";;
esac
