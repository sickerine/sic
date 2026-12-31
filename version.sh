#!/bin/sh
# Names a build, so that every program, measurement and report can say which sic it was.
#   version.sh [COMMIT]        the name of a commit, or of this folder as it is
#   version.sh -- COMMAND...   runs a command that builds, so that the program says that name
#                              and whether it was built with --lto. Where Git can't tell it,
#                              SIC_VERSION does: `NAME HASH SECONDS`, the last two only if they're known.
#                              With SIC_PROFILE=FILE it's built with that profile, as the downloads are, and says so
#   version.sh train FILE      makes that profile, for this very commit and this kind of machine, in about five minutes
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
  tmp=${tmp:-$(mktemp -d)} || return 1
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

# Has a program that counts its steps load and search made-up documents, and writes what it counted. The last build then knows
# what runs often. If any of it fails there's no file, and without it no build that asks for it.
train() {
  at=$(made_for) && tmp=$(mktemp -d) && real=$(command -v "${BLOOD_CC:-clang}") || return 1
  trap 'rm -rf "$tmp"' EXIT; trap 'exit 130' INT TERM HUP
  # The server ends too quickly to write anything, so it's told when to. Its encoder is built beside it and doesn't count.
  cat > "$tmp/end.c" <<'C'
#include <signal.h>
#include <unistd.h>
int __llvm_profile_write_file(void);
static void end(int signal) { _exit(__llvm_profile_write_file()); }
__attribute__((constructor)) static void listen(void) { signal(SIGUSR2, end); }
C
  cat > "$tmp/clang" <<SH
#!/bin/sh
case " \$* " in *" -c "*) ;; *" -fprofile-generate"*) set -- "\$@" "$tmp/end.o";; esac
exec "$real" "\$@"
SH
  chmod +x "$tmp/clang" && "$real" -O1 -c "$tmp/end.c" -o "$tmp/end.o" &&
    SIC_PROFILE='' BLOOD_CC="$tmp/clang" sh "$0" -- blood build --release --lto thin --pgo generate="$tmp/counts" sic.server.main -o "$tmp/program" &&
    LLVM_PROFILE_FILE="$tmp/counts/%p.profraw" python3 "$(dirname "$0")/bench/train.py" "$tmp/program" "$tmp/data" &&
    "$("$real" -print-prog-name=llvm-profdata)" merge -text -o "$tmp/text" "$tmp"/counts/*.profraw &&
    echo "# $at" > "$tmp/profile" &&
    python3 "$(dirname "$0")/bench/train.py" text "$tmp/text" "$tmp/profile" &&
    mv "$tmp/profile" "$1"
}

# A profile only helps the program it was made with, on the same kind of processor.
made_for() { at=${SIC_VERSION:-$(name)} && [ -n "$at" ] && echo "sic ${at%% *} on $(uname -sm)"; }

# With a profile the compiler makes what ran often fast. What took fewer than 1,000 steps in the whole training is built for
# size, by a clang that marks it: Blood hands each package over as LLVM's text, where every function can have its own level.
# Blood compiles again when what's in this file changes, so the sum of the names is written into it, but not its folder.
profiled() {
  [ -s "$SIC_PROFILE" ] || { echo "version.sh: no profile $SIC_PROFILE" >&2; return 1; }
  at=$(made_for) && [ "$(head -1 "$SIC_PROFILE")" = "# $at" ] || { echo "version.sh: $SIC_PROFILE isn't of $at" >&2; return 1; }
  tmp=${tmp:-$(mktemp -d)} && mkdir "$tmp/seldom" && real=$(command -v "${BLOOD_CC:-clang}") || return 1
  perl -00 -ne 'my ($of) = /^([^:#\n].*)/m or next; my ($n) = /^# Counter Values:\n((?:\d+\n)+)/m or next; my $sum = 0; $sum += $_ for split /\n/, $n;
    print $of =~ s/.*;//r, "\n" if $sum < 1000' "$SIC_PROFILE" > "$tmp/seldom/names" && [ -s "$tmp/seldom/names" ] || { echo "version.sh: $SIC_PROFILE is broken" >&2; return 1; }
  # Blood only takes the form that isn't text.
  "$("$real" -print-prog-name=llvm-profdata)" merge -o "$tmp/seldom/sic.profdata" "$SIC_PROFILE" || return 1
  cat > "$tmp/seldom/clang" <<SH
#!/bin/sh
# $(cksum < "$tmp/seldom/names")
for text in "\$@"; do :; done
case \$text in *.ll)
  # What a function is like stands before where it goes.
  NAMES="\$(dirname "\$0")/names" perl -pi -e 'BEGIN { open my \$n, "<", \$ENV{NAMES} or die \$!; while (<\$n>) { chomp; \$seldom{\$_} = 1 } }
    if (/^define .*?\@"?([^"(]+)"?\(/ && \$seldom{\$1} && !/ (alwaysinline|optnone|minsize) /) {
      s/ align 64(?= )//; s/(?= (?:section "|partition "|comdat\b|gc "|prefix |prologue |personality ))|(?=(?: #\d+)?(?: !\w+ !\d+)* \{\$)/ optsize minsize/ }' "\$text" || exit 1;;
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
    rm -f "$tmp/clang" "$tmp/encoder" "$tmp/probed" "$tmp/pack" "$tmp/bytes" "$tmp/seldom/clang" "$tmp/seldom/names" "$tmp/seldom/sic.profdata"
    [ ! -d "$tmp/seldom" ] || rmdir "$tmp/seldom"
    rmdir "$tmp"
  fi
}

case $1 in
--)
  shift; file=$(dirname "$0")/server/version.blood
  tmp=; write; trap clean EXIT; trap 'exit 130' INT TERM HUP
  lto=$(printf '%s ' "$@" | grep -o -e '--lto [a-z]*')
  [ -z "$SIC_PROFILE" ] || profiled || exit 1
  write "$lto${SIC_PROFILE:+${lto:+ and }profile $(shasum -a 256 "$SIC_PROFILE" | cut -c1-12)}" ${SIC_VERSION:-$(name && git show -s --format='%H %ct')}
  case "$(uname -sm) $* " in
    "Linux x86_64 blood build"*" --release "*"sic.server.main "*) encoder || exit 1;;
  esac
  case "${BLOOD_CPU:-default} $(uname -sm) $* " in
    *" --target"*) tile .None;;
    "default Linux x86_64 blood build "*) tile '.Some(.Pairs)';;
    "default Linux aarch64 blood build "*|"default Darwin arm64 blood build "*) tile '.Some(.Arm)';;
    *) tile .None;;
  esac || exit 1
  if [ -n "$SIC_PROFILE" ]; then BLOOD_CC="$tmp/seldom/clang" "$@" --pgo use="$tmp/seldom/sic.profdata"; else "$@"; fi;;
train) train "$2";;
next) echo "v$next-nightly.$(($(git tag -l "v$next-nightly.*" | sed 's/.*\.//' | sort -n | tail -1) + 1))";;
list) TZ=UTC git for-each-ref --sort=-v:refname 'refs/tags/v*-nightly.*' --format='%(refname:short)  %(if)%(*objectname)%(then)%(*objectname:short=7)%(else)%(objectname:short=7)%(end)  %(creatordate:format-local:%Y-%m-%d %H:%M)  %(contents:subject)';;
*) name "$1";;
esac
