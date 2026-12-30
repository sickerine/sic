# The inner parts of the three jobs on made-up papers: load with a kill among waiting uploads, the end when all can be searched, the joins, the searches.
# T is the loader's commit. The server is built from the commit of nightly.29; the load itself takes the published program, see 43-oa-apart.sbatch.
F=$FILES/many-segments; [ -s $F/scripts-$T.tar ] || { echo "no scripts of the loader $T"; exit 2; }
[ -x $BASE ] || (cd /work/base && timed blood build --release sic.server.main -o $BASE) || exit 1
export NODE=/work/m S=$F/made/sorted FROM=$F/made MEMORY=1GiB KILL=1 B=$BASE_COMMIT PYTHONDONTWRITEBYTECODE=1; J=$NODE/job sic=$NODE/job/programs/$BASE_COMMIT bad=
# The same Python as in the jobs.
mkdir -p $J/programs $J/oa $NODE/bin $NODE/near; ln -sf $W/bin/python3.12 $NODE/bin/python3; export PATH=$NODE/bin:$PATH; python3 --version || exit 1
cp $BASE $sic; tar -xf $F/scripts-$T.tar -C $J/oa; cp $F/oa-apart.sh $F/oa_apart.py $J/; cd $J || exit 1
ended() { echo "[$SECONDS s] $1 ENDED WITH $2, $([ $2 = $3 ] && echo "as it should" || echo "BUT $3 IS RIGHT")"; [ $2 = $3 ] || bad="$bad $1,"; }
# The papers are in one snapshot of their own, in small groups.
sed -i 's/ --every 5//; s/^sleep 5; //; s/; sleep 5$//' oa-apart.sh; sed -i 's/^GROUP = .*/GROUP = 250_000/; s/--room", type=float, default=60/--room", type=float, default=1/' oa/bench/all_papers.py
[ $(grep -c '^GROUP = 250_000$\|--room", type=float, default=1)' oa/bench/all_papers.py) = 2 ] && ! grep -q 'every 5\|^sleep\|sleep 5$' oa-apart.sh || { echo "the scripts aren't as small as the papers"; exit 1; }
# With papers as few as these the kill may come between two uploads, and a join may be over before it's seen. Then once more.
for i in 1 2 3; do rm -rf $NODE/trial; bash oa-apart.sh; r=$?; [ $r = 1 ] || break; done
[ $r = 7 ] && grep -q '^NO MODEL TAKEN' oa-marks.txt && { echo "all is loaded; the marks are meant for papers by the million"; r=0; }; ended "THE LOAD" $r 0
cp -r $NODE/trial $NODE/apart; bash oa-apart.sh batches; ended "THE LOOK AT THE BATCHES" $? 0
rest() { for i in 1 2 3; do rm -rf $NODE/$1; cp -r $NODE/apart $NODE/$1; python3 oa_apart.py rest oa/bench $sic $NODE/$1/store $2 $3 && break; done; ended "THE JOINS, $1," $? 0; python3 oa_apart.py segments $NODE/$1; }
rest some 512MiB; rest many 1GiB 0.004; rest few 256MiB
asleep() { python3 oa_apart.py asleep oa/bench $sic $NODE/$1/store $2; ended "ASLEEP, $1," $? $3; }
asleep some 512MiB 0; asleep few 256MiB 0; asleep many 1GiB 1
python3 -c 'import json, sys; json.dump([{"q": q, "limit": 10, "attributesToRetrieve": ["id", "title"]} for q in json.load(open(sys.argv[1]))[:4]], open(sys.argv[2], "w"))' oa/bench/questions/cold_openalex.json fifty.json
MEILI_MAX_INDEXING_MEMORY=512MiB python3 oa/bench/few_searches.py $NODE/some $sic $NODE/near fifty.json --rounds 1; ended "THE SEARCHES" $? 0; ls $NODE/some
asleep near 512MiB 0
[ -z "$bad" ] && echo "ALL AS IT SHOULD BE" || { echo "NOT AS IT SHOULD BE:$bad"; exit 1; }
