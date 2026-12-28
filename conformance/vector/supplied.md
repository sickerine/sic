# Search with supplied vectors

These measurements are from before sic had [lists for such vectors](clients.md). It compared all of them then.

## 384 dimensions

On the eight Zen 5 cores described below, sic first lost on unfiltered
median latency at 100,000 rows. At one million it took 57.60 ms to
return 20 hits, against 7.25 ms for Meilisearch. It found every exact
neighbour, against 71.83% for Meilisearch. With the filter admitting
one row in ten, both found every neighbour and sic had the lower
median at every size.

| Width | Rows | Server | Load s | Disk MB | Load PSS MB | Search PSS MB | All p50/p95 ms | Overlap | 10% p50/p95 ms | Overlap |
|---:|---:|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| 384 | 10k | sic | 4.77 | 16.0 | 189.2 | 25.9 | 1.09 / 1.65 | 100.00% | 0.66 / 1.07 | 100.00% |
| 384 | 10k | Meili | 2.26 | 45.0 | 140.5 | 84.5 | 2.54 / 3.79 | 88.75% | 2.19 / 3.15 | 100.00% |
| 384 | 100k | sic | 19.94 | 161.4 | 320.2 | 163.6 | 7.19 / 9.76 | 100.00% | 3.02 / 4.21 | 100.00% |
| 384 | 100k | Meili | 35.47 | 433.7 | 545.2 | 431.8 | 4.84 / 43.22 | 61.67% | 10.29 / 12.79 | 100.00% |
| 384 | 1M | sic | 176.56 | 1587.8 | 652.7 | 1585.4 | 57.60 / 68.34 | 100.00% | 22.31 / 25.42 | 100.00% |
| 384 | 1M | Meili | 712.55 | 4703.1 | 4183.4 | 3754.6 | 7.25 / 9.48 | 71.83% | 78.84 / 85.47 | 100.00% |

The crossover is bounded by 10,000 and 100,000 rows. The test did
not pinpoint it. Meilisearch’s first measured unfiltered pass at 100,000
had a 16.18 ms median, then 4.35 to 4.77 ms on the next four. The
table keeps that first pass. Median of the five pass medians at one
million was 58.34 ms against 7.15 unfiltered, 22.53 against 80.00
with the filter.

During the first million-row search run, other jobs left about 2 GB
of file cache for over 6 GB of database files. We stopped it during pass four and repeated the five
passes on the same databases after reading their files into cache.
The server trees incurred one additional major page fault between
opening the stores and finishing the repeat. The table reports this
repeat. These figures do not describe cold searches.

## What to try

For broad nearest-neighbour requests, try the existing clustered lists
as a second index for large single-vector parts. Keep the exact part for
retrieval. Apply live document and filter checks while scanning lists,
collect a larger candidate set and use `Search.rescore` on the exact
part before merging the segment results. Keep the direct path for
small or selective searches and for parts with missing, zero, multiple
or fragmented vectors. Benchmark probe and candidate counts against
the same questions. Require at least the reference overlap in each
case and bitwise agreement on retrieved vectors. The timings above
measure the current scan only.

## How to repeat the comparison

Use the release server from `04b7a28` and the Linux x86-64 build of
Meilisearch 1.60.1 with its default vector store. Both servers ran on the
same eight Zen 5 cores (16 hardware threads, Ubuntu 24.04 under WSL,
20 GiB job limit). The driver used Python 3.12.3, NumPy 2.5.5 and orjson
3.13.0. The queries need no inference or GPU.

The inputs are the [Leaf IR](../../embed/quality.md) matrices. Put the
following NumPy files in `$source` in the original row order.

* `crowd.leaf-ir.d.npy` contains one million OpenAlex records, 768
  components each, saved as float16 and expanded to float32 for upload.
* `scifact.leaf-ir.q.npy` holds the 300 SciFact queries. Use rows
  0, 5, …, 295.
* `leaf-ir.basis.npy` holds 384 directions for the narrower run. Normalize
  every seventh document starting at zero, stack those unit rows in a
  float32 matrix X, and take the leading 384 eigenvectors of XᵀX in
  descending order as float32 columns. Project unit documents and queries
  onto these columns and normalize again.

Use absolute paths to the release binaries. Compute the exact answers
first, then run the two servers on reserved cores. This table covers
only the projected 384-dimensional inputs.

```sh
export OPENBLAS_NUM_THREADS=1
python3 -B conformance/vector/supplied.py "$source" "$work" 384
python3 -B conformance/vector/supplied.py "$source" "$work" 384 --binary "$sic" "$meili" --preload
```

Each document contains its zero-based integer id, a filterable number
`bucket = id % 10` and one `_vectors.m` row. The embedder uses
`source: userProvided`. The driver verifies matching SHA-256 digests of
the upload streams, document counts and the float32 bits of the first,
middle and last vectors fetched with `retrieveVectors` at each size.

* **Load** is cumulative wall time through successful task completion,
  including generating and sending NDJSON over loopback. Each server gets
  10,000 rows, then 90,000 more, then nine batches of 100,000. The driver
  waits for each batch and alternates the order of the servers at each
  size. Settings, restarts and verification are outside the timer. Each
  load is one observation. Meilisearch gets an indexing memory budget of
  2 GiB. The driver requests eight threads for both engines.
* **Disk** is growth in allocated file blocks under the database directory
  over the configured empty index, measured after shutdown. **PSS** is proportional
  resident memory summed over the server process tree, including mapped
  pages. The samples are taken after the last successful upload task at
  each size and again after searching. These are snapshots, not peaks.
  MB uses one million bytes.
* **Search** runs on both restarted servers, one request at a time, with
  `semanticRatio: 1`, `limit: 20` and either no filter or `bucket = 0`.
  Five questions warm each case. Five passes over 60 questions alternate
  engine and filter order. The median and 95th percentile cover all 300
  loopback times per case through receipt of the last response byte.
  Client JSON parsing is outside the timer.
* **Overlap** is the mean fraction of the exact top 20 present in the
  response. The reference exhaustively scores the uploaded float32 rows
  by cosine in float64, applying the filter before selecting and breaking
  ties by ascending id. It measures retrieval against the supplied vectors,
  independent of whether a paper answers the question.
