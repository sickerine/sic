# sic and Elasticsearch on 10 million documents

10,300,310 works of OpenAlex with title, abstract, authors, source, field, year, type, language and citations, 8.2 GB packed with zstd. Both on the same machine, one at a time, each with 20 GB of memory, cached files included.

**With everything in memory and one client, sic is typically faster than Elasticsearch as it comes in ten of thirteen kinds of search, level in one and slower in two:** *by default* and all words with a filter. Its slow searches take 2.1 to 3.2 times as long in three kinds: those two and all words as spelled. In the same three it gives fewer answers with 16 clients. With nothing in memory sic is typically faster in ten of twelve kinds, and slower in the same two.

## Five runs in turns

sic 0.1.0-nightly.36 and Elasticsearch 9.5.5 on 1 January 2027 from 06:52 to 07:58 UTC, five runs of each in turns in changing order, each with a server started for it and nothing else running. 200 questions, 50 of 40 words and 30 of 200. For each question the middle of the five runs, then the middle of all questions as *typical* and the 95th of 100 as *slow*. For a new filter it's the middle of the runs. **Bold** is where sic is better, or at most 5% behind.

Elasticsearch ran with two stores of the same papers, each in the same turns:

| | as it comes | with sic's words |
|---|---|---|
| splits the text | itself, with `standard` | got every text already split by sic, so both look for the same words |
| packs its records | with its default | with `best_compression` |
| on disk | 30.8 GB | 14.7 GB |
| segments | 2 | 1 |

<!-- elasticsearch -->
sic nightly.36 and Elasticsearch 9.5.5. Beside **Elasticsearch as it comes**, which splits the text itself:

| sic answers | files in memory | the same, slow | 16 at once | nothing in memory | the same, slow |
|---|---:|---:|---:|---:|---:|
| by default | 1.2× slower | 2.3× slower | 1.2× slower | 1.4× slower | 2.4× slower |
| all words, typos allowed | **2.4× faster** | **2.6× faster** | **2.7× faster** | **1.7× faster** | **the same** |
| all words, as spelled | **the same** | 3.2× slower | 1.6× slower | **1.1× faster** | 1.5× slower |
| the same with a filter | 1.1× slower | 2.1× slower | 1.4× slower | 1.7× slower | **1.1× faster** |
| BM25, all words | **1.5× faster** | **1.4× faster** | **1.8× faster** | **2.2× faster** | **2.4× faster** |
| BM25, any word | **1.7× faster** | **1.3× faster** | **2.1× faster** | **2.7× faster** | **2.2× faster** |
| BM25, any word, all counted | **5.2× faster** | **6.3× faster** | **12× faster** | **3.3× faster** | **4.6× faster** |
| BM25, any word, with a filter | **1.6× faster** | **3.5× faster** | **1.4× faster** | **2.1× faster** | **2.5× faster** |
| BM25, a question of 40 words | **19× faster** | **23× faster** | **9.7× faster** | **4.2× faster** | **5.5× faster** |
| BM25, a question of 200 words | **35× faster** | **28× faster** | **12× faster** | **11× faster** | **11× faster** |
| how many match a filter asked before | **8.3× faster** | **31× faster** | **1.2× faster** | – | – |
| how many match a new filter | **1.9× faster** | **3.2× faster** | **1.3× faster** | **1.5× faster** | **1.7× faster** |
| all records by author | **11× faster** | **11× faster** | **4.6× faster** | **8.6× faster** | **11× faster** |

Beside **Elasticsearch with sic's words** and `best_compression`, so that both look for the same words:

| sic answers | files in memory | the same, slow | 16 at once | nothing in memory | the same, slow |
|---|---:|---:|---:|---:|---:|
| by default | **1.2× faster** | 1.6× slower | 1.2× slower | 1.05× slower | 1.8× slower |
| all words, typos allowed | **2.6× faster** | **2.2× faster** | **2.0× faster** | **1.7× faster** | **1.2× faster** |
| all words, as spelled | **1.7× faster** | 2.3× slower | 1.4× slower | **1.4× faster** | 1.2× slower |
| the same with a filter | **the same** | 1.3× slower | 1.2× slower | 1.7× slower | **1.8× faster** |
| BM25, all words | **2.7× faster** | **1.8× faster** | **2.1× faster** | **3.0× faster** | **3.0× faster** |
| BM25, any word | **2.6× faster** | **1.6× faster** | **2.2× faster** | **3.4× faster** | **3.1× faster** |
| BM25, any word, all counted | **7.5× faster** | **7.5× faster** | **8.9× faster** | **4.2× faster** | **4.7× faster** |
| BM25, any word, with a filter | **2.8× faster** | **5.7× faster** | **1.6× faster** | **2.9× faster** | **3.8× faster** |
| BM25, a question of 40 words | **29× faster** | **35× faster** | **7.7× faster** | **5.2× faster** | **7.6× faster** |
| BM25, a question of 200 words | **33× faster** | **25× faster** | **6.4× faster** | **10× faster** | **10× faster** |
| how many match a filter asked before | **16× faster** | **56× faster** | **1.1× faster** | – | – |
| how many match a new filter | **3.1× faster** | **5.5× faster** | **1.4× faster** | **2.5× faster** | **2.8× faster** |
| all records by author | **6.0× faster** | **6.1× faster** | **Elasticsearch failed** | **5.4× faster** | **5.4× faster** |

<details>
<summary>All numbers</summary>

| files in memory, typical, ms | Elasticsearch | with sic's words | sic |
|---|---:|---:|---:|
| by default | 1.92 | 2.80 | 2.38 |
| all words, typos allowed | 5.37 | 5.65 | **2.21** |
| all words, as spelled | 0.91 | 1.52 | **0.88** |
| the same with a filter | 0.65 | 0.70 | 0.73 |
| BM25, all words | 0.77 | 1.37 | **0.52** |
| BM25, any word | 1.51 | 2.30 | **0.88** |
| BM25, any word, all counted | 7.94 | 11.4 | **1.52** |
| BM25, any word, with a filter | 2.73 | 4.71 | **1.70** |
| BM25, a question of 40 words | 61.2 | 91.9 | **3.14** |
| BM25, a question of 200 words | 307 | 289 | **8.88** |
| how many match a filter asked before | 1.53 | 2.88 | **0.18** |
| how many match a new filter | 1.76 | 2.80 | **0.90** |
| all records by author | 1,732 | 940 | **156** |

| files in memory, slow, ms | Elasticsearch | with sic's words | sic |
|---|---:|---:|---:|
| by default | 5.58 | 7.96 | 12.7 |
| all words, typos allowed | 42.8 | 36.4 | **16.5** |
| all words, as spelled | 2.68 | 3.71 | 8.56 |
| the same with a filter | 2.98 | 4.96 | 6.33 |
| BM25, all words | 2.57 | 3.49 | **1.90** |
| BM25, any word | 5.47 | 6.63 | **4.19** |
| BM25, any word, all counted | 34.5 | 41.2 | **5.51** |
| BM25, any word, with a filter | 8.47 | 13.9 | **2.43** |
| BM25, a question of 40 words | 115 | 169 | **4.91** |
| BM25, a question of 200 words | 358 | 321 | **13.0** |
| how many match a filter asked before | 6.49 | 11.8 | **0.21** |
| how many match a new filter | 4.00 | 6.96 | **1.26** |
| all records by author | 1,766 | 965 | **157** |

| files in memory, mean, ms | Elasticsearch | with sic's words | sic |
|---|---:|---:|---:|
| by default | 2.38 | 3.31 | 4.03 |
| all words, typos allowed | 8.66 | 9.93 | **5.39** |
| all words, as spelled | 1.18 | 1.70 | 2.43 |
| the same with a filter | 1.08 | 1.53 | 1.64 |
| BM25, all words | 1.13 | 1.62 | **0.79** |
| BM25, any word | 1.95 | 2.76 | **1.30** |
| BM25, any word, all counted | 12.6 | 16.0 | **1.95** |
| BM25, any word, with a filter | 3.48 | 5.92 | **1.67** |
| BM25, a question of 40 words | 61.6 | 91.4 | **3.13** |
| BM25, a question of 200 words | 301 | 278 | **8.43** |
| how many match a filter asked before | 1.89 | 3.37 | **0.18** |
| all records by author | 1,741 | 945 | **156** |

| 16 at once, answers a second | Elasticsearch | with sic's words | sic |
|---|---:|---:|---:|
| by default | 3,891 | 4,032 | 3,253 |
| all words, typos allowed | 899 | 1,235 | **2,436** |
| all words, as spelled | 8,704 | 7,453 | 5,384 |
| the same with a filter | 10,370 | 9,055 | 7,592 |
| BM25, all words | 8,853 | 7,690 | **16,222** |
| BM25, any word | 4,581 | 4,529 | **9,791** |
| BM25, any word, all counted | 543 | 744 | **6,632** |
| BM25, any word, with a filter | 2,535 | 2,312 | **3,633** |
| BM25, a question of 40 words | 119 | 149 | **1,147** |
| BM25, a question of 200 words | 24.4 | 45.4 | **291** |
| how many match a filter asked before | 24,029 | 26,034 | **29,098** |
| how many match a new filter | 4,655 | 4,325 | **5,928** |
| all records by author | 6.84 | failed | **31.6** |

| nothing in memory, typical, ms | Elasticsearch | with sic's words | sic |
|---|---:|---:|---:|
| by default | 25.4 | 32.7 | 34.4 |
| all words, typos allowed | 52.4 | 49.7 | **29.9** |
| all words, as spelled | 20.4 | 26.0 | **18.3** |
| the same with a filter | 10.9 | 10.8 | 18.6 |
| BM25, all words | 20.0 | 27.1 | **9.05** |
| BM25, any word | 25.0 | 31.7 | **9.30** |
| BM25, any word, all counted | 31.5 | 39.5 | **9.48** |
| BM25, any word, with a filter | 34.0 | 47.2 | **16.1** |
| BM25, a question of 40 words | 116 | 142 | **27.5** |
| BM25, a question of 200 words | 495 | 449 | **43.7** |
| how many match a new filter | 12.8 | 20.7 | **8.27** |
| all records by author | 1,706 | 1,067 | **199** |

| nothing in memory, slow, ms | Elasticsearch | with sic's words | sic |
|---|---:|---:|---:|
| by default | 30.6 | 41.5 | 73.4 |
| all words, typos allowed | 97.6 | 116 | **96.7** |
| all words, as spelled | 34.7 | 43.1 | 50.7 |
| the same with a filter | 56.4 | 87.2 | **49.2** |
| BM25, all words | 29.2 | 35.4 | **11.9** |
| BM25, any word | 30.2 | 41.7 | **13.6** |
| BM25, any word, all counted | 63.5 | 65.5 | **13.8** |
| BM25, any word, with a filter | 47.8 | 72.6 | **19.3** |
| BM25, a question of 40 words | 173 | 238 | **31.4** |
| BM25, a question of 200 words | 543 | 494 | **48.5** |
| how many match a new filter | 16.1 | 26.8 | **9.46** |
| all records by author | 2,274 | 1,132 | **208** |

</details>

| sic loads |  | Elasticsearch | sic |
|---|---:|---:|---:|
| ready to search | **1.4× faster** | 406 s | 298 s |
| merging is done | **1.9× faster** | 655 s | 346 s |
| processor time | **1.8× less** | 1,948 s | 1,056 s |
| on disk | **2.7× smaller** | 14.6 GB | 5.5 GB |
| most on disk while loading | **3.0× less** | 42.6 GB | 14.2 GB |
| most memory | **2.1× less** | 3.0 GB | 1.4 GB |

sic 129870fd and Elasticsearch 9.5.5. One load each, one after the other, from 01:56 to 02:14 UTC on 29 December 2026, with 8 GB of memory for each and 2 GB of heap for Elasticsearch. Nothing else was meant to run, but another job took some of the machine for two and a half minutes of Elasticsearch's load. That cost it about 25 s by our estimate, so sic is ready 1.3 to 1.4 times as fast. It was still Elasticsearch's fastest of six. The papers weren't sent alike: sic got 100 uploads of 103,000 papers, one after another, and Elasticsearch uploads of about 1,160 papers from 8 clients at once. Elasticsearch packed its records with `best_compression`. As it comes, its store takes 30.8 GB at rest instead of 14.6. It also had `translog.durability: async`, which isn't its default and favours it: it answers an upload before that is safe on the disk, and a failure can cost it the last five seconds. sic writes each upload to the disk first.

| read from the disk for a search, MB | Elasticsearch | with sic's words | sic |
|---|---:|---:|---:|
| by default | 17.3 | 15.7 | 26.2 |
| all words, typos allowed | 26.7 | 21.7 | 25.3 |
| all words, as spelled | 8.3 | 8.5 | 14.2 |
| the same with a filter | 6.2 | 4.7 | 22.8 |
| BM25, all words | 8.8 | 10.5 | 14.2 |
| BM25, any word | 17.3 | 15.7 | 14.2 |
| BM25, any word, all counted | 17.7 | 16.0 | 14.2 |
| BM25, any word, with a filter | 28.8 | 25.6 | 26.3 |
| BM25, a question of 40 words | 73.6 | 60.4 | 48.1 |
| BM25, a question of 200 words | 202 | 154 | 96.4 |
| how many match a new filter | 15.3 | 15.0 | 12.1 |
| all records by author | 100 | 102 | 85.0 |
<!-- end -->

- ***By default* isn't the same work.** Elasticsearch takes records with any of the words, sic wants all of them and drops some from the end until it has enough.
- **sic's slow searches are its weak spot.** They also decide how many answers it gives with 16 clients, since that goes with the mean time and not the typical one. For *all words, as spelled* the typical times are level, but sic's mean is 2.1 times as long.
- **Level isn't ahead.** sic is at most 5% faster for *all words, as spelled* with files in memory, and for the slow ones of *all words, typos allowed* with nothing in memory.
- **Where Elasticsearch failed** it ran out of its 4 GB of heap.

### What was wrong with our earlier table

Until now this page compared sic only with the second store, and its records were packed with `best_compression`. That isn't Elasticsearch's default, and it slows every search that returns papers. So the table flattered sic.

- **By how much.** In a small test with 103,000 papers, two stores that differed only in this were asked in turns. With `best_compression` a typical search *by default* took 1.83 ms instead of 1.06, and *BM25, any word* 1.72 instead of 0.92. That's 0.8 ms for ten papers. Searches for all words took the same time in both, but few papers have all of them among so few.
- **What that means for the old numbers.** Without those 0.8 ms sic nightly.23 would have been about 2.0 times slower by default instead of 1.6, and 1.5 times faster instead of 2.1 for any word. That is reckoned, not measured.
- **Among all 10.3 million** the store as it comes is typically 0.9 ms faster by default, 0.8 for any word and 0.6 for all words, as spelled or ranked by BM25. Its own words and its second segment play a part in that too, and we didn't measure them apart. Beside the second store sic would now be 1.2 times *faster* by default. Beside Elasticsearch as it comes it's 1.2 times slower.
- **Leaving out the papers doesn't show it.** When the second store returned only IDs, it was 0.3 ms faster by default, 0.2 for all words as spelled and at most 0.1 in the other short kinds. But the IDs are packed together with the records.

### Long questions

The words come from abstracts, each only once in a question, and a paper needs 10% of them. They ran in the same turns as the rest.

- **Threads.** With one client sic spreads a long question over threads that have nothing else to do. Elasticsearch uses one thread for a segment. So sic's lead is larger with one client than with 16.
- **Processor time** wasn't measured this time. On 29 December a question of 40 words took sic 23d108fb 55.9 ms of it and Elasticsearch 121, one of 200 words 215 and 351.
- **Counts.** Elasticsearch got its quickest way at each length: no count for 40 words, and all counted for 200. sic reports up to 1,000, its default.

### With nothing in memory

Three runs of each in turns on 1 January 2027 from 08:15 to 08:58 UTC, with the same programs and stores. 50 questions of a kind and 10 for authors, the same for all, each asked once in a run. Each question counts with the mean of its runs. The last table above says what they read from the disk.

- **What stays in memory.** Before each question the index's files are dropped from memory, and Linux then says for each page whether it's still there: at most 0.01 MB stayed of either engine's. What a server keeps in memory of its own stays, on both sides: with sic that includes the document models.
- **Left out.** An answer during which something else used the disk isn't counted. That was 1 of 5,040.
- **sic reads more where it's behind:** 26 MB instead of 17 by default, and 23 instead of 6 for all words with a filter.

### sic's load now

sic nightly.36 loaded the papers right before the race: ready to search after 203 s, merged after 237 s, with 972 s of processor time, at most 0.96 GB of memory and 12.2 GB on the disk, where 5.52 GB stay. Elasticsearch has no time of that day to put beside it, [because its clients paused](#how-it-was-measured). So the table of loads is still the one of 29 December.

## Same answers

sic nightly.36 and both stores of Elasticsearch were asked 1,000 questions in each of eleven ways.

- **With the same words** both give the same: for all and for any of the words, with a filter and without, they return the same records with the same scores, except where scores tie. Totals, sorted results and counts per value agree too, for every question.
- **Filters, orders and groups** agree: 1,000 filters counted, 1,000 sorted, types and years, sources. Of the 100 largest groups of authors one differs, 68,509 to 68,499: ten names are "Unknown" with a space in front, which sic takes off like Meilisearch.

With words of its own Elasticsearch counts differently:

- **BM25, all counted:** for all words `/ask` finds 26,270,387 records over the 1,000 questions, Elasticsearch 24,896,700, for any word 1.87 and 1.81 billion.
- **All words, both counting all:** the same number for 446 of 1,000 questions, sic more for 551, Elasticsearch more for 3. They split words differently. Elasticsearch keeps `changes.Here`, `object.jacq.org`, `glo_txt` and `Harper's` as one word each; sic also finds two neighbouring words written as one. The other way round, `N=50` and `18°C` are one word for sic, as for Meilisearch.
- **With a filter:** 841 the same, 157 and 2.
- **With typos:** 303 the same, 593 and 104. On top of the words, their limits differ: sic takes at most 150 spellings with one typo and 50 with two, Elasticsearch 150 in all, and only sic allows a typo in the beginning of an unfinished word. We didn't trace each difference.
- **sic against Meilisearch 1.60.1**, 20,000 of the records and the same 1,000 questions, with typos and beginnings and without: the same records for every question. That was with an earlier sic.

## What sic is missing for this over HTTP

- A way to say that the count isn't needed.
- Reading less for a question when nothing is in memory, above all with a filter.

## How it was measured

AMD Ryzen 9 9950X3D2 with Linux (Ubuntu 24.04 under WSL2). The server had 8 cores with 16 threads to itself, and those who asked had 6 others. Elasticsearch 9.5.5 had one shard, no copies and 4 GB of heap; sic had its defaults but for the fields. Only for the counts, orders and groups it had `rankingRules: ["sort"]`, the 100 largest groups and no limit to its count. Title, abstract and author names are one field for Elasticsearch.

- **Warming up.** All files are read before a run. Then each kind is asked over and over until its typical time stays within 3% from one three seconds to the next, for at most 30 seconds. All had settled by then, in every run.
- **More files than memory.** As it comes, Elasticsearch's store doesn't fit into 20 GB: 12.7 to 14.1 of its 30.8 GB were in memory at the end of a run. 27.8 GB of it are the papers themselves, and only those that are found are needed. No engine read more than 4 KB from the disk while searches of one client were timed. With 16 clients, who asked the same questions right after, we didn't record it.
- **Loading the store as it comes.** At full speed it once passed the room we had on the disk. Elasticsearch keeps every upload unpacked in its log until it's flushed, and the files it has joined stay until the joined one is done. So its clients paused whenever it took more than 30 GB. That doesn't change what it finds, but its load has no time.
- **Segments.** That store was joined into two, as sic's has two: for one the disk had no room. Elasticsearch searches several segments at the same time, so one client may even gain by it. That's probably why counting what a filter finds took this store 1.5 ms and the other 2.9. [In Boolean searches](boolean.md) 14 segments were quicker than one for most kinds, and here we didn't try more than two.
- **The store with sic's words** is the one of the earlier race. It was split by an older sic, and nightly.36 splits 30,000 of 30,000 papers we compared into the same words.
- **Tuning.** Before the loads of 29 December Elasticsearch loaded five files with seven settings; heap, number of clients, size of requests and slowing of merges. The one that settled first was taken: 2 GB of heap, 8 clients, 10 MB, merges not slowed. After that load it was merged into one segment, which took 533 s and 313 s of processor time that aren't in the table.
- **Clock**: the processor's own counter for all times, and what Linux counts for the group of processes for processor time.

### Settings that aren't Elasticsearch's own

What Elasticsearch 9.5.5 has by itself comes from an empty index of its own. sic ran with its defaults, but for what the text above says.

| setting | by itself | here | why, and whom it helps |
|---|---|---|---|
| `translog.durability` | `request` | `async` | **Helps Elasticsearch load.** It answers an upload before it's safe on the disk, and a failure can cost up to five seconds of uploads it has answered. sic, like Elasticsearch by itself, writes each upload to the disk first. |
| `refresh_interval` | `1s` | off while loading, then once | Helps Elasticsearch load. Nobody searches meanwhile. |
| `merge.scheduler.auto_throttle` | `true` | `false` | Helps Elasticsearch settle. It was the quickest of the seven settings tried. |
| `translog.flush_threshold_size` | `10gb` | `2gb` | Helps Elasticsearch's size while it loads. We didn't measure what it costs in time. |
| `codec` | `default` | `default` as it comes, `best_compression` with sic's words and in the table of loads | `best_compression` helps Elasticsearch's size on disk and [slows searches that return records](#what-was-wrong-with-our-earlier-table). |
| merging after the load | never | into two segments as it comes, into one with sic's words | Meant to help Elasticsearch's searches. The time it takes isn't in the loads. |
| heap | chosen from the memory there is | 4 GB, and 2 GB in the table of loads | A small heap leaves more memory for cached files, and with 2 GB *all records by author* failed with 16 clients in an earlier race. |
| `request_cache`, with each search | on, if no records are asked for | off | **Helps sic** in groups that are asked for again, such as *all records by author*: Elasticsearch would answer them from memory, while sic works them out each time. We wanted to time the work. |
| `track_total_hits` | up to 10,000 | differs by row | For the long questions see *Counts* above. |
| `number_of_replicas` | 1 | 0 | Helps nobody. With a single server there is no place for a copy. |
| security, machine learning, places of IP addresses, the watch on free disk space, the question to Amazon's cloud | on | off | Helps Elasticsearch start sooner and use less memory. None of it is needed here. |

To repeat it: [engines/race.py](engines/race.py) and [engines/same.py](engines/same.py) say how to load, ask and compare. The script that ran them in these turns and emptied the memory isn't here yet.
