#!/bin/bash
#SBATCH --job-name=sic-singles --nodes=1 --ntasks=1 --cpus-per-task=8 --mem=20G --time=01:00:00 --no-requeue --signal=B:TERM@90
# 6-singles.sh NEW BASE [COMMIT...]
#   Decides     which searches that 1-check.sh NEW BASE found over 5% dearer still are, once all programs are built like the ones people download, and since which commit
#   Does        builds NEW, BASE and each COMMIT that way, takes these searches from the kept result of the check, and counts them again, six rounds in turns with BASE.
#               Each program searches the store that the check asked, or the kept one of its own format that was finished last. It loads nothing
#   Needs       8 cores, 20 GB, 1 hour, 30 GB on the node's own disk. At most 6.6 SU, likely 2, and 1 more for each COMMIT that isn't built yet, of which 3 fit
#   Before      ./fetch.sh NEW BASE COMMIT... The check has left its result, and the stores of both formats in $SHARE/sic-batch/stores
#   Comes back  result.txt, at most 50 lines, printed too. singles.json stays in $SHARE/sic-batch/results/singles-NEW-BASE-lto, or …-download if a profile was made
#   Ends with   0 LEVEL: none is over 5% with NEW any more, 1 some are or a reply differs, 2 no answer
new=${1:?NEW} base=${2:?BASE}; shift 2; batch=${BATCH:-${SLURM_SUBMIT_DIR:-$(cd "$(dirname "$0")" && pwd)}}; . "$batch/node.sh" "singles-${new:0:8}-${base:0:8}"
check=$sic/results/check-${new:0:8}-${base:0:8}; found=${RESULT:-$(ls -t "$check"{,-lto,-alike,-download}/result.json 2>/dev/null | head -1)}; [ -s "$found" ] || { echo "NOT STARTED: no result of the check in $check. RESULT=PATH says where else it is"; exit 2; }
room "${ROOM:-30}"; links; results() { cp "$here"/work/{result.txt,singles.json} "$here/log.txt" "$to/" 2>/dev/null; }
BUILT=${BUILT:-download}; builds "$base" "$new" "$@"
run $((57 - SECONDS / 60)) python3 "$batch/singles.py" "$tools/bench" "$here/work" "$sic/stores" "$found" "${programs[@]}" > "$here/log.txt" 2>&1
s=$?; [ -s "$here/work/result.txt" ] && cat "$here/work/result.txt" || { echo "NO ANSWER, ended with $s"; tail -20 "$here/log.txt" | cut -c1-200; s=2; }; exit $s
