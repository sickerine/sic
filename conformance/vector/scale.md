# Search over real vectors

Use a release build of the combined fixture and separate writable directories
for each corpus, index and set of results. The Python drivers need NumPy,
orjson, h5py, safetensors, tokenizers and faiss-cpu. All embeddings and
judgments stay local.

```sh
blood build --release sic.embedders.main -o "$work/vector"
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
most 16, and verifies identical ids against mapped reads. This measures
cache-bypass requests with a resident router. It does not flush the system
cache or prove every request reached the SSD.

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
