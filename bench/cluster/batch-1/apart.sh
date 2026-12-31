#!/bin/bash
# apart.sh DATA [end]   Keeps the segments in a server's data folder as they are, with its usual memory. With `end` they're joined again. No sic may run on it meanwhile.
# Before a join sic takes the room for it on the disk with the file DATA/room. A folder there can't be that file, so sic takes it for a full disk, begins no join and
# tries again a minute later. It may learn a new model first, each time in vain, which would be counted. The file `joining` says that this broke off three times, so it doesn't.
# Less memory for joins would do too, but searches share an eighth of that, and some half-typed ones would take three to four times as long as anybody's.
set -euo pipefail; shopt -s nullglob; data=${1:?DATA}
if [ "${2:-}" = end ]; then rm -rf "$data/room"; rm -f "$data"/indexes/*/joining; exit; fi
mkdir -p "$data/room"; : > "$data/room/none"
for i in "$data"/indexes/*/; do echo '{"now":[],"broken":[0],"tries":3}' > "$i/joining"; done
