# sic

[![Checks](https://github.com/sickerine/sic/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/sickerine/sic/actions/workflows/checks.yml?query=branch%3Amain)

A search engine written from scratch in [Blood](https://github.com/anomalyco/blood). It searches by words, by meaning, or by both at once. It speaks [Meilisearch](https://github.com/meilisearch/meilisearch)'s API, with a [better order for whole questions](server/README.md#word-searches).

**It's an experiment, so don't use it for real work yet.** A new version may ask you to load your documents again.

<!-- short -->
| sic against | Meilisearch | Elasticsearch |
|---|---:|---:|
| *short titles, typos allowed* <sub>c9d9038f</sub> | *1 million* | *1 million* |
| a typical search | **3.2× faster** | **4.3× faster** |
| answers a second, 16 clients | **3.5× more** | **3.7× more** |
| answers a second, 4,000 clients | **5.4× more** | **2.8× more** |
| start to first answer | **12× faster** | **1,329× faster** |
| memory at rest | **6.2× less** | **549× less** |
| size of the program <sub>nightly.32</sub> | **11× smaller** | **48× smaller** |
| *papers with abstracts* | *100,000* <sub>nightly.27</sub> | *10.3 million* <sub>129870fd</sub> |
| loading, until all can be searched | **8.4× faster** | **1.4× faster** |
| most memory while loading | **14× less** | **2.1× less** |
| on disk | **27× smaller** | **2.7× smaller** |
| *paper pages a second, 64 clients* <sub>nightly.31</sub> | *1 million* | *1 million* |
| 20 papers by ID | **2.9× more** | **4.5× more** |
| a paper, 20 others by ID and 20 similar | **3.2× more** | **1.1× more** |
| the same with nothing in memory | **1.3× more** | **3.6× more** |
| 20 similar papers | **3.2× more** | 1.4× fewer |
| a paper by its ID | 3.3× fewer | **1.1× more** |
| a paper by its ID, nothing in memory | **1.7× more** | 1.4× fewer |

<sub>The sic of each part stands in its first row. [Titles](bench/load.md): Meilisearch 1.60.1 and Elasticsearch 9.5.5. Papers: Meilisearch 1.60.2 ([numbers](bench/meilisearch.md#100000-papers-again-with-nightly27)), Elasticsearch 9.5.5 ([numbers](bench/elasticsearch.md#five-runs-in-turns)). Paper pages: Meilisearch 1.60.2 and Elasticsearch 9.5.5, the others tuned to find 95% of the similar papers, where sic finds 99.8% ([numbers](bench/pages.md)).</sub>
<!-- end -->

- **In Meilisearch mode.** sic passes 1,174 of Meilisearch's own 1,180 tests and 1,763 of the 1,765 of its JavaScript SDK. In 54,000 ordinary searches every document, order, score and total was the same. [All results](conformance/README.md#results)
- **All of OpenAlex, 465 million papers, in one index on one machine.** 277 GB on the disk, loaded in 5.9 hours in two parts, on 8 cores and with 1.6 GB of memory. Short searches take 84 ms in the middle there, and the hardest one we tried 19 s. [What it took, and what's slow](bench/all-of-openalex.md)
- **A fifth of it in 53 minutes.** That long it took until 93 million papers could be searched, on 16 cores and with 1.5 GB of memory. [How they load](bench/load.md#93-million-papers) and [what 100 million smaller records take](bench/goals.md#100-million-papers)
- **Other languages too.** With Chinese, Japanese, Korean, Thai and German texts sic gives Meilisearch's answers, and loading takes 7 to 27 times fewer instructions. German compounds are the exception. [Six languages](bench/languages.md)
- **Moving is quick.** A Meilisearch dump of 1 million papers takes 25 seconds and 0.4 GB of memory to import. Meilisearch needs 187 seconds and 5.3 GB. [How to move](server/README.md#moving-from-meilisearch)
- **A million papers load in 256 MB.** sic takes a quarter of the memory there is for loading, and in our run it was never ended for want of it. Searching there is slow, as the files don't fit. [What it costs](bench/load.md#a-million-papers-in-256-mb)
- **10,000 shops in one server.** A first search in a shop takes 0.67 ms, 1.9 times faster than in Meilisearch, and a shop takes 1.5 times less disk. [Ten thousand shops](bench/meilisearch.md#ten-thousand-shops-in-one-server)

<!-- large -->
| 10.3 million papers | Elasticsearch | sic | sic is |
|---|---:|---:|---:|
| a question of 40 words ¹ <sub>23d108fb</sub> | 110 ms | 5.09 ms | **22× faster** |
| count all papers by author | 1,265 ms | 118 ms | **11× faster** |
| count what a new filter finds | 3.33 ms | 1.04 ms | **3.2× faster** |
| any of the words, with a filter ¹ | 5.59 ms | 1.90 ms | **2.9× faster** |
| all words, ranked by BM25 ¹ | 1.59 ms | 0.77 ms | **2.1× faster** |
| all words, typos allowed | 6.48 ms | 6.20 ms | the same |
| each engine's default search | 3.48 ms | 5.55 ms | 1.6× slower |

<sub>Typical times with files in memory, one search at a time. sic nightly.23 and Elasticsearch 9.5.5, where a row names no other sic. ¹ With `/ask`, which is experimental and off by default. sic spreads a long question over all cores: in processor time it's 2.2 times ahead. [Every kind, the slow searches too, and with nothing in memory](bench/elasticsearch.md#five-runs-in-turns)</sub>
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

There's a page to try searches in at <http://localhost:7700>.

| File | For |
|---|---|
| `macos-arm64` | Apple silicon, macOS 15 or later |
| `linux-x86_64` | Intel or AMD with AVX2, glibc 2.34 or later |
| `linux-arm64` | Armv8.2 with dot products, glibc 2.34 or later |

If macOS blocks the first start, the release notes say what to do. There's also [a Docker image](server/README.md#docker), a guide to [your own files](server/README.md#your-own-file) and one to [building sic](CONTRIBUTING.md#build-and-run).

## Search by meaning

sic brings its own model, so a search by meaning needs no other service, and nothing leaves your computer once the model has been fetched. Turn it on with `PATCH /indexes/{uid}/settings`:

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

[How good the answers to questions are](bench/retrieval.md) · [What the model costs, and other languages](embedders/README.md#what-the-built-in-models-cost)

## Boolean search

Give a search `boolean` in place of `q`, and it takes brackets, phrases, wildcards, fields and distance between words:

```json
{"boolean": "(\"heart failure\" OR cardio*) AND (exercise NEAR/3 train*) NOT title:mice"}
```

- **The total is always complete**, however many match.
- **It reads searches from other databases** as they stand: Ovid, PubMed, Embase, Scopus, Web of Science, EBSCO, the Cochrane Library and the ACM Digital Library. Headings become words, and a note says what was changed or left out.

<!-- few_boolean -->
| 10.3 million papers | Elasticsearch | sic | sic is |
|---|---:|---:|---:|
| a phrase of common words, *of the* | 72.1 ms | 11.5 ms | **6.3× faster** |
| a reviewer's search, 20 to 183 terms | 7.13 ms | 2.0 ms | **3.6× faster** |
| two words with `NEAR/3` | 3.61 ms | 1.6 ms | **2.3× faster** |
| 2 to 4 words with `AND` | 2.79 ms | 1.3 ms | **2.1× faster** |

<sub>Typical times with files in memory. sic c9d9038f and Elasticsearch 9.5.5.</sub>
<!-- end -->

[The language](boolean/README.md) · [All 14 kinds, also where Elasticsearch is ahead](bench/boolean.md#how-they-compare)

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

- **The default search among 10 million papers**, by 1.6 times. Elasticsearch takes papers with any of the words, sic looks for all of them first. With all words and typos allowed the two are level.
- **Its slowest searches.** In that race one in twenty took sic more than 21 ms, and Elasticsearch more than 8.8.
- **Many searches by meaning at once.** With 16 clients Elasticsearch gives 1.9 times as many answers, though it finds 17% of the nearest papers there and sic 99%.
- **Many features in one search.** Among a million records one in twenty of such searches takes sic 0.29 seconds or more, and Meilisearch 0.03.
- **Common words in larger shops.** With 100,000 products one in twenty takes 3.5 ms or more, and 2.6 in Meilisearch.
- **Some very common words, in any language.** Among 80,000 articles 73 of 360 such searches take sic more instructions than Meilisearch, a Japanese pair such as *年に* 5.6 times as many. All 360 together take sic 2.9 billion and Meilisearch 4.4.
- **Starting with 10,000 shops.** sic took 1.15 s until it answered, Meilisearch 31 ms, and a new setting for every shop took 6 times as long. With 10,000 smaller shops nightly.35 halved the start against nightly.34 and cut the settings to a quarter. Meilisearch wasn't measured again.
- **Whole questions in Meilisearch mode.** Elasticsearch found better answers in the comparison below. The default now uses [question ranking](server/README.md#word-searches) from five words on.

<sub>[10 million papers](bench/elasticsearch.md#five-runs-in-turns): sic nightly.23. [Many features](bench/meilisearch.md#three-sets-of-records): c2b819ed. [Shops](bench/meilisearch.md#small-shops): nightly.27. [Common words](bench/languages.md#very-common-words-in-nightly33): nightly.33. [10,000 shops](bench/meilisearch.md#ten-thousand-shops-in-one-server): nightly.33, since then nightly.35 against nightly.34. [Whole questions](bench/retrieval.md#three-engines): 3d6367af.</sub>

## More

- **Every number:** against [Meilisearch](bench/meilisearch.md), [Elasticsearch](bench/elasticsearch.md) and [six other engines](bench/engines.md), in [Boolean search](bench/boolean.md), and [at rest and with many clients](bench/load.md)
- **[Where it's going](bench/goals.md):** fast searches among all 465 million papers of OpenAlex, on a small machine
- **[How it works](DESIGN.md)**
- Use `--search-mode=meilisearch` for Meilisearch’s order, or `"matchingStrategy":"last"` for one request. Federated and hybrid searches and indexes with custom ranking rules keep their previous order.
- **[What differs from Meilisearch](conformance/not-tested.md)**, and [what its files survive](server/README.md#what-it-needs-and-after-a-crash)
- **[Build it, test it, report a problem](CONTRIBUTING.md)**

## Licence

[AGPL, version 3 only](LICENSE). Whoever lets others use a changed sic over a network has to offer them its source. Versions up to 0.1.0-nightly.22 stay under the [MIT licence](NOTICE-MIT.md), and [parts that come from others](THIRD-PARTY-NOTICES.md) keep their own.
