#!/bin/bash
# trial.sh PIECE: throwaway, runs stopped.py on this commit or on one with a mistake
set -o pipefail; unset BLOOD_RT_LOCKDEP; export SIC_VERSION=0.1.0-stopped
T=$RUNNER_TEMP; sudo sysctl -q vm.dirty_writeback_centisecs=0; sudo mkdir -p /dev/shm/w; sudo chown $USER /dev/shm/w
build() { sh version.sh -- blood build --release sic.server.main -o "$T/$1" > "$T/$1.build" 2>&1 || { echo "thousands of instructions"; echo "no build of $1"; tail -30 "$T/$1.build"; exit 1; }; }
try() { # NAME PROGRAM ARGUMENTS
  n=$1; p=$2; shift 2; timeout ${LIMIT:-1500} python3 conformance/tasks/stopped.py $T/$p /dev/shm/w/$n "$@" > $T/$n.log 2>&1; echo "exit $?" >> $T/$n.log; }
show() { echo "thousands of instructions"; uname -mr; for f in $T/*.log; do echo "== $(basename $f .log)"; cut -c1-1800 $f | tail -${LINES_OF:-40}; done
  for f in /dev/shm/w/*/*.tar.xz; do [ -f $f ] && [ $(stat -c %s $f) -lt 3000000 ] && [ -n "$FILES" ] && { echo "BEGIN FILES $(basename $(dirname $f))"; base64 -w 4000 $f; echo "END FILES"; }; done; true; }
export FILES=1
case $1 in
a) build sic
  try cut141 sic --seed 141 --ways cut,edge & try cut142 sic --seed 142 --ways cut,edge --senders 1 & wait;;
x) build sic
  try cut144 sic --seed 144 --ways cut,edge & try cut145 sic --seed 145 --ways cut,edge,refuse & wait;;
esac
{ sudo modprobe dm-log-writes && echo "dm-log-writes there"; sudo dmsetup targets; ls -l /dev/kvm; } > $T/module.log 2>&1
show
