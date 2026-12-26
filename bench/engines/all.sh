#!/bin/bash
# Runs all steps of run.py for `ENGINE SET FILES`, each argument one such line, and cleans up after each.
# On a shared machine TURN is a command that waits for its turn; the steps give it back after three minutes.
here=$(cd "$(dirname "$0")" && pwd); work=${WORK:-$HOME/.cache/sic/work/engines}; python=${PYTHON:-python3}
if [ "$1" = --steps ]; then
  shift; began=$SECONDS
  for step in load warm cold; do
    grep -q "^$step $*\$" "$work/done" 2>/dev/null && continue
    [ $((SECONDS - began)) -gt 180 ] && exit 75
    "$python" "$here/run.py" "$1" "$2" $step --files "$3" --work "$work" || exit
    echo "$step $*" >> "$work/done"
  done
  exit
fi
for line in "$@"; do
  echo "== $line"
  while :; do
    $TURN "$0" --steps $line; code=$?
    [ $code = 75 ] || break
  done
  [ $code = 0 ] || echo "failed: $line"
  set -- $line; "$python" "$here/run.py" "$1" "$2" clean --files "$3" --work "$work"
done
