#!/bin/bash
# The race on changing products in steps, each on its own. The same command goes on after a stop.
#   steps.sh a    the highest rate of each kind of change that each engine keeps up with: a round for each kind, 30 s a rate
#   steps.sh b    ten minutes of price changes, once for each engine. Without a at 2,000 a second, with both of Elasticsearch's ways to refresh
#   steps.sh c    five rounds with the four texts and three with all fields, 60 s a kind, at the rates that a found
# Needs SIC=PROGRAM, VERSION=what it calls itself, and FOLDER with app/ and shop/ as whole.py wants them. PRODUCTS, SERVER and CLIENTS (how many
# cores each side gets), WARM (seconds) and LIMIT (seconds a run may take) can be given; RATES, SECONDS_EACH, FIVE and THREE only for trying.
# A round that was stopped in the middle is run again by all engines, and so is, once, one that others disturbed. What they had is kept aside.
# Ends with 0 when it's through, 1 when a round doesn't count, 2 if something is missing, 3 when it was stopped, 5 if sic lost a change, showed a wrong one or failed.
set -u; cd "$(dirname "$(readlink -f "$0")")"; F=${FOLDER:?} status=0; export SIC LOOSE=1 PYTHONDONTWRITEBYTECODE=1
"$SIC" --version | head -1 | grep -qxF "sic ${VERSION:?}" || { echo "$SIC isn't $VERSION"; exit 2; }
race() { # NAME OPTIONS...
    local d="$F/$1" x i c p; shift; mkdir -p "$d" "$F/stores"; for x in app shop stores; do ln -sfn "$F/$x" "$d/$x"; done
    for i in 1 2; do
        setsid python3 -B whole.py race "$d" --products ${PRODUCTS:-2000000} --cores ${SERVER:-6} ${CLIENTS:-2} --hold 0 --no-most --limit ${LIMIT:-2700} --hours 999 --keep --whole-rounds --times --warm ${WARM:-60} "$@" > "$d/said" 2>&1 & p=$!
        # Bash looks at a signal only once its own command has ended, so this one waits for it.
        trap 'trap "" TERM INT; kill -TERM -- -$p 2>/dev/null; for _ in {1..300}; do pgrep -g $p >/dev/null || break; sleep 0.1; done; echo "stopped"; exit 3' TERM INT
        wait $p; c=$?; trap - TERM INT
        grep -E '^[0-9:]{8} round|^round|^Traceback|Error' "$d/said"
        python3 -B decide.py check "$d/results.jsonl" || exit 5
        [ $c != 0 ] || return 0
    done
    status=1; echo "${d##*/}: not every round counts, see its summary.md"
}
found() { python3 -B decide.py $1 "$F"/a-*/results.jsonl; }
case ${1:-} in
a) for x in price label text field whole delete; do
       race a-$x --only sic-texts elasticsearch-texts meilisearch-texts --rounds 1 --seconds ${SECONDS_EACH:-30} --kinds $x --rates ${RATES:-500 1000 2000 5000 10000}
   done;;
b) if [ -n "${RATES:-}" ]; then rate=$RATES way=texts
   elif compgen -G "$F/a-*/results.jsonl" > /dev/null; then x=$(found b) || exit 2; read -r rate way <<< "$x"
   else rate=2000 way=texts; fi
   race b --only sic-texts elasticsearch-$way meilisearch-texts --rounds 1 --seconds ${SECONDS_EACH:-600} --kinds price --rates $rate;;
c) x=${AT:-$(found c)} && [ -n "$x" ] || exit 2; read -r way at <<< "$x"
   for x in $at; do k=${x#*:}; race five-${x%%:*} --only sic-texts elasticsearch-$way meilisearch-texts --rounds ${FIVE:-5} --seconds ${SECONDS_EACH:-60} --kinds ${k//,/ } --rates ${x%%:*}; done
   rm -rf -- "$F"/stores/{sic,elasticsearch,meilisearch}-texts
   for x in $at; do k=${x#*:}; race three-${x%%:*} --only sic-all meilisearch-all --rounds ${THREE:-3} --seconds ${SECONDS_EACH:-60} --kinds ${k//,/ } --rates ${x%%:*}; done;;
*) exit 2;;
esac
exit $status
