# Boolean searches in sic and Elasticsearch on 10 million documents

10,300,310 works of OpenAlex, the same as in [elasticsearch.md](elasticsearch.md), both on the same machine, one at a time, each with 8 GB of memory, cached files included. 28 December 2026, sic c9d9038f in one segment and Elasticsearch 9.5.5. Elasticsearch in 14 segments is from the day before. With nothing in memory sic 23d108fb and Elasticsearch in one segment were measured again that evening, and *a phrase* the next morning.

**Both find the same, with five exceptions.** Of 2,613 searches both counted 2,591 exactly alike. Five that reviews published differ:

- In four Elasticsearch takes one word for both sides of a NEAR and finds more: three times 252 records instead of 244, and once 10 instead of 9.
- One has phrases with a `*` and a comma, where its `intervals` can't say at which place the gap is. It finds 34,802 records, sic 34,425.

In these parts we looked at the words of up to 400 records that only Elasticsearch finds, and none fits the search. There was none that only sic finds.

**Elasticsearch refuses 17 searches**, 16 because the beginning of a word stands for too many terms and one because it's nested too deep. They are left out of its times. sic answers them, and its times include them.

**Elasticsearch counts at its best.** It was measured in one segment and in the 14 that its load leaves. One is quicker for some kinds with nothing in memory, 14 for most kinds with files in memory, as it can search several segments at the same time. What follows compares sic with the better number of the two.

**With files in memory sic is faster in all 13 kinds**, 2.1 to 6.3 times in the middle. The time that 95 of 100 stay under is 1.9 to 22 times shorter. For that it spreads a search over up to 8 cores.

**On a single core** the middle of sic is ahead of Elasticsearch in one segment in all 13 kinds, and of the better number in 12, though two of those are level, long searches of reviewers that are counted or filtered. Phrases of common words take 1.7 times as long as in 14 segments. The time for 95 of 100 is longer than Elasticsearch's better one in 6 of 13 kinds, most for long searches of reviewers (34.6 ms against 20.7) and NEAR (27.8 against 18.2). The worst search of another database takes 802 ms, Elasticsearch's 685.

**Phrases of two words that sic hasn't stored as a pair** were raced later and only against one segment, so they aren't among the 13 kinds. sic stores which records have up to 14 pairs of very common words side by side, and such phrases say little about others. Both engines count the same for each of the 200 others. With files in memory and on 8 cores sic is quicker with 199 of them, 2.6 times in the middle and 5 times in the time for 95 of 100. On a single core it's quicker with 186, 1.9 times in the middle. The time for 95 of 100 is level with Elasticsearch's (28.2 ms against 27.5) and longer than when that stops counting at 10,000 (20.6).

**With nothing in memory sic leads in 13 of 14 kinds** in the middle, by 1.7 to 4.3 times. Elasticsearch leads in NEAR, by 1.9 times. The time for 95 of 100 is 1.4 to 4.9 times shorter with sic in the same 13 kinds, and level for NEAR. sic reads three times as much from the disk as Elasticsearch in one segment for NEAR and twice as much for phrases of two words that aren't stored as a pair. In nine kinds it reads as much or less.

**With 16 clients sic answers more in all 13 kinds**, 1.7 to 3.2 times as many.

**Since c9d9038f** sic's middle with nothing in memory got 1.8 to 11 times shorter in the 13 kinds that were measured with both, and it reads less from the disk in each. Not all of that is sic: Elasticsearch read about as much as before, and its middle got up to 2.3 times shorter too, probably because other programs disturbed less this time. c9d9038f took more memory than f66bc12, the version compared before it (its name in today's history isn't recorded): up to 425 MB with one client, before 55.

## How they compare

Both had 8 cores.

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

Elasticsearch was measured in one segment and in the 14 that its load leaves, and the better time of the two counts here. Its memory and disk are those of one segment. sic spreads a warm search over up to 8 cores. On a single one it still wins every median against one segment, and 12 of 13 against the better time: phrases of common words take 124 ms there, in 14 segments 72. The slow time, which 95 of 100 searches stay under, is ahead of one segment in all 13 kinds as well, but behind the 14, which Elasticsearch searches on several cores, in six: words joined by AND (6.95 ms against 5.63), groups of OR (13.2 against 12.6), NEAR/3 (27.8 against 18.2) and long searches for a review, ranked (34.6 against 20.7), only counted (15.4 against 14.7) or with a filter (29.3 against 18.7).

The last row isn't among these 13. sic stores which records have some pairs of very common words side by side, as in `of the`, and finds such phrases quicker. So we also drew 200 phrases of two words from titles at random, none of them stored that way, and asked them of Elasticsearch in one segment only. With files in memory and on 8 cores sic is quicker with 199 of them. On one core it's quicker with 186, and typically takes 2.06 ms against 3.89, but its slow time is no better: 28.2 ms against 27.5, or 20.6 if Elasticsearch stops counting at 10,000 records.

With nothing in memory sic leads in 13 of the 14 kinds, by 1.7 to 4.3 times. Elasticsearch leads in NEAR, where sic reads three times as much from the disk. Those times come from 50 searches a kind and 12 *phrases of common words*. The ones that other programs disturbed are left out for both engines, which leaves 34 to 50 a kind and 8 of the 12. Elasticsearch still got faster after 30 s of warming up in *a beginning of a word and a word*. Of 2,613 searches both counted 2,591 alike and Elasticsearch refused 17. The other five differ because of [how it takes NEAR and gaps in phrases](#boolean-searches-in-sic-and-elasticsearch-on-10-million-documents).

## What nightly.32 to nightly.35 changed, counted in sic alone

The times on this page are still those of c9d9038f, and nobody has raced Elasticsearch again since. What later nightlies did to the same kinds among the same 10.3 million papers was counted in processor instructions, each nightly against the one before it, with the same answers. Instructions aren't milliseconds, and these rows say nothing about Elasticsearch.

| 10.3 million papers, millions of instructions | before | after |
|---|---:|---:|
| `(the OR of) NEAR/2 (and OR in)` | 9,302 <sub>nightly.31</sub> | **127** <sub>nightly.32</sub> |
| the same with a filter | 9,308 <sub>nightly.31</sub> | **195** <sub>nightly.32</sub> |
| `the AND in` | 269 <sub>nightly.32</sub> | **192** <sub>nightly.33</sub> |

- **Long searches with pairs of common words inside `OR`** need half as many: 298 of them 51% fewer together in nightly.32, the two longest 87%.
- **Phrases in `OR`** need 14% fewer in nightly.33 (368 searches).
- **`NEAR` beside a wide `OR`** reads each alternative once in nightly.35: 18 of 26 such searches need 38 to 86% fewer.
- **`NEAR` with `distinct`** stays dear.

## Times

Milliseconds over HTTP: the middle, the 95th of 100 and the worst. 200 questions of each kind, but 12 phrases of common words, 197 searches for reviews with 5 to 19 terms and 198 with more. Both return 10 whole records, best first, and the exact number of all. *Counting to 10,000* is how Elasticsearch comes: it stops counting there, here in one segment.

In 14 segments Elasticsearch was asked a few other searches for reviews: 190 of the 197 and 198 are the same, 170 with the same filter, and only those count in that column. It wasn't asked the searches of other databases.

### Files in memory

| | Elasticsearch, one segment | 14 segments | counting to 10,000 | sic | sic on one core |
|---|---:|---:|---:|---:|---:|
| 2 to 4 words joined by AND | 2.91 / 10.9 / 70.9 | 2.79 / 5.63 / 28.9 | 2.64 / 7.03 / 15.4 | 1.30 / 2.92 / 6.30 | 1.40 / 6.95 / 22.4 |
| groups of OR joined by AND | 6.35 / 29.7 / 152 | 4.21 / 12.6 / 52.2 | 6.28 / 29.2 / 139 | 1.82 / 3.37 / 5.90 | 3.74 / 13.2 / 19.2 |
| NOT a common word | 4.73 / 14.9 / 69.9 | 3.73 / 7.51 / 25.5 | 4.19 / 6.65 / 12.6 | 1.28 / 1.98 / 2.40 | 2.39 / 4.71 / 8.20 |
| a phrase | 3.04 / 28.6 / 423 | 2.19 / 12.4 / 155 | 2.47 / 22.2 / 104 | 0.67 / 4.17 / 24.8 | 0.80 / 11.2 / 110 |
| two words with NEAR/3 | 3.95 / 40.0 / 989 | 3.61 / 18.2 / 372 | 4.10 / 41.6 / 1,004 | 1.60 / 5.77 / 37.7 | 1.99 / 27.8 / 447 |
| a beginning of a word and a word | 5.59 / 24.9 / 68.7 | 3.94 / 11.9 / 28.7 | 5.17 / 21.8 / 59.5 | 1.63 / 3.22 / 6.70 | 2.24 / 8.92 / 17.4 |
| phrases of common words | 186 / 3,229 / 3,229 | 72.1 / 1,118 / 1,118 | 143 / 3,023 / 3,022 | 11.5 / 50.9 / 50.9 | 124 / 585 / 585 |
| search for a review, 5 to 19 terms | 3.12 / 14.3 / 36.6 | 4.03 / 9.22 / 18.0 | 5.05 / 17.4 / 32.6 | 1.46 / 4.44 / 6.50 | 1.84 / 7.69 / 30.6 |
| search for a review, 20 to 183 terms | 7.28 / 37.9 / 202 | 7.13 / 20.7 / 96.1 | 7.74 / 37.4 / 222 | 2.00 / 5.96 / 13.3 | 5.65 / 34.6 / 85.4 |
| the same, only counted | 7.41 / 37.0 / 247 | 3.93 / 14.7 / 84.1 | 6.44 / 34.9 / 259 | 1.12 / 3.34 / 7.80 | 3.84 / 15.4 / 37.8 |
| the same with a filter | 8.40 / 47.7 / 268 | 5.32 / 18.7 / 82.7 | 8.86 / 46.5 / 250 | 1.58 / 5.88 / 11.5 | 5.20 / 29.3 / 61.6 |
| the same, newest 100 | 13.5 / 47.7 / 232 | 16.6 / 50.6 / 211 | 13.8 / 48.6 / 227 | 4.90 / 12.9 / 18.6 | 9.95 / 27.1 / 53.3 |
| searches of other databases | 7.54 / 91.7 / 685 | – | 6.99 / 82.9 / 495 | 2.19 / 10.4 / 69.8 | 4.61 / 41.6 / 802 |
| a phrase of two words, none stored as a pair | 3.89 / 27.5 / 48.6 | – | 3.54 / 20.6 / 30.1 | 1.51 / 5.48 / 11.7 | 2.06 / 28.2 / 49.2 |

For each question the middle of five rounds. The same kind measured twice in Elasticsearch differed by up to 1.3 times in the middle, so don't read much into less than that.

### Nothing in memory before each question

sic 23d108fb and Elasticsearch in one segment on 28 December 2026 from 21:53 to 22:18 UTC, and *a phrase* on the 29th from 05:36 to 05:38, since others had disturbed 36 of its 50 questions the evening before. The other two columns are older: 14 segments of 27 December, and c9d9038f of earlier on the 28th.

| | Elasticsearch, one segment | 14 segments | sic | sic c9d9038f on one core |
|---|---:|---:|---:|---:|
| 2 to 4 words joined by AND | 30.7 / 59.6 / 63.4 | 42.8 / 165 / 228 | 10.4 / 22.4 / 25.1 | 63.4 / 145 / 170 |
| groups of OR joined by AND | 47.6 / 65.8 / 136 | 71.8 / 92.2 / 95.4 | 11.7 / 17.3 / 17.6 | 93.4 / 257 / 366 |
| NOT a common word | 34.4 / 51.9 / 79.0 | 38.3 / 54.2 / 118 | 10.4 / 14.3 / 49.4 | 79.0 / 412 / 588 |
| a phrase | 21.8 / 148 / 175 | 40.0 / 98.2 / 133 | 6.07 / 40.4 / 52.8 | 73.4 / 455 / 708 |
| two words with NEAR/3 | 18.4 / 113 / 400 | 36.8 / 65.3 / 129 | 35.0 / 63.4 / 104 | 99.9 / 464 / 521 |
| a beginning of a word and a word | 38.1 / 52.0 / 108 | 42.9 / 64.9 / 87.1 | 8.84 / 17.1 / 22.2 | 92.2 / 170 / 199 |
| phrases of common words | 226 / 466 / 466 | 146 / 1,493 / 1,493 | 80.8 / 94.4 / 94.4 | 293 / 801 / 801 |
| search for a review, 5 to 19 terms | 32.3 / 76.9 / 133 | 69.6 / 156 / 289 | 9.17 / 26.3 / 44.1 | 72.3 / 140 / 201 |
| search for a review, 20 to 183 terms | 56.1 / 154 / 195 | 117 / 200 / 226 | 18.1 / 43.9 / 73.0 | 93.5 / 176 / 264 |
| the same, only counted | 39.3 / 122 / 127 | 80.6 / 154 / 207 | 9.35 / 36.4 / 60.7 | 19.7 / 132 / 196 |
| the same with a filter | 44.3 / 110 / 245 | 113 / 193 / 302 | 18.4 / 45.7 / 82.6 | 72.2 / 546 / 929 |
| the same, newest 100 | 87.3 / 197 / 256 | 241 / 528 / 884 | 23.7 / 49.2 / 81.5 | 154 / 402 / 815 |
| searches of other databases | 51.8 / 243 / 473 | – | 19.0 / 61.1 / 95.7 | 140 / 646 / 988 |
| a phrase of two words, none stored as a pair | 33.5 / 65.1 / 106 | – | 20.2 / 47.8 / 49.4 | – |

50 questions of each kind, 12 phrases of common words. All files were taken out before each. sic's index was a copy that no other program had open, with `searchCutoffMs` at 60,000, so that no search was cut short.

- **Only undisturbed questions count.** Each waited for others to leave the disk alone. If they still moved more than a tenth of what the question itself read, it's left out for both engines. The number left is in the next table.
- **Warming up.** Both were first asked other questions until their typical time stayed within 3%, for at most 30 seconds. Elasticsearch hadn't settled by then for *a beginning of a word and a word*, so it may be a little quicker there than this.
- **The better number.** Where Elasticsearch was quicker in 14 segments the day before, that number counts against sic: the middle of *phrases of common words*, 146 ms instead of 226, and the time for 95 of 100 of NEAR, 65.3 instead of 113, and of *a phrase*, 98.2 instead of 148.

What was read from the disk for a question, on average, and in how many reads:

| | questions left | Elasticsearch | sic |
|---|---:|---:|---:|
| 2 to 4 words joined by AND | 41 of 50 | 8.9 MB, 108 | 10.3 MB, 242 |
| groups of OR joined by AND | 34 of 50 | 17.2 MB, 190 | 13.3 MB, 691 |
| NOT a common word | 46 of 50 | 12.6 MB, 151 | 12.1 MB, 554 |
| a phrase | 50 of 50 | 11.5 MB, 174 | 17.5 MB, 628 |
| two words with NEAR/3 | 44 of 50 | 7.4 MB, 113 | 23.7 MB, 888 |
| a beginning of a word and a word | 50 of 50 | 14.0 MB, 165 | 12.4 MB, 478 |
| phrases of common words | 8 of 12 | 73.8 MB, 645 | 83.9 MB, 1,284 |
| search for a review, 5 to 19 terms | 42 of 50 | 10.4 MB, 133 | 10.4 MB, 448 |
| search for a review, 20 to 183 terms | 44 of 50 | 22.7 MB, 280 | 20.0 MB, 1,214 |
| the same, only counted | 44 of 50 | 17.4 MB, 183 | 9.8 MB, 482 |
| the same with a filter | 49 of 50 | 22.6 MB, 221 | 22.7 MB, 589 |
| the same, newest 100 | 48 of 50 | 27.7 MB, 430 | 18.9 MB, 618 |
| searches of other databases | 35 of 50 | 23.7 MB, 322 | 21.1 MB, 1,083 |
| a phrase of two words, none stored as a pair | 50 of 50 | 14.4 MB, 169 | 27.6 MB, 780 |

### Sixteen at once, answers a second

| | Elasticsearch, one segment | 14 segments | counting to 10,000 | sic |
|---|---:|---:|---:|---:|
| 2 to 4 words joined by AND | 3,097 | 3,650 | 3,785 | 6,081 |
| groups of OR joined by AND | 1,255 | 1,453 | 1,465 | 2,625 |
| NOT a common word | 2,556 | 2,658 | 2,940 | 5,678 |
| a phrase | 708 | 1,613 | 986 | 3,618 |
| two words with NEAR/3 | 289 | 436 | 294 | 831 |
| a beginning of a word and a word | 1,107 | 1,770 | 1,384 | 3,381 |
| phrases of common words | 13 | 27 | 14 | 84 |
| search for a review, 5 to 19 terms | 2,022 | 2,108 | 2,218 | 3,664 |
| search for a review, 20 to 183 terms | 606 | 422 | 604 | 1,081 |
| the same, only counted | 630 | 413 | 737 | 1,770 |
| the same with a filter | 645 | 368 | 580 | 1,405 |
| the same, newest 100 | 427 | 315 | 480 | 1,148 |
| searches of other databases | 224 | – | 218 | 713 |

In one segment Elasticsearch had 4 GB of heap here, 2 GB with one client. In the searches of other databases it still refused 426 answers because the heap was full. In 14 segments it had 2 GB here too. Only real answers count.

### The slowest phrases

Files in memory, one time for each: the middle of five rounds. The eight slowest of sic and of Elasticsearch in one segment among the 212 phrases, one of which is a NEAR of common words:

| | Elasticsearch, one segment | 14 segments | counting to 10,000 | sic | sic on one core |
|---|---:|---:|---:|---:|---:|
| `(the OR of) NEAR/2 (and OR in)` | 3,229 | 1,118 | 3,023 | 50.9 | 585 |
| `"of the"` | 453 | 163 | 97.5 | 2.48 | 14.3 |
| `"and the"` | 423 | 155 | 104 | 1.75 | 7.83 |
| `"the development of the" OR "the analysis of the" OR "the structure of the"` | 289 | 108 | 274 | 12.3 | 141 |
| `"the effect of" OR "the effects of" OR "the impact of" OR "the role of"` | 264 | 102 | 232 | 15.3 | 172 |
| `"on the other hand" OR "in addition to" OR "as well as" OR "in order to"` | 186 | 71.7 | 171 | 12.1 | 130 |
| `"a case of" OR "a study of" OR "an analysis of"` | 186 | 71.6 | 143 | 11.5 | 124 |
| `"in this study" OR "in this paper" OR "this paper presents" OR "we present a"` | 185 | 72.1 | 141 | 12.6 | 138 |
| `"for a"` | 164 | 64.5 | 49.2 | 9.69 | 110 |
| `"occurrence download"` | 19.5 | 9.47 | 8.81 | 24.8 | 25.4 |

`"occurrence download"` is the only one of the 1,409 searches in the first eight kinds that took sic longer than Elasticsearch in one segment.

### Processor time

Milliseconds for a question on average, files in memory. sic shares a search between cores, so it's done sooner but costs more than on a single one.

| | Elasticsearch | sic | sic on one core |
|---|---:|---:|---:|
| 2 to 4 words joined by AND | 5.52 | 2.78 | 2.05 |
| groups of OR joined by AND | 12.5 | 6.12 | 4.87 |
| NOT a common word | 8.54 | 2.70 | 2.22 |
| a phrase | 11.7 | 3.67 | 3.16 |
| two words with NEAR/3 | 27.9 | 15.7 | 12.9 |
| a beginning of a word and a word | 10.5 | 6.06 | 3.35 |
| phrases of common words | 450 | 160 | 128 |
| search for a review, 5 to 19 terms | 6.60 | 4.24 | 2.63 |
| search for a review, 20 to 183 terms | 15.8 | 14.2 | 9.15 |
| the same, only counted | 15.3 | 9.19 | 5.32 |
| the same with a filter | 18.7 | 11.2 | 7.54 |
| the same, newest 100 | 20.6 | 14.7 | 11.0 |
| searches of other databases | 29.8 | 23.0 | 13.8 |
| a phrase of two words, none stored as a pair | 9.67 | 5.80 | 5.63 |

## With other forms of the words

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

The time that 95 of 100 searches stay under is shorter as well, by 2.6 to 6.1 times and on one core by 1.2 to 2.6 times. One core falls behind the four most in NEAR/3, with 80 ms instead of 17. In both kinds of ranked searches for reviews its worst one takes longer than Elasticsearch's, 42 ms against 33 and 180 against 159.

The same three numbers, files in memory, for searches with `"wordForms": true`: words outside of quotes also find their other English forms. sic 66653138, 28 December 2026.

| | searches | Elasticsearch | sic | sic, one core |
|---|---:|---:|---:|---:|
| 2 to 4 words joined by AND | 99 | 5.62 / 22.3 / 76.4 | 2.25 / 4.94 / 6.39 | 2.37 / 11.3 / 18.3 |
| groups of OR joined by AND | 100 | 12.8 / 44.8 / 93.7 | 4.35 / 7.39 / 11.9 | 7.51 / 19.4 / 22.1 |
| two words with NEAR/3 | 95 | 9.96 / 99.7 / 410 | 3.19 / 17.0 / 31.0 | 3.49 / 79.9 / 192 |
| search for a review, 5 to 19 terms | 100 | 5.68 / 20.9 / 33.1 | 3.32 / 8.11 / 10.2 | 4.43 / 14.6 / 42.1 |
| search for a review, 20 to 183 terms | 96 | 21.8 / 87.8 / 159 | 8.40 / 23.5 / 45.1 | 15.1 / 76.1 / 180 |
| the same, only counted | 96 | 16.2 / 69.5 / 146 | 6.41 / 17.4 / 19.6 | 11.2 / 26.5 / 59.3 |
| the same, newest 100 | 96 | 26.7 / 85.3 / 141 | 15.5 / 27.0 / 33.2 | 18.5 / 39.9 / 80.3 |

- **Elasticsearch was given the same forms, joined by OR**: for each word a `bool` with a `term` for every form that sic found in the index, and `any_of` in NEAR. Phrases in quotes stay exact. So it doesn't look up the forms itself, which sic does within its time. Its `english` analyzer would store stems and need no OR. That's still to be measured.
- **The number of papers is the same** for every search here. Four more searches for reviews were left out: they have a word that no paper has, and an empty list of forms finds everything in our query for Elasticsearch.
- **On 4 cores** with 8 threads, for sic also on a single core. The sides ran one after the other instead of taking turns, and others were using the machine's other cores. Of each search the middle of five times counts. The other kinds of searches, asking once, nothing in memory and 16 clients weren't measured with forms.

## Room and memory

| | Elasticsearch | sic |
|---|---:|---:|
| on disk | 14.73 GB | 5.54 GB |
| most memory, one client, Elasticsearch with 2 GB of heap | 2,923 MB | 425 MB |
| most memory, 16 clients, Elasticsearch with 4 GB of heap | 5,120 MB | 430 MB |
| both, with cached files | up to 8 GB | up to 8 GB |

*Memory* is what the processes hold besides cached files: anonymous and shared memory of their control group, looked at 20 times a second, the most in any kind of question. It includes everything the server starts. For Elasticsearch most of it is the heap that it was given, which it takes whole at the start: 2 GB with one client and 4 GB with 16. The rest of its 8 GB is for cached files.

sic's index fits into 8 GB and Elasticsearch's doesn't. That's why the questions themselves were asked until nothing they need was missing. So often did either still read from the disk while about 1,000 questions of a kind were timed:

| | Elasticsearch | the same, counting to 10,000 | sic | sic on one core |
|---|---:|---:|---:|---:|
| 2 to 4 words joined by AND | 0 | 0 | 0 | 0 |
| groups of OR joined by AND | 0 | 0 | 2 | 0 |
| NOT a common word | 1 | 2 | 0 | 0 |
| a phrase | 1 | 0 | 0 | 0 |
| two words with NEAR/3 | 4 | 3 | 0 | 0 |
| a beginning of a word and a word | 2 | 0 | 0 | 0 |
| phrases of common words | 0 | 0 | 0 | 0 |
| search for a review, 5 to 19 terms | 4 | 0 | 0 | 0 |
| search for a review, 20 to 183 terms | 0 | 2 | 0 | 0 |
| the same, only counted | 4 | 0 | 0 | 0 |
| the same with a filter | 9 | 0 | 0 | 0 |
| the same, newest 100 | 3 | 2 | 0 | 9 |
| searches of other databases | 0 | 0 | 1 | 0 |
| a phrase of two words, none stored as a pair | 0 | 0 | 0 | 0 |

## The questions

| | |
|---|---|
| 2 to 4 words joined by AND | from titles of works |
| groups of OR joined by AND | up to three groups of 2 to 5 words |
| NOT a common word | the longest word of a title without one of `the of and in a for with on to study analysis effect using based` |
| a phrase | 2 to 5 words of a title that stand together |
| two words with NEAR/3 | the first two words of such a phrase |
| a beginning of a word and a word | at least 4 letters with `*`, AND a word |
| phrases of common words | 12 written by us to be hard, such as `"in this study" OR "in this paper" OR …` |
| searches for reviews | published by reviewers of medicine and computer science, 198 with 20 to 183 terms and 197 with 5 to 19 |
| searches of other databases | 1,006 as reviews published them for Ovid, PubMed, Scopus and others, with the signs of those databases. All were counted and 200 timed |
| a phrase of two words, none stored as a pair | two neighbours from anywhere in 200 other pieces of titles. sic may only have stored pairs made of the 20 words that most records have, and none of these phrases is made of them alone |

The searches for reviews come from the [collection of seed studies](https://github.com/ielab/sysrev-seed-collection) (MIT) and [SR4CS](https://doi.org/10.5281/zenodo.17163932) (CC BY 4.0). They aren't in this repository; [boolean/questions.py](boolean/questions.py) makes the questions from them and takes out the codes of the databases they were written for, so the counts say nothing about the reviews. 6 of 100 can't be read by sic even then and were left out for both.

## How it was measured

As in [elasticsearch.md](elasticsearch.md), on 8 cores with 16 threads. In addition:

- **The same words.** Elasticsearch got its text already split by sic, one word for each of sic's places. So it has the same phrases, and the numbers have to be equal. That includes sic's gaps: we gave it empty places where sic leaves seven, after a comma, a semicolon or the end of a sentence and between two values, such as the names of two authors. Left to itself it would leave none and a hundred there. Of the questions 16 of other databases have a NEAR/7 or above, which could reach across such a gap. This also saves it the work of splitting a question.
- **Its questions** are what somebody who knows it would write: `bool` with `term`, `prefix`, `wildcard`, `match_phrase`, and `intervals` for NEAR and for phrases with a `*`. What needn't count for the score is in `filter`. Its own cache of whole answers is off, its cache of filters on. It counts exactly with `track_total_hits`. `intervals` take a phrase or a NEAR as one term for the score and sic does too, but not with the same numbers, so only counts were compared here, not the order.
- **sic's order** is checked elsewhere, [record by record](../boolean/README.md#how-its-checked): 200 searches over 10.1 million of these records, with others deleted and changed, by the version after f66bc12, and none was answered wrongly.
- **One after the other.** Elasticsearch in 14 segments was measured on 27 December in turns with an older sic, in one segment the day after, and sic c9d9038f some hours later, each alone on the 8 cores. The later round with nothing in memory took a kind at a time, Elasticsearch first and then sic. Others were using the machine's other cores. A kind only counted if at most 1 in 100 questions read from the disk; otherwise it was measured again.

To repeat it: [boolean/race.py](boolean/race.py) says how. The numbers are in [boolean.json](boolean.json).
