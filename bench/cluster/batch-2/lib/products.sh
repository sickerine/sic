# What the jobs on changing products share, after begin.sh. STEP is the step of bench/shop/steps.sh.
# What earlier jobs found lies in $SHARE/batch-2/products-NIGHTLY-COUNT, so that the same job, sent again, goes on after the last whole round.
COUNT=${COUNT:-2000000} KEPT=$SHARE/batch-2/products-$NIGHTLY-${COUNT}${TRY:+-try} MADE=$SHARE/batch-2/shop; mkdir -p "$KEPT" race/app/es race/shop tools/bench
cp -r "$BATCH"/../../{engines,shop,bench.py} tools/bench/ && cp -r "$BATCH/../../../conformance" tools/ || { echo "NOT STARTED: this folder has to lie in the whole repository"; exit 2; }
given=$(python3 -c 'import os; print(len(os.sched_getaffinity(0)))')
[ "$given" -le "${SLURM_CPUS_PER_TASK:-$given}" ] || { echo "NOT STARTED: the job may use $given processors and asked for $SLURM_CPUS_PER_TASK. The engines need processors of their own (taskset, or Slurm's cpuset)"; exit 2; }
[ "$given" -ge $((${SERVER:-6} + ${CLIENTS:-2})) ] || { echo "NOT STARTED: only $given processors"; exit 2; }
ln -s "$PROGRAMS/meilisearch" race/app/meilisearch; [ ! -e "$PROGRAMS/meilisearch.program" ] || ln -s "$PROGRAMS/meilisearch.program" race/app/; ln -s "$PROGRAMS/elasticsearch" race/app/es/elasticsearch-9.5.5
export FOLDER=$HERE/race SIC=$PROGRAMS/sic/sic VERSION=0.1.0-nightly.$NIGHTLY PRODUCTS=$COUNT PORTS=$((${SLURM_JOB_ID:-$$} % 200 * 100)) CLI_JAVA_OPTS=-XX:-UsePerfData
# This step's own folders and those of a, which the others go by.
case $STEP in a) own="a-*";; b) own=b;; c) own="five-* three-*";; try) own="b five-* three-*";; esac
(cd "$KEPT" && for d in a-* $own; do [ ! -s "$d/results.jsonl" ] || { mkdir -p "$HERE/race/$d" && cp "$d"/*.jsonl "$HERE/race/$d/"; }; done)
save() {
  local d f; cd "$HERE/race" || return
  for d in $own; do [ -s "$d/results.jsonl" ] || continue; mkdir -p "$KEPT/$d"
    for f in results.jsonl thrown-away.jsonl loads.jsonl summary.md; do [ ! -s "$d/$f" ] || { sed "${names[@]}" "$d/$f" > "$KEPT/$d/$f.new" && mv "$KEPT/$d/$f.new" "$KEPT/$d/$f"; }; done
    for f in "$d"/log-*; do [ ! -s "$f" ] || tail -c 20000 "$f" | sed "${names[@]}" > "$KEPT/$f"; done
  done; cd "$HERE"
}
eval "keep_text() $(declare -f keep | tail -n +2)"
# The table comes back however the job ends, so it's made anew each time.
keep() { save; python3 "$BATCH/lib/products.py" $STEP race "$JOB.json" > table 2>&1; keep_text; [ -e whole ] || sed "${names[@]}" table >> "$KEEP/$JOB-$ID.txt"; }
products() {
  local x n=products-$COUNT.ndjson
  if [ ! -s "$MADE/$COUNT.tar.gz" ]; then
    [ -s "$MADE/examples.parquet" ] && [ -s "$MADE/products.parquet" ] || { echo "NOT STARTED: run products-fetch.sh first"; return 2; }
    for x in examples products; do ln -s "$MADE/$x.parquet" "race/shop/shopping_queries_dataset_$x.parquet"; done
    PYTHONPATH=$MADE/lib python3 "$HERE/tools/bench/shop/prepare.py" race/shop $COUNT || return 2
    tar -C race/shop -cf - $n numbers-$COUNT.tsv questions-$COUNT.json | gzip -1 > "$MADE/$COUNT.$$" && mv "$MADE/$COUNT.$$" "$MADE/$COUNT.tar.gz"
  else cp "$MADE/$COUNT.tar.gz" packed && tar -xzf packed -C race/shop && rm packed || return 2; fi
  x=$(cat race/shop/$n race/shop/numbers-$COUNT.tsv race/shop/questions-$COUNT.json | sha256sum | cut -c1-16)
  case $COUNT in 2000000) [ $x = 54635b520430509b ];; 100000) [ $x = 23b72dd656565d96 ];; *) true;; esac || { echo "WRONG: these aren't the products of the other races: $x"; return 2; }
  echo "$COUNT products: $x"
}
work() {
  local s; products || return
  ( while sleep 60; do keep; done ) > /dev/null 2>&1 &
  steps; s=$?; save
  python3 "$BATCH/lib/products.py" $STEP race "$JOB.json" $s; s=$?; touch whole; return $s
}
steps() { "$HERE/tools/bench/shop/steps.sh" $STEP; }
