# sic

[![Checks](https://github.com/sickerine/sic/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/sickerine/sic/actions/workflows/checks.yml?query=branch%3Amain)

A search engine written from scratch in [Blood](https://github.com/anomalyco/blood). It searches by words, by meaning, or by both at once. It speaks [Meilisearch](https://github.com/meilisearch/meilisearch)'s API and gives the same answers, in less time and on much less disk.

**It's an experiment, so don't use it for real work yet.** A new version may ask you to load your documents again.

<!-- short -->
| sic against | Meilisearch | Elasticsearch |
|---|---:|---:|
| a typical search, typos allowed | **3.2× faster** | **4.3× faster** |
| answers a second, 16 clients | **3.5× more** | **3.7× more** |
| memory at rest | **6.2× less** | **549× less** |
| start to first answer | **12× faster** | **1,329× faster** |
| loading, until all can be searched | **6.0× faster** | **1.4× faster** |
| most memory while loading | **14× less** | **2.1× less** |
| on disk | **27× smaller** | **2.7× smaller** |

<sub>The first four rows: 1 million short titles, sic c9d9038f, Meilisearch 1.60.1 and Elasticsearch 9.5.5. The others: 100,000 papers against Meilisearch (sic nightly.19 and Meilisearch 1.60.1) and 10.3 million against Elasticsearch (sic 129870fd and Elasticsearch 9.5.5). The numbers themselves: [the first four rows](bench/load.md), [Meilisearch](bench/meilisearch.md), [Elasticsearch](bench/elasticsearch.md#five-runs-in-turns)</sub>
<!-- end -->

- **The same answers.** sic passes 1,174 of Meilisearch's own 1,180 tests and 1,763 of the 1,765 of its JavaScript SDK. In 54,000 ordinary searches every document, order, score and total was the same. [All results](conformance/README.md#results)
- **100 million papers on one machine.** On 18 cores they loaded in 32 minutes with 1.9 GB of memory, and took up to 4.5 GB while the files were merged afterwards. [How it does with them](bench/goals.md#100-million-papers)
- **Moving is quick.** A Meilisearch dump of 1 million papers takes 25 seconds to import, where Meilisearch needs 187. [How to move](server/README.md#moving-from-meilisearch)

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
{"embedders": {"mine": {
  "source": "builtIn",
  "documentTemplate": "{{doc.title}} {{doc.abstract}}",
  "documentTemplateMaxBytes": 2000
}}}
```

Then ask for both words and meaning with `POST /indexes/{uid}/search`:

```json
{"q": "heart failure", "hybrid": {"embedder": "mine", "semanticRatio": 0.5}}
```

<!-- meaning -->
| how good the answers are | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| words | **43.2** | 22.3 | 42.6 |
| meaning | **52.4** | 52.3 | 52.1 |
| words and meaning | **53.2** | 52.3 | 52.9 |

<sub>nDCG@10, from 0 to 100: the mean of 8 public sets of questions with judged documents. Each engine was set up for questions, sic with its experimental `/ask`, and all got the same vectors. With its own model instead sic gets 51.3 by meaning and 52.2 with both. sic 3d6367af, Meilisearch 1.60.1 and Elasticsearch 9.5.5.</sub>
<!-- end -->

[How good the answers are](bench/retrieval.md) · [What the models cost, and other languages](embedders/README.md#what-the-built-in-models-cost)

## Boolean search

Give a search `boolean` in place of `q`, and it takes brackets, phrases, wildcards, fields and distance between words:

```json
{"boolean": "(\"heart failure\" OR cardio*) AND (exercise NEAR/3 train*) NOT title:mice"}
```

- **The total is always complete**, however many match.
- **It's faster than Elasticsearch** in all 13 kinds we timed among 10.3 million papers, typically 2.1 to 6.3 times with files in memory.
- **It reads searches from other databases** as they stand: Ovid, PubMed, Embase, Scopus, Web of Science, EBSCO, the Cochrane Library and the ACM Digital Library.

[The language](boolean/README.md) · [All times, also where Elasticsearch is ahead](bench/boolean.md)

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

- **The default search among 10 million papers.** Elasticsearch typically answers in 3.5 ms and sic in 5.6. Elasticsearch takes papers with any of the words, sic looks for all of them first.
- **Its slowest searches.** In that race one in twenty took sic more than 21 ms, and Elasticsearch more than 8.8.
- **Many features in one search.** Among a million records one in twenty of such searches takes sic 0.29 seconds or more, and Meilisearch 0.03.
- **Common words in larger shops.** With 100,000 products one in twenty takes 2.7 ms or more, and 2.0 in Meilisearch.
- **Whole questions in the ordinary search.** It's made for a few words, as in Meilisearch, and Elasticsearch finds better answers. sic has [`/ask`](bm25/README.md) for questions, which is still experimental.

<sub>[10 million papers](bench/elasticsearch.md#five-runs-in-turns): sic nightly.23. [Many features](bench/meilisearch.md#three-sets-of-records): c2b819ed. [Shops](bench/meilisearch.md#small-shops): nightly.26. [Whole questions](bench/retrieval.md#three-engines): 3d6367af.</sub>

## More

- **Every number:** against [Meilisearch](bench/meilisearch.md), [Elasticsearch](bench/elasticsearch.md) and [six other engines](bench/engines.md), in [Boolean search](bench/boolean.md), and [at rest and with many clients](bench/load.md)
- **[Where it's going](bench/goals.md):** all 465 million papers of OpenAlex on a small machine
- **[How it works](DESIGN.md)**
- **[What differs from Meilisearch](conformance/not-tested.md)**, and [what its files survive](server/README.md#what-it-needs-and-after-a-crash)
- **[Build it, test it, report a problem](CONTRIBUTING.md)**

## Licence

[AGPL, version 3 only](LICENSE). Whoever lets others use a changed sic over a network has to offer them its source. Versions up to 0.1.0-nightly.22 stay under the [MIT licence](NOTICE-MIT.md), and [parts that come from others](THIRD-PARTY-NOTICES.md) keep their own.
