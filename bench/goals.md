# Where sic stands, and what's still to go

27 to 31 December 2026. Papers are works of OpenAlex with title, abstract, authors and more.

## Small and fast

| Small and fast, 10.3 million papers | now | goal | still to go |
|---|---:|---:|---:|
| on disk per paper | 539 bytes | 400 bytes | 1.3× smaller |
| a typical search | 11 ms | 3 ms | 3.6× faster |
| a slow search¹ | 54 ms | 15 ms | 3.6× faster |
| a typical search, nothing in memory | 41 ms | 25 ms | 1.6× faster |
| 16 clients at once | 2,085 a second | 5,000 a second | 2.4× more |
| processor time to load them³ | 1,055 s | 700 s | 1.5× less |
| a typical search after deleting 1.7%² | 9% slower | 10% slower at most | reached |
| a question to `/ask` after deleting 1.7%² | 14% slower | 10% slower at most | 1.04× faster |

- ¹ 95 of 100 take less. These are searches asked for the first time, on one core.
- ² Processor time, against the same papers with none deleted. Of twelve kinds of search ten are at most 10% slower. `/ask` is in the next row, and exact words are 17% slower in the middle but 2% on average. For both rows hundreds of questions were asked once each, of a server started anew for every hundred or so, which is the harder case: asked again, a question to `/ask` costs 1% more.
- ³ On 8 cores with 16 threads, sent as 100 uploads of 103,000 papers, one after another.

## Ahead of Elasticsearch in every row

In [the race on 10.3 million papers](elasticsearch.md) sic isn't ahead everywhere yet. The goal is to win every row, also where Elasticsearch has the easier job, with the same answers as today:

| Files in memory, typical / slow | Elasticsearch | sic | goal |
|---|---:|---:|---:|
| by default | 3.48 / 8.84 ms | 5.55 / 20.9 ms | 1 / 3 ms |
| all words, typos allowed | 6.48 / 37.2 ms | 6.20 / 30.5 ms | 1 / 5 ms |
| all words, as spelled | 1.73 / 4.46 ms | 1.59 / 13.1 ms | 1 / 2 ms |
| the same with a filter | 0.89 / 5.45 ms | 1.26 / 9.42 ms | 0.3 / 2 ms |

| Answers a second, 16 at once | Elasticsearch | sic | goal |
|---|---:|---:|---:|
| by default | 4,023 | 2,085 | 20,000 |
| all words, as spelled | 6,940 | 3,898 | 25,000 |
| the same with a filter | 8,286 | 5,369 | 30,000 |

With nothing in memory the goal by default is 10 ms typically and 15 ms for a slow one, instead of 40.8 and 96.3. The numbers are those of 0.1.0-nightly.23 and Elasticsearch 9.5.5.

## All of OpenAlex

| All of OpenAlex on a small machine | now | goal | still to go |
|---|---:|---:|---:|
| papers in one index | 465 million | 465 million | reached |
| short searches over 50 ms, files in memory | 41 of 74 | none | 41 of 74 |
| the longest of them | 1,568 ms | 50 ms | 31× faster |
| the first search after a start, in the middle | 1,521 ms | 100 ms | 15× faster |
| the longest of those | 4,736 ms | 250 ms | 19× faster |

All 464,765,468 papers, with all their fields, are in one index. They take 595.8 bytes each, 277 GB on the disk together. Loading took 5.9 hours in two parts, on 8 cores and with 1.6 GB of memory. [What it took, and what's slow](all-of-openalex.md)

**What's still to go is speed:**

- **With the files in memory** a short search takes 84 ms in the middle, on 4 cores, and each should take less than 50. These 74 searches were made for shops, from the names of products. We still have to measure with words that people look for among papers. The hardest search we tried took 18.9 s.
- **The first search after a start,** with nothing in memory, takes far too long. We tried it with ten short questions, on 13 cores.
- **The machine isn't small enough yet.** [The aim](../DESIGN.md#what-it-has-to-do) is about 4 cores and 8 to 16 GB of memory. These papers were loaded on 8 cores with 24 GB and searched with 48 GB. We haven't tried less.
- **Loading them in one go** hasn't been done yet either. [A fifth of the papers](load.md#93-million-papers) took 53 minutes, on 16 cores.

## 100 million papers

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

## Which sic was measured

On disk per paper and processor time to load: nightly.27. A typical and a slow search, and after deleting: c9d9038f. A typical search with nothing in memory and 16 clients at once: 0.1.0-nightly.23. All of OpenAlex: loaded with nightly.30 and a84aab925, searched with 93407ca1, a build between nightly.30 and nightly.31. 93 million papers: nightly.29. 100 million papers: nightly.16, on an AMD EPYC 7313 shared with others.
