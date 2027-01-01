# sic and Meilisearch

Papers, Hacker News and movies on one machine, then small shops on GitHub's. Texts in Chinese, Japanese, Korean, Thai and German have [a page of their own](languages.md). **Bold** is where sic is better or level, which means at most 5% behind.

## Three sets of records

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

These are ordinary questions. Unusual ones can still be much slower than in Meilisearch: of 1,128 random searches with many features at once on a million records, 95 of 100 took at most 0.10 s, against 0.02 s in Meilisearch, and none came near sic's limit of 1.5 s. sic nightly.36 and Meilisearch 1.60.1, 2027-01-01, medians of five runs in turns on one core, files in memory. The three dearest, 0.25 to 0.30 s each, are multi-searches of three or four queries, with up to 13 short, common words or beginnings such as *t*, *ma* and *tan*, some with the `frequency` or `last` strategy: sic spends 42 to 62% of their time reading the lists of those words' places block by block, and a quarter to a third comparing the places for proximity.

### 100,000 papers again, with nightly.27

sic nightly.27 and Meilisearch 1.60.2, 30 December 2026, on 4 cores with 8 GB of memory, five pairs in turns, the same papers and script as the table above. The numbers are in [meilisearch_papers.json](meilisearch_papers.json).

| 100,000 papers | Meilisearch | sic | sic is |
|---|---:|---:|---:|
| a typical search for 2 to 4 words | 3.57 ms | 1.32 ms | **2.7× faster** |
| ready to search | 17.7 s | 2.1 s | **8.4× faster** |
| processor time to load | 51.8 s | 6.2 s | **8.4× less** |
| most memory while loading | 4,556 MB | 330 MB | **14× less** |
| on disk | 1,609 MB | 58.8 MB | **27× smaller** |

## Values of a field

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

## Stored documents

<!-- fetch -->
Returning stored documents over HTTP, on one local connection and one request at a time: 100,000 papers with 8,716 bytes of JSON each on average. sic 0.1.0-nightly.1 and Meilisearch 1.60.1, 2026-12-29, on 4 cores with 8 GB of memory, files in memory. Medians of 5 rounds in turns. Both give the same documents, but Meilisearch changes the last digit of some long numbers.

| milliseconds | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| one paper by its ID | 0.72 | **0.26** | 1.01 | **0.37** |
| 1,000 whole papers | 261 | **21.0** | 294 | **27.6** |
| 1,000 papers, three fields of each | 4.07 | **2.31** | 4.96 | **2.86** |
<!-- end -->

## A dump

A dump of 1 million papers took sic 25 s, 0.4 GB of memory of its own and at most 1.3 GB of disk, and Meilisearch 187 s, 5.3 GB and 24 GB (medians of three). [How to move](../server/README.md#moving-from-meilisearch).

## Small shops

sic nightly.36 and Meilisearch 1.60.2 searched the title, brand, colour and bullet points of [shop products](shop/README.md#data). They took turns for [five rounds on GitHub](https://github.com/sickerine/sic/actions/runs/53091231877) on 1 January 2027, on x86-64 and on Arm64 machines with four processors. Each server had three of them and the client had one.

GitHub's machines have a helper that reads how much memory the largest processes use, once a second, also while we time. Here that's mostly Meilisearch. [One more such reader](https://github.com/sickerine/sic/actions/runs/53071171464) made its median at most 1.1% slower and its answers a second at most 1.2% fewer, its p99 3.7% slower in one of four cases. For sic it was 0.5%, 0.3% and 2.5%. So the times on this page that come from GitHub are left as they are.

These times are in milliseconds for 100 questions sampled from what shoppers asked, with a typo added to some. Each question counts with its middle time over the five rounds.

| products | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 1.16 | **0.39** | 2.71 | **0.60** |
| 10,000 on x86-64 | 1.73 | **0.56** | 3.98 | **0.96** |
| 100,000 on x86-64 | 2.32 | **0.70** | 5.89 | **1.71** |
| 1,000 on Arm64 | 1.05 | **0.38** | 2.30 | **0.55** |
| 10,000 on Arm64 | 1.56 | **0.52** | 3.62 | **0.84** |
| 100,000 on Arm64 | 2.50 | **0.77** | 6.28 | **1.83** |

**A whole shop page and changes.** A shop page here has no words, only a filter on stock and price, 20 products, three facets, highlights and a cropped text. A change is sent and then searched for again and again until a search shows it: a new price of one product, or a new product with a word of its own. Typical times in milliseconds.

| products | Meilisearch, page | sic, page | Meilisearch, new price | sic, new price |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 4.57 | **0.72** | 15.9 | **1.01** |
| 10,000 on x86-64 | 3.97 | **0.74** | 44.9 | **1.27** |
| 100,000 on x86-64 | 3.44 | **0.87** | 105 | **0.97** |
| 1,000 on Arm64 | 4.01 | **0.67** | 11.6 | **1.00** |
| 10,000 on Arm64 | 3.68 | **0.73** | 31.1 | **1.06** |
| 100,000 on Arm64 | 3.91 | **1.10** | 106 | **1.12** |

A new product took Meilisearch 116 ms until it could be found among 10,000 products on x86-64, and sic 1.34 ms. Among 100,000 it was 383 and 1.04 ms.

**How often sic was slower.** We also timed 1,160 searches separately, including common words, short beginnings, filters and sorting. Each server answered each search seven times in a row. We counted every search where sic's middle time was longer, even by less than 5%. The same words can occur more than once.

| products | slower on x86-64 | slower on Arm64 |
|---|---:|---:|
| 1,000 | 0 | 0 |
| 10,000 | 21 | 8 |
| 100,000 | 170 | 173 |

<details>
<summary>Two letters, common words and loading</summary>

For the 60 most common two-letter beginnings of words in titles, sic usually answered faster. At 100,000 products its slow searches took more than twice as long on both machines. Times in milliseconds from the five rounds.

| products | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 1.17 | **0.47** | 1.52 | **0.74** |
| 10,000 on x86-64 | 1.08 | **0.61** | 1.26 | **1.18** |
| 100,000 on x86-64 | 0.86 | **0.70** | 0.94 | 2.04 |
| 1,000 on Arm64 | 1.06 | **0.44** | 1.41 | **0.66** |
| 10,000 on Arm64 | 1.01 | **0.57** | 1.14 | **0.95** |
| 100,000 on Arm64 | 1.01 | **0.82** | 1.07 | 2.38 |

Slow searches with a common word, in milliseconds. All words had to match. In the second pair the cheapest products came first. At 100,000 products on Arm64 sic was 7% slower in the first pair.

| products | Meilisearch | sic | Meilisearch, sorted | sic, sorted |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 1.90 | **0.79** | 3.54 | **0.81** |
| 10,000 on x86-64 | 2.26 | **1.02** | 2.99 | **1.58** |
| 100,000 on x86-64 | 2.40 | **2.25** | 3.55 | **2.69** |
| 1,000 on Arm64 | 1.72 | **0.72** | 3.03 | **0.73** |
| 10,000 on Arm64 | 1.70 | **0.91** | 2.64 | **1.50** |
| 100,000 on Arm64 | 2.52 | 2.70 | 3.95 | **2.82** |

Time to load all products, in seconds.

| products | Meilisearch, x86-64 | sic, x86-64 | Meilisearch, Arm64 | sic, Arm64 |
|---|---:|---:|---:|---:|
| 1,000 | 1.09 | **0.08** | 0.93 | **0.07** |
| 10,000 | 7.40 | **0.45** | 6.97 | **0.43** |
| 100,000 | 52.5 | **2.42** | 64.3 | **3.00** |

</details>

## Ten thousand shops in one server

10,000 indexes in one server, each a shop of 1,000 short products, and then 10,000 of 100. sic nightly.36 and Meilisearch 1.60.2 took turns for [five rounds on GitHub](https://github.com/sickerine/sic/actions/runs/53091231877) on machines with four processors, 1 January 2027. Both took everything: neither ran out of open files, mappings, memory or disk.

| 10,000 shops of 1,000 products | Meilisearch | sic | sic is |
|---|---:|---:|---:|
| the first search in a shop after a start | 1.08 ms | 0.53 ms | **2.1× faster** |
| the same search again | 0.75 ms | 0.27 ms | **2.8× faster** |
| a new setting in every shop | 22.4 s | 4.41 s | **5.1× faster** |
| on disk, a shop, right after loading | 836 KiB | 545 KiB | **1.5× smaller** |
| start until it answers, right after loading | 23 ms | 1,108 ms | 49× slower |
| start until it answers, after the new settings | 23 ms | 156 ms | 6.8× slower |

| 10,000 shops of 100 products | Meilisearch | sic | sic is |
|---|---:|---:|---:|
| the first search in a shop after a start | 0.99 ms | 0.28 ms | **3.5× faster** |
| a new setting in every shop | 22.3 s | 4.10 s | **5.4× faster** |
| start until it answers, right after loading | 22 ms | 155 ms | 7.1× slower |
| start until it answers, after the new settings | 21 ms | 97 ms | 4.7× slower |

A search asks for one word and returns 20 whole products, in every shop once, in shuffled order, the middle of all. The new setting is other displayed fields, sent to one shop after the other, each waiting for the one before. A start is timed from starting the program until `/health` says it's available, the middle of five rounds. sic was stopped right after the loads and right after the settings.

**Why sic starts slowly here.** At a start sic reads its whole log and checks every record in it. The log keeps what each index committed, up to 4 MiB of it, until a pause lets sic make the index safe by itself and write the log anew. Here it was stopped before that: right after loading the log had 3.49 GB, after the settings 330 to 440 MB, and the time follows that size. Meilisearch opens its files without reading them.
