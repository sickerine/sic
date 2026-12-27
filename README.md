# sic

A search engine written from scratch in [Blood](https://github.com/anomalyco/blood). The aim is a drop-in replacement for Meilisearch: the same API, the same answers, a fraction of the time and the disk space.

It isn't usable yet: no release, and its files may still change. [DESIGN.md](DESIGN.md) says how it works and where it's going, and [AGENTS.md](AGENTS.md) how to work on it.

## Where it stands

27 December 2026. Papers are works of OpenAlex with title, abstract, authors and more.

| | now | goal |
|---|---:|---:|
| **The same as Meilisearch 1.60.1** | | |
| Meilisearch's own tests over HTTP¹ | 1,172 of 1,179 | all but the [differences on purpose](conformance/not-tested.md) |
| tests of its JavaScript SDK | 1,763 of 1,765 | the same |
| random searches with many features at once, a million books: right within the time limit² | 1,084 of 1,128 | 1,128 |
| **As small and fast as possible, 10.3 million papers** | | |
| bytes on disk per paper | 632 | 400 |
| a usual search, asked for the first time, one core: middle / 95th of 100 | 17 / 76 ms | 3 / 15 ms |
| the same with nothing in memory yet | 193 ms | 25 ms |
| searches a second with 16 clients | 733 | 5,000 |
| processor time to load them all | 1,541 s | 700 s |
| **All of OpenAlex on a small machine** | | |
| most papers in one index so far | 10.3 million | 465 million |
| searches once a few papers were deleted or replaced | 3 to 9 times as slow | at most 10% slower |

¹ The other 22 can't run against another server. ² None is wrong. 39 take longer than the limit of 1.5 s, one didn't end within 30 s, and in 4 Meilisearch is the slow one.

## What each can do

| | sic | Meilisearch 1.60.1 | Elasticsearch 9.5 |
|---|---|---|---|
| **sic can, and one of them can't** | | | |
| Works with Meilisearch's SDKs, settings and dumps | yes | yes | no |
| Finds words with typos and unfinished words without being told | yes | yes | asked for in each query |
| Ranking by BM25, for questions | yes, experimental | no | yes |
| Finds other forms of a word (*study*, *studies*) | English, experimental | no | many languages |
| Runs as one program without anything else | 39 MB | 356 MB | needs Java, which it brings along |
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

Two comparisons, measured again when sic changes enough to matter. Lower is better except for questions per second, and **bold** is the winner.

### Elasticsearch, 10 million papers

10,300,310 works of OpenAlex with abstracts, on 8 cores and 8 GB of memory, sic 8839ace and Elasticsearch 9.5.5, 27 December 2026. Each cell is the middle and the 95th of 100 over 200 questions.

| | warm, ms: Elasticsearch | sic | cold, ms: Elasticsearch | sic | 16 clients, a second: Elasticsearch | sic |
|---|---:|---:|---:|---:|---:|---:|
| as people type them¹ | **5.1 / 13.7** | 14.4 / 54.9 | **43.8 / 65.9** | 193 / 451 | **2,594** | 716 |
| all words, typos allowed | **7.7** / 72.9 | 17.3 / **59.2** | **68.3 / 119** | 241 / 463 | **905** | 640 |
| all words, as spelled | **1.9 / 7.6** | 6.0 / 31.6 | **25.8 / 52.5** | 160 / 259 | **6,460** | 1,569 |
| the same with a filter | **0.9 / 8.1** | 10.2 / 29.4 | **15.9 / 95.0** | 171 / 276 | **7,472** | 1,183 |
| BM25, all words | 1.8 / 6.7 | **0.8 / 3.3** | **27.3 / 49.6** | 40.9 / 60.2 | 6,420 | **8,270** |
| BM25, any word | 3.8 / 11.3 | **1.6 / 8.3** | **43.2** / 65.7 | 48.5 / **64.4** | 2,761 | **4,050** |
| BM25, any word, all counted | 17.7 / 75.6 | **2.9 / 11.2** | **48.0** / 112 | 48.9 / **59.7** | 477 | **2,618** |
| BM25, any word, with a filter | **6.2 / 17.8** | 9.9 / 30.7 | 73.0 / 97.8 | **69.9 / 94.0** | **2,168** | 713 |
| how many match a filter | 3.3 / 13.9 | **2.0 / 2.4** | 21.9 / 31.9 | **17.8 / 21.7** | **25,928** | 2,231 |
| all records by author | 1,137 / 1,219 | **215 / 234** | 1,414 / 1,530 | **494 / 559** | failed | **26** |

| load | Elasticsearch | sic |
|---|---:|---:|
| everything can be searched | 456 s | **332 s** |
| merging is done | 723 s | **444 s** |
| processor time | **1,841 s** | 1,884 s |
| on disk | 14.7 GB | **6.5 GB** |
| most on disk while loading | 52.3 GB | **15.5 GB** |

¹ Not the same work: sic wants all words and then drops some from the end, Elasticsearch takes any of them. *Cold* means that none of the files are in memory. [bench/elasticsearch.md](bench/elasticsearch.md) has every kind of search, the settings and where the answers differ.

### Meilisearch

<!-- meilisearch -->
Being measured.
<!-- end -->

These are ordinary questions. Unusual ones can still be much slower than in Meilisearch: of 1,128 random searches with many features at once on a million records, 39 reached sic's limit of 1.5 s, where Meilisearch takes about 0.01 s.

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

What to expect, with titles and abstracts of papers in English:

| | without | `english` | `multilingual` |
|---|---|---|---|
| 1,000 abstracts on one core | 0.13 s | 100 s | 62 s |
| 1,000 abstracts on eight cores | 0.04 s | 19 s | 14 s |
| a question | 0.4 ms | 10 ms | 7 ms |
| a question, nothing in memory yet | 4.6 ms | 81 ms | 57 ms |
| more on disk per document | | 195 bytes | 195 bytes |
| nDCG@10, words alone | 17.3 | | |
| nDCG@10, `semanticRatio` 0.5 | | 41.8 | 40.5 |
| nDCG@10, by meaning alone | | 43.7 | 42.1 |

- Times are medians of five runs on an Apple M5 with other work going on, over 150 abstracts on one core and 500 on eight. The abstracts have about 310 tokens (pieces of words). The time grows with the length: on one core a text of 32, 128 and 512 tokens takes 8, 36 and 170 ms with `english`, and 6, 26 and 112 ms with `multilingual`.
- `documentTemplateMaxBytes` is 400 unless you set it, as in Meilisearch: about 100 tokens, so a third of the time, and most of an abstract isn't read. `english` reads at most 512 tokens and `multilingual` 8,192.
- Of the 195 bytes, 72 are read to find documents and 100 more for the best 200 of them. The rest is overhead.
- nDCG@10 goes from 0 to 100 and is the mean over four public sets of questions with judged papers. The words are ranked by Meilisearch's rules, which want most words of a question to be there. [embed/quality.md](embed/quality.md) has every set, other languages and larger collections.
- In other languages than English use `multilingual`: `english` finds next to nothing in many of them.
- The lists that let a search skip most vectors are laid out from the first documents an index gets. If those are few, every search reads all vectors, 72 MB for a million. What's found stays the same.
