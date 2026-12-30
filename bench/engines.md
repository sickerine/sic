# sic and the other engines on a small set

31,944 movies with title, overview, genres and release date, 16 MB of JSON. sic is at 3c485caa. Loading and searching with nothing in memory were measured on 28 and 29 December 2026: the middle of five rounds, with the engines in another order each time and other work going on on the machine. With everything in memory it's one run of each engine, sic on 28 December and the others on 26 and 27 December. The larger sets aren't measured for all engines yet; for 10 million documents see [elasticsearch.md](elasticsearch.md).

**Among the engines asked over HTTP sic has the shortest middle time for all ten kinds of question when everything is in memory.** It can be searched and settles first after a load, for which it uses the least processor time. It isn't first everywhere:

- **Manticore** answers 95 of 100 questions within a shorter time in eight of the nine kinds it can do. With nothing in memory it's faster than sic in seven of them.
- **Quickwit** takes the least memory for loading. On disk it's level with sic.
- **Typesense** is faster than sic in all nine kinds it can do when nothing is in the cache, because it holds its index in memory of its own.
- **Tantivy**, a library asked without HTTP, is faster than every server when everything is in memory, and than sic in five of ten kinds when nothing is.

## How they compare

<!-- engines -->
sic 3c485caa, and the others in the versions beside their names.

| to load, sic is | ready to search | processor time | on disk |
|---|---:|---:|---:|
| Meilisearch 1.60.1 | **9.5× faster** | **16× less** | **14× smaller** |
| Elasticsearch 9.5.5 | **6.0× faster** | **96× less** | **1.4× smaller** |
| Manticore 32.1.3 | **1.5× faster** | **2.5× less** | **1.8× smaller** |
| Quickwit 0.9.3 | **11× faster** | **2.3× less** | **the same** |
| Typesense 30.2 | **10× faster** | **5.5× less** | **11× smaller** |
| Vespa 8.804.15 | **36× faster** | **209× less** | **4.6× smaller** |
| Tantivy 0.27.0 | **3.1× faster** | **2.8× less** | **1.3× smaller** |

| to answer, sic is | one word | all words | misspelled | one word, nothing in memory |
|---|---:|---:|---:|---:|
| Meilisearch 1.60.1 | **2.3× faster** | **2.5× faster** | **2.6× faster** | **3.8× faster** |
| Elasticsearch 9.5.5 | **6.6× faster** | **2.4× faster** | **4.3× faster** | **6.7× faster** |
| Manticore 32.1.3 | **1.5× faster** | **1.3× faster** | – | 1.3× slower |
| Quickwit 0.9.3 | **9.3× faster** | **6.8× faster** | – | **1.5× faster** |
| Typesense 30.2 | **1.5× faster** | **1.08× faster** | **1.8× faster** | 2.4× slower |
| Vespa 8.804.15 | **5.7× faster** | **3.5× faster** | – | **the same** |
| Tantivy 0.27.0 | 2.8× slower | 6.6× slower | 2.3× slower | **1.06× faster** |

Loading, and searching with nothing in memory: the middle of five rounds on 28 and 29 December, the engines in another order each time and with other work going on. With files in memory: one run of each engine, sic on 28 December and the others on 26 and 27 December. With nothing in memory, a round has 15 searches of a kind. Before each one the files are dropped from memory, and the engine is warm from other searches. What an engine keeps in memory of its own stays: Typesense holds its index there and hardly reads from the disk.

<details>
<summary>All numbers</summary>

| loading | ready to search | processor time | on disk |
|---|---:|---:|---:|
| sic | **0.27 s** | **0.68 s** | **10.8 MB** |
| Meilisearch 1.60.1 | 2.57 s | 10.7 s | 156 MB |
| Elasticsearch 9.5.5 | 1.62 s | 65.6 s | 14.9 MB |
| Manticore 32.1.3 | 0.41 s | 1.71 s | 19.7 MB |
| Quickwit 0.9.3 | 3.09 s | 1.58 s | 10.9 MB |
| Typesense 30.2 | 2.72 s | 3.79 s | 122 MB |
| Vespa 8.804.15 | 9.74 s | 143 s | 49.2 MB |
| Tantivy 0.27.0 | 0.83 s | 1.89 s | 13.7 MB |

| typical time, ms | one word | all words | misspelled | one word, nothing in memory |
|---|---:|---:|---:|---:|
| sic | 0.45 | 0.53 | 0.46 | 4.55 |
| Meilisearch 1.60.1 | 1.04 | 1.3 | 1.18 | 17.5 |
| Elasticsearch 9.5.5 | 2.95 | 1.25 | 1.97 | 30.4 |
| Manticore 32.1.3 | 0.66 | 0.68 | – | 3.43 |
| Quickwit 0.9.3 | 4.18 | 3.62 | – | 6.94 |
| Typesense 30.2 | 0.66 | 0.57 | 0.83 | 1.91 |
| Vespa 8.804.15 | 2.57 | 1.84 | – | 4.47 |
| Tantivy 0.27.0 | 0.16 | 0.08 | 0.2 | 4.82 |

| slow time, ms | one word | all words | misspelled |
|---|---:|---:|---:|
| sic | 1.03 | 1.03 | 1.12 |
| Meilisearch 1.60.1 | 1.45 | 2.18 | 2.11 |
| Elasticsearch 9.5.5 | 3.3 | 2.3 | 2.29 |
| Manticore 32.1.3 | 0.7 | 0.71 | – |
| Quickwit 0.9.3 | 4.69 | 4.71 | – |
| Typesense 30.2 | 4.95 | 1.02 | 1.64 |
| Vespa 8.804.15 | 4.74 | 1.97 | – |
| Tantivy 0.27.0 | 0.2 | 0.22 | 0.29 |

</details>
<!-- end -->

- Tantivy is a library and was asked without HTTP, which the others weren't.
- sic and Meilisearch always look for misspellings, the others only under *misspelled*. A dash is what an engine can't do the way it was set up. Manticore has an option for misspelled words that wasn't.

## Loading

|  | searchable, s | settled, s | processor, s | memory, MB | on disk, MB | start, s |
|---|---:|---:|---:|---:|---:|---:|
| **sic** | 0.27 | 0.27 | 0.68 | 140 | 10.8 | 0.01 |
| Meilisearch | 2.57 | 2.57 | 10.7 | 1168 | 156 | 0.14 |
| Elasticsearch | 1.62 | 2.66 | 65.6 | 2856 | 14.9 | 14.3 |
| Tantivy ¹ | 0.83 | 1.28 | 1.89 | 125 | 13.7 | 0.05 |
| Quickwit | 3.09 | 3.09 | 1.58 | 75.4 | 10.9 | 1.02 |
| Manticore | 0.41 | 1.17 | 1.71 | 118 | 19.7 | 0.05 |
| Typesense | 2.72 | 57.4 | 3.79 | 460 | 122 | 1.51 |
| Vespa | 9.74 | 10.6 | 143 | 2255 | 49.2 | 20.8 |

*Searchable* is when a question finds everything, *settled* when merging is done. Memory is the most used besides cached files. Disk includes the documents. Typesense's 57 s are mostly waiting for its next snapshot. Elasticsearch doesn't ask Amazon's cloud where it is when it starts, which would take about seven seconds more: we switched that off.

## Searching, everything in memory

Milliseconds for the whole request, half of 100 questions within / 95 of 100 within. *Nothing* is a request that does no work.

|  | nothing | one word | whole records | all words | any word | phrase | beginning | misspelled | filter | sort | groups |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **sic** | 0.20 | 0.45 / 1.03 | 0.49 / 1.05 | 0.53 / 1.03 | 0.61 / 1.17 | 0.33 / 0.58 | 0.50 / 1.76 | 0.46 / 1.12 | 0.46 / 1.37 | 0.46 / 0.96 | 0.52 / 1.88 |
| Meilisearch | 0.22 | 1.04 / 1.45 | 1.10 / 1.32 | 1.30 / 2.18 | 1.53 / 2.30 | 0.90 / 1.01 | 1.16 / 1.97 | 1.18 / 2.11 | 1.21 / 2.12 | 1.39 / 2.11 | 1.40 / 2.48 |
| Elasticsearch | 0.73 | 2.95 / 3.30 | 2.33 / 2.50 | 1.25 / 2.30 | 2.19 / 2.40 | 1.46 / 2.31 | 2.04 / 2.39 | 1.97 / 2.29 | 1.66 / 2.33 | 1.79 / 2.04 | 2.06 / 3.04 |
| Tantivy ¹ | 0.00 | 0.16 / 0.20 | 0.16 / 0.20 | 0.08 / 0.22 | 0.21 / 0.29 | 0.11 / 0.33 | 0.17 / 0.42 | 0.20 / 0.29 | 0.17 / 0.46 | 0.12 / 0.19 | 0.18 / 1.10 |
| Quickwit | 0.18 | 4.18 / 4.69 | 4.15 / 4.62 | 3.62 / 4.71 | 4.78 / 5.37 | 3.93 / 5.28 | 4.89 / 5.67 | – | 3.95 / 4.71 | 3.91 / 4.25 | 4.15 / 5.29 |
| Manticore | 0.21 | 0.66 / 0.70 | 0.71 / 0.76 | 0.68 / 0.71 | 0.70 / 0.75 | 0.67 / 0.71 | 0.74 / 1.51 | – | 0.71 / 1.02 | 0.68 / 0.73 | 0.86 / 1.39 |
| Typesense | 0.22 | 0.66 / 4.95 | 0.82 / 5.37 | 0.57 / 1.02 | – | 0.68 / 1.49 | 1.42 / 13.5 | 0.83 / 1.64 | 3.70 / 5.37 | 0.68 / 4.64 | 0.90 / 6.32 |
| Vespa | 1.13 | 2.57 / 4.74 | 2.17 / 4.20 | 1.84 / 1.97 | 1.93 / 4.31 | 1.69 / 2.01 | – | – | 1.63 / 2.17 | 1.78 / 1.93 | 2.59 / 7.03 |

## Searching, nothing in memory

Milliseconds, half of 15 questions within, the middle of five rounds. All files were taken out of the cache before each question. The engine was running and warm from about three seconds of other questions of each kind, so that Java, slow at first, isn't what is measured. Up to 0.13 MB of sic's files and 0.12 MB of Vespa's couldn't be taken out, and nothing of the others'.

|  | one word | whole records | all words | any word | phrase | beginning | misspelled | filter | sort | groups |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **sic** | 4.55 | 4.75 | 5.80 | 4.95 | 3.23 | 4.99 | 5.32 | 5.19 | 5.01 | 4.84 |
| Meilisearch | 17.5 | 17.3 | 29.8 | 27.8 | 15.1 | 19.6 | 21.6 | 21.5 | 23.3 | 34.3 |
| Elasticsearch | 30.4 | 29.9 | 10.6 | 31.4 | 20.1 | 17.2 | 29.5 | 26.5 | 28.4 | 32.6 |
| Tantivy ¹ | 4.82 | 5.14 | 4.13 | 5.53 | 4.94 | 4.37 | 4.38 | 4.84 | 4.43 | 5.58 |
| Quickwit | 6.94 | 6.55 | 6.49 | 7.51 | 6.85 | 7.54 | – | 7.03 | 7.15 | 7.45 |
| Manticore | 3.43 | 5.74 | 3.18 | 3.95 | 4.06 | 4.24 | – | 3.14 | 2.79 | 3.58 |
| Typesense | 1.91 | 2.07 | 1.47 | – | 2.52 | 3.24 | 2.68 | 4.88 | 2.91 | 2.67 |
| Vespa | 4.47 | 8.22 | 5.77 | 6.14 | 5.66 | – | – | 5.36 | 5.44 | 7.34 |

¹ Tantivy is a library. It was asked inside a small program of ours, without HTTP, which saves about 0.2 ms, and more for larger answers.

**PISA** is a library too, for research: only the index, 2.1 MB, without documents, server, filters or typos. On one core and by its own clock half of the questions take at most 9 µs for one word, 5 µs for all words and 20 µs for any word, each with its fastest method.

## Not the same work

- **sic and Meilisearch** always look for misspellings and take the last word as a beginning, so they do more in most columns. They found the same number of records for each of the 1,000 questions. Both count up to 1,000 records per question.
- **The others** got the text already split into lower-case words, so differences in splitting don't show. Their numbers of matches agree to within 0.1% (Typesense for misspelled words 4% fewer). Vespa's sort stops early on purpose.
- **Any word**: sic and Meilisearch drop words from the end until they have enough records (`matchingStrategy: last`). The others take records with any of the words.
- **Ranking**: BM25 in all but sic, Meilisearch and Typesense, which have rules of their own.
- **Counting**: Elasticsearch, Tantivy, Quickwit and Manticore didn't have to count and may stop early. The others count anyway.
- **A dash** is what an engine can't do on a field of text the way it was set up: Quickwit has no search for misspelled words; Vespa has that and beginnings of words only for its attributes; Manticore has [an option for it](https://manual.manticoresearch.com/Searching/Spell_correction#Fuzzy-Search), which needs its helper Buddy and wasn't set up here; Typesense can't search for any of several words.

## Versions and settings

| | version | set up as |
|---|---|---|
| sic | 3c485caa | defaults |
| Meilisearch | 1.60.1 | defaults |
| Elasticsearch | 9.5.5 | 2 GB heap, `best_compression`, asynchronous translog, merged to one segment |
| Tantivy | 0.27.0 | stored documents with zstd, merged to one segment |
| Quickwit | 0.9.3 | `tool local-ingest`, one split, no cache of partial answers |
| Manticore | 32.1.3 | row-wise columns, `lz4hc` for documents, no query cache, `ranker=bm25`, merged to one chunk |
| Typesense | 30.2 | defaults, a snapshot every 20 s |
| Vespa | 8.804.15 | one node, zstd 9 for summaries, `fast-search` attributes |
| PISA | 97282c4 | `block_simdbp` with block maxima |

- **Machine**: AMD Ryzen 9 9950X3D2, Linux (Ubuntu 24.04 under WSL2), NVMe. 8 cores with 16 threads for engine and client together, 8 GB of memory, cached files included, no swap.
- **Questions**: 100 of each kind, words that stand together in a title, 10 results, only their keys except for *whole records*. The client is Python over one local connection.
- **Everything in memory** means the same questions for 3 s first, then the middle of 5 to 9 rounds for each. Repeating helps engines that remember something: sic keeps the spellings it found for a word.
- **Elasticsearch's** log of writes isn't counted in its size.
- **Clock**: the processor's own counter for sic. Some of the other engines ran while Linux's clock was 10% fast; those times were divided by 1.1.

## Settings that aren't their own

sic and Meilisearch ran with their defaults, except that they take uploads of any size. For the others this differs from what they do by themselves, as far as we know their manuals:

| engine | setting | by itself | here | why, and whom it helps |
|---|---|---|---|---|
| Elasticsearch | everything | | | The same as [for 10 million records](elasticsearch.md#settings-that-arent-elasticsearchs-own). `translog.durability: async` helps it load, but isn't as safe. Merges are slowed as they are by itself. |
| Tantivy | documents | LZ4 | zstd | Helps its size, may cost time. |
| Tantivy | merging | while it loads | once, into one segment | Helps its searches. |
| Quickwit | `partial_request_cache_capacity` | 64 MB | 0 | Helps the others: it would answer a question that comes again partly from memory. |
| Quickwit | `commit_timeout_secs` | 60 | 3,600 | Helps its searches: everything ends up in one split. |
| Typesense | `--snapshot-interval-seconds` | 3,600 | 20 | Helps its size: the log of writes goes sooner. May cost time while loading. |
| Typesense | `max_candidates` | 4 | 10,000 | Helps the others: it has to try as many spellings and beginnings as they do. |
| Manticore | `rt_mem_limit` | 128 MB | 1 GB | Helps it load. |
| Manticore | `docstore_compression` | `lz4` | `lz4hc` | Helps its size, may cost time while loading. |
| Manticore | `min_prefix_len` | 0 | 2 | Needed for beginnings of words. Costs it space and time while loading. |
| Manticore | `qcache_max_bytes` | 16 MB | 0 | Meant to keep it from answering out of memory. Helps the others, if anybody. |
| Manticore | Buddy, its helper | on | off | Helps its memory, but it can't search for misspelled words without it. |
| Vespa | compression of summaries | zstd 3 | zstd 9 | Helps its size, may cost time while loading. |
| Vespa | `fast-search` on fields to filter by | off | on | Helps its filters, costs memory. |
| Vespa | heap of its container | not looked up | 512 MB | Helps its memory. |
| Vespa | `targetHits` for any word | 100 | 10 | Helps it: it looks for no more than are asked for. |
| Vespa | `ranking.softtimeout.enable` | on | off | Helps the others: it may not stop early and leave records out. |

**When an upload is answered.** sic has each upload on the disk before it answers. Meilisearch writes its list of tasks to the disk first, but not the file with the documents: [uploads.md](uploads.md) shows its system calls and how to see them. If the power fails in the next moments, it can know of an upload whose documents are gone. It has no setting for that. We didn't look at the others.

To repeat it: [setup.sh](engines/setup.sh) fetches the engines, [flat.py](engines/flat.py) prepares the files, [run.py](engines/run.py) measures one engine and [table.py](engines/table.py) writes the tables.
