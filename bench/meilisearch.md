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

These are ordinary questions. Unusual ones can still be much slower than in Meilisearch: of 1,128 random searches with many features at once on a million records, 95 of 100 took at most 0.29 s, against 0.03 s in Meilisearch, and 1 ran into sic's limit of 1.5 s, with the right answer all the same. sic c2b819ed and Meilisearch 1.60.1, 2026-12-29, medians of five runs in turns on one core, files in memory.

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

sic nightly.26 and Meilisearch 1.60.2 searched the title, brand, colour and bullet points of [shop products](shop/README.md#data). They took turns for [five rounds on GitHub](https://github.com/sickerine/sic/actions/runs/52681198354) on 30 December 2026, between 04:44 and 04:57 UTC. Each server had three processors and the client had one. The replies compared in the first round matched.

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
