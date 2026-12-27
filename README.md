# sic

A search engine written from scratch in [Blood](https://github.com/anomalyco/blood). The aim is a drop-in replacement for Meilisearch: the same API, the same answers, a fraction of the time and the disk space.

It isn't usable yet: no release, and its files may still change. [DESIGN.md](DESIGN.md) says how it works and where it's going, and [AGENTS.md](AGENTS.md) how to work on it.

## Where it stands

27 December 2026. Papers are works of OpenAlex with title, abstract, authors and more. **×** says how far it still is to the goal.

| | now | goal | × |
|---|---:|---:|---:|
| **The same as Meilisearch 1.60.1** |  |  |  |
| Meilisearch's own tests over HTTP¹ | 1,172 of 1,179 | all but the [differences on purpose](conformance/not-tested.md) |  |
| tests of its JavaScript SDK | 1,763 of 1,765 | the same |  |
| random searches with many features at once, a million books: right within the time limit² | 1,084 of 1,128 | 1,128 |  |
| **As small and fast as possible, 10.3 million papers** |  |  |  |
| bytes on disk per paper | 632 | 400 | 1.6× |
| a usual search, asked for the first time, one core: middle / 95th of 100 | 17 / 76 ms | 3 / 15 ms | 5.7× / 5.1× |
| the same with nothing in memory yet | 193 ms | 25 ms | 7.7× |
| searches a second with 16 clients | 733 | 5,000 | 6.8× |
| processor time to load them all | 1,541 s | 700 s | 2.2× |
| **All of OpenAlex on a small machine** |  |  |  |
| most papers in one index so far | 10.3 million | 465 million | 45× |
| searches once a few papers were deleted or replaced | 3 to 9 times as slow | at most 10% slower |  |

¹ The other 22 can't run against another server. ² None is wrong. 39 take longer than the limit of 1.5 s, one didn't end within 30 s, and in 4 Meilisearch is the slow one.

## What each can do

| | sic | Meilisearch 1.60.1 | Elasticsearch 9.5 |
|---|---|---|---|
| **sic can, and one of them can't** | | | |
| Works with Meilisearch's SDKs, settings and dumps | yes | yes | no |
| Finds words with typos and unfinished words without being told | yes | yes | asked for in each query |
| Ranking by BM25, for questions | yes, experimental | no | yes |
| Finds other forms of a word (*study*, *studies*) | English, experimental | no | many languages |
| Runs as one program without anything else | 39 MB | 356 MB (9.1×) | needs Java, which it brings along |
| **All three can** | | | |
| Facets, filters, sorting, places on a map, several indexes at once | yes | yes | yes |
| Ranking by meaning, alone or mixed with words | yes | yes | yes |
| A model for that inside the server | yes | yes | with the right subscription |
| **sic can't yet** | | | |
| Boolean search: AND, OR, NOT, brackets, wildcards, distance | being built | no | yes |
| Splitting German compounds | no | yes | with a word list of your own |
| TLS in the server | no | yes | yes |
| Snapshots straight to S3 | no | Enterprise Edition | yes |
| A page to try searches in | no | yes | Kibana, a program of its own |
| Counts and groups of any kind | facets, smallest and largest | facets, smallest and largest | yes |
| One index over several machines | no | Enterprise Edition | yes |

The word lists in [dictionaries](dictionaries/README.md) come from PyThaiNLP, ICU, jieba, UniDic and mecab-ko-dic, each under its own licence.

## How fast it is

Three comparisons, measured again when sic changes enough to matter. Lower is better except for questions per second, and **bold** is the winner. **×** says how many times better sic is: 2× is twice as fast or half as big, and 0.5× means that the other is twice as good.

### Elasticsearch, 10 million papers

10,300,310 works of OpenAlex with abstracts, on 8 cores and 8 GB of memory, sic 8839ace and Elasticsearch 9.5.5, 27 December 2026. Each cell is the middle and the 95th of 100 over 200 questions.

|  | warm, ms: Elasticsearch | sic | × | cold, ms: Elasticsearch | sic | × | 16 clients, a second: Elasticsearch | sic | × |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| as people type them¹ | **5.1 / 13.7** | 14.4 / 54.9 | 0.35× / 0.25× | **43.8 / 65.9** | 193 / 451 | 0.23× / 0.15× | **2,594** | 716 | 0.28× |
| all words, typos allowed | **7.7** / 72.9 | 17.3 / **59.2** | 0.45× / 1.2× | **68.3 / 119** | 241 / 463 | 0.28× / 0.26× | **905** | 640 | 0.71× |
| all words, as spelled | **1.9 / 7.6** | 6.0 / 31.6 | 0.32× / 0.24× | **25.8 / 52.5** | 160 / 259 | 0.16× / 0.20× | **6,460** | 1,569 | 0.24× |
| the same with a filter | **0.9 / 8.1** | 10.2 / 29.4 | 0.09× / 0.28× | **15.9 / 95.0** | 171 / 276 | 0.09× / 0.34× | **7,472** | 1,183 | 0.16× |
| BM25, all words | 1.8 / 6.7 | **0.8 / 3.3** | 2.2× / 2.0× | **27.3 / 49.6** | 40.9 / 60.2 | 0.67× / 0.82× | 6,420 | **8,270** | 1.3× |
| BM25, any word | 3.8 / 11.3 | **1.6 / 8.3** | 2.4× / 1.4× | **43.2** / 65.7 | 48.5 / **64.4** | 0.89× / 1.0× | 2,761 | **4,050** | 1.5× |
| BM25, any word, all counted | 17.7 / 75.6 | **2.9 / 11.2** | 6.1× / 6.8× | **48.0** / 112 | 48.9 / **59.7** | 0.98× / 1.9× | 477 | **2,618** | 5.5× |
| BM25, any word, with a filter | **6.2 / 17.8** | 9.9 / 30.7 | 0.63× / 0.58× | 73.0 / 97.8 | **69.9 / 94.0** | 1.0× / 1.0× | **2,168** | 713 | 0.33× |
| how many match a filter | 3.3 / 13.9 | **2.0 / 2.4** | 1.6× / 5.8× | 21.9 / 31.9 | **17.8 / 21.7** | 1.2× / 1.5× | **25,928** | 2,231 | 0.09× |
| all records by author | 1,137 / 1,219 | **215 / 234** | 5.3× / 5.2× | 1,414 / 1,530 | **494 / 559** | 2.9× / 2.7× | failed | **26** |  |

| load | Elasticsearch | sic | × |
|---|---:|---:|---:|
| everything can be searched | 456 s | **332 s** | 1.4× |
| merging is done | 723 s | **444 s** | 1.6× |
| processor time | **1,841 s** | 1,884 s | 0.98× |
| on disk | 14.7 GB | **6.5 GB** | 2.3× |
| most on disk while loading | 52.3 GB | **15.5 GB** | 3.4× |
| most memory, besides files | 3.0 GB | **1.4 GB** | 2.1× |

¹ Not the same work: sic wants all words and then drops some from the end, Elasticsearch takes any of them. *Cold* means that none of the files are in memory. [bench/elasticsearch.md](bench/elasticsearch.md) has every kind of search, the settings and where the answers differ.

### Meilisearch

<!-- meilisearch -->
sic 9dda27a and Meilisearch 1.60.1, 2026-12-27: papers 100,000 records, 872 MB of JSON; Hacker News 1,000,000 records, 460 MB of JSON; movies 31,944 records, 16.2 MB of JSON. Four cores and 8 GB of memory, one client over HTTP, 200 questions of each kind, medians of 5 rounds in turns. sic has the faster middle in 36 of 36 and the faster 95th in 34.

| ms, middle / 95th of 100 | papers: Meilisearch | papers: sic | × | Hacker News: Meilisearch | Hacker News: sic | × | movies: Meilisearch | movies: sic | × |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| one word | 4.22 / 6.51 | **1.55 / 4.23** | 2.7× / 1.5× | 2.45 / 6.32 | **0.73 / 1.66** | 3.4× / 3.8× | 1.40 / 1.86 | **0.71 / 1.52** | 2.0× / 1.2× |
| 2 to 4 words | 5.44 / 9.36 | **2.00 / 4.66** | 2.7× / 2.0× | 2.19 / 3.63 | **0.81 / 2.08** | 2.7× / 1.7× | 1.91 / 3.23 | **0.74 / 1.41** | 2.6× / 2.3× |
| 2 to 4 words, all needed | 3.29 / 7.31 | **1.31 / 4.16** | 2.5× / 1.8× | 1.47 / 2.24 | **0.53 / 1.35** | 2.8× / 1.7× | 1.59 / 2.90 | **0.59 / 2.06** | 2.7× / 1.4× |
| while typing | 4.41 / 8.35 | **2.20 / 6.87** | 2.0× / 1.2× | 2.29 / 3.80 | **0.89 / 2.77** | 2.6× / 1.4× | 1.74 / 2.98 | **0.80 / 2.28** | 2.2× / 1.3× |
| a misspelled word | 5.06 / 8.88 | **2.25 / 7.05** | 2.2× / 1.3× | 2.04 / 3.29 | **0.78 / 1.59** | 2.6× / 2.1× | 1.84 / 2.76 | **0.74 / 1.77** | 2.5× / 1.6× |
| a whole title | 7.27 / 12.5 | **2.96 / 5.66** | 2.5× / 2.2× | 2.77 / 4.69 | **1.46 / 3.29** | 1.9× / 1.4× | 2.20 / 3.74 | **0.81 / 1.44** | 2.7× / 2.6× |
| a phrase | 1.57 / 5.04 | **0.50 / 3.17** | 3.1× / 1.6× | 1.14 / 1.70 | **0.37 / 0.69** | 3.1× / 2.5× | 1.03 / 1.39 | **0.37 / 1.27** | 2.8× / 1.1× |
| with a very common word | 4.67 / 7.20 | **2.58 / 6.50** | 1.8× / 1.1× | 2.10 / 3.85 | **0.75 / 2.55** | 2.8× / 1.5× | 1.58 / **2.30** | **0.73** / 2.31 | 2.2× / 1.0× |
| with a filter | 5.85 / 10.2 | **2.25 / 6.12** | 2.6× / 1.7× | 1.09 / **1.63** | **0.75** / 2.17 | 1.5× / 0.75× | 1.77 / 2.98 | **0.84 / 2.02** | 2.1× / 1.5× |
| sorted | 6.12 / 10.2 | **2.60 / 8.22** | 2.4× / 1.2× | 2.45 / 4.00 | **1.24 / 3.52** | 2.0× / 1.1× | 2.15 / 3.94 | **0.84 / 2.40** | 2.6× / 1.6× |
| with facet counts | 5.59 / 10.5 | **3.00 / 7.49** | 1.9× / 1.4× | 2.73 / 5.22 | **1.80 / 3.62** | 1.5× / 1.4× | 1.85 / 3.43 | **0.92 / 2.86** | 2.0× / 1.2× |
| no words: filter, sort, facets | 11.1 / 15.4 | **2.33 / 3.02** | 4.8× / 5.1× | 2.15 / 3.30 | **0.78 / 1.36** | 2.8× / 2.4× | 1.38 / 1.64 | **0.71 / 0.91** | 1.9× / 1.8× |

| load | papers: Meilisearch | papers: sic | × | Hacker News: Meilisearch | Hacker News: sic | × | movies: Meilisearch | movies: sic | × |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| everything can be searched, s | 29.9 | **5.86** | 5.1× | 11.0 | **3.06** | 3.6× | 3.36 | **0.46** | 7.3× |
| processor time, s | 71.8 | **12.1** | 5.9× | 26.6 | **10.6** | 2.5× | 9.36 | **0.76** | 12× |
| most memory, MB | 4,538 | **450** | 10× | 2,071 | **499** | 4.2× | 904 | **162** | 5.6× |
| on disk, MB | 1,609 | **66.5** | 24× | 1,137 | **156** | 7.3× | 159 | **11.2** | 14× |
<!-- end -->

These are ordinary questions. Unusual ones can still be much slower than in Meilisearch: of 1,128 random searches with many features at once on a million records, 39 reached sic's limit of 1.5 s, where Meilisearch takes about 0.01 s.

### Other engines, 31,944 movies

sic 9dda27a, 26 and 27 December 2026: 16 MB of JSON, 8 cores and 8 GB of memory, one client over HTTP. Milliseconds are the middle and the 95th of 100 over 100 questions, the same ones asked repeatedly. Each engine loaded once. In brackets: how many times better sic is.

<!-- first row -->
| | searchable after, s | processor time, s | on disk, MB | one word | all words | misspelled | cold, one word |
|---|---:|---:|---:|---:|---:|---:|---:|
| sic | 0.46 | **1.07** | 11.2 | **0.55** / 0.92 | **0.57** / 1.05 | **0.51 / 1.31** | 3.4 |
| Meilisearch 1.60.1 | 2.32 (5.0×) | 8.64 (8.1×) | 155 (14×) | 1.04 / 1.45 (1.9× / 1.6×) | 1.30 / 2.18 (2.3× / 2.1×) | 1.18 / 2.11 (2.3× / 1.6×) | 38 (11×) |
| Elasticsearch 9.5.5 | 1.39 (3.0×) | 57.4 (54×) | 14.9 (1.3×) | 2.95 / 3.30 (5.4× / 3.6×) | 1.25 / 2.30 (2.2× / 2.2×) | 1.97 / 2.29 (3.9× / 1.7×) | 190¹ (56×) |
| Manticore 32.1.3 | **0.31** (0.67×) | 1.26 (1.2×) | 19.7 (1.8×) | 0.66 / **0.70** (1.2× / 0.76×) | 0.68 / **0.71** (1.2× / 0.68×) | – | 6.0 (1.8×) |
| Quickwit 0.9.3 | 2.82 (6.1×) | 1.29 (1.2×) | **10.9** (0.97×) | 4.18 / 4.69 (7.6× / 5.1×) | 3.62 / 4.71 (6.4× / 4.5×) | – | 6.9 (2.0×) |
| Typesense 30.2 | 1.80 (3.9×) | 2.93 (2.7×) | 118 (11×) | 0.66 / 4.95 (1.2× / 5.4×) | **0.57** / 1.02 (1.0× / 0.97×) | 0.83 / 1.64 (1.6× / 1.3×) | **2.7** (0.79×) |
| Vespa 8.804.15 | 8.49 (18×) | 125 (117×) | 49.0 (4.4×) | 2.57 / 4.74 (4.7× / 5.2×) | 1.84 / 1.97 (3.2× / 1.9×) | – | 12 (3.5×) |
| Tantivy 0.27.0² | 1.61 (3.5×) | 1.71 (1.6×) | 13.7 (1.2×) | 0.16 / 0.20 (0.29× / 0.22×) | 0.08 / 0.22 (0.14× / 0.21×) | 0.20 / 0.29 (0.39× / 0.22×) | 24 (7.1×) |

¹ Only just started, when Java is slow. ² A library asked without HTTP, so out of the running for bold. sic and Meilisearch look for misspellings in every column, the others only where it says so. [bench/engines.md](bench/engines.md) has the other kinds of question, the settings and what isn't the same work.

## Search by meaning without a service

An embedder can run inside sic. It's off unless an index's settings name it:

```json
{"embedders": {"mine": {"source": "builtIn", "documentTemplate": "{{doc.title}} {{doc.abstract}}", "documentTemplateMaxBytes": 2000}}}
```

Then search with `"hybrid": {"embedder": "mine", "semanticRatio": 0.5}` as in Meilisearch, which doesn't have this source. `"model": "multilingual"` takes the second of two models:

| `model` | runs | for | licence | file |
|---|---|---|---|---|
| `english`, if none is given | [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) | English | Apache 2.0 | 94 MB |
| `multilingual` | [bekko-embedding-v1-a8m](https://huggingface.co/hotchpotch/bekko-embedding-v1-a8m) | many languages | MIT | 446 MB |

The first index that names a model fetches it from the Hugging Face Hub into the folder `models` of the database. After that nothing leaves the computer. Until then, nothing is fetched, kept or shown.

What to expect, with titles and abstracts of papers in English. In brackets: how many times as much as without a model.

| | without | `english` | `multilingual` |
|---|---|---|---|
| 1,000 abstracts on one core | 0.13 s | 100 s (770×) | 62 s (480×) |
| 1,000 abstracts on eight cores | 0.04 s | 19 s (480×) | 14 s (350×) |
| a question | 0.4 ms | 10 ms (25×) | 7 ms (18×) |
| a question, nothing in memory yet | 4.6 ms | 81 ms (18×) | 57 ms (12×) |
| more on disk per document | | 195 bytes | 195 bytes |
| nDCG@10, words alone | 17.3 | | |
| nDCG@10, `semanticRatio` 0.5 | | 41.8 (2.4×) | 40.5 (2.3×) |
| nDCG@10, by meaning alone | | 43.7 (2.5×) | 42.1 (2.4×) |

- Times are medians of five runs on an Apple M5 with other work going on, over 150 abstracts on one core and 500 on eight. The abstracts have about 310 tokens (pieces of words). The time grows with the length: on one core a text of 32, 128 and 512 tokens takes 8, 36 and 170 ms with `english`, and 6, 26 and 112 ms with `multilingual`.
- `documentTemplateMaxBytes` is 400 unless you set it, as in Meilisearch: about 100 tokens, so a third of the time, and most of an abstract isn't read. `english` reads at most 512 tokens and `multilingual` 8,192.
- Of the 195 bytes, 72 are read to find documents and 100 more for the best 200 of them. The rest is overhead.
- nDCG@10 goes from 0 to 100 and is the mean over four public sets of questions with judged papers. The words are ranked by Meilisearch's rules, which want most words of a question to be there. [embed/quality.md](embed/quality.md) has every set, other languages and larger collections.
- In other languages than English use `multilingual`: `english` finds next to nothing in many of them.
- The lists that let a search skip most vectors are laid out from the first documents an index gets. If those are few, every search reads all vectors, 72 MB for a million. What's found stays the same.

## Licence

sic is under the [MIT licence](LICENSE). The word lists, the tables of characters and some other parts come from others and keep their own licences: see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
