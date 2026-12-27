#!/bin/bash
# Works through the lines `ENGINE SET FILES` of WORK/plan, all steps of run.py for each, and cleans up after each line.
# What's done is noted in WORK/done, so it can stop after a line or five minutes, with exit code 75, and go on when it's called again.
here=$(cd "$(dirname "$0")" && pwd); work=${WORK:-$HOME/.cache/sic/work/engines}; python=${PYTHON:-python3}
exec 2>&1
while read -r engine set files <&3; do
  for step in load warm cold clean; do
    line="$engine $set $files $step"
    grep -qxF "$line" "$work/done" 2>/dev/null && continue
    # A line that failed is left for a person to look at.
    grep -qxF "failed $engine $set $files" "$work/done" 2>/dev/null && break
    [ $SECONDS -gt 200 ] && exit 75
    # Loads that can't be interrupted need most of the time.
    case "$engine $files $step" in tantivy\ 7\ load | quickwit\ 7\ load) [ $SECONDS -gt 60 ] && exit 75 ;; esac
    echo "== $line at $SECONDS s"
    "$python" "$here/run.py" "$engine" "$set" $step --files "$files" --work "$work" --limit $((280 - SECONDS))
    code=$?
    [ $code = 75 ] && exit 75
    [ $code = 0 ] || { echo "FAILED $line"; line="failed $engine $set $files"; }
    echo "$line" >> "$work/done"
    [ $code = 0 ] || break
    # One engine and set each time.
    [ $step = clean ] && exit 75
  done
done 3< "$work/plan"
