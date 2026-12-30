#!/bin/bash
# keep.sh STORE NEW   Keeps the state of a finished load before its segments are joined: NEW gets links to them, on the same storage. Takes seconds and hardly any room.
#   No sic may run on STORE meanwhile. Afterwards the segments of STORE can be joined, and NEW stays as it is.
#   If the storage can't link, it copies nothing and says so. Then 5-first465.sh has to run before the segments are joined
set -uo pipefail; cd "$(dirname "$0")"; . ./tools-hash; exec python3 "${SHARE:?}/sic-batch/source/$T/bench/bring.py" "${1:?STORE}" "${2:?NEW}" --link
