# sic and Meilisearch

Papers, Hacker News and movies on one machine, then small shops on GitHub's. Texts in Chinese, Japanese, Korean, Thai and German have [a page of their own](languages.md). **Bold** is where sic is better or level, which means at most 5% behind.

## Three sets of records

<!-- meilisearch -->
sic nightly.38 and Meilisearch 1.60.2, 2027-01-01, on 4 cores with 8 GB of memory. Medians of 5 rounds in turns.

| sic answers a typical search | papers | Hacker News | movies |
|---|---:|---:|---:|
| one word | **3.5× faster** | **2.9× faster** | **2.8× faster** |
| 2 to 4 words | **3.8× faster** | **3.1× faster** | **3.1× faster** |
| 2 to 4 words, all needed | **4.3× faster** | **3.6× faster** | **3.0× faster** |
| while typing | **3.0× faster** | **2.8× faster** | **2.6× faster** |
| a misspelled word | **3.8× faster** | **3.2× faster** | **3.0× faster** |
| a whole title | **5.8× faster** | **4.9× faster** | **4.0× faster** |
| a phrase | **3.4× faster** | **2.9× faster** | **3.0× faster** |
| with a very common word | **3.1× faster** | **3.6× faster** | **2.9× faster** |
| with a filter | **3.1× faster** | **1.6× faster** | **2.4× faster** |
| sorted | **2.9× faster** | **2.5× faster** | **3.1× faster** |
| with facet counts | **2.8× faster** | **1.8× faster** | **2.6× faster** |
| no words: filter, sort, facets | **6.0× faster** | **3.6× faster** | **2.9× faster** |

| sic loads | papers | Hacker News | movies |
|---|---:|---:|---:|
| ready to search | **8.4× faster** | **3.4× faster** | **13× faster** |
| processor time | **8.5× less** | **2.3× less** | **14× less** |
| most memory | **14× less** | **5.8× less** | **6.3× less** |
| on disk | **27× smaller** | **8.2× smaller** | **15× smaller** |

Processor time, memory and disk are taken when a server has nothing left to do. sic then still merged for 0.3 s with papers and 0.4 s with Hacker News, which isn't counted in its time to be ready. Meilisearch was busy for 0.1 s with papers.

Typical is the middle one of 200 searches. sic is faster there in 36 of 36 cases, and in 36 for the slow ones (95 of 100 searches take less).

These times are of sic's own order, which it has by default. It also ran each round with `--search-mode=meilisearch`, which keeps Meilisearch's order. Of the 27 kinds of search and sets where the order can matter, a typical search took more than 5% more or less there in 7: 2 to 4 words among papers, 0.96 ms in Meilisearch's order and 0.88 in sic's; a misspelled word among papers, 0.96 ms in Meilisearch's order and 0.89 in sic's; a whole title among papers, 1.24 ms in Meilisearch's order and 0.84 in sic's; a whole title among Hacker News, 0.61 ms in Meilisearch's order and 0.38 in sic's; with a filter among Hacker News, 0.35 ms in Meilisearch's order and 0.47 in sic's; with facet counts among Hacker News, 0.79 ms in Meilisearch's order and 1.00 in sic's; a whole title among movies, 0.49 ms in Meilisearch's order and 0.40 in sic's. In that order it found the same documents in the same order as Meilisearch in every search.

<details>
<summary>All numbers for papers: 100,000 records, 872 MB of JSON</summary>

| milliseconds | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| one word | 2.73 | **0.79** | 4.31 | **1.61** |
| 2 to 4 words | 3.36 | **0.88** | 5.90 | **1.89** |
| 2 to 4 words, all needed | 2.28 | **0.54** | 5.12 | **1.76** |
| while typing | 3.06 | **1.01** | 5.53 | **2.48** |
| a misspelled word | 3.39 | **0.89** | 5.81 | **1.93** |
| a whole title | 4.89 | **0.84** | 8.34 | **1.38** |
| a phrase | 1.10 | **0.32** | 3.10 | **1.48** |
| with a very common word | 2.93 | **0.96** | 4.55 | **2.61** |
| with a filter | 3.90 | **1.28** | 6.05 | **2.72** |
| sorted | 3.79 | **1.32** | 6.28 | **3.85** |
| with facet counts | 3.48 | **1.24** | 6.23 | **3.24** |
| no words: filter, sort, facets | 7.07 | **1.18** | 9.27 | **1.53** |

| loading | Meilisearch | sic |
|---|---:|---:|
| ready to search | 17.4 s | **2.07 s** |
| processor time | 51.0 s | **6.01 s** |
| most memory | 4,563 MB | **330 MB** |
| on disk | 1,610 MB | **59.9 MB** |

</details>

<details>
<summary>All numbers for Hacker News: 1,000,000 records, 460 MB of JSON</summary>

| milliseconds | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| one word | 1.10 | **0.38** | 2.64 | **0.69** |
| 2 to 4 words | 1.37 | **0.44** | 2.32 | **0.69** |
| 2 to 4 words, all needed | 1.04 | **0.29** | 1.54 | **0.69** |
| while typing | 1.33 | **0.47** | 2.42 | **1.30** |
| a misspelled word | 1.29 | **0.41** | 2.03 | **0.67** |
| a whole title | 1.84 | **0.38** | 3.09 | **0.58** |
| a phrase | 0.77 | **0.27** | 1.08 | **0.45** |
| with a very common word | 1.45 | **0.40** | 2.93 | **0.89** |
| with a filter | 0.77 | **0.47** | 1.12 | **1.05** |
| sorted | 1.65 | **0.66** | 2.56 | **1.62** |
| with facet counts | 1.83 | **1.00** | 3.35 | **1.61** |
| no words: filter, sort, facets | 1.53 | **0.42** | 2.37 | **0.76** |

| loading | Meilisearch | sic |
|---|---:|---:|
| ready to search | 6.44 s | **1.87 s** |
| processor time | 20.4 s | **8.84 s** |
| most memory | 2,919 MB | **504 MB** |
| on disk | 1,171 MB | **142 MB** |

</details>

<details>
<summary>All numbers for movies: 31,944 records, 16.2 MB of JSON</summary>

| milliseconds | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| one word | 0.99 | **0.36** | 1.35 | **0.58** |
| 2 to 4 words | 1.37 | **0.45** | 2.27 | **0.77** |
| 2 to 4 words, all needed | 1.13 | **0.38** | 2.11 | **1.05** |
| while typing | 1.21 | **0.47** | 2.05 | **1.10** |
| a misspelled word | 1.27 | **0.42** | 2.02 | **0.88** |
| a whole title | 1.60 | **0.40** | 2.75 | **0.57** |
| a phrase | 0.75 | **0.25** | 1.05 | **0.59** |
| with a very common word | 1.12 | **0.39** | 1.74 | **1.17** |
| with a filter | 1.23 | **0.52** | 2.10 | **1.04** |
| sorted | 1.52 | **0.49** | 2.53 | **1.19** |
| with facet counts | 1.30 | **0.49** | 2.36 | **1.01** |
| no words: filter, sort, facets | 0.96 | **0.33** | 1.30 | **0.42** |

| loading | Meilisearch | sic |
|---|---:|---:|
| ready to search | 2.19 s | **0.17 s** |
| processor time | 6.32 s | **0.44 s** |
| most memory | 904 MB | **143 MB** |
| on disk | 158 MB | **10.9 MB** |

</details>
<!-- end -->

Runs that something else on the machine disturbed were done again, by themselves and not in turns.

These are ordinary questions. Unusual ones can still be much slower than in Meilisearch: of 1,128 random searches with many features at once on a million records, 95 of 100 took at most 0.10 s, against 0.02 s in Meilisearch, and none came near sic's limit of 1.5 s. sic nightly.36 and Meilisearch 1.60.1, 2027-01-01, medians of five runs in turns on one core, files in memory. The three dearest, 0.25 to 0.30 s each, are multi-searches of three or four queries, with up to 13 short, common words or beginnings such as *t*, *ma* and *tan*, some with the `frequency` or `last` strategy: sic spends 42 to 62% of their time reading the lists of those words' places block by block, and a quarter to a third comparing the places for proximity.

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

sic nightly.38 and Meilisearch 1.60.2 searched the title, brand, colour and bullet points of [shop products](shop/README.md#data). They took turns for [five rounds on GitHub](https://github.com/sickerine/sic/actions/runs/53183150716) on 1 January 2027, on x86-64 and on Arm64 machines with four processors. Each server had three of them and the client had one.

The times are of sic's own order, which people get by default. In each round sic also ran with `--search-mode=meilisearch`, and in that order all 2,760 of its replies on each machine and size were the same as Meilisearch's. There a typical shopper's question took 8 to 9% less time among 1,000 products, and 11 to 27% more among 100,000, where the slow ones took 1.9 times as long, as did the slow searches for whole titles 1.5 to 1.6 times and for misspelled words 1.3 times. Among 10,000 products a typical one took 6% less on x86-64 and was within 5% on Arm64, and the slow ones took 11 to 16% more. Pages of 20 with facets, highlights and a crop, asked as one types, took 17 to 25% less in Meilisearch's order at every size, and 100 hits at once less than half among 1,000 products. Shop pages, prices, two letters and the searches below with all words or sorted don't depend on the order.

GitHub's machines have a helper that reads how much memory the largest processes use, once a second, also while we time. Here that's mostly Meilisearch. [One more such reader](https://github.com/sickerine/sic/actions/runs/53071171464) made its median at most 1.1% slower and its answers a second at most 1.2% fewer, its p99 3.7% slower in one of four cases. For sic it was 0.5%, 0.3% and 2.5%. So the times on this page that come from GitHub are left as they are.

These times are in milliseconds for 100 questions sampled from what shoppers asked, with a typo added to some. Each question counts with its middle time over the five rounds.

| products | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 0.95 | **0.35** | 2.22 | **0.60** |
| 10,000 on x86-64 | 1.34 | **0.45** | 3.15 | **0.65** |
| 100,000 on x86-64 | 2.29 | **0.57** | 5.91 | **0.90** |
| 1,000 on Arm64 | 1.06 | **0.41** | 2.32 | **0.66** |
| 10,000 on Arm64 | 1.61 | **0.54** | 3.62 | **0.74** |
| 100,000 on Arm64 | 2.46 | **0.66** | 6.19 | **0.96** |

**A whole shop page and changes.** A shop page here has no words, only a filter on stock and price, 20 products, three facets, highlights and a cropped text. A change is sent and then searched for again and again until a search shows it: a new price of one product, or a new product with a word of its own. Typical times in milliseconds.

| products | Meilisearch, page | sic, page | Meilisearch, new price | sic, new price |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 3.63 | **0.57** | 21.6 | **1.05** |
| 10,000 on x86-64 | 2.92 | **0.56** | 31.5 | **0.85** |
| 100,000 on x86-64 | 3.40 | **0.86** | 104 | **0.99** |
| 1,000 on Arm64 | 4.02 | **0.67** | 12.1 | **1.04** |
| 10,000 on Arm64 | 3.70 | **0.73** | 32.5 | **1.09** |
| 100,000 on Arm64 | 3.85 | **1.10** | 104 | **0.89** |

A new product took Meilisearch 106 ms until it could be found among 10,000 products on x86-64, and sic 0.86 ms. Among 100,000 it was 389 and 1.04 ms.

**How often sic was slower.** We also timed 1,160 searches separately, including common words, short beginnings, filters and sorting. Each server answered each search seven times in a row. We counted every search where sic's middle time was longer, even by less than 5%. The same words can occur more than once. sic ran in its own order here.

| products | slower on x86-64 | slower on Arm64 |
|---|---:|---:|
| 1,000 | 4 | 4 |
| 10,000 | 11 | 10 |
| 100,000 | 180 | 182 |

<details>
<summary>Two letters, common words and loading</summary>

For the 60 most common two-letter beginnings of words in titles, sic usually answered faster. At 100,000 products its slow searches took more than twice as long on both machines. Times in milliseconds from the five rounds.

| products | Meilisearch, typical | sic, typical | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 0.98 | **0.39** | 1.26 | **0.60** |
| 10,000 on x86-64 | 0.87 | **0.48** | 1.32 | **0.82** |
| 100,000 on x86-64 | 0.84 | **0.69** | 0.92 | 2.03 |
| 1,000 on Arm64 | 1.07 | **0.44** | 1.40 | **0.69** |
| 10,000 on Arm64 | 1.03 | **0.59** | 1.18 | **0.97** |
| 100,000 on Arm64 | 0.98 | **0.80** | 1.05 | 2.37 |

Slow searches with a common word, in milliseconds. All words had to match. In the second pair the cheapest products came first. At 100,000 products on Arm64 sic was level in the first pair.

| products | Meilisearch | sic | Meilisearch, sorted | sic, sorted |
|---|---:|---:|---:|---:|
| 1,000 on x86-64 | 1.54 | **0.62** | 2.75 | **0.67** |
| 10,000 on x86-64 | 1.52 | **0.76** | 2.26 | **1.20** |
| 100,000 on x86-64 | 2.37 | **2.25** | 3.60 | **2.64** |
| 1,000 on Arm64 | 1.75 | **0.71** | 3.03 | **0.71** |
| 10,000 on Arm64 | 1.69 | **0.92** | 2.69 | **1.51** |
| 100,000 on Arm64 | 2.57 | **2.59** | 3.85 | **2.75** |

Time to load all products, in seconds.

| products | Meilisearch, x86-64 | sic, x86-64 | Meilisearch, Arm64 | sic, Arm64 |
|---|---:|---:|---:|---:|
| 1,000 | 1.08 | **0.08** | 0.96 | **0.07** |
| 10,000 | 6.14 | **0.43** | 7.29 | **0.49** |
| 100,000 | 51.9 | **2.38** | 62.9 | **2.88** |

</details>

## Ten thousand shops in one server

10,000 indexes in one server, each a shop of 1,000 short products, and then 10,000 of 100. sic nightly.38 and Meilisearch 1.60.2 took turns for [five rounds on GitHub](https://github.com/sickerine/sic/actions/runs/53183150716) on machines with four processors, 1 January 2027. Both took everything: neither ran out of open files, mappings, memory or disk, and after each kill the three shops we looked at had their last setting.

| 10,000 shops of 1,000 products | Meilisearch | sic | sic is |
|---|---:|---:|---:|
| the first search in a shop after a start | 1.05 ms | 0.66 ms | **1.6× faster** |
| the same search again | 0.75 ms | 0.28 ms | **2.7× faster** |
| a new setting in every shop | 26.2 s | 14.2 s | **1.8× faster** |
| on disk, a shop, right after loading | 830 KiB | 586 KiB | **1.4× smaller** |
| a clean stop right after loading | 16 ms | 8.0 ms | **2.0× faster** |
| start until it answers, after that | 26 ms | 15 ms | **1.8× faster** |
| start until it answers, after the new settings | 26 ms | 22 ms | **1.2× faster** |
| start until it answers, after a kill | 26 ms | 19 ms | **1.4× faster** |
| the same, killed right after another setting in every shop | 26 ms | 27 ms | **level** |

| 10,000 shops of 100 products | Meilisearch | sic | sic is |
|---|---:|---:|---:|
| the first search in a shop after a start | 0.96 ms | 0.31 ms | **3.1× faster** |
| a new setting in every shop | 26.2 s | 8.85 s | **3.0× faster** |
| a clean stop right after loading | 16 ms | 8.0 ms | **2.0× faster** |
| start until it answers, after that | 27 ms | 14 ms | **1.9× faster** |
| start until it answers, after the new settings | 27 ms | 20 ms | **1.4× faster** |
| start until it answers, after a kill | 26 ms | 19 ms | **1.4× faster** |
| the same, killed right after another setting in every shop | 25 ms | 26 ms | 1.1× slower |

A search asks for one word and returns 20 whole products, in every shop once, in shuffled order, the middle of all. The new setting is other displayed fields, sent to one shop after the other, each waiting for the one before. A start is timed from starting the program until `/health` says it's available, a clean stop from the signal until no process of the server is left, the middle of five rounds. A kill ends the server at once. The second setting was sent to every shop the same way, and the kill came as soon as the last one had succeeded. One word is a search that has the same order in both of sic's modes.

sic's time for the new settings moved much from one machine to the next, from 4.1 to 16.1 s for the shops of 100 and from 5.1 to 18.9 s for those of 1,000, and Meilisearch's from 22.1 to 58.3 s and from 22.3 to 42.2 s. The table has the middle of five.
