#!/bin/bash
#SBATCH --job-name=sic-clients --nodes=1 --ntasks=1 --cpus-per-task=16 --mem=24G --time=00:40:00 --no-requeue --signal=B:TERM@90
# clients.sh NEW BASE [OPTIONS OF clients.py]   Does NEW cost searches anything with many clients? Whole hashes that fetch.sh has fetched. Sent from the folder with node.sh.
#   Builds both alike, loads 200,000 made-up papers with BASE and times both with 1, 16, 64 and 256 clients: see clients.py beside this.
#   Ends with 0 within the bar, 1 over it, 2 no answer
new=${1:?NEW} base=${2:?BASE} batch=${BATCH:-${SLURM_SUBMIT_DIR:-$PWD}}
. "$batch/node.sh" "clients-${new:0:8}-${base:0:8}"
[ -f "$sic/source/$new/bench/clients.py" ] && bench=$sic/source/$new/bench || bench=$(ls -d "$sic"/source/*/bench/clients.py 2>/dev/null | tail -1) bench=${bench%/clients.py}
[ -n "$bench" ] || { echo "NOT STARTED: no commit with clients.py is fetched" >&2; exit 2; }
room 5; builds "$base" "$new"
results() { cp "$here"/work/rows.json "$here/log.txt" "$to/" 2>/dev/null; }
run 15 python3 "$bench/clients.py" "$here/work" "${programs[@]}" "${@:3}" > "$here/log.txt" 2>&1; s=$?
cat "$here/log.txt"; grep -q "THE BAR\|CAN'T SAY" "$here/log.txt" || { echo "NO ANSWER, ended with $s"; s=2; }; exit $s
