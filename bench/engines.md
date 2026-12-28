# sic and the other engines on a small set

31,944 movies with title, overview, genres and release date, 16 MB of JSON. Each engine ran by itself on the same machine, 26 and 27 December 2026, sic at 9dda27a, which is b48bcbf8 in today's history. The larger sets aren't measured for all engines yet; for 10 million documents see [elasticsearch.md](elasticsearch.md).

**Among the engines asked over HTTP sic has the shortest middle time for nine of ten kinds of question** and ties with Typesense in the tenth, all words. It settles first and uses the least processor time for loading. It isn't first everywhere:

- **Manticore** can be searched sooner after a load, and 95 of 100 questions stay within a shorter time in all nine kinds it can do.
- **Quickwit** takes the least disk and memory, though on disk only by a little.
- **Typesense** is faster in seven of ten kinds when nothing is in the cache, because it holds its index in memory. sic is faster there than all others, but for Quickwit with all words.
- **Tantivy**, a library asked without HTTP, is faster than every server when everything is in memory.

## Loading

|  | searchable, s | settled, s | processor, s | memory, MB | on disk, MB | start, s |
|---|---:|---:|---:|---:|---:|---:|
| **sic** | 0.46 | 0.46 | 1.07 | 162 | 11.2 | 0.08 |
| Meilisearch | 2.32 | 2.32 | 8.64 | 1167 | 155 | 0.23 |
| Elasticsearch | 1.39 | 2.41 | 57.4 | 2874 | 14.9 | – |
| Tantivy ¹ | 1.61 | 2.14 | 1.71 | 147 | 13.7 | 0.06 |
| Quickwit | 2.82 | 2.82 | 1.29 | 85.5 | 10.9 | 0.97 |
| Manticore | 0.31 | 1.02 | 1.26 | 118 | 19.7 | 0.27 |
| Typesense | 1.80 | 53.4 | 2.93 | 450 | 118 | 1.17 |
| Vespa | 8.49 | 9.49 | 125 | 2381 | 49.0 | 19.6 |

*Searchable* is when a question finds everything, *settled* when merging is done. Each engine loaded once. Memory is the most used besides cached files. Disk includes the documents. Typesense's 53 s are mostly waiting for its next snapshot. Elasticsearch's start isn't given, because it spent about seven seconds of it asking Amazon's cloud where it is, which we now switch off.

## Searching, everything in memory

Milliseconds for the whole request, half of 100 questions within / 95 of 100 within. *Nothing* is a request that does no work.

|  | nothing | one word | whole records | all words | any word | phrase | beginning | misspelled | filter | sort | groups |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **sic** | 0.19 | 0.55 / 0.92 | 0.61 / 1.02 | 0.57 / 1.05 | 0.68 / 1.29 | 0.36 / 0.76 | 0.64 / 2.23 | 0.51 / 1.31 | 0.55 / 1.34 | 0.54 / 1.31 | 0.64 / 3.11 |
| Meilisearch | 0.22 | 1.04 / 1.45 | 1.10 / 1.32 | 1.30 / 2.18 | 1.53 / 2.30 | 0.90 / 1.01 | 1.16 / 1.97 | 1.18 / 2.11 | 1.21 / 2.12 | 1.39 / 2.11 | 1.40 / 2.48 |
| Elasticsearch | 0.73 | 2.95 / 3.30 | 2.33 / 2.50 | 1.25 / 2.30 | 2.19 / 2.40 | 1.46 / 2.31 | 2.04 / 2.39 | 1.97 / 2.29 | 1.66 / 2.33 | 1.79 / 2.04 | 2.06 / 3.04 |
| Tantivy ¹ | 0.00 | 0.16 / 0.20 | 0.16 / 0.20 | 0.08 / 0.22 | 0.21 / 0.29 | 0.11 / 0.33 | 0.17 / 0.42 | 0.20 / 0.29 | 0.17 / 0.46 | 0.12 / 0.19 | 0.18 / 1.10 |
| Quickwit | 0.18 | 4.18 / 4.69 | 4.15 / 4.62 | 3.62 / 4.71 | 4.78 / 5.37 | 3.93 / 5.28 | 4.89 / 5.67 | – | 3.95 / 4.71 | 3.91 / 4.25 | 4.15 / 5.29 |
| Manticore | 0.21 | 0.66 / 0.70 | 0.71 / 0.76 | 0.68 / 0.71 | 0.70 / 0.75 | 0.67 / 0.71 | 0.74 / 1.51 | – | 0.71 / 1.02 | 0.68 / 0.73 | 0.86 / 1.39 |
| Typesense | 0.22 | 0.66 / 4.95 | 0.82 / 5.37 | 0.57 / 1.02 | – | 0.68 / 1.49 | 1.42 / 13.5 | 0.83 / 1.64 | 3.70 / 5.37 | 0.68 / 4.64 | 0.90 / 6.32 |
| Vespa | 1.13 | 2.57 / 4.74 | 2.17 / 4.20 | 1.84 / 1.97 | 1.93 / 4.31 | 1.69 / 2.01 | – | – | 1.63 / 2.17 | 1.78 / 1.93 | 2.59 / 7.03 |

## Searching, nothing in memory

Milliseconds, half of 15 questions within. All files were out of the cache before each question, with the engine running but freshly started. That's hard on Elasticsearch and Vespa, whose Java is slow at first: on 100,000 larger documents Elasticsearch needed only about 20 ms, so don't read much into its row. 0.6 MB of sic's files couldn't be taken out of the cache, and nothing or little of the others'.

|  | one word | whole records | all words | any word | phrase | beginning | misspelled | filter | sort | groups |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **sic** | 3.38 | 3.58 | 7.05 | 7.31 | 3.16 | 5.55 | 5.05 | 4.64 | 4.90 | 5.67 |
| Meilisearch | 38.3 | 48.0 | 54.2 | 74.5 | 29.8 | 35.9 | 53.2 | 38.9 | 35.6 | 74.3 |
| Elasticsearch | 190 | 179 | 59.1 | 202 | 125 | 98.0 | 119 | 95.9 | 143 | 129 |
| Tantivy ¹ | 24.3 | 21.2 | 12.6 | 27.2 | 22.2 | 22.9 | 19.4 | 13.5 | 12.2 | 24.4 |
| Quickwit | 6.87 | 10.0 | 5.84 | 10.8 | 9.97 | 11.4 | – | 10.3 | 8.90 | 9.83 |
| Manticore | 6.01 | 15.7 | 9.07 | 11.2 | 12.0 | 12.4 | – | 8.97 | 6.05 | 8.67 |
| Typesense | 2.67 | 2.12 | 1.91 | – | 3.88 | 4.78 | 2.91 | 5.25 | 3.22 | 2.30 |
| Vespa | 12.4 | 16.3 | 10.9 | 15.4 | 16.9 | – | – | 10.3 | 17.7 | 15.4 |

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
| sic | 9dda27a | defaults |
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

To repeat it: [setup.sh](engines/setup.sh) fetches the engines, [flat.py](engines/flat.py) prepares the files, [run.py](engines/run.py) measures one engine and [table.py](engines/table.py) writes the tables.
