# sic

[![Checks](https://github.com/sickerine/sic/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/sickerine/sic/actions/workflows/checks.yml?query=branch%3Amain)

A search engine written from scratch in [Blood](https://github.com/anomalyco/blood). It searches by words, by meaning, or by both at once. It speaks [Meilisearch](https://github.com/meilisearch/meilisearch)'s API, in less time and on much less disk, and by default it puts [better answers first](bench/retrieval.md#the-default-search).

**It's an experiment, so don't use it for real work yet.** A new version may ask you to load your documents again.

<!-- short -->
| sic against | Meilisearch | Elasticsearch |
|---|---:|---:|
| *short titles, typos allowed* <sub>nightly.36</sub> | *1 million* | *1 million* |
| a typical search | **5.4× faster** | **9.3× faster** |
| answers a second, 4,000 clients | **4.7× more** | **6.0× more** |
| start to first answer | **3.4× faster** | **1,788× faster** |
| memory at rest | **2.3× less** | **537× less** |
| size of the program | **11× smaller** | **46× smaller** |
| *shop products* <sub>nightly.36</sub> | *10,000* | – |
| a new price, until searches show it | **35× faster** | – |
| a whole shop page | **5.4× faster** | – |
| *papers with abstracts* | *100,000* <sub>nightly.27</sub> | *10.3 million* <sub>129870fd</sub> |
| loading, until all can be searched | **8.4× faster** | **1.4× faster** |
| most memory while loading | **14× less** | **2.1× less** |
| on disk | **27× smaller** | **2.7× smaller** |
| *paper pages a second, 64 clients* <sub>nightly.31</sub> | *1 million* | *1 million* |
| a paper, 20 others by ID and 20 similar | **3.2× more** | **1.1× more** |
| the same with nothing in memory | **1.3× more** | **3.6× more** |
| 20 similar papers | **3.2× more** | 1.4× fewer |
| *papers by ID, 64 clients* <sub>nightly.36</sub> | *1 million short* | *2.1 million whole* |
| a paper by its ID | **1.6× more** | **3.3× more** |
| the same with nothing in memory | – | 1.3× fewer |
| 20 papers by ID | – | **19× more** |
| the same with nothing in memory | – | **2.9× more** |

<sub>The sic of each part stands in its first row. [Titles](bench/load.md): Meilisearch 1.60.2 and Elasticsearch 9.5.5. [Shops](bench/meilisearch.md#small-shops): Meilisearch 1.60.2, typical times. Papers: Meilisearch 1.60.2 ([numbers](bench/meilisearch.md#100000-papers-again-with-nightly27)), Elasticsearch 9.5.5 ([numbers](bench/elasticsearch.md#five-runs-in-turns)). Paper pages: Meilisearch 1.60.2 and Elasticsearch 9.5.5, the others tuned to find 95% of the similar papers, where sic finds 99.8% ([numbers](bench/pages.md)). Papers by ID: Elasticsearch 9.5.5 with its default store on another collection, 2,060,949 whole records of 9 KB ([numbers](bench/pages.md#2060949-papers)). Meilisearch only on the million short records of 519 bytes, as its store of whole ones needs more disk than we had ([numbers](bench/pages.md#a-paper-by-its-id-again)).</sub>
<!-- end -->

- **Better answers by default.** On twelve public sets of judged questions sic scores 46.4 points of nDCG@10 on average, Elasticsearch 44.0 and Meilisearch's order 21.1. sic is best on eleven of them. [Every set](bench/retrieval.md#the-default-search)
- **Or exactly Meilisearch's.** With `--search-mode=meilisearch` it passes 1,174 of Meilisearch's own 1,180 tests and 1,763 of the 1,765 of its JavaScript SDK. In 54,000 ordinary searches every document, order, score and total was the same. [All results](conformance/README.md#results)
- **All of OpenAlex, 465 million papers, in one index on one machine.** 277 GB on the disk, loaded in 5.9 hours in two parts, on 8 cores and with 1.6 GB of memory. Short searches take 84 ms in the middle there, and the hardest one we tried 19 s. [What it took, and what's slow](bench/all-of-openalex.md). A fifth of it could be searched after 53 minutes, on 16 cores and with 1.5 GB. [How](bench/load.md#93-million-papers)
- **Other languages too.** With Chinese, Japanese, Korean, Thai and German texts sic gives Meilisearch's answers, and loading takes 7 to 27 times fewer instructions. German compounds are the exception. [Six languages](bench/languages.md)
- **Moving is quick.** A Meilisearch dump of 1 million papers takes 25 seconds and 0.4 GB of memory to import. Meilisearch needs 187 seconds and 5.3 GB. [How to move](server/README.md#moving-from-meilisearch)
- **A million papers load in 256 MB.** sic takes a quarter of the memory there is for loading, and in our run it was never ended for want of it. Searching there is slow, as the files don't fit. [What it costs](bench/load.md#a-million-papers-in-256-mb)
- **10,000 shops in one server.** A first search in a shop takes 0.53 ms, 2.1 times faster than in Meilisearch, and a new setting in every shop 4.4 s, 5.1 times faster. [Ten thousand shops](bench/meilisearch.md#ten-thousand-shops-in-one-server)

<!-- large -->
| 10.3 million papers | Elasticsearch | sic | sic is |
|---|---:|---:|---:|
| a question of 40 words ¹ | 61.2 ms | 3.14 ms | **19× faster** |
| count all papers by author | 1,732 ms | 156 ms | **11× faster** |
| count what a new filter finds | 1.76 ms | 0.90 ms | **1.9× faster** |
| any of the words, with a filter ¹ | 2.73 ms | 1.70 ms | **1.6× faster** |
| all words, ranked by BM25 ¹ | 0.77 ms | 0.52 ms | **1.5× faster** |
| all words, typos allowed | 5.37 ms | 2.21 ms | **2.4× faster** |
| each engine's default search | 1.92 ms | 2.38 ms | 1.2× slower |

<sub>Typical times with files in memory, one search at a time. sic nightly.36 and Elasticsearch 9.5.5 as it comes. ¹ With `/ask`, which is experimental and off by default. sic spreads a long question over all cores. With 16 at once it's 9.7 times ahead. [Every kind, the slow searches too, and with nothing in memory](bench/elasticsearch.md#five-runs-in-turns)</sub>
<!-- end -->

## Running it

Download the [newest nightly](https://github.com/sickerine/sic/releases) for your system into an empty folder, and start it there:

```sh
tar -xzf sic-*.tar.gz --strip-components=1
./sic --db-path data
```

In a second terminal, send it two products:

```sh
curl localhost:7700/indexes/products/documents -H 'Content-Type: application/json' \
  -d '[{"id":1,"name":"Snow boots"},{"id":2,"name":"Raincoat"}]'
```

Then search them. The typo is on purpose:

```sh
curl 'localhost:7700/indexes/products/search?q=raincot'
```

| File | For |
|---|---|
| `macos-arm64` | Apple silicon, macOS 15 or later |
| `linux-x86_64` | Intel or AMD with AVX2, glibc 2.34 or later |
| `linux-arm64` | Armv8.2 with dot products, glibc 2.34 or later |

There's a page to try searches in at <http://localhost:7700>. If macOS blocks the first start, the release notes say what to do. There's also [a Docker image](server/README.md#docker), a guide to [your own files](server/README.md#your-own-file) and one to [building sic](CONTRIBUTING.md#build-and-run).

## Search by meaning

sic brings its own model, so a search by meaning needs no other service, and nothing leaves your computer once the model has been fetched ([what it costs, and other languages](embedders/README.md#what-the-built-in-models-cost), [how good the answers are](bench/retrieval.md)). Turn it on with `PATCH /indexes/{uid}/settings`:

```json
{"embedders": {"mine": {"source": "builtIn", "documentTemplate": "{{doc.title}} {{doc.abstract}}"}}}
```

Then ask for both words and meaning with `POST /indexes/{uid}/search`:

```json
{"q": "heart failure", "hybrid": {"embedder": "mine", "semanticRatio": 0.5}}
```

<!-- meaning -->
| by meaning, 1 million papers | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| right results, with the defaults | **98.8%** | 49.9% | 16.9% |
| a search, with the defaults | **3.76 ms** | 5.79 ms | 6.34 ms |
| searches a second, 16 clients | 3,456 | 2,805 | 6,626 |
| a search that finds at least 90% | **3.76 ms** | 178 ms | 17.0 ms |
| searches a second at 90%, 16 clients | **1,557** | 86.3 | 368 |

<sub>Right results: how many of the 20 nearest papers are among the first 20 hits. sic nightly.26, Meilisearch 1.60.2 and Elasticsearch 9.5.5, all with the same vectors and files in memory, without the time to make a question's vector. The searches a second at 90% come from short batches, those with the defaults from runs of ten seconds. On the public NYTimes set they find 95.6%, 87.2%, 79.9% with 6,712, 3,515, 8,757 searches a second. [Everything measured](bench/vectors.md)</sub>
<!-- end -->

## Boolean search

Give a search `boolean` in place of `q`, and it takes brackets, phrases, wildcards, fields and distance between words:

```json
{"boolean": "(\"heart failure\" OR cardio*) AND (exercise NEAR/3 train*) NOT title:mice"}
```

The total is always complete, however many match. It reads searches from other databases as they stand: Ovid, PubMed, Embase, Scopus, Web of Science, EBSCO, the Cochrane Library and the ACM Digital Library. Headings become words, and a note says what was changed or left out. [The language](boolean/README.md) · [All 14 kinds, also where Elasticsearch is ahead](bench/boolean.md#how-they-compare)

<!-- few_boolean -->
| 10.3 million papers | Elasticsearch | sic | sic is |
|---|---:|---:|---:|
| a phrase of common words, *of the* | 72.1 ms | 11.5 ms | **6.3× faster** |
| a reviewer's search, 20 to 183 terms | 7.13 ms | 2.0 ms | **3.6× faster** |
| two words with `NEAR/3` | 3.61 ms | 1.6 ms | **2.3× faster** |
| 2 to 4 words with `AND` | 2.79 ms | 1.3 ms | **2.1× faster** |

<sub>Typical times with files in memory. sic c9d9038f and Elasticsearch 9.5.5.</sub>
<!-- end -->

## What each can do

| | sic | Meilisearch | Elasticsearch |
|---|:---:|:---:|:---:|
| Works with Meilisearch's SDKs, settings and dumps | ✅ | ✅ | ❌ |
| Finds misspelled and unfinished words by default | ✅ | ✅ | ❌ |
| Facets, filters and sorting | ✅ | ✅ | ✅ |
| Places on a map | ✅ | ✅ | ✅ |
| Several indexes in one search | ✅ | ✅ | ✅ |
| Ranking by meaning, alone or mixed with words | ✅ | ✅ | ✅ |
| A model for that inside the server | ✅ | ✅ | ✅ ¹ |
| [Boolean search](boolean/README.md) with brackets, wildcards and distance | ✅ | ❌ | ✅ |
| Boolean searches as they stand in Ovid, PubMed, Scopus and others | ✅ | ❌ | ❌ |
| Is a single file to install | ✅ | ✅ | ❌ |
| Ranking by BM25, for questions | ✅ ² | ❌ | ✅ |
| Finds other forms of an English word (*study*, *studies*) | ✅ ² | ❌ | ✅ |
| The same in other languages | ❌ | ❌ | ✅ |
| Counts and groups of any kind, beyond facets | ❌ | ❌ | ✅ |
| Splits German compounds | ❌ | ✅ | ✅ ³ |
| TLS in the server | ✅ ⁶ | ✅ | ✅ |
| A page to try searches in | ✅ | ✅ | ✅ ⁴ |
| Snapshots straight to S3 | ❌ | ✅ ⁵ | ✅ |
| One index over several machines | ❌ | ✅ ⁵ | ✅ |

<sub>Meilisearch 1.60.1 and Elasticsearch 9.5.5. ¹ With the right subscription. ² Experimental, off by default. ³ With a word list of your own. ⁴ Kibana, a program of its own. ⁵ Only in the Enterprise Edition. ⁶ TLS 1.3 only, with a young library that nobody has audited, so [use a proxy](server/README.md#https) for anything that matters.</sub>

## Where sic still loses

- **Three kinds of search among 10 million papers.** Elasticsearch's default search is 1.2 times faster: it takes papers with any of the words, sic looks for all of them first. All words with a filter are 1.1 times faster there, and without one the two are level. One default search in twenty took sic more than 12.7 ms, and Elasticsearch more than 5.6. With 16 clients Elasticsearch gives 1.2 to 1.6 times as many answers in these three kinds.
- **Many searches by meaning at once.** With 16 clients Elasticsearch gives 1.9 times as many answers, though it finds 17% of the nearest papers there and sic 99%.
- **Many features in one search.** Among a million records one in twenty of such searches takes sic 0.10 seconds or more, and Meilisearch 0.02.
- **Short beginnings in larger shops.** With 100,000 products one two-letter search in twenty takes sic 2.0 ms or more, and Meilisearch 0.94. Of 1,160 searches timed there sic is slower in 170.
- **Some very common words, in any language.** Among 80,000 articles 73 of 360 such searches take sic more instructions than Meilisearch, a Japanese pair such as *年に* 5.6 times as many. All 360 together take sic 2.9 billion and Meilisearch 4.4.
- **Starting with 10,000 shops.** Right after loading them sic took 1.1 s until it answered, and 156 ms after a new setting in each, Meilisearch 23 ms. sic reads and checks its whole log at a start, and the log still held what the shops had committed.
- **Short searches that few records answer in full.** sic now looks for the next best there too, which can cost several times as much as in nightly.36.

<sub>[10 million papers](bench/elasticsearch.md#five-runs-in-turns): nightly.36. [Many features](bench/meilisearch.md#three-sets-of-records): nightly.36. [Shops](bench/meilisearch.md#small-shops): nightly.36. [Common words](bench/languages.md#very-common-words-in-nightly33): nightly.33. [10,000 shops](bench/meilisearch.md#ten-thousand-shops-in-one-server): nightly.36. [Short searches](bench/retrieval.md#the-default-search): nightly.37.</sub>

## More

Every number against [Meilisearch](bench/meilisearch.md), [Elasticsearch](bench/elasticsearch.md), [six other engines](bench/engines.md), in [Boolean search](bench/boolean.md) and [at rest and with many clients](bench/load.md) · [Where it's going](bench/goals.md) · [How it works](DESIGN.md) · [What differs from Meilisearch](conformance/not-tested.md) and [what its files survive](server/README.md#what-it-needs-and-after-a-crash) · [Build it, test it, report a problem](CONTRIBUTING.md)

## Licence

[AGPL, version 3 only](LICENSE). Whoever lets others use a changed sic over a network has to offer them its source. Versions up to 0.1.0-nightly.22 stay under the [MIT licence](NOTICE-MIT.md), and [parts that come from others](THIRD-PARTY-NOTICES.md) keep their own.
