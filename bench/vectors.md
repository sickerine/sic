# Finding the nearest vectors

We sent each engine the same million OpenAlex papers and the same vectors from `mdbr-leaf-ir`, with 384 numbers per paper and per question. Each server had the index in memory and searched without a filter. The questions came from SciFact, NFCorpus, SCIDOCS, LitSearch and TREC-COVID.

**Found** is the share of the nearest 20 in the first 20 hits. We count ties by accepting any cosine within a millionth of the twentieth best or higher. We tried settings on 100 separate questions and kept the least work that reached each goal. **Missed** means none we tried reached it.

<!-- vectors -->
sic nightly.26, Meilisearch 1.60.2 and Elasticsearch 9.5.5. 2026-12-30.

| Goal | By meaning | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|---:|
| Default | Found | **98.80%** | 49.89% | 16.95% |
| Default | 1 client | **3.76 ms** | 5.79 ms | 6.34 ms |
| Default | 16 clients, searches/s | 3,456 | 2,805 | 6,626 |
| 90% | Found | **98.74%** | 91.72% | 91.54% |
| 90% | 1 client | **3.76 ms** | 177.56 ms | 16.99 ms |
| 90% | 16 clients, searches/s | **1,557** | 86 | 368 |
| 95% | Found | **98.74%** | 96.75% | missed |
| 95% | 1 client | **3.76 ms** | 1,260.56 ms | missed |
| 95% | 16 clients, searches/s | **1,557** | 12 | missed |

## When a paper is the question

The questions account for part of the gap. We used 200 of the indexed papers as queries, requested 21 hits and left the paper itself out of the answers and the exact search.

| Default settings | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| Found | **99.78%** | 91.08% | 65.20% |

On a separate check with 480 questions, Elasticsearch found 18.62% at its defaults. Asking for 200 candidates raised that to 22.21%. Merging the 11 segments into one and asking for 200 gave 20.04%.

## With words as well

A good match on words can displace a nearer paper. This counts how many of the nearest 20 remain. For how useful the answers are, see [the questions with human judgments](retrieval.md).

| Goal | Words and meaning | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|---:|
| 90% | Nearest neighbours kept | **93.20%** | 91.72% | 91.54% |
| 90% | 1 client | **4.82 ms** | 190.13 ms | 16.71 ms |
| 90% | 16 clients, searches/s | **1,965** | 77 | 337 |
| 95% | Nearest neighbours kept | missed | 96.75% | missed |
| 95% | 1 client | missed | 1,281.85 ms | missed |
| 95% | 16 clients, searches/s | missed | 12 | missed |

## A public set

On [NYTimes](https://ann-benchmarks.com/nytimes-256-angular_10_angular.html) we used the supplied questions and checked their nearest neighbours by cosine. We omitted 239 zero vectors and 9 zero queries because their angle is undefined. That leaves 289,761 documents with 256 numbers each. Elasticsearch chose `int8_hnsw` here.

| NYTimes, defaults | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| Found | **95.64%** | 87.25% | 79.91% |
| 16 clients, searches/s | 6,712 | 3,515 | 8,757 |

As a separate check we ran plain HNSW on Elasticsearch with 16 links, 500 candidates at construction and 200 at search. It found 91.87% of the nearest ten across all 9,991 nonzero queries using the ANN-Benchmarks tolerance. The closest comparison we found is hnswlib at 92.99%. We inferred its search setting from the [published list](https://github.com/erikbern/ann-benchmarks/blob/main/ann_benchmarks/algorithms/hnswlib/config.yml).

## Space on disk, including the text

| OpenAlex, defaults | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| After loading | **1.93 GB** | 16.18 GB | 3.62 GB |

Meilisearch’s own compaction command took 64 seconds and brought its store down to 8.93 GB. We timed it on that smaller store.

## What the clients used

The 16 HTTP clients shared the server’s 16 logical CPUs. These are the CPU seconds they used per second of the sustained run, including sending and receiving. They parsed the answers afterwards.

| Client CPU, defaults | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| OpenAlex | 0.82 | 0.75 | 1.29 |
| NYTimes | 1.20 | 0.67 | 1.56 |
<!-- end -->

## How we measured

Five rounds on Zen 5, one engine at a time. With one client we took the median response time in each round, then the median of those five times. Rates are the median of five rates. Times include receiving the hits and exclude making the vectors.

- **Defaults with 16 clients.** Each round used the same 960 distinct questions. After one pass and another second to warm up, clients kept asking them in shuffled order for ten seconds. Each question counts once for the share found. The default rows use this share.
- **One client and the higher goals.** Each round used 96 new questions from the same set, 480 in all. These short batches include the start and finish. This explains why sic has different rates with the same settings. Compare rates within a row.
- **Meilisearch.** We asked for 20 hits by default. To reach the higher shares we asked for 2,000 and 20,000 and counted the first 20.
- **Elasticsearch.** One shard, no replicas, `bbq_hnsw` with rescoring by default on the papers. For 90% we used unquantized HNSW with 32 links, 200 candidates at construction and 10,000 at search, with early termination off.
- **Words and meaning.** We used a weight of 0.9 on sic’s `/ask`, 0.6 on Meilisearch with `matchingStrategy` set to `frequency`, and a vector boost of 500 on Elasticsearch.
- **What sic leaves out.** From nightly.31 on, sic skips full vectors that its short codes rule out by a limit from experience, not proof: compared with checking every candidate, it lost none of the hits of 480 questions each on the papers and on NYTimes, and 12 of about 87,000 in made-up sets with tight groups of nearly equal vectors.

[Results, settings and checks](vectors.json), without the times of single questions
