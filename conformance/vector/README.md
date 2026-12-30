# Vector comparisons

For supplied vectors over HTTP at 10,000 to one million rows, see [the server comparison](supplied.md).
For what the lists beside such vectors find, and how fast, see [lists beside the vectors of clients](clients.md).
For clustered search on title and word embeddings, see [real vector measurements](scale.md).
For the lists that the index uses for built-in models, see [lists of a segment's own](lists.md).
For combined keyword and vector quality, see [judged retrieval](judged.md).

Build the fixture from the workspace root. Give the scripts absolute paths for
the two release binaries and a private temporary directory. The measurement
script uses Python 3.10 or later, numpy, orjson and faiss-cpu. The other scripts use the Python
standard library. The reference process always binds a fresh loopback port
and uses a disposable database. Run measurements through the lab scheduler.

```sh
blood build --release sic.programs.embedders.main -o "$work/sic-vector"
python3 -B conformance/vector/cases.py "$work/sic-vector" "$meili" "$work"
python3 -B conformance/vector/provenance.py "$work/sic-vector" "$meili" "$work"
python3 -B conformance/vector/service.py "$work/sic-vector"
python3 -B conformance/vector/compare.py "$work/sic-vector" "$meili" "$work" 10000 384 --methods sic meili ivf graph rescore
```

Run `python3 -B conformance/vector/storage.py "$meili" "$sic" "$work"` with
the two server binaries to check exact and binary retrieval, updates and all
four source and destination pairs for dumps. The comparison includes the
sign of zero and the full JSON precision of the returned numbers.

`cases.py` compares the package's answers with Meilisearch 1.60.2 over HTTP.
All 68 cases passed. It checks exact settings or failure code and message,
document order, returned vector components and regeneration flags, and scores
within 1e-7. Cases include the similar-document and semantic-only test vectors,
zero and opposite vectors, multi-vector documents, explicit nulls and binary
quantization. For hybrid queries the harness supplies the keyword ranking
returned by Meilisearch, then compares the merged order, original scores and
semanticHitCount at ratios 0.2, 0.5 and 0.8. This exercises the package through its fixture. The live server also
handles sort rules and distinct values. These comparisons do not cover
that additional logic.

`provenance.py` points the real server at a local REST stub. After each of
13 writes and settings changes it compares all five provenance and failure
filters and retrieveVectors with the Blood writer. The script supplies
the task markers at this boundary. It also checks that clients cannot
set those markers.

`service.py` checks real local POST requests against a fake embedding service.
It covers REST, OpenAI and both Ollama endpoints, dimension discovery, ten
plus two inputs, one-at-a-time requests, reserved characters, authorization
and custom headers, 429 and 503 recovery, repeated 429s and terminal 401.
No credentials or remote inference service are required.

`local.py` puts the built-in model through updates, a dump and a snapshot over
HTTP. `broken.py` kills the server at random moments of uploads and merges, or
lets its disk run full, and checks that every document is as it was sent last
and has the vector that the model makes of it. Both start with the path of the
server and can take the prepared file of the model.

`large.py` does the same with segments large enough for lists of their own,
4,096 vectors with the built-in model and 65,536 documents with vectors of
clients. It kills the server while such segments are written, lets the disk run
full, and restores a dump and a snapshot. Then documents, vectors and the share
of the true 20 neighbors that searches find must be as without harm. Damage to
a few rows of a list can be too little for it to notice.

[embed/built_in.py](../embed/built_in.py) measures what the built-in models
cost and find, over HTTP.

## Measurements

These are independent random queries and synthetic vectors, with each
component an integer drawn uniformly from -127 through 127. All methods see
identical inputs. The oracle normalizes the original floats and exhaustively
compares blocks of 4,096 rows. Recall is the fraction of its ten neighbors
found per query, averaged over all queries. This distribution is difficult
for graph and cluster pruning. It also favors byte quantization. Results on
trained embeddings could differ substantially.

Each line prints rows, dimensions, round, method, build seconds, bytes per
vector, first query ms, median remaining query ms, and recall@10. The first
query follows a fresh mapping, with no attempt to evict filesystem caches.
The table reports medians of five release runs of 20 queries except where
marked. The full scan, Meilisearch and IVF alternated at 10,000 rows. The
projection alternated with HNSW in a separate run there. At one million by 384 the two
scans and IVF alternated.

| Rows | Dimensions | Method | Build s | B/vector | First ms | Later ms | Recall@10 |
|---:|---:|---|---:|---:|---:|---:|---:|
| 10,000 | 384 | Meilisearch HTTP | 11.168 | 2,831 | 3.13 | 2.185 | .530 |
| | | Full scan | .014 | 1,548 | .97 | .286 | 1 |
| | | Byte scan + rescore | .053 | 1,944 | .61 | .234 | 1 |
| | | HNSW | .728 | 1,680 | .30 | .186 | .615 |
| | | IVF | .012 | 1,559 | .08 | .032 | .190 |
| 10,000 | 1,536 | Meilisearch HTTP | 20.617 | 16,777 | 4.90 | 3.889 | .410 |
| | | Full scan | .056 | 6,156 | 4.05 | 1.130 | 1 |
| | | Byte scan + rescore | .134 | 7,704 | 1.52 | .644 | 1 |
| | | HNSW | 4.136 | 6,288 | .75 | .746 | .500 |
| | | IVF | .049 | 6,213 | .52 | .163 | .135 |
| 1,000,000 | 384 | Full scan | 1.394 | 1,548 | 104.71 | 34.725 | 1 |
| | | Byte scan + rescore | 1.942 | 1,944 | 32.79 | 16.717 | 1 |
| | | IVF | 1.749 | 1,546 | 9.71 | 4.901 | .280 |
| 1,000,000 | 1,536 | Full scan, single run | 5.325 | 6,156 | 11,906.79 | 12,830.777 | 1 |
| | | Byte scan + rescore, single run | 11.172 | 7,704 | 270.15 | 82.147 | 1 |
| | | IVF, single run | 3.654 | 6,158 | 17.28 | 13.179 | .133 |

The last three rows used six queries and separate runs. The original
20-query full scan was interrupted due to paging. A 6.16 GB file did not
stay resident. For IVF the option `--slice-size 65536` bounds memory by
sharing trained centroids across slices and summing their search times.
That figure excludes merging the per-slice top tens. These single runs
support no relative speed claim. The million-row Meilisearch and HNSW indexes
were outside the shared build budget. Even the 10,000-row Meilisearch
index took 11–21 seconds to build.

The scopes differ. Meilisearch uses the default Arroy index and HTTP, including
JSON serialization, document writes and polling every 10 ms for each 4,096
row batch. Its size is growth in allocated index database blocks including
documents and index overhead, excluding tasks. The Blood fixture times
streaming byte input into parts with a 1 MiB buffer and searching those mapped
parts directly. It excludes HTTP, document storage and durable sync. IVF
uses FAISS flat cosine lists, floor(sqrt(N)) centroids trained on 40 samples
per centroid and 10% of lists probed. Its size counts vectors, ids and
centroids. No end-to-end speedup follows from this comparison.

The graph baseline uses FAISS HNSW over normalized float vectors with 16
links, efConstruction 80 and efSearch 128. Size is the serialized index.
Both FAISS runs use four threads, as does Meilisearch indexing. The Blood
search loop uses one. The matrix input uses NumPy's default generator with
seed 2026. Pass `--rounds 1 --queries 6` for the largest dimension at one
million, adding `--slice-size 65536` for IVF. Restrict those runs with
`--methods` to avoid starting a million-row reference build.

A separate binaryQuantized smoke run with 10,000 rows gave the following
results. Recall again uses full precision neighbors so that sign loss is
visible. These are one-run observations.

| Dimensions | Method | Build s | B/vector | Later ms | Recall@10 |
|---:|---|---:|---:|---:|---:|
| 384 | Meilisearch HTTP | 7.825 | 839 | 1.262 | .145 |
| 384 | Packed signs | .0018 | 60 | .083 | .210 |
| 1,536 | Meilisearch HTTP | 9.824 | 1,049 | 1.744 | .125 |
| 1,536 | Packed signs | .0065 | 204 | .169 | .250 |

## Choice and limits

Use the original part for small sets and selective filters. On large
unfiltered segments the byte projection can shortlist 100 documents for
exact rescoring. It retains the original components for retrieveVectors.
Recall on arbitrary input is approximate. The tested IVF and HNSW search budgets lost
too many neighbors. Sign storage belongs only to explicit binaryQuantized.

At 100 million rows the fixed widths project to 154.8 and 615.6 GB of
originals at 384 and 1,536 dimensions. Adding projections gives 194.4 and
770.4 GB total. One projected scan still reads 39.6 or 154.8 GB before
rescoring. At an assumed 3 GB/s sequential cold throughput that alone costs
13.2 or 51.6 seconds. Binary-only storage would take 6 or 20.4 GB. These
are arithmetic extrapolations. Multiplying the million-row projected runs
by 100 gives build times of 194 and 1,117 seconds and resident queries of
1.67 and 8.21 seconds. These assume constant throughput and enough RAM to
keep the scan resident, which the measurement machine does not have.
No 100-million-row index was built. A
full-width projection cannot deliver a handful of cold reads at this scale.

### Two files for Leaf IR

Build the release fixture with `blood build --release sic.programs.embedders.main -o /tmp/vectors`.
Use `refine.py build /tmp/vectors EMBED OUTPUT`, then
`refine.py score /tmp/vectors EMBED OUTPUT --rows 196608`. The input
folder needs the embed benchmark's cached judgments in `data`, the
384-column basis, 768-dimensional rows and queries under `emb`, and
BM25 and exact Leaf rankings under `runs/SET+1m`. The driver projects
and normalizes rows in bounded batches. The 10M version adds
`--crowd 10m --groups 64 --input INPUT/leaf-ir.f16` to both commands.
It uses the corresponding completed `leaf-ir.json`, projected crowd
rows, `ten/SET.same.npy` duplicate exclusions and `runs/SET+10m`.

All five sets share a single table with the crowd. Each search masks
other sets, removes self-matches and uses only its own judgments.
Use `--sets scifact --rounds 4` for a warm run on its 300 questions,
or `--sets scifact --cold` on Linux to request eviction of both vector
files between questions. The centroid table and the places of documents stay resident.
These times include routing, vector retrieval, joining the supplied
word ranking (30% words, 70% vectors) and rescoring the first 200. They exclude model inference,
keyword retrieval, initialization and writing results. Use one output
folder per simultaneous run. The driver replaces files in that folder.
