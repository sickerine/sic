# Search over real vectors

Use a release build of the combined fixture and separate writable directories
for each corpus, index and set of results. The Python drivers need NumPy,
orjson, h5py, safetensors, tokenizers and faiss-cpu. All embeddings and
judgments stay local.

```sh
blood build --release sic.programs.embedders.main -o "$work/vector"
python3 -B conformance/vector/corpus.py "$work/glove" "$glove_h5"
python3 -B conformance/vector/corpus.py "$work/titles" "$model_dir" "$works"/*.ndjson
python3 -B conformance/vector/scale.py "$work/g100" 100 --source "$work/glove" --n 1183514
python3 -B conformance/vector/scale.py "$work/oa256" 256 --source "$work/titles" --width 384
python3 -B conformance/vector/scale.py "$work/oa256" 256 --binary "$work/vector" --build 32 32 2 --probes 1 4 16 64 256 1024
python3 -B conformance/vector/scale.py "$work/oa256" 256 --binary "$work/vector" --probes 4 16 64 256 1024 --filters
python3 -B conformance/vector/scale.py "$work/oa256" 256 --binary "$work/vector" --probes 1 4 16 64 --cold
```

For GloVe substitute the g100 directory and 100 dimensions and use
`--build 32 32 4`. To repeat a search omit `--build`. Each build writes a
new generation to the chosen output directory. The fixture limits each
run to 1.2 million rows. The engine can merge multiple bounded runs using
the same centers.

## Inputs

- [GloVe-100 angular](https://ann-benchmarks.com/glove-100-angular.hdf5)
  from [ANN-Benchmarks](https://ann-benchmarks.com/), 1,183,514 word
  vectors. Use the first 100 test queries and their published top tens.
- OpenAlex titles from the 2026-10-14 public works snapshot. Sample files
  without replacement with probability proportional to record count, using
  Python random seed 7. Take the first 1,200,000 works in file order.
  Skip empty titles and zero vectors. Hold out the first 100 encoded titles
  as queries. Index the next million. Duplicate titles are retained.
  Use [lattice-retrieval](https://huggingface.co/erikkaum/lattice-retrieval)
  at revision `0925206b12cddc454956c2fb3207a0285bf12701`. Sum the WordPiece
  embeddings without special tokens, cut to the requested width and
  normalize. Begin with a 384-wide copy so the 256-wide run needs no new
  tokenization. No abstracts or citation graph enter these vectors.

All rankings use cosine. The oracle scans all normalized float32 vectors in
blocks. Equal scores at the boundary use increasing document number. Filtered
ground truth is recomputed inside each subset. The random subsets are nested
prefixes of a seeded permutation. The topic subsets are the rows closest to
the first query by cosine. Both use 1, 10, 100 and 500 per thousand rows.

## Reading the output

The build line includes training in elapsed seconds, followed by training time
alone and stored bytes per row. Size counts both files including all centers,
list offsets, global numbers, norms and codes. It excludes the model, original
documents and the benchmark's input and oracle. Search requires neither the
original matrix nor the tokenizer once a query vector is available.

Columns are filter, probes, recall@10 against float32, overlap@10 with the
last probe budget, median and p95 milliseconds, median 4 KiB pages and median
bytes of codes and metadata in the requested ranges. End at groups times
leaves to measure the effect of routing separately from quantization.
The median latency is the median of five per-pass medians over the queries.
The p95 uses all query times. Each lookup includes routing, coalescing,
filtering, scoring and selection. JSON, tokenization and service overhead
are outside the query timer.

The table and directory are already open. Page counts are distinct logical
pages covered by the requested list ranges, computed from file offsets.
They do not count filesystem readahead or hardware operations. On macOS,
`--cold` reads these ranges explicitly with F_NOCACHE, in batches of at
most 16. On Linux the driver starts a fresh reader for each query after
syncing the list file once and requesting POSIX_FADV_DONTNEED on that
file before every query. Loading the routing table and opening the list
directory are outside the timer. Opening the directory can bring a few
adjacent records into cache. Both paths check identical ids against mapped
reads. Neither procedure flushes the system cache or proves every request
reached the SSD. Use ordinary filter masks for these runs. Preparing a
physical lookup for `--allowed` would read the index first.

For a same-input comparison with the default Meilisearch index, FAISS IVF
and FAISS HNSW, pass `--corpus "$work/titles" --methods meili ivf graph
--queries 100 --rounds 1` to [compare.py](compare.py), using 10,000 rows
at 384 dimensions. Use the GloVe folder for 100 dimensions. At a million
rows restrict the comparison to IVF and use the 256-wide folder. See
[the baseline methodology](README.md) for the different timing scopes.

## Ten thousand rows

All measurements below use an Apple M5 with 24 GB of memory running macOS.

The first 10,000 rows of each corpus were searched with the same 100
held-out queries as the full corpus. Ground truth was recomputed on each
prefix. Both oracle implementations agreed on all 1,000 neighbors per set.
The two-bit 384-wide code includes the sign tail. GloVe uses four bits.
These runs use eight groups with eight leaves each.

| Corpus and width | Method | Build s | B/row | Median ms | Recall@10 | Pages |
|---|---|---:|---:|---:|---:|---:|
| OpenAlex 384 | Meilisearch 1.60.1 | 4.936 | 2,831 | 2.577 | .995 | |
| | FAISS IVF | .074 | 1,559 | .040 | .869 | |
| | FAISS HNSW | .699 | 1,680 | .137 | .984 | |
| | 4 lists | .033 | 90.85 | .043 | .618 | 21 |
| | 16 lists | | | .069 | .718 | 67.5 |
| | 64 lists | | | .224 | .795 | 215 |
| GloVe 100 | Meilisearch 1.60.1 | 4.000 | 1,363 | 2.620 | .966 | |
| | FAISS IVF | .009 | 412 | .029 | .756 | |
| | FAISS HNSW | .348 | 544 | .070 | .973 | |
| | 4 lists | .013 | 72.80 | .014 | .538 | 20 |
| | 16 lists | | | .036 | .790 | 76 |
| | 64 lists | | | .081 | .870 | 176 |

The reference and FAISS columns are single builds with the first query
excluded from latency. The Blood timings are one build and five query
passes. Meilisearch includes HTTP and document indexing. FAISS and Blood
measure the vector index in-process. These figures establish no end-to-end
speed ratio. The full 64-list scan isolates quantization loss. Use the
existing exact path when full precision or exact retrieval is required.
The random fixture's IVF recall is not representative of these corpora.

## A million rows

The same 100 queries against one million OpenAlex titles and all 1,183,514
GloVe rows. This time use 32 groups of 32 leaves. The exact GloVe scan
agreed with all 1,000 published neighbors. The 384-wide title run uses the
same preparation command as 256 with both widths set to 384.

| Corpus | Width | Bits | Build s | Training s | B/row |
|---|---:|---:|---:|---:|---:|
| Titles | 256 | 2 | 3.718 | 1.949 | 72.28 |
| Titles | 384 | 2 with sign tail | 2.568 | .309 | 88.42 |
| GloVe | 100 | 4 | 2.941 | .847 | 72.10 |

Each build is one observation. No comparison of build speed is implied.
The release driver samples 24 rows per leaf, runs five iterations at each
level and assigns once by group then leaf. The following table uses warm
mapped lists. The last column uses four workers for the cache-bypass
read path. Its returned ids matched the mapped path on all four runs.

| Corpus | Lists | Recall@10 | Median ms | p95 ms | Pages | Median bytes | Bypass ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Titles 256 | 1 | .496 | .095 | .168 | 39 | 155196 | .375 |
| | 4 | .654 | .172 | .502 | 122.5 | 483372 | .570 |
| | 16 | .732 | .421 | 1.091 | 407.5 | 1614744 | 1.257 |
| | 64 | .764 | 1.322 | 2.336 | 1454.5 | 5793156 | 2.625 |
| | 256 | .773 | 4.418 | 6.350 | 5244 | 21019896 | |
| | 1024 | .778 | 15.573 | 22.397 | 17579 | 72000000 | |
| Titles 384 | 1 | .492 | .112 | .229 | 50 | 198440 | |
| | 4 | .679 | .237 | .502 | 185 | 740696 | |
| | 16 | .749 | .579 | 1.313 | 569.5 | 2280652 | |
| | 64 | .785 | 1.896 | 3.247 | 1946.5 | 7820912 | |
| | 256 | .796 | 6.036 | 7.528 | 6531 | 26187832 | |
| | 1024 | .795 | 20.096 | 23.065 | 21485 | 88000000 | |
| GloVe 100 | 1 | .302 | .083 | .153 | 36 | 143640 | |
| | 4 | .521 | .136 | .187 | 155.5 | 619596 | |
| | 16 | .683 | .306 | .441 | 569.5 | 2279952 | |
| | 64 | .771 | .940 | 1.392 | 2067 | 8319888 | |
| | 256 | .808 | 3.427 | 5.979 | 7844.5 | 31570956 | |
| | 1024 | .820 | 8.463 | 10.550 | 20804 | 85213008 | |

FAISS IVFFlat with four threads, floor(sqrt(rows)) lists and one tenth
of them probed reached .890 recall on the 256-wide titles in 1.721 ms
and .956 on GloVe in .997 ms. Its float rows, ids and centers account
for 1,033.02 and 408.37 bytes per row respectively. One build took .920
and .849 seconds. As above this is a single pass with the first query
excluded. Meilisearch was measured only on the smaller real prefixes.

### Filters on one million titles at 256 dimensions

Every cell shows recall@10 against exact cosine restricted to that mask.
These runs deliberately force a fixed number of lists and test the mask
inside each. The list ranges read are the same as for unfiltered search.

| Mask | Share | 4 | 16 | 64 | 256 | All | All median ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Random | 0.1% | .423 | .610 | .730 | .779 | .805 | 1.639 |
| Random | 1% | .549 | .664 | .727 | .745 | .760 | 1.891 |
| Random | 10% | .618 | .710 | .746 | .774 | .782 | 3.352 |
| Random | 50% | .628 | .708 | .747 | .761 | .765 | 11.223 |
| Topic | 0.1% | .035 | .104 | .217 | .391 | .663 | 1.631 |
| Topic | 1% | .189 | .295 | .420 | .583 | .747 | 1.754 |
| Topic | 10% | .392 | .507 | .678 | .717 | .733 | 3.286 |
| Topic | 50% | .545 | .673 | .718 | .742 | .750 | 9.599 |

At 0.1% selectivity, even 256 probes cover only .431 of the ten hits
from scanning the whole compressed index under the topic mask. A fixed
probe count based on selectivity alone cannot protect filtered recall.
A caller requiring exact filtered results must keep an exact part.
The compressed generation alone cannot recover the original directions.

The 384-wide layout meets the size budget at this scale. Its full scan
missed 205 out of 1,000 neighbors. One list met the page budget but missed
508. Neither the recall target nor the combined latency and page target
was reached. No ten-million-row measurement is implied. At 465 million
rows the 88-byte records alone would occupy 40.92 GB in decimal units,
before centers, offsets, filesystem overhead or any refinement data.

## Residual precision

These experiments use the Linux PC (16 Zen 5 cores, 30 GiB for Linux).
All comparisons within this section use 100 held-out OpenAlex titles, 384
dimensions, exact float32 cosine and the same list assignments within each
corpus. [precision.py](precision.py) reads a completed list build, estimates
a mean for each leaf from all of its members and scores every code in blocks.
It is a quality simulation. No latency, disk throughput or packed SIMD
implementation is inferred from it.

For one or two bits, store signs or signed odd integers of magnitude 1 or 3.
For two bits test every possible transition threshold in descending order
of residual magnitude, maximizing cosine. The other mixed or wider widths
use a grid search followed by three scale updates. A mixed width gives the
extra bits to the first coordinates after the rotation. The rotation uses a
fixed-seed Gaussian QR decomposition. The per-row factors are rounded to
IEEE float16. See the [estimator](https://vectordb-ntu.github.io/RaBitQ-Library/rabitq/estimator/)
and [scaling search](https://vectordb-ntu.github.io/RaBitQ-Library/rabitq/quantizer/).

| 10,000 titles, two bits throughout | Keep norm | Correct projection | Correct squared distance |
|---|---:|---:|---:|
| Raw, fixed threshold | .820 | .823 | .823 |
| Raw, all thresholds | .824 | .825 | .825 |
| Rotated, all thresholds | .814 | .816 | .816 |
| Residual, fixed threshold | .828 | .831 | .865 |
| Residual, all thresholds | .828 | .832 | .865 |
| Rotated residual, fixed threshold | .824 | .830 | .867 |
| Rotated residual, all thresholds | .836 | .844 | .868 |

Code bytes in this table exclude the four-byte id, two 16-bit factors and
shared routing data. Each split column uses the high bits of the same
code to select 100 candidates. It then ranks those candidates by their
full-code scores. This costs another pair of 16-bit factors. The prefix
and refinement occupy separate arrays in list order. Page counts use
the byte offsets of the 100 fine records in a 4 KiB page model. The
simulation computes all full scores to compare the two rankings.

| Code B | 10k full | 10k scan 48 | 10k scan 64 | 1M full | 1M scan 48 | 1M scan 64 | 1M extra pages 48 / 64 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 48 | .753 | | | .691 | | | |
| 64 | .783 | .783 | | .728 | .727 | | 54 / — |
| 96 | .868 | .866 | .867 | .802 | .803 | .807 | 71.5 / 65 |
| 128 | .904 | .902 | .905 | .834 | .831 | .836 | 81 / 78 |
| 160 | .934 | .930 | .932 | .866 | .863 | .865 | 85 / 82.5 |

A 48-byte scan followed by 160-byte refinement gains .172 recall over
scanning 48 bytes alone at one million rows, at the cost of 116 extra bytes
per stored row and 85 additional pages per query. Scanning all 160 bytes
gains another .003. Gains over the full-code scan at some widths are
possible when truncation excludes a false positive. The 48-byte shortlist
contains .969 of the true ten, so better refinement is still possible.
These split representations are experiments. The engine does not retain
a second file of fine bits.

### Overlapping lists

For 10,000 titles, reuse the first assignment and rank the normalized means
of all 64 lists. Assign a second list to the fraction with the smallest
difference in squared distance between their assigned and alternate means.
Compare the nearest alternative with a [SOAR](https://arxiv.org/abs/2404.00774)
penalty of 1.5 times the squared projection of the alternate residual on
the primary residual direction. The table counts coverage of exact neighbors
before quantization, with duplicate ids counted once.

| Second assignment | 4 lists | Median unique rows | 16 lists | Median unique rows |
|---|---:|---:|---:|---:|
| None | .739 | 841 | .890 | 2826 |
| Nearest, 10% | .800 | 868 | .919 | 2969 |
| Penalized, 10% | .799 | 872 | .918 | 2987 |
| Nearest, 25% | .832 | 972 | .936 | 3162 |
| Penalized, 25% | .823 | 962 | .933 | 3191 |
| Nearest, all | .869 | 1179 | .962 | 4113 |
| Penalized, all | .867 | 1276 | .963 | 4296 |

The extra copies improve coverage at a fixed list count. This comparison
does not hold bytes read constant. No second assignment is stored by the
production writer.

### Repeating the measurements

```sh
python3 -B conformance/vector/precision.py "$work/oa10k"
python3 -B conformance/vector/precision.py "$work/oa384"
python3 -B conformance/vector/corpus.py "$work/shared" "$model_dir" "$works"/*.ndjson "$more"/*.gz --width 512 --half
python3 -B conformance/vector/stream.py "$work/vector" "$work/shared" "$work/large" --rows 10000000 --dims 256
```

[stream.py](stream.py) expands and normalizes only the current block of
the 512-dimensional half-precision source. It computes exhaustive cosine
in blocks, trains once on a deterministic sample, then sends at most
500,000 rows per run through the Blood writer. It merges the mapped runs
through the same compaction primitive as the engine. The elapsed total
includes converting the source and the sample build, excluding the oracle.
The sample build also encodes the sample rows and discards those codes.
The working directory holds the input chunk and temporarily both the
source runs and the merged codes. Use a separate output folder per run.

## The 64-byte engine on Linux

On the same PC, one million OpenAlex titles, Lattice 256, 100 held-out
queries, 32 groups and 32 leaves. These are separate runs of the Blood
fixture against the same normalized float32 inputs and exact answers.
The original build used 72.2828 B per row and took 9.91 s including 4.09 s
training. The corrected build used 72.2869 B and took 21.89 s including
11.82 s training. Training includes a final sample pass for the mean
projection. Build times are single observations on a shared host.

| Lists | Original recall | Corrected recall | Original ms | Corrected ms | Corrected p95 ms | Pages |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | .496 | .536 | .199 | .154 | .325 | 39 |
| 4 | .654 | .711 | .338 | .305 | .804 | 122.5 |
| 16 | .732 | .805 | .830 | .853 | 2.336 | 407.5 |
| 64 | .764 | .838 | 2.548 | 2.273 | 4.213 | 1454.5 |
| 256 | .773 | .853 | 8.224 | 7.536 | 10.532 | 5244 |
| 1024 | .778 | .856 | 28.587 | 25.854 | 32.920 | 17579 |

The original 384-wide layout on the same machine used 88.418 B per row.
It reached .493, .678, .749, .784, .795 and .795 recall at the same
budgets. The measured median milliseconds were .244, .480, 1.290, 3.835,
11.951 and 41.089. The 256-dimensional corrected engine uses sample
means, a signed Walsh-Hadamard transform and an eight-bit query. It has
a different oracle from the 384-dimensional precision study.

### Filter budgets

Use `--allowed --probes 1024 16384 65536 1000000` to ask for matching
rows instead of lists. The following PC measurements use the original
256-dimensional codes and one million title rows. The fixture prepares
the segment lookup and the live filter before the timed queries. It
reports both costs on stderr. A changing filter must pay for each new
selection. At 1,000 rows the lookup and filter in one run took 52.76 ms
and .371 ms respectively. A wide mask can be much more expensive.

| Mask | Share | 1024 | 16384 | 65536 | Full | Overlap with full at 65536 |
|---|---:|---:|---:|---:|---:|---:|
| Random | 0.1% | .805 | .805 | .805 | .805 | 1 |
| Random | 1% | .727 | .760 | .760 | .760 | 1 |
| Random | 10% | .648 | .767 | .781 | .782 | .995 |
| Random | 50% | .532 | .714 | .758 | .765 | .966 |
| Topic | 0.1% | .663 | .663 | .663 | .663 | 1 |
| Topic | 1% | .568 | .747 | .747 | .747 | 1 |
| Topic | 10% | .571 | .712 | .734 | .733 | .986 |
| Topic | 50% | .528 | .686 | .729 | .750 | .966 |

At 0.1% the planner touches 72,000 code bytes in either mask, covering a
median of 367 logical pages for topic and 989 for random. It recovers all
ten results of the corresponding compressed scan. The .663 float recall
for topic is still below the unfiltered .778. Keeping a float part is
necessary if a selective filter must be scored against the originals.

## One million titles from the shared half-precision matrix

These runs use the Linux PC and the first million Lattice rows of the
512-wide half-precision matrix. Hold out 100 float32 title queries and
normalize after cutting both inputs to the desired width. Each width
has its own exact cosine oracle. Use `stream.py` with `--rows 1000000
--groups 32 --leaves 32 --chunk 250000 --probes 1 4 16 64 256 1024`.
Each of the four runs uses the same 24,576-row sample for its width.
One build and merge took 12.38 s at 384 dimensions and 14.86 s at 512.
The merged files took 72.422 and 72.557 bytes per row, respectively.
The 384-dimensional run used one core. The 512-dimensional run used
the shared timing pool. Both search one query at a time.

| Lists | 384 recall | Mapped ms | Evicted ms | Pages | 512 recall | Mapped ms | Pages |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | .566 | .218 | 3.058 | 36 | .525 | .234 | 34 |
| 4 | .708 | .559 | 5.943 | 150 | .694 | .555 | 124 |
| 16 | .765 | 1.323 | 9.304 | 460 | .749 | 1.467 | 410.5 |
| 64 | .779 | 4.459 | | 1624.5 | .775 | 5.008 | 1566.5 |
| 256 | .785 | 15.013 | | 5364 | .792 | 15.790 | 5306 |
| 1024 | .782 | 51.094 | | 17579 | .797 | 49.419 | 17579 |

The mixed code uses two bits for 128 rotated coordinates and one for
each of the remaining 256. The 512-dimensional code uses signs throughout.
At 384 dimensions the last increase in probes allowed approximate scores
to displace three correct hits out of 1,000. Rerunning the first three
budgets with `scale.py --cold` returned the same ids. The p95 latencies
under eviction were 8.28, 33.83 and 37.09 ms on the shared Linux host.

### Linux baselines

Rebuild the first 10,000 original float32 Lattice title rows at 384
dimensions and query the same 100 held-out titles. This is a separate
run on the Linux PC with 8 groups and 8 leaves for the mixed code, FAISS
1.16.1 and Meilisearch 1.60.1. Build times are single observations on
a shared machine. The size for Meilisearch is growth in allocated
index database blocks. HTTP timings include serialization and transport.
FAISS and the list search start with an in-memory query vector.

| Method | Build s | B/row | Median ms | Recall@10 |
|---|---:|---:|---:|---:|
| Meilisearch | 15.88 | 4364.3 | 2.413 | .987 |
| FAISS IVF | .060 | 1559.4 | .041 | .867 |
| FAISS HNSW | .375 | 1680.0 | .085 | .984 |
| 4 lists | .185 | 74.9 | .071 | .635 |
| 16 lists | | | .151 | .713 |
| 64 lists | | | .582 | .781 |

## Ten million OpenAlex titles

On one core of the Linux PC, extend the same title sample with additional
works from the same snapshot. Keep the original 100 held-out queries. Cut
the shared 512-wide float16 rows and float32 queries to 256 dimensions,
normalize in float32 and compute the exhaustive cosine neighbors in blocks.
Train 64 groups of 64 leaves on 98,304 evenly spaced sample rows. Write
twenty runs of 500,000 vectors and merge. This produced 721,130,792 bytes
including the table, directory, document numbers and factors, or 72.113
bytes per row. No source vectors, refinement or optional filter lookup
are in that total. The timed build including source conversion and
compaction took 413.3 seconds once on a busy disk. This run wrote the
expanded chunks to disk. Use `TMPDIR` on tmpfs to avoid those writes.
A 10,000-row control produced byte-identical lists, centers and queries
from seven such chunks and from a single disk-backed chunk.

```sh
python3 -B conformance/vector/scale.py "$work/large" 256 --binary "$work/vector" --probes 0 1 4 16 64 256 --ceiling
python3 -B conformance/vector/scale.py "$work/large" 256 --binary "$work/vector" --probes 1 4 16 --cold
```

With `--ceiling` the driver measures overlap against one separate
exhaustive scan of all codes. That scan recovered 829 of 1,000 exact
neighbors. Zero probes includes the query preparation and leaf ordering
without reading any list rows. The table reports the five-pass sweep
with this comparison enabled.

| Lists | Recall@10 | Overlap with full codes | Median ms | p95 ms | Pages | Bytes |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | | | .466 | .602 | 0 | 0 |
| 1 | .533 | .558 | .634 | 1.094 | 79.5 | 321336 |
| 4 | .697 | .787 | 1.013 | 2.190 | 344.5 | 1397448 |
| 16 | .770 | .901 | 2.155 | 5.360 | 1099 | 4435308 |
| 64 | .803 | .955 | 6.497 | 14.911 | 4054 | 16395372 |
| 256 | .816 | .975 | 21.830 | 34.884 | 14158.5 | 57351780 |

At 64 probes the search already recovers 95.5% of the full code ranking
but only 80.3% of the exact neighbors. Larger probe budgets alone did
not reach .95 exact recall. Only the one-list search came in under one
millisecond and even that read 79.5 logical pages at the median.
At 465 million rows, extrapolating the records alone gives
465,000,000 × 72 = 33.48 GB. Add the chosen routing table, list offsets
and any optional filter lookup (465,000,000 × 8 = 3.72 GB in memory).
No latency or recall at 465 million was measured.

Requesting file eviction before each query returned identical ids at
one, four and sixteen probes. Median latencies were 2.768, 5.455 and
38.643 ms, and p95 latencies were 18.491, 35.752 and 98.296 ms. These
are measurements with other jobs using the disk. The explicit-read
fixture used up to two workers on a single physical core in this run.

### Scaling the same title queries

Pair the first million rows of the shared matrix with all ten million.
Train on 24 rows per leaf, using 1,024 and 4,096 leaves respectively.
Both searches use the same 100 queries, Lattice 256, unit vectors,
cosine and a single Linux PC core. Alternate corpus order on each of
five passes for each probe count. Start a fresh reader per pass with
warm filesystem cache. As above, time routing through selection.
These are medians of per-pass medians. Values in the last column are
ratios of the unrounded timings.

| Lists | 1M recall | 10M recall | 1M ms | 10M ms | Ratio |
|---:|---:|---:|---:|---:|---:|
| 0 | | | .119 | .509 | 4.27 |
| 1 | .494 | .533 | .190 | .660 | 3.48 |
| 4 | .731 | .697 | .385 | 1.186 | 3.09 |
| 16 | .794 | .770 | .937 | 2.717 | 2.90 |
| 64 | .832 | .803 | 2.644 | 8.155 | 3.08 |
| 256 | .849 | .816 | 9.126 | 25.055 | 2.75 |

Routing ranks every leaf. It grew by 4.27× when the number of leaves
quadrupled. Average list length grew 2.5×. At 16 probes the median
requested bytes grew from 1.62 to 4.44 MB, or 2.74×. Total search
times at 16 and 64 probes grew close to √10. Two sizes do not establish
a scaling law, and recall also changed.

To prepare the million-row prefix, use
`scale.py "$work/paired" 256 --source "$work/shared" --width 512 --n 1000000`.
Build with `--build 32 32 2`. In one separate Linux PC run, this took
9.07 seconds at 72.287 bytes per row. Scanning all 1,024 lists took
28.304 ms median at .849 recall. On the same rows and queries FAISS IVF
with 1,000 lists and 100 probes took 5.68 seconds to build at 1,033
bytes per row, 4.601 ms median at .896 recall. See the timing scopes
above. This comparison does not establish a speedup.

### Filtered rankings on that prefix

Use `--allowed --probes 1024 16384 65536 --ceiling` on the 256-dimensional
million-row prefix. The three budgets count matching rows. The full
column is recall against exact cosine after scoring every matching code.
The last column compares the 65,536-row budget with that full code ranking.

| Mask | Share | 1024 | 16384 | 65536 | Full | Overlap |
|---|---:|---:|---:|---:|---:|---:|
| Random | 0.1% | .857 | .857 | .857 | .857 | 1 |
| Random | 1% | .818 | .848 | .848 | .848 | 1 |
| Random | 10% | .679 | .850 | .867 | .868 | .997 |
| Random | 50% | .573 | .807 | .829 | .842 | .969 |
| Topic | 0.1% | .673 | .673 | .673 | .673 | 1 |
| Topic | 1% | .517 | .712 | .712 | .712 | 1 |
| Topic | 10% | .600 | .771 | .792 | .782 | .954 |
| Topic | 50% | .584 | .778 | .812 | .829 | .965 |

At the two smallest shares 16,384 matching rows cover everything, yet
topic recall stays lower than random recall. The original vectors are
still necessary to guarantee exact results for those filters.

### Scheduling cold reads

The earlier reader issued parallel positional reads for up to 16
coalesced ranges in file order, then scored the whole batch. The new
reader orders ranges by their nearest leaf, asks Linux to fetch each
range with WillNeed, and marks the individual reading descriptors Random.
Workers score their range as soon as it returns. Only local top hits
need to be combined. Reuse the same lists, table and 100 queries at 10M
on the Linux PC. Build the old reader from commit dd2b354 and the new
one from e3153e1. Run [disk.py](disk.py) on the same pool of eight
physical cores with two hardware threads each.

```sh
python3 -B conformance/vector/disk.py "$work/large" "$before" "$after" --queries 100 --probes 1 16
```

Alternate reader and worker order across five passes. Every query runs
after requesting eviction of the list file, with a fresh mapping. Check
every returned id and score against the mapped search. Input MB is the
median of five mean Linux child process input counts (ru_inblock × 512
per query), including directory reads and process startup. Requested MB
is the mean of the actual spans. The timing scope starts after startup
and directory validation. Zero probes on a 20-query control charged
131,072 input bytes.

| Lists | Workers | Requested MB | Earlier input MB | New input MB | Earlier ms | New ms | Earlier p95 | New p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 2 | .505 | .808 | .640 | 7.133 | 3.692 | 19.370 | 11.093 |
| 1 | 16 | .505 | .808 | .640 | 7.144 | 3.646 | 18.478 | 14.431 |
| 16 | 2 | 5.945 | 8.168 | 6.130 | 51.253 | 5.588 | 106.309 | 65.224 |
| 16 | 16 | 5.945 | 8.165 | 6.130 | 17.537 | 10.449 | 48.479 | 66.304 |

At 16 probes with two workers the earlier reader charged 2.09 MB above
the requested ranges and directory. With explicit prefetch and automatic
read-ahead disabled, about 55 kB remained, consistent with page rounding.
These counts show excess reads in the guest. They cannot identify which
requests reached physical media or quantify caching below Linux. The
timings include contention with other disk users. Adding workers improved
the earlier median while worsening the new one. At 16 workers the new
p95 was higher than the earlier p95.

A separate diagnostic kept the new scheduling, 16 workers and 16 probes
but limited just the positional reads with a shared two-permit semaphore.
Repeat the 100 queries in five alternating passes. With eviction, the
median moved from 10.235 to 7.732 ms while p95 moved from 54.706 to
52.940 ms. Both read 6.130 MB per query. Without eviction, after a
warm-up pass through the explicit read path, the median moved from
1.284 to 1.514 ms and p95 from 3.180 to 3.290 ms. Limiting reads did
little for the cold tail and cost time on the warm path, so the reader
keeps the original pool limit. This experiment did not measure concurrent
clients or isolate the virtual disk from the underlying drive.
