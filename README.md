# sic

[![Checks](https://github.com/sickerine/sic/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/sickerine/sic/actions/workflows/checks.yml?query=branch%3Amain)

An experimental search engine written from scratch in [Blood](https://github.com/anomalyco/blood). It searches by words, by meaning, or by both at once. The aim is a drop-in replacement for [Meilisearch](https://github.com/meilisearch/meilisearch): the same API and the same answers, with less time and disk space.

**Don't use it for real work yet.** The format of its files changes, and a new version needn't open the folder of an older one. [Download sic and try a search](#running-it).

**[Moving from Meilisearch 1.60.2](server/README.md#moving-from-meilisearch)** requires a dump. Pause writes before making it and resume them only after the switch. sic can't read Meilisearch's own files.
Indexes, documents, settings, keys, tasks, webhooks, chats and search rules come along, and a dump of sic goes back into Meilisearch the same way, apart from [one case](conformance/not-tested.md#4-where-sic-differs-on-purpose).
A dump of 1 million papers took sic 25 s, 0.4 GB of memory of its own and at most 1.3 GB of disk, and Meilisearch 187 s, 5.3 GB and 24 GB (medians of three).

<!-- short -->
| 100,000 papers | Meilisearch 1.60.1 | sic nightly.19 | sic is |
|---|---:|---:|---:|
| a typical search for 2 to 4 words | 4.32 ms | 1.53 ms | **2.8× faster** |
| ready to search | 21.8 s | 3.62 s | **6.0× faster** |
| on disk | 1,610 MB | 58.9 MB | **27× smaller** |
<!-- end -->

It isn't faster everywhere. With 10 million papers Elasticsearch is still ahead in ordinary searches, and some unusual searches take much longer than in Meilisearch.

**On this page:** [Where it stands](#where-it-stands) · [What each can do](#what-each-can-do) · [How fast it is](#how-fast-it-is) · [How good the answers are](#how-good-the-answers-are) · [Search by meaning](#search-by-meaning-without-a-service) · [Licence](#licence)

**More:** [How it works](DESIGN.md) · [Build it, test it, report a problem](CONTRIBUTING.md)

## Where it stands

27 to 30 December 2026. Papers are works of OpenAlex with title, abstract, authors and more.

| [Tests passed](https://github.com/sickerine/sic/actions/runs/52681198354) | Meilisearch 1.60.2 | sic nightly.26 | skipped by both |
|---|---:|---:|---:|
| Meilisearch's own tests¹ | 1,180 | 1,174 | 22 |
| tests of its JavaScript SDK | 1,765 | 1,763 | 11 |

| Same answers as Meilisearch 1.60.1 | sic | matches | compared |
|---|---|---:|---:|
| [ordinary searches](conformance/README.md#ordinary-searches) | nightly.13 | **54,000** | 54,000 |
| random hard searches, right and in time² | c2b819ed | 1,125 | 1,128 |

| Small and fast, 10.3 million papers | now | goal | still to go |
|---|---:|---:|---:|
| on disk per paper | 539 bytes | 400 bytes | 1.3× smaller |
| a typical search | 11 ms | 3 ms | 3.6× faster |
| a slow search³ | 54 ms | 15 ms | 3.6× faster |
| a typical search, nothing in memory | 41 ms | 25 ms | 1.6× faster |
| 16 clients at once | 2,085 a second | 5,000 a second | 2.4× more |
| processor time to load them⁵ | 1,055 s | 700 s | 1.5× less |
| a typical search after deleting 1.7%⁴ | 9% slower | 10% slower at most | reached |
| a question to `/ask` after deleting 1.7%⁴ | 14% slower | 10% slower at most | 1.04× faster |

| All of OpenAlex on a small machine | now | goal | still to go |
|---|---:|---:|---:|
| papers in one index | 50 million | 465 million | 9.3× more |

The 50 million loaded in 85 minutes with less than 2 GB of memory. Searching them isn't fast enough yet: a typical search that was asked before takes 49 ms and a slow one 375 ms, and with nothing in memory a typical one takes 1.6 s. The machine's clock ran fast that day, so these times are up to 6% too long.

**100 million papers** of Semantic Scholar, with title, year, fields, citations and, where there is one, abstract, on 18 cores and 64 GB with sic nightly.16. They loaded in 32 minutes with 1.9 GB of memory. For 6 minutes after that sic merged files, with up to 4.5 GB of memory at a limit of 4 GiB. At rest they take 42.5 GB on the disk, and for a while it was 74 GB. A version of two days before took only 27 minutes, and we're finding out why. Each question was asked for the first time, by one client, and the goal is less than 50 ms for each kind:

| 100 million papers | typical | 95 of 100 take less |
|---|---:|---:|
| one word | 10 ms | 39 ms |
| several words | 35 ms | 689 ms |
| a quoted phrase | 48 ms | 233 ms |
| while typing | 104 ms | 972 ms |
| misspelled words | 106 ms | 1,007 ms |
| with a filter | 113 ms | 790 ms |
| a whole title | 134 ms | 507 ms |
| sorted | 167 ms | 1,504 ms |
| with counts per value | 296 ms | 1,523 ms |

As in Meilisearch, a search stops after 1.5 s and answers with what it has, unless you set another limit.

All of OpenAlex, with all fields, would take about 310 GB at rest, and up to 360 GB while it's being joined. Both are estimates. 50 million papers from whole files picked by chance take 697 bytes each with a version shortly before nightly.1, and 55% of them have an abstract, against 53% of all works. Loaded in OpenAlex's own order they pack a little better. The 10.3 million above are smaller records, and 46% have an abstract.

- ¹ Of the 22 [tests left out](conformance/not-tested.md#1-skipped-when-running), 12 need Meilisearch's own files or its search queue, one tests nothing and Meilisearch's authors switched off nine. The goal is to pass all but the [differences on purpose](conformance/not-tested.md#4-where-sic-differs-on-purpose). The [JavaScript tests left out](conformance/js-left-out.txt) need the Enterprise Edition or a paid service.
- ² Many features at once, on a million books, with sic c2b819ed. None is wrong: in the other 3 Meilisearch is the slow one, so that there's no whole answer to compare with.
- ³ 95 of 100 take less. These are searches asked for the first time, on one core.
- ⁴ Processor time, against the same papers with none deleted. Of twelve kinds of search ten are at most 10% slower. `/ask` is in the next row, and exact words are 17% slower in the middle but 2% on average. For both rows hundreds of questions were asked once each, of a server started anew for every hundred or so, which is the harder case: asked again, a question to `/ask` costs 1% more.
- ⁵ On 8 cores with 16 threads, sent as 100 uploads of 103,000 papers, one after another.
- **Which sic was measured.** Meilisearch's own tests and the JavaScript SDK above ran on nightly.26. The [full client comparison](#client-test-results) used nightly.25. Ordinary searches used nightly.13 and hard searches used c2b819ed. On disk per paper and processor time to load: nightly.27. A typical and a slow search, and after deleting: c9d9038f. A typical search with nothing in memory and 16 clients at once: 0.1.0-nightly.23. 50 million papers: loaded with 1d515d00, searched with 51c272d6. 100 million papers: nightly.16, on an AMD EPYC 7313 shared with others.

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

Meilisearch 1.60.1 and Elasticsearch 9.5.5. ¹ With the right subscription. ² Experimental, off by default. ³ With a word list of your own. ⁴ Kibana, a program of its own. ⁵ Only in the Enterprise Edition. ⁶ Only TLS 1.3, with a library that's unaudited and at an early stage, so [use a proxy](server/README.md#https) for anything that matters.

### Running it

Download the [newest nightly](https://github.com/sickerine/sic/releases) into an empty folder. Choose the file by the end of its name.

- On a Mac with Apple silicon and macOS 15 or later, use `macos-arm64.tar.gz`. If macOS blocks the first start, follow the Mac instructions in the release notes.
- On Linux with glibc 2.34 or later, use `linux-x86_64.tar.gz` for Intel or AMD with AVX2, or `linux-arm64.tar.gz` for Armv8.2 with dot products.
- For Docker, [start the container](server/README.md#docker) and skip to the first file.

Open a terminal in that folder. If you're [moving from Meilisearch](server/README.md#moving-from-meilisearch), unpack sic and follow the import steps before starting it.

```sh
tar -xzf sic-*.tar.gz --strip-components=1
./sic --db-path data --http-addr 127.0.0.1:7700
```

Keep sic running. In a second terminal in the same folder, send your first file with `curl` and `jq`. For [your own file](server/README.md#your-own-file), choose the fields to filter or sort by before you send it.

```sh
printf '%s\n' '[{"id":1,"name":"Snow boots"},{"id":2,"name":"Raincoat"}]' > products.json
url=http://127.0.0.1:7700
uid=$(curl -sS "$url/indexes/products/documents" -H 'Content-Type: application/json' \
  --data-binary @products.json | jq -er '.taskUid // error(.message)') &&
while task=$(curl -fsS "$url/tasks/$uid"); do
  case $(printf '%s' "$task" | jq -r .status) in
    enqueued|processing) sleep 1 ;;
    succeeded) curl -fsS "$url/indexes/products/search?q=boots" | jq .hits; break ;;
    *) printf '%s\n' "$task" | jq .; break ;;
  esac
done
```

The upload gives you a task number. The loop waits for that task, then searches for `boots`. You should see **Snow boots**. To reopen the index, run the same `./sic` command from the same folder.

| | sic |
|---|---|
| systems | Linux and macOS |
| processors | Arm, or x86-64 with AVX2 |
| to install | [built from source](CONTRIBUTING.md#build-and-run) |
| data of another version of sic | don't count on it: files may change with any nightly. Load your documents again |
| checksums | of each 16 KB of the files with documents and words, compared when they're joined, before a document in them is changed and before ids or a filter choose what to delete, change or export, not when they're searched. If what a task chooses by is damaged, the task fails and changes nothing. So a vector of yours that was damaged on the disk is returned as it is, without an error, until a join finds it and names the file in the log. A document that's damaged can't be updated anymore, but replaced or deleted. `fieldDistribution` still counts it then, until a change of settings makes the index anew. Not of the lists that find your own vectors |
| after a crash | starts again, open requests are lost. Meanwhile it compares the files of the indexes that were open with their checksums, and one that's damaged is refused from then on with an error that names the place, until you delete it or put the file back. That finds nothing in the lists that find your own vectors, which have no checksums |

To compile sic, follow [Build and run](CONTRIBUTING.md#build-and-run).

### Client test results

The tests of Meilisearch's SDKs and integrations [ran against both servers](https://github.com/sickerine/sic/actions/runs/52645124572/job/162921193743), Meilisearch 1.60.1 and sic nightly.25, on GitHub's Linux machines on 30 December 2026. **Bold** means as many tests passed with sic. The [count](conformance/README.md#other-clients) leaves out 34 skipped tests on each server, including JavaScript tests that [need the Enterprise Edition or a paid service](conformance/js-left-out.txt).

| Client | tests | pass with Meilisearch | pass with sic |
|---|---:|---:|---:|
| JavaScript | 1,765 | 1,765 | 1,763 |
| Python | 407 | 405 | 404 |
| PHP | 734 | 720 | **720** |
| Ruby | 467 | 467 | 463 |
| Go | 955 | 951 | 946 |
| Java | 358 | 358 | **358** |
| .NET | 580 | 580 | **580** |
| Rust | 406 | 406 | **406** |
| Swift | 273 | 273 | **273** |
| Dart | 235 | 235 | **235** |
| command line | 103 | 103 | **103** |
| InstantSearch, autocomplete | 282 | 282 | **282** |
| Rails | 175 | 175 | **175** |
| Laravel Scout | 17 | 17 | **17** |
| Symfony | 500 | 500 | **500** |

Of 7,257 tests, 20 failed with both servers. Sixteen need the Enterprise Edition and four need a template feature missing from 1.60.1.

Twelve more failed with sic. Four Go tests and their parent expect [4,096 bytes on disk](conformance/not-tested.md#1-skipped-when-running) where sic used 1,281. Two JavaScript tests ask for the documents of a task [after it has finished](conformance/not-tested.md#tests-that-fail-when-the-server-is-quick). One Python test expects to wait for a second poll and four Ruby tests expect a timeout.

## How fast it is

Six comparisons, measured again when sic changes enough to matter. *Typical* is the middle one of all searches, and of 100 searches 95 take less than the *slow* time. **Bold** is where sic is better or level, which means at most 5% behind. Open the details under each table for the measurements.

### Elasticsearch, 10 million papers

10,300,310 works of OpenAlex with abstracts, 200 searches of each kind on 8 cores with 8 GB of memory. Elasticsearch got the texts already split into sic's words, so that both look for the same ones. Five runs of each engine in turns, from 23:58 UTC on 29 December 2026 to 01:24, with no other jobs on the machine. sic had the papers in two segments, as it leaves them after loading, and Elasticsearch in one.

<!-- elasticsearch -->
sic nightly.23 and Elasticsearch 9.5.5.

| sic answers a typical search | files in memory | nothing in memory | 16 at once |
|---|---:|---:|---:|
| by default | 1.6× slower | 1.2× slower | 1.9× slower |
| all words, typos allowed | **the same** | **1.3× faster** | **1.2× faster** |
| all words, as spelled | **1.09× faster** | **1.2× faster** | 1.8× slower |
| the same with a filter | 1.4× slower | 1.5× slower | 1.5× slower |
| BM25, all words | **2.1× faster** | **3.6× faster** | **2.2× faster** |
| BM25, any word | **2.1× faster** | **4.2× faster** | **2.1× faster** |
| BM25, any word, all counted | **5.3× faster** | **5.2× faster** | **7.3× faster** |
| BM25, any word, with a filter | **2.9× faster** | **3.2× faster** | **1.5× faster** |
| BM25, a question of 40 words | **22× faster** | **6.0× faster** | **3.4× faster** |
| BM25, a question of 200 words | **24× faster** | **12× faster** | **2.6× faster** |
| how many match a filter asked before | **16× faster** | – | **2.1× faster** |
| how many match a new filter | **3.2× faster** | **1.8× faster** | **1.3× faster** |
| all records by author | **11× faster** | **7.6× faster** | **Elasticsearch failed** |

*By default* isn't the same work: Elasticsearch takes records with any of the words, sic wants all of them and drops some from the end until it has enough. With 16 at once the mean time decides and not the typical one, so sic's slow searches weigh more: for *all words, as spelled* its typical time is a little shorter than Elasticsearch's, but its mean twice as long.

**sic's slow searches are its weak spot.** With files in memory the slow time, which 95 of 100 searches stay under, is longer than Elasticsearch's in three kinds: *by default* 2.4 times, *all words, as spelled* 2.9 times and *the same with a filter* 1.7 times.

**Both engines ran faster than in our race of 28 December**, with files in memory Elasticsearch typically by 1.4 times and sic by 1.3 times, and Elasticsearch is the same program with the same files. We don't know for certain why. Nothing else ran on the machine this time, and last time five to eight other jobs did, on cores of their own. So compare how many times faster one is, not the milliseconds, with older numbers.

The two long questions weren't part of this race and are older. They were measured by themselves, with files in memory while other jobs ran too, with sic 23d108fb, five runs of each engine in turns from 03:38 to 05:12 UTC on 29 December: 50 questions of 40 words and 30 of 200. A paper needs a tenth of the words. With one client sic spreads such a question over 10 to 12 threads and Elasticsearch uses one, so the processor time is the fairer comparison: 56 ms against 121 for a question of 40 words, 215 against 351 for 200. Elasticsearch hadn't settled after 30 seconds in one of its five runs at each length. With nothing in memory it's sic 1e0f8c1a, three runs of each in turns from 05:20 to 05:43 UTC the same day, 50 questions of each length.

| sic loads |  | Elasticsearch | sic |
|---|---:|---:|---:|
| ready to search | **1.4× faster** | 406 s | 298 s |
| merging is done | **1.9× faster** | 655 s | 346 s |
| processor time | **1.8× less** | 1,948 s | 1,056 s |
| on disk | **2.7× smaller** | 14.6 GB | 5.5 GB |
| most on disk while loading | **3.0× less** | 42.6 GB | 14.2 GB |
| most memory | **2.1× less** | 3.0 GB | 1.4 GB |

sic 129870fd and Elasticsearch 9.5.5. One load each, one after the other, from 01:56 to 02:14 UTC on 29 December 2026. Nothing else was meant to run, but another job took some of the machine for two and a half minutes of Elasticsearch's load. That cost it about 25 s by our estimate, so sic is ready 1.3 to 1.4 times as fast. It was still Elasticsearch's fastest of six. The papers weren't sent alike: sic got 100 uploads of 103,000 papers, one after another, and Elasticsearch uploads of about 1,160 papers from 8 clients at once. Elasticsearch had `translog.durability: async`, which isn't its default and favours it: it answers an upload before that is safe on the disk, and a failure can cost it the last five seconds. sic writes each upload to the disk first.

sic nightly.27 loaded the same papers on 30 December: ready to search after 225 s, merged after 267 s, with at most 0.9 GB of memory and 12.9 GB on the disk, where 5.55 GB stay. It took the same processor time, 1,055 s. The machine was quieter, so these times don't belong beside Elasticsearch's above.

<details>
<summary>All numbers</summary>

| files in memory, ms | Elasticsearch, typical | sic, typical | Elasticsearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| by default | 3.48 | 5.55 | 8.84 | 20.9 |
| all words, typos allowed | 6.48 | **6.20** | 37.2 | **30.5** |
| all words, as spelled | 1.73 | **1.59** | 4.46 | 13.1 |
| the same with a filter | 0.89 | 1.26 | 5.45 | 9.42 |
| BM25, all words | 1.59 | **0.77** | 4.02 | **2.61** |
| BM25, any word | 2.78 | **1.30** | 7.91 | **5.54** |
| BM25, any word, all counted | 12.3 | **2.31** | 44.0 | **8.48** |
| BM25, any word, with a filter | 5.59 | **1.90** | 14.5 | **3.59** |
| BM25, a question of 40 words | 110 | **5.09** | 198 | **7.34** |
| BM25, a question of 200 words | 363 | **15.1** | 398 | **22.1** |
| how many match a filter asked before | 3.13 | **0.20** | 11.8 | **0.22** |
| how many match a new filter | 3.33 | **1.04** | 8.25 | **1.47** |
| all records by author | 1,265 | **118** | 1,337 | **120** |

| nothing in memory, ms | Elasticsearch, typical | sic, typical | Elasticsearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| by default | 34.9 | 40.8 | 45.1 | 96.3 |
| all words, typos allowed | 53.3 | **39.7** | 122 | 201 |
| all words, as spelled | 27.1 | **22.2** | 45.3 | 121 |
| the same with a filter | 11.1 | 16.2 | 95.3 | **97.2** |
| BM25, all words | 28.4 | **7.83** | 38.5 | **10.9** |
| BM25, any word | 34.0 | **8.12** | 43.7 | **10.9** |
| BM25, any word, all counted | 42.4 | **8.16** | 68.4 | **12.1** |
| BM25, any word, with a filter | 51.1 | **16.1** | 78.2 | **18.7** |
| BM25, a question of 40 words | 113 | **18.9** | 253 | **23.0** |
| BM25, a question of 200 words | 486 | **41.2** | 537 | **46.3** |
| how many match a new filter | 21.5 | **12.2** | 26.4 | **13.3** |
| all records by author | 1,378 | **181** | 1,466 | **231** |

| 16 at once, answers a second | Elasticsearch | sic |
|---|---:|---:|
| by default | 4,023 | 2,085 |
| all words, typos allowed | 1,188 | **1,382** |
| all words, as spelled | 6,940 | 3,898 |
| the same with a filter | 8,286 | 5,369 |
| BM25, all words | 6,917 | **14,990** |
| BM25, any word | 4,211 | **8,878** |
| BM25, any word, all counted | 748 | **5,429** |
| BM25, any word, with a filter | 2,251 | **3,393** |
| BM25, a question of 40 words | 122 | **414** |
| BM25, a question of 200 words | 36.3 | **93.0** |
| how many match a filter asked before | 25,345 | **52,608** |
| how many match a new filter | 4,044 | **5,309** |
| all records by author | failed | **35.6** |

</details>
<!-- end -->

With nothing in memory sic is typically faster in ten of twelve kinds, but its slow searches take longer in three: by default 2.1 times as long as with Elasticsearch, as spelled 2.7 times and with typos 1.7 times. Two kinds got slower since our last race, though sic reads about as much for them: a new filter (12.2 ms instead of 9.6) and all words with a filter (16.2 instead of 15.2). It reads that in more pieces now, probably because it has two segments and had one then.

Before each question the index's files are dropped from memory. What a server keeps in memory of its own stays, on both sides: with sic that includes the document models. These times come from 50 searches a kind, and all records by author from 10. Without the long questions, 35 of 4,600 answers aren't counted, because something else used the disk meanwhile. With 1 GB instead of 8, sic takes about the same time: between 6% less and 6% more typically, with one pass of 8 GB and two of 1 GB. Elasticsearch wasn't measured with 1 GB.

Where Elasticsearch failed it ran out of its 2 GB of heap, in all five runs. With 4 GB it gave 8 answers a second on 27 December.

[bench/elasticsearch.md](bench/elasticsearch.md) has every kind of search, the settings and where the answers differ.

### Boolean search, 10 million papers

Boolean searches give the complete total even when you can page through only the first 1,000 matches. Other searches report at most 1,000 matches by default, as in Meilisearch. Raise `pagination.maxTotalHits` to see more.

sic also takes a search as it stands in Ovid, PubMed, Embase, Scopus, Web of Science, EBSCO, the Cochrane Library or the ACM Digital Library. Of 1,208 that reviews published it reads 1,052, and [90 of 100 looked at](boolean/README.md#searches-from-other-databases) were read as they were meant.

<!-- boolean -->
sic c9d9038f and Elasticsearch 9.5.5, 2026-12-27 to 2026-12-28. With nothing in memory: sic 23d108fb and Elasticsearch 9.5.5.

| sic answers a typical search | files in memory | nothing in memory | 16 at once |
|---|---:|---:|---:|
| 2 to 4 words joined by AND | **2.1× faster** | **2.9× faster** | **1.7× faster** |
| groups of OR joined by AND | **2.3× faster** | **4.1× faster** | **1.8× faster** |
| NOT a common word | **2.9× faster** | **3.3× faster** | **2.1× faster** |
| a phrase | **3.3× faster** | **3.6× faster** | **2.2× faster** |
| two words with NEAR/3 | **2.3× faster** | 1.9× slower | **1.9× faster** |
| a beginning of a word and a word | **2.4× faster** | **4.3× faster** | **1.9× faster** |
| phrases of common words | **6.3× faster** | **1.8× faster** | **3.1× faster** |
| search for a review, 5 to 19 terms | **2.1× faster** | **3.5× faster** | **1.7× faster** |
| search for a review, 20 to 183 terms | **3.6× faster** | **3.1× faster** | **1.8× faster** |
| the same, only counted | **3.5× faster** | **4.2× faster** | **2.8× faster** |
| the same with a filter | **3.4× faster** | **2.4× faster** | **2.2× faster** |
| the same, newest 100 | **2.8× faster** | **3.7× faster** | **2.7× faster** |
| searches of other databases | **3.4× faster** | **2.7× faster** | **3.2× faster** |
| a phrase of two words, none stored as a pair | **2.6× faster** | **1.7× faster** | – |

| sic takes |  | Elasticsearch | sic |
|---|---:|---:|---:|
| on disk | **2.7× smaller** | 14.7 GB | 5.54 GB |
| most memory besides cached files, one client, Elasticsearch with 2 GB of heap | **6.9× less** | 2,923 MB | 425 MB |
| most memory besides cached files, 16 clients, Elasticsearch with 4 GB of heap | **12× less** | 5,120 MB | 430 MB |

<details>
<summary>All numbers</summary>

| files in memory, ms | Elasticsearch, typical | sic, typical | Elasticsearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 2 to 4 words joined by AND | 2.79 | **1.3** | 5.63 | **2.92** |
| groups of OR joined by AND | 4.21 | **1.82** | 12.6 | **3.37** |
| NOT a common word | 3.73 | **1.28** | 7.51 | **1.98** |
| a phrase | 2.19 | **0.67** | 12.4 | **4.17** |
| two words with NEAR/3 | 3.61 | **1.6** | 18.2 | **5.77** |
| a beginning of a word and a word | 3.94 | **1.63** | 11.9 | **3.22** |
| phrases of common words | 72.1 | **11.5** | 1,118 | **50.9** |
| search for a review, 5 to 19 terms | 3.12 | **1.46** | 9.22 | **4.44** |
| search for a review, 20 to 183 terms | 7.13 | **2.0** | 20.7 | **5.96** |
| the same, only counted | 3.93 | **1.12** | 14.7 | **3.34** |
| the same with a filter | 5.32 | **1.58** | 18.7 | **5.88** |
| the same, newest 100 | 13.5 | **4.9** | 47.7 | **12.9** |
| searches of other databases | 7.54 | **2.19** | 91.7 | **10.4** |
| a phrase of two words, none stored as a pair | 3.89 | **1.51** | 27.5 | **5.48** |

| nothing in memory, ms | Elasticsearch, typical | sic, typical | Elasticsearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 2 to 4 words joined by AND | 30.7 | **10.4** | 59.6 | **22.4** |
| groups of OR joined by AND | 47.6 | **11.7** | 65.8 | **17.3** |
| NOT a common word | 34.4 | **10.4** | 51.9 | **14.3** |
| a phrase | 21.8 | **6.07** | 98.2 | **40.4** |
| two words with NEAR/3 | 18.4 | 35.0 | 65.3 | **63.4** |
| a beginning of a word and a word | 38.1 | **8.84** | 52.0 | **17.1** |
| phrases of common words | 146 | **80.8** | 466 | **94.4** |
| search for a review, 5 to 19 terms | 32.3 | **9.17** | 76.9 | **26.3** |
| search for a review, 20 to 183 terms | 56.1 | **18.1** | 154 | **43.9** |
| the same, only counted | 39.3 | **9.35** | 122 | **36.4** |
| the same with a filter | 44.3 | **18.4** | 110 | **45.7** |
| the same, newest 100 | 87.3 | **23.7** | 197 | **49.2** |
| searches of other databases | 51.8 | **19.0** | 243 | **61.1** |
| a phrase of two words, none stored as a pair | 33.5 | **20.2** | 65.1 | **47.8** |

| 16 at once, answers a second | Elasticsearch | sic |
|---|---:|---:|
| 2 to 4 words joined by AND | 3,650 | **6,081** |
| groups of OR joined by AND | 1,453 | **2,625** |
| NOT a common word | 2,658 | **5,678** |
| a phrase | 1,613 | **3,618** |
| two words with NEAR/3 | 436 | **831** |
| a beginning of a word and a word | 1,770 | **3,381** |
| phrases of common words | 27.0 | **84.0** |
| search for a review, 5 to 19 terms | 2,108 | **3,664** |
| search for a review, 20 to 183 terms | 606 | **1,081** |
| the same, only counted | 630 | **1,770** |
| the same with a filter | 645 | **1,405** |
| the same, newest 100 | 427 | **1,148** |
| searches of other databases | 224 | **713** |

</details>
<!-- end -->

Both had 8 cores. Elasticsearch was measured in one segment and in the 14 that its load leaves, and the better time of the two counts here. Its memory and disk are those of one segment. sic spreads a warm search over up to 8 cores. On a single one it still wins every median against one segment, and 12 of 13 against the better time: phrases of common words take 124 ms there, in 14 segments 72. The slow time, which 95 of 100 searches stay under, is ahead of one segment in all 13 kinds as well, but behind the 14, which Elasticsearch searches on several cores, in six: words joined by AND (6.95 ms against 5.63), groups of OR (13.2 against 12.6), NEAR/3 (27.8 against 18.2) and long searches for a review, ranked (34.6 against 20.7), only counted (15.4 against 14.7) or with a filter (29.3 against 18.7).

The last row isn't among these 13. sic stores which records have some pairs of very common words side by side, as in `of the`, and finds such phrases quicker. So we also drew 200 phrases of two words from titles at random, none of them stored that way, and asked them of Elasticsearch in one segment only. With files in memory and on 8 cores sic is quicker with 199 of them. On one core it's quicker with 186, and typically takes 2.06 ms against 3.89, but its slow time is no better: 28.2 ms against 27.5, or 20.6 if Elasticsearch stops counting at 10,000 records.

With nothing in memory sic leads in 13 of the 14 kinds, by 1.7 to 4.3 times. Elasticsearch leads in NEAR, where sic reads three times as much from the disk. Those times come from 50 searches a kind and 12 *phrases of common words*. The ones that other programs disturbed are left out for both engines, which leaves 34 to 50 a kind and 8 of the 12. Elasticsearch still got faster after 30 s of warming up in *a beginning of a word and a word*. Of 2,613 searches both counted 2,591 alike and Elasticsearch refused 17. The other five differ because of [how it takes NEAR and gaps in phrases](bench/boolean.md). There are also the worst times, the slowest phrases and how all this was measured.

**With other forms of the words** (`"wordForms": true`, so `trial` also finds `trials`) sic is faster in all seven kinds measured, on one core too. Elasticsearch was given the same forms, joined by OR. Its own `english` analyzer, which stores stems, wasn't measured. Files in memory, sic 66653138, 28 December 2026. Elasticsearch had 4 cores in both columns:

| sic answers a typical search | on 4 cores | on one core |
|---|---:|---:|
| 2 to 4 words joined by AND | **2.5× faster** | **2.4× faster** |
| groups of OR joined by AND | **2.9× faster** | **1.7× faster** |
| two words with NEAR/3 | **3.1× faster** | **2.9× faster** |
| search for a review, 5 to 19 terms | **1.7× faster** | **1.3× faster** |
| search for a review, 20 to 183 terms | **2.6× faster** | **1.4× faster** |
| the same, only counted | **2.5× faster** | **1.5× faster** |
| the same, newest 100 | **1.7× faster** | **1.4× faster** |

The time that 95 of 100 searches stay under is shorter as well, by 2.6 to 6.1 times and on one core by 1.2 to 2.6 times. One core falls behind the four most in NEAR/3, with 80 ms instead of 17. In both kinds of ranked searches for reviews its worst one takes longer than Elasticsearch's, 42 ms against 33 and 180 against 159. [All numbers](bench/boolean.md#with-other-forms-of-the-words).

### Meilisearch

<!-- meilisearch -->
sic nightly.19 and Meilisearch 1.60.1, 2026-12-29, on 4 cores with 8 GB of memory. Medians of 5 rounds in turns.

| sic answers a typical search | papers | Hacker News | movies |
|---|---:|---:|---:|
| one word | **3.1× faster** | **2.4× faster** | **2.2× faster** |
| 2 to 4 words | **2.8× faster** | **2.4× faster** | **2.5× faster** |
| 2 to 4 words, all needed | **3.0× faster** | **2.6× faster** | **2.7× faster** |
| while typing | **2.6× faster** | **2.2× faster** | **2.1× faster** |
| a misspelled word | **2.6× faster** | **2.4× faster** | **2.3× faster** |
| a whole title | **2.9× faster** | **2.3× faster** | **2.4× faster** |
| a phrase | **3.0× faster** | **2.4× faster** | **2.6× faster** |
| with a very common word | **2.4× faster** | **2.8× faster** | **2.3× faster** |
| with a filter | **2.9× faster** | **1.7× faster** | **2.1× faster** |
| sorted | **2.5× faster** | **2.0× faster** | **2.3× faster** |
| with facet counts | **2.3× faster** | **1.7× faster** | **2.1× faster** |
| no words: filter, sort, facets | **5.8× faster** | **2.7× faster** | **2.1× faster** |

| sic loads | papers | Hacker News | movies |
|---|---:|---:|---:|
| ready to search | **6.0× faster** | **2.7× faster** | **8.8× faster** |
| processor time | **8.4× less** | **2.2× less** | **13× less** |
| most memory | **14× less** | **6.0× less** | **6.2× less** |
| on disk | **27× smaller** | **7.6× smaller** | **15× smaller** |

Processor time, memory and disk are taken when a server has nothing left to do. sic then still merged for 0.3 s with papers and 0.8 s with Hacker News, which isn't counted in its time to be ready. Meilisearch was busy for 0.1 s with papers.

Typical is the middle one of 200 searches. sic is faster there in 36 of 36 cases, and in 35 for the slow ones (95 of 100 searches take less).

<details>
<summary>All numbers for papers: 100,000 records, 872 MB of JSON</summary>

| milliseconds | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| one word | 3.60 | **1.18** | 5.79 | **3.06** |
| 2 to 4 words | 4.32 | **1.53** | 7.29 | **3.26** |
| 2 to 4 words, all needed | 2.76 | **0.92** | 6.15 | **2.53** |
| while typing | 3.98 | **1.55** | 7.12 | **5.03** |
| a misspelled word | 4.37 | **1.70** | 7.27 | **5.30** |
| a whole title | 6.15 | **2.12** | 10.7 | **4.33** |
| a phrase | 1.31 | **0.43** | 3.79 | **2.45** |
| with a very common word | 3.79 | **1.58** | 5.81 | **5.75** |
| with a filter | 4.91 | **1.66** | 7.99 | **3.92** |
| sorted | 4.83 | **1.97** | 8.27 | **5.95** |
| with facet counts | 4.46 | **1.98** | 8.22 | **5.88** |
| no words: filter, sort, facets | 9.71 | **1.66** | 12.3 | **2.19** |

| loading | Meilisearch | sic |
|---|---:|---:|
| ready to search | 21.8 s | **3.62 s** |
| processor time | 60.4 s | **7.16 s** |
| most memory | 4,547 MB | **316 MB** |
| on disk | 1,610 MB | **58.9 MB** |

</details>

<details>
<summary>All numbers for Hacker News: 1,000,000 records, 460 MB of JSON</summary>

| milliseconds | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| one word | 1.35 | **0.57** | 2.98 | **1.15** |
| 2 to 4 words | 1.6 | **0.66** | 2.60 | **1.27** |
| 2 to 4 words, all needed | 1.18 | **0.45** | 1.78 | **1.00** |
| while typing | 1.60 | **0.71** | 2.84 | **1.69** |
| a misspelled word | 1.53 | **0.64** | 2.37 | **1.12** |
| a whole title | 2.17 | **0.96** | 3.82 | **1.7** |
| a phrase | 0.86 | **0.36** | 1.22 | **0.64** |
| with a very common word | 1.69 | **0.6** | 3.13 | **1.75** |
| with a filter | 0.91 | **0.54** | 1.34 | 1.45 |
| sorted | 2.00 | **1.02** | 3.24 | **2.60** |
| with facet counts | 2.23 | **1.30** | 4.22 | **2.47** |
| no words: filter, sort, facets | 1.91 | **0.70** | 2.83 | **1.12** |

| loading | Meilisearch | sic |
|---|---:|---:|
| ready to search | 7.43 s | **2.77 s** |
| processor time | 22.2 s | **10.0 s** |
| most memory | 2,923 MB | **487 MB** |
| on disk | 1,099 MB | **145 MB** |

</details>

<details>
<summary>All numbers for movies: 31,944 records, 16.2 MB of JSON</summary>

| milliseconds | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| one word | 1.19 | **0.53** | 1.61 | **1.17** |
| 2 to 4 words | 1.65 | **0.66** | 2.64 | **1.27** |
| 2 to 4 words, all needed | 1.36 | **0.51** | 2.42 | **1.58** |
| while typing | 1.45 | **0.71** | 2.35 | **1.83** |
| a misspelled word | 1.59 | **0.69** | 2.65 | **1.55** |
| a whole title | 1.81 | **0.76** | 3.29 | **1.36** |
| a phrase | 0.91 | **0.35** | 1.25 | **0.88** |
| with a very common word | 1.31 | **0.56** | 2.03 | **1.81** |
| with a filter | 1.51 | **0.73** | 2.42 | **1.57** |
| sorted | 1.81 | **0.80** | 3.24 | **2.12** |
| with facet counts | 1.60 | **0.77** | 2.99 | **1.99** |
| no words: filter, sort, facets | 1.13 | **0.54** | 1.42 | **0.74** |

| loading | Meilisearch | sic |
|---|---:|---:|
| ready to search | 2.90 s | **0.33 s** |
| processor time | 8.08 s | **0.63 s** |
| most memory | 903 MB | **145 MB** |
| on disk | 159 MB | **10.8 MB** |

</details>
<!-- end -->

Runs that something else on the machine disturbed were done again, by themselves and not in turns.

These are ordinary questions. Unusual ones can still be much slower than in Meilisearch: of 1,128 random searches with many features at once on a million records, 95 of 100 took at most 0.29 s, against 0.03 s in Meilisearch, and 1 ran into sic's limit of 1.5 s, with the right answer all the same. sic c2b819ed and Meilisearch 1.60.1, 2026-12-29, medians of five runs in turns on one core, files in memory.

<!-- facet_search -->
Looking for values of a field with `/facet-search`, here for authors by what's typed of a name. sic f09f530d and Meilisearch 1.60.1, 2026-12-28, files in memory, on 16 threads, one search at a time in turns. Median in milliseconds. Both give the same replies.

| typed | 40,000 papers, Meilisearch | 40,000 papers, sic | 0.3M papers, Meilisearch | 0.3M papers, sic |
|---|---:|---:|---:|---:|
| `smith` | 0.98 | **0.77** | 1.91 | **1.52** |
| `smith j` | 1.05 | **0.81** | 1.76 | **1.27** |
| `jonhson` | 1.04 | **0.86** | 1.8 | **1.39** |
| `christopher` | 1.86 | 2.13 | 5.84 | **4.09** |
| `wang` | 0.96 | **0.5** | 2.29 | **1.64** |
| `s` | 8.91 | **4.02** | 68.5 | **20.4** |
| nothing | 43.4 | **18.7** | 453 | **35.9** |
<!-- end -->

<!-- fetch -->
Returning stored documents over HTTP, on one local connection and one request at a time: 100,000 papers with 8,716 bytes of JSON each on average. sic 0.1.0-nightly.1 and Meilisearch 1.60.1, 2026-12-29, on 4 cores with 8 GB of memory, files in memory. Medians of 5 rounds in turns. Both give the same documents, but Meilisearch changes the last digit of some long numbers.

| milliseconds | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| one paper by its ID | 0.72 | **0.26** | 1.01 | **0.37** |
| 1,000 whole papers | 261 | **21.0** | 294 | **27.6** |
| 1,000 papers, three fields of each | 4.07 | **2.31** | 4.96 | **2.86** |
<!-- end -->

### Small shops

sic nightly.26 and Meilisearch 1.60.2 searched the title, brand, colour and bullet points of [shop products](bench/shop/README.md#data). They took turns for [five rounds on GitHub](https://github.com/sickerine/sic/actions/runs/52681198354) on 30 December 2026, between 04:44 and 04:57 UTC. Each server had three processors and the client had one. The replies compared in the first round matched.

These times are in milliseconds for 100 questions sampled from what shoppers asked, with a typo added to some. Each question counts with its middle time over the five rounds.

| products | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 0.88 | **0.34** | 2.02 | **0.58** |
| 10,000 on x86-64 | 1.39 | **0.51** | 3.32 | **1.00** |
| 100,000 on x86-64 | 1.83 | **0.62** | 4.76 | **1.58** |
| 1,000 on Arm64 | 0.65 | **0.25** | 1.63 | **0.41** |
| 10,000 on Arm64 | 1.65 | **0.63** | 3.72 | **1.05** |
| 100,000 on Arm64 | 2.47 | **0.88** | 6.29 | **2.15** |

**How often sic was slower.** We also timed 1,160 searches separately, including common words, short beginnings, filters and sorting. Each server answered each search seven times in a row. We counted every search where sic's middle time was longer, even by less than 5%. The same words can occur more than once.

| products | slower on x86-64 | slower on Arm64 |
|---|---:|---:|
| 1,000 | 36 | 50 |
| 10,000 | 80 | 68 |
| 100,000 | 268 | 276 |

<details>
<summary>Two letters, common words, loading and changing a price</summary>

For the 60 most common two-letter beginnings of words in titles, sic usually answered faster. At 100,000 products its slow searches took more than twice as long on both machines. Times in milliseconds from the five rounds.

| products | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 0.94 | **0.60** | 1.18 | 1.36 |
| 10,000 on x86-64 | 0.82 | **0.51** | 0.99 | **0.96** |
| 100,000 on x86-64 | 0.65 | **0.60** | 0.70 | 1.86 |
| 1,000 on Arm64 | 0.68 | **0.46** | 0.90 | 1.04 |
| 10,000 on Arm64 | 1.05 | **0.66** | 1.20 | **1.24** |
| 100,000 on Arm64 | 1.00 | **0.91** | 1.06 | 2.75 |

Slow searches with a common word, in milliseconds. All words had to match. In the second pair the cheapest products came first. At 100,000 products sic also fell behind on slow phrase searches and while typing.

| products | Meilisearch | sic | Meilisearch, sorted | sic, sorted |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 1.49 | **0.81** | 2.54 | **1.72** |
| 10,000 on x86-64 | 1.47 | 1.80 | 2.38 | **2.25** |
| 100,000 on x86-64 | 1.99 | 2.67 | 2.94 | 3.30 |
| 1,000 on Arm64 | 1.13 | **0.61** | 2.11 | **1.16** |
| 10,000 on Arm64 | 1.72 | 2.24 | 2.76 | 3.09 |
| 100,000 on Arm64 | 2.53 | 3.90 | 3.92 | 5.33 |

Time to load all products in seconds and typical time until a search shows a new price in milliseconds.

| products | Meilisearch, load | sic, load | Meilisearch, price | sic, price |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 0.77 | **0.07** | 10.9 | **1.37** |
| 10,000 on x86-64 | 5.36 | **0.39** | 30.1 | **1.26** |
| 100,000 on x86-64 | 47.1 | **2.91** | 93.3 | **1.07** |
| 1,000 on Arm64 | 0.69 | **0.06** | 7.26 | **0.75** |
| 10,000 on Arm64 | 7.74 | **0.57** | 34.3 | **1.75** |
| 100,000 on Arm64 | 64.3 | **3.38** | 105 | **1.44** |

</details>

### Other engines, 31,944 movies

16 MB of JSON, 100 searches of each kind asked repeatedly, on 8 cores with 8 GB of memory, 26 to 29 December 2026.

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

[bench/engines.md](bench/engines.md) has the other kinds of search, the settings and what isn't the same work.

### At rest and with many clients

1,000,000 Hacker News records, each server on 6 cores with 8 GB of memory and the clients on 2 others, medians of 5 rounds in turns. These are short titles, so the answers a second can't be compared with those of the 10.3 million papers above, searched on 8 cores. *At rest* is a server that has loaded them, answered one search and waits. Its memory is what only it has, without files that the system keeps in memory. Most of Elasticsearch's is the 2 GB heap that it was given, which it takes whole when it starts.

<!-- load -->
sic c9d9038f, Meilisearch 1.60.1 and Elasticsearch 9.5.5, 2026-12-28.

| sic takes | than Meilisearch | than Elasticsearch |
|---|---:|---:|
| memory at rest | **6.2× less** | **549× less** |
| memory at rest right after loading 1M records | **1.6× less** | **12× less** |
| processor time at rest, a minute | **nothing** | **nothing** |
| size of the program | **8.6× smaller** | **36× smaller** |
| start to first answer | **12× faster** | **1,329× faster** |
| the same, nothing in memory | **3.8× faster** | **289× faster** |
| 4,000 silent connections | **8.3× less** | **5.8× less** |

| sic answers a second | than Meilisearch | than Elasticsearch |
|---|---:|---:|
| 1 client | **2.7× more** | **3.7× more** |
| 4 clients | **2.6× more** | **3.4× more** |
| 16 clients | **3.5× more** | **3.7× more** |
| 64 clients | **3.8× more** | **3.0× more** |
| 256 clients | **4.1× more** | **3.0× more** |
| 4,000 clients | **5.4× more** | **2.8× more** |
| 256 clients, words as spelled | **8.6× more** | **3.6× more** |

<details>
<summary>All numbers</summary>

|  | Meilisearch | Elasticsearch | sic |
|---|---:|---:|---:|
| memory at rest | 29.5 MB | 2,606 MB | **4.75 MB** |
| memory at rest right after loading 1M records | 360 MB | 2,780 MB | **224 MB** |
| processor time at rest, a minute | 73.1 ms | 573 ms | **0.0 ms** |
| size of the program | 356 MB | 1,503 MB | **41.6 MB** |
| start to first answer | 120 ms | 13,294 ms | **10.0 ms** |
| the same, nothing in memory | 218 ms | 16,487 ms | **57.0 ms** |
| 4,000 silent connections | 54.7 MB | 38.6 MB | **6.62 MB** |

| answers a second | Meilisearch | Elasticsearch | sic |
|---|---:|---:|---:|
| 1 client | 885 | 643 | **2,379** |
| 4 clients | 3,414 | 2,644 | **9,001** |
| 16 clients | 7,817 | 7,450 | **27,340** |
| 64 clients | 7,281 | 9,121 | **27,575** |
| 256 clients | 6,490 | 8,925 | **26,517** |
| 4,000 clients | 4,713 | 9,102 | **25,364** |
| 256 clients, words as spelled | 5,800 | 13,795 | **50,157** |

| a slow answer, ms | Meilisearch | Elasticsearch | sic |
|---|---:|---:|---:|
| 1 client | 1.59 | 2.78 | **0.9** |
| 4 clients | 1.64 | 2.76 | **0.94** |
| 16 clients | 3.09 | 4.31 | **1.16** |
| 64 clients | 10.2 | 13.1 | **2.99** |
| 256 clients | 42.3 | 36.0 | **10.7** |
| 4,000 clients | 863 | 467 | **163** |

</details>
<!-- end -->

sic is ahead in every row, but right after loading it holds 47 times as much memory as after a fresh start. That's still too much.

Starting times differ from the older ones in [bench/engines.md](bench/engines.md): the clock now starts with the program instead of the script's own preparations, and stops at the first search that finds something in 1,000,000 records, not at the first sign of life with 31,944.

After a crash sic reads from its log which prices and other numbers changed. In a shop with 2 million products and the longest log, 279,000 changes, the first search by price then took 119 ms instead of 62 ms, once.

[bench/load.md](bench/load.md) says how it was measured and how to repeat it.

## How good the answers are

Public sets of questions with documents that people judged, asked of the real servers. nDCG@10 goes from 0 to 100 and is 100 if the best documents come first. **Bold** is where no other is more than a point better. 27 and 28 December 2026.

<!-- retrieval -->
sic 3d6367af, Meilisearch 1.60.1 and Elasticsearch 9.5.5.

| nDCG@10, mean of 8 sets | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| words, with the defaults | 17.5 | 17.5 | 41.0 |
| words, set up for questions | **43.2** | 22.3 | 42.6 |
| by meaning | **52.4** | 52.3 | 52.1 |
| words and meaning | **53.2** | 52.3 | 52.9 |

<details>
<summary>Every set</summary>

| words, with the defaults | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| scifact | 37.7 | 37.7 | 66.1 |
| nfcorpus | 25.7 | 25.7 | 30.7 |
| scidocs | 4.7 | 4.7 | 14.9 |
| litsearch | 1.1 | 1.1 | 39.9 |
| trec-covid | 18.8 | 18.8 | 59.4 |
| fiqa | 6.3 | 6.3 | 23.9 |
| arguana | 15.1 | 15.1 | 45.8 |
| cqadupstack-gaming | 30.3 | 30.3 | 47.1 |

| words, set up for questions | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| scifact | **68.8** | 46.7 | 68.3 |
| nfcorpus | **32.4** | 26.9 | 32.2 |
| scidocs | **15.5** | 8.6 | 15.5 |
| litsearch | **42.4** | 3.7 | 41.1 |
| trec-covid | **65.5** | 23.6 | 61.4 |
| fiqa | **25.2** | 11.6 | 25.4 |
| arguana | **47.8** | 19.6 | 48.3 |
| cqadupstack-gaming | 47.7 | 37.6 | 49.1 |

| by meaning | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| scifact | **70.6** | 70.6 | 70.4 |
| nfcorpus | **36.6** | 36.6 | 36.6 |
| scidocs | **19.8** | 19.8 | 19.8 |
| litsearch | **50.3** | 50.2 | 50.0 |
| trec-covid | **82.0** | 82.0 | 82.1 |
| fiqa | **39.2** | 38.8 | 38.0 |
| arguana | **59.8** | 59.8 | 59.8 |
| cqadupstack-gaming | **60.7** | 60.6 | 60.3 |

| words and meaning | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| scifact | **72.1** | 70.6 | 72.7 |
| nfcorpus | **37.5** | 36.6 | 37.8 |
| scidocs | **19.8** | 19.8 | 19.9 |
| litsearch | **52.1** | 50.2 | 52.3 |
| trec-covid | **83.9** | 82.0 | 83.8 |
| fiqa | **39.3** | 38.8 | 39.1 |
| arguana | **60.1** | 59.8 | 56.1 |
| cqadupstack-gaming | **60.4** | 60.6 | 61.3 |

</details>
<!-- end -->

- `/search` ranks like Meilisearch: every question got the same documents in the same order. That's made for a few words. For whole questions Elasticsearch's defaults are far better.
- `/ask` is made for questions. It's experimental and off by default, and stands behind sic's numbers for *set up for questions* and for *words and meaning*.
- With words set up for questions sic loses one set, cqadupstack-gaming, questions of a forum for players, by 1.4 points.
- With its [own model](#search-by-meaning-without-a-service) instead of vectors made outside, sic gets 51.3 by meaning and 52.2 mixed, about a point less.
- All three got the same vectors, turned by chance so that Elasticsearch's one-bit codes can do their best. That changes no distance. Elasticsearch's own way of joining two rankings needs a paid licence, so its scores are added.

[bench/retrieval.md](bench/retrieval.md) has Quickwit and Typesense too, the settings, how the weights were chosen and more numbers.

## Search by meaning without a service

An embedder can run inside sic. For an index where every document has a `title` and an `abstract`, send these settings with `PATCH /indexes/{uid}/settings`.

```json
{"embedders": {"mine": {"source": "builtIn", "documentTemplate": "{{doc.title}} {{doc.abstract}}", "documentTemplateMaxBytes": 2000}}}
```

Once the task succeeds, send a search to `POST /indexes/{uid}/search` as in Meilisearch.

```json
{"q": "heart failure", "hybrid": {"embedder": "mine", "semanticRatio": 0.5}}
```

Only sic has the `builtIn` source. Set `"model": "multilingual"` beside `"source"` for the second model.

| `model` | runs | for | licence | file |
|---|---|---|---|---|
| `english`, if none is given | [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) | English | Apache 2.0 | 27 MB |
| `multilingual` | [bekko-embedding-v1-a8m](https://huggingface.co/hotchpotch/bekko-embedding-v1-a8m) | many languages | MIT | 129 MB |

The first index that names a model fetches it from the Hugging Face Hub into the folder `models` of the database. After that nothing leaves the computer. Until then, nothing is fetched, kept or shown.

What to expect, with titles and abstracts of papers in English. In brackets: how many times as much as without a model.

| | without | `english` | `multilingual` |
|---|---|---|---|
| 1,000 abstracts on one core | 0.43 s | 54 s (130×) | 42 s (99×) |
| 1,000 abstracts on eight cores | 0.06 s | 7.6 s (130×) | 5.0 s (82×) |
| a question | 0.7 ms | 7.5 ms (11×) | 6.0 ms (9×) |
| a question, nothing in memory yet | 7.1 ms | 49 ms (7×) | 67 ms (9×) |
| more on disk per document | | 200 bytes | 200 bytes |
| nDCG@10, words alone | 17.3 | | |
| nDCG@10, `semanticRatio` 0.5 | | 42.0 (2.4×) | 40.5 (2.3×) |
| nDCG@10, by meaning alone | | 44.2 (2.6×) | 42.0 (2.4×) |

- sic nightly.1 on 29 December 2026, the program that runs on any x86-64 processor with AVX2, on Zen 5 with other work going on. Loading on one core: medians of ten runs over 150 abstracts, from 51 to 61 s with `english` and from 36 to 56 s with `multilingual`. On eight cores: medians of five runs over 1,000 abstracts, from 7.2 to 7.9 s and from 4.8 to 5.3 s. Without a model a load is so short that the factors are rough. A question has `semanticRatio` 0.5: the median of 100, and of 15 with nothing in memory. With a model a document takes 185 to 223 bytes more, depending on the set.
- [Built for AVX-512](CONTRIBUTING.md), it makes the same vectors in less time: 1,000 abstracts took 19 s with `english` and 13 s with `multilingual` on one core, and 4.5 and 2.0 s on eight. That was on 27 December with 38d36f27, a trial build, as were the times in the next line.
- The abstracts have about 310 tokens (pieces of words), and the time grows with the length: on one core a text of 32, 128 and 512 tokens took 5, 21 and 97 ms with `english`, and 4, 14 and 64 ms with `multilingual`.
- `documentTemplateMaxBytes` is 400 unless you set it, as in Meilisearch: about 100 tokens, so a third of the time, and most of an abstract isn't read. `english` reads at most 512 tokens and `multilingual` 8,192.
- Of the 200 bytes, 72 are read to find documents and 100 more for the best 200 of them. The rest is overhead.
- nDCG@10 goes from 0 to 100 and is the mean over four public sets of questions with judged papers. The words are ranked by Meilisearch's rules, which want most words of a question to be there. [embed/quality.md](embed/quality.md) has every set, other languages and larger collections.
- In other languages than English use `multilingual`: `english` finds next to nothing in many of them.
- A search reads the 196,608 vectors that promise most, wherever they are in the index, 20 to 30 MB. With fewer documents it reads all of them.

Vectors that you send, or that any other embedder makes, are compared with every question as long as at most 65,536 documents may be found. With more, sic looks in lists for those that may be the nearest and compares only these, so the nearest are found approximately, as in Meilisearch: of the true nearest 20 among a million, sic finds 99% in 5 ms. Meilisearch finds 66% in 10 ms as it comes, and 95% in 143 ms if it's asked for 1,000 hits, the only way to make it look further (28 December 2026, sic's version not recorded; [how that was measured](conformance/vector/clients.md)).

## Licence

sic is under the [GNU Affero General Public License](LICENSE), version 3 only (`AGPL-3.0-only`). Its source is in [this repository](https://github.com/sickerine/sic). Whoever lets others use a changed sic over a network has to offer them the source of the changed one. Versions up to 0.1.0-nightly.22 were published under the [MIT licence](NOTICE-MIT.md) and stay under it. The word lists, the tables of characters and some other parts come from others and keep their own licences: see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
