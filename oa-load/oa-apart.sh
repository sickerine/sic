# Of 43-oa-apart.sbatch, inside of the container: loads with a kill after $KILL groups, goes on, and ends the loader once all can be searched, before sic
# joins at rest. Ends with 7 if all is loaded but the marks don't hold. With a word it only looks at the uploads around the kill.
W=$NODE/trial; bench=$PWD/oa/bench
if [ "$1" = batches ]; then python3 oa_apart.py batches $bench $PWD/programs/$B $W oa-kill.json; exit; fi
mkdir -p $W; cp $FROM/manifest.json $W/
load="python3 $bench/all_papers.py $W $PWD/programs/$B --every 5 --memory $MEMORY --sorted $S"
loaded() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("loaded", 0))' $W/store/grow.json 2>/dev/null || echo 0; }
$load > oa-trial-1.txt 2>&1 & p=$!
while kill -0 $p 2>/dev/null && [ $(loaded) -lt $KILL ]; do sleep 1; done
# In the middle of an upload, with others waiting.
sleep 5; python3 oa_apart.py kill $p $W oa-kill.json || { tail -20 oa-trial-1.txt; exit 1; }; wait $p; echo "killed on purpose after $(loaded) groups, $SECONDS s"; sleep 5
python3 oa_apart.py segments $W
$load > oa-trial-2.txt 2>&1 & p=$!
while kill -0 $p 2>/dev/null && ! grep -q '"what": "all can be searched"' $W/store/grow.json; do sleep 0.2; done
grep -q '"what": "all can be searched"' $W/store/grow.json || { tail -20 oa-trial-2.txt; exit 1; }
# sic ends with the loader. What it has joined by then, in less than a second, isn't kept.
kill -9 $p; wait $p; echo "all can be searched, and the loader ended on purpose, $SECONDS s"
for i in 1 2 3 4 5 6 7 8 9 10; do pgrep -f "$W/store/data" > /dev/null || break; sleep 1; done; ! pgrep -f "$W/store/data" || { echo "sic is still there"; exit 1; }
python3 oa_apart.py segments $W; python3 oa_apart.py marks $W $S > oa-marks.txt 2>&1; marks=$?; cat oa-marks.txt; [ $marks = 0 ] || exit 7
