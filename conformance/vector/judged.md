# Judged retrieval

The five saved sets use Lattice documents (float16 source) and queries
(float32 source) cut to 256 dimensions and normalized. The source runs
and judgments use the [embedding benchmark](../embed/). Set `SIC_SETS`
to its prepared data folder. The input directory must include
`emb/SET.lattice.d.npy`, `emb/SET.lattice.q.npy` and
`runs/SET/bm25.npz`. Empty documents remain eligible for keyword search.
The vector search omits zero directions and maps the results back to the
original row numbers. Exclude a query's own document in both rankings.

Use the same 1000-hit BM25 and dense prefixes and the same equal-weight
min-max score combination as the embedding benchmark. This is a model
quality experiment. The API rule is measured separately below. The
reported deltas use per-query nDCG@10 differences in percentage points,
with a paired normal 95% margin of 1.96 standard errors. An interval
containing zero does not establish equivalence.

```sh
python3 -B conformance/vector/judged.py "$binary" "$saved" "$out" scifact nfcorpus scidocs litsearch trec-covid
python3 -B conformance/vector/corpus.py "$crowd" "$model" "$works"/*.ndjson "$more"/*.gz --width 256 --queries 0 --abstracts --limit 1000000 --titles 1000000
python3 -B conformance/vector/distractors.py "$crowd/bm25.npz" scifact "$crowd/titles.jsonl"
python3 -B conformance/vector/judged.py "$binary" "$saved" "$out" scifact --extra "$crowd" --words "$crowd/bm25.npz" --probes 16 64 256 1024
python3 -B conformance/vector/distractors.py "$crowd/api.npz" scifact "$crowd/titles.jsonl" --meili "$meili"
python3 -B conformance/vector/semantic.py "$binary" scifact "$crowd/api.npz" "$out" --ratios .4 .45 .5 .55 .6 .7 .8
```

Use separate output directories for each corpus. For the bare-title
control omit `--abstracts` and hold out the first 100 titles as queries.
[The keyword driver](distractors.py) requires bm25s 0.3.17, PyStemmer
and SciPy. It keeps postings only for terms in the questions while
retaining the document length and frequency statistics of the whole
corpus. A 100,000-title control reproduced all 3,000 top-ten document
ids and scores of the full bm25s run.

## PC results

All measurements in this file are from the Linux PC with 16 Zen 5 cores.
Each code is 64 bytes plus 8 bytes for the id and factors. Probe all
lists to isolate quantization. Overlap compares dense top tens to exact
cosine. The two hybrid columns compare original and corrected codes to
the exact hybrid on the same keyword ranking.

| Corpus | Nonzero docs | Queries | BM25 | Exact hybrid | Original hybrid | Corrected hybrid | Corrected overlap | Corrected delta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| SciFact | 5,183 | 300 | 67.909 | 70.506 | 69.880 | 70.630 | .843 | +.124 ± .787 |
| NFCorpus | 3,633 | 323 | 31.824 | 33.734 | 33.559 | 33.466 | .820 | −.268 ± .344 |
| SciDocs | 25,657 | 1000 | 15.650 | 17.717 | 17.630 | 17.707 | .843 | −.010 ± .196 |
| LitSearch | 57,984 | 597 | 41.475 | 42.806 | 42.618 | 43.042 | .779 | +.236 ± .693 |
| TREC-COVID | 171,331 | 50 | 61.006 | 70.126 | 70.280 | 70.052 | .832 | −.074 ± .976 |

### One million additional documents

Append one million OpenAlex records to SciFact. Refit BM25 on all
1,005,183 rows. Only the 5,183 original documents have judgments, so
these data measure sensitivity to distractors. A useful new answer can
still count as a miss. Short titles also change BM25 length statistics.
The second run requires both a title and an abstract and encodes them
together. The first run uses the original title sample. The two additional
sets therefore differ in membership as well as length.

| Added texts | Lists | Overlap | Dense nDCG | Hybrid nDCG | Hybrid recall@100 | Hybrid delta |
|---|---:|---:|---:|---:|---:|---:|
| Titles | Exact | 1 | 46.307 | 33.563 | 77.289 | |
| | 16 | .721 | 42.743 | 33.448 | 71.122 | −.115 ± 1.611 |
| | 64 | .778 | 45.291 | 33.643 | 75.189 | +.081 ± .966 |
| | 256 | .817 | 45.592 | 33.820 | 76.289 | +.257 ± .692 |
| | 1024 | .820 | 45.386 | 33.738 | 76.622 | +.176 ± .707 |
| Titles and abstracts | Exact | 1 | 43.232 | 56.750 | 82.233 | |
| | 16 | .726 | 40.910 | 52.198 | 80.722 | −4.552 ± 2.278 |
| | 64 | .790 | 42.823 | 54.889 | 80.900 | −1.861 ± 1.511 |
| | 256 | .803 | 43.013 | 56.180 | 81.233 | −.570 ± .904 |
| | 1024 | .805 | 42.998 | 56.040 | 81.233 | −.710 ± .928 |

BM25 alone scored 16.943 on the title control and 55.959 on full records.
The title-only result does not generalize. At 64 probes the full-record
combined score fell by more than its paired margin. The full scan lost
one point of recall@100 and its nDCG change was inside that margin.

### API combination

Use a real Meilisearch 1.60.1 keyword index over the same concatenated
texts, returning `_rankingScore` for 100 results. [semantic.py](semantic.py)
passes these and the top 100 vector scores to the release fixture. It uses
`sic.vector.enough` and `sic.vector.hybrid` with the requested semanticRatio.
There is no distribution override. Exact cosine scores are converted to
(1 + cosine) / 2. This measures the API merge rule with the same candidate
lists, separately from measuring an end-to-end HTTP hybrid request.

On SciFact alone the keyword ranking reached 37.671 nDCG@10. At ratio .5,
the exact merge reached 62.523 and the full corrected scan reached 62.183
(−.340 ± 1.152). At ratio .6, the results were 61.534 and 60.866.

With one million additional titles and abstracts, use the same 300
SciFact questions and the same 1,005,183 rows for both sources on the
Linux PC. The keyword reference indexed the first 565,248 records in
batches of 8,192 and the remainder in batches of up to 49,152. The
current driver uses the larger size throughout. It checks the final
document count before collecting scores.

Meilisearch keywords alone reached 24.968 nDCG@10 and 44.422 recall@100.
Exact Lattice 256 alone reached 43.232 and 75.511. The table reports
merged nDCG@10. The last column counts questions with the same ordered
top ten as exact vector search alone when merging with exact vectors.

| semanticRatio | Exact | 16 lists | 64 lists | 256 lists | 1024 lists | Same top ten |
|---:|---:|---:|---:|---:|---:|---:|
| .40 | 39.156 | 37.955 | 38.559 | 38.751 | 38.737 | 149 |
| .45 | 41.200 | 39.710 | 40.441 | 40.631 | 40.616 | 189 |
| .50 | 43.360 | 41.795 | 42.936 | 43.126 | 43.111 | 228 |
| .55 | 43.598 | 41.309 | 43.110 | 43.299 | 43.285 | 278 |
| .60, .70, .80 | 43.232 | 40.910 | 42.823 | 43.013 | 42.998 | 300 |

At .50, adding keywords to exact vectors changed nDCG by +.129 ± 1.716.
Relative to the exact merge, using 64 lists changed it by −.424 ± 1.157,
and scanning every code by −.249 ± 1.045. Recall@100 was 75.456 for
exact, 72.900 at 64 lists and 74.567 for all codes. At .55 the exact
gain over dense alone was +.366 ± .832. At .60, .70 and .80 the exact
merge reproduced the entire ordered top 100 for every query. The scores
give little evidence of a gain from this merge on this corpus. The BM25
experiment used a different keyword ranking, candidate depth and
normalization, so the difference from its 56.750 cannot be attributed
to any one of those choices.

## Leaf IR with 10.30 million additional papers

The paired experiment uses one index of 10,506,465 unit vectors. It
includes 269,988 records from SciFact, NFCorpus, SciDocs, LitSearch
and TREC-COVID, plus 10,236,477 OpenAlex records with titles. The
remaining 63,833 OpenAlex records had no vectors. We average each
metric over the five sets equally, with 2,270 judged queries in all.
We normalize each of two prefixes of 1,000 hits separately, then use
30% BM25 and 70% vector score. The best 200 combined hits get a second
look, including those found only by their words. This experiment uses
the benchmark's stemmed BM25 ranking and projected Leaf IR embeddings.
The HTTP hybrid route follows Meilisearch's different scoring rule.

| Method | nDCG@10 | Recall@100 | nDCG gap to full, 95% paired interval | Warm ms | Cold ms |
|---|---:|---:|---:|---:|---:|
| Words only | 25.775 | 33.497 | | | |
| Words and 64 lists | 36.636 | 38.287 | −0.541 ±0.502 | 19.84 | 66.65 |
| Words and 128 lists | 36.955 | 39.309 | −0.222 ±0.423 | 37.25 | 146.09 |
| Words and 256 lists | 36.957 | 39.184 | −0.220 ±0.398 | 99.65 | 336.94 |
| Words and full vectors | 37.177 | 40.305 | | | |

The table had 4,096 lists. Building from precomputed vectors took
123 seconds with four workers on the shared PC. The two files and
table cost 172.16 bytes per vector. These runs chose a number of lists.
Segments of this size have lists of their own since, and a question chooses
a number of rows. The build, scoring and retrieval commands are in the
[reproduction notes](README.md#two-files-for-leaf-ir).

Times are medians for 300 SciFact questions on one Zen 5 physical
core under Linux on WSL. Eight I/O workers issue requests together.
Warm measurements take the median of three passes after warmup for
each question. Cold measurements request Linux cache eviction before
each query. Host caches may still serve reads. All three rankings
(first pass, second pass and vector alone) agreed between cold and warm
runs at every probe count. Times omit keyword search and the encoder.
They measure the two-file scorer with a shared table trained on a
sample, not an HTTP index built incrementally. The native model derives
a different basis for the same 384-dimensional subspace. Distances
before compression agree up to rounding. Quantization can differ.
