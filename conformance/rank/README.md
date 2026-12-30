# Comparing keyword searches

Use a disposable Meilisearch 1.60.2 on loopback. Each script creates a new index with a
random name and deletes it on exit. Supply an empty scratch directory outside this checkout
and the port of the running server.

```sh
conformance/rank/build.sh "$tmp/random"
python3 -B conformance/rank/compare.py "$tmp/random/compare" "$port" "$tmp/failures"
python3 -B conformance/rank/compare.py "$tmp/random/compare" "$port" "$tmp/orders" \
  --modes default --orders 5760 --queries 5 --size 14
python3 -B conformance/rank/compare.py "$tmp/random/compare" "$port" "$tmp/more" \
  --seed 81 --datasets 3 --queries 100 --size 38
conformance/rank/build.sh "$tmp/movies" movies
python3 -B conformance/rank/movies.py "$tmp/movies/compare" "$port" movies.json "$tmp/movie-errors"
python3 -B conformance/rank/measure.py "$port" "$tmp/random/compare"
```

The random test compares the complete ordered list of IDs, every global and per-rule score,
and the total for each query. Its small collections have many ties and related spellings.
The rule permutations cover both the unified attribute rule (6!) and the separate rules
(7!). The twelve modes vary word position, proximity precision, stop words, synonyms, typo and prefix
settings, geo sorting, Unicode, filtering, columns and a zero search cutoff. The test uses real index snapshots, and sic.filter
for filters, sorting and distinct. The columns mode sorts by up to three fields and places in both
directions, among mixed numbers, texts, lists and nothing, with distinct by any of them. Filter queries compare
the exact matching IDs with a facet of the same name. The test also checks score detail member order. Geo points lie along the equator, with the target at (0, 0).
The movie test uses the public plain search function and includes all fields by default.

After deletions leave fewer than 100 distinct spellings for a prefix, sic scores reversed
matches like a fresh Meilisearch 1.60.1 dump import, while the running Meilisearch index
can retain the old proximity scores.

The timing test verifies answers before timing. It builds a fresh on-disk index with
300,000 short titles, warms each query once and reports the median of five runs. The
Meilisearch number includes local HTTP and JSON. The Blood number measures the query
inside the process, excluding serialization. Pass several release binaries to compare
them on the same input.

For a release sweep of the benchmark's six keyword categories, set `data` to the
directory containing movies.json and hackernews/*.ndjson. Use a separate scratch
directory for each dataset. Loading and serialization are outside the measured
interval. Each question gets one warmup and five timed searches. Each line shows
the median and worst of those per-question medians. A second binary on the
same command line must give identical IDs, totals, scores and score details.

```sh
conformance/rank/build.sh "$tmp/sweep" sweep
for name in movies hackernews; do
    python3 -B conformance/rank/sweep.py "$name" "$data" "$tmp/$name" "$tmp/sweep/compare" --load
    python3 -B conformance/rank/sweep.py "$name" "$data" "$tmp/$name" "$tmp/sweep/compare"
done
```

Use `--count` to vary the number of questions in each category, or
`--kinds probe` for the same short prefixes and movie searches on both indexes.

For HTTP measurements on Linux, load the server with `bench/bench.py --keep` first.
Use a separate folder for each on-disk format. The latency run pins the server
to one core. The throughput run uses its normal CPU set and 16 clients, each
walking the same questions in a different order. Both runs check that the hits
stay the same. The throughput run also checks totals against the single client.

```sh
python3 -B conformance/rank/clients.py hackernews "$data" "$tmp/loaded" "$tmp/server"
```
