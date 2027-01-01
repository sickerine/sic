# sic and Elasticsearch on 10 million documents

10,300,310 works of OpenAlex with title, abstract, authors, source, field, year, type, language and citations, 8.2 GB packed with zstd. Both on the same machine, one at a time, each with 8 GB of memory, cached files included.

**With everything in memory and one client, sic is typically faster in eight of eleven kinds of search, level in one and slower in two:** *by default* and all words with a filter. With 16 clients it gives more answers in eight and fewer in three. In three kinds its slow searches take 1.7 to 2.9 times as long as Elasticsearch's. With nothing in memory sic is [typically faster in eight of ten kinds](#with-nothing-in-memory), but its slow searches take up to 2.7 times as long. **sic wins the load**: everything can be searched in 73% of the time and is settled in 53%, in 38% of the room and with 54% of the processor time.

## Five runs in turns

sic 0.1.0-nightly.23 and Elasticsearch 9.5.5, from 23:58 UTC on 29 December 2026 to 01:02, five runs of each in turns, each with a server started for it. sic has the records in two segments, as it leaves them after loading, Elasticsearch in one. 200 questions, everything in memory. For each question the middle of the five runs, then the middle of all questions as *typical* and the 95th of 100 as *slow*. For a new filter it's the middle of the runs. **Bold** is where sic is better, or at most 5% behind.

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

The two long questions weren't part of this race: [how they were measured](#long-questions).

| sic loads |  | Elasticsearch | sic |
|---|---:|---:|---:|
| ready to search | **1.4× faster** | 406 s | 298 s |
| merging is done | **1.9× faster** | 655 s | 346 s |
| processor time | **1.8× less** | 1,948 s | 1,056 s |
| on disk | **2.7× smaller** | 14.6 GB | 5.5 GB |
| most on disk while loading | **3.0× less** | 42.6 GB | 14.2 GB |
| most memory | **2.1× less** | 3.0 GB | 1.4 GB |

sic 129870fd and Elasticsearch 9.5.5. One load each, one after the other, from 01:56 to 02:14 UTC on 29 December 2026. Nothing else was meant to run, but another job took some of the machine for two and a half minutes of Elasticsearch's load. That cost it about 25 s by our estimate, so sic is ready 1.3 to 1.4 times as fast. It was still Elasticsearch's fastest of six. The papers weren't sent alike: sic got 100 uploads of 103,000 papers, one after another, and Elasticsearch uploads of about 1,160 papers from 8 clients at once. Elasticsearch had `translog.durability: async`, which isn't its default and favours it: it answers an upload before that is safe on the disk, and a failure can cost it the last five seconds. sic writes each upload to the disk first.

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

sic nightly.27 loaded the same papers on 30 December: ready to search after 225 s, merged after 267 s, with at most 0.9 GB of memory and 12.9 GB on the disk, where 5.55 GB stay. It took the same processor time, 1,055 s. The machine was quieter, so these times don't belong beside Elasticsearch's above.

With nothing in memory sic is typically faster in ten of twelve kinds, but its slow searches take longer in three: by default 2.1 times as long as with Elasticsearch, as spelled 2.7 times and with typos 1.7 times. Two kinds got slower since our last race, though sic reads about as much for them: a new filter (12.2 ms instead of 9.6) and all words with a filter (16.2 instead of 15.2). It reads that in more pieces now, probably because it has two segments and had one then.

Before each question the index's files are dropped from memory. What a server keeps in memory of its own stays, on both sides: with sic that includes the document models. These times come from 50 searches a kind, and all records by author from 10. Without the long questions, 35 of 4,600 answers aren't counted, because something else used the disk meanwhile. With 1 GB instead of 8, sic takes about the same time: between 6% less and 6% more typically, with one pass of 8 GB and two of 1 GB. Elasticsearch wasn't measured with 1 GB.

Where Elasticsearch failed it ran out of its 2 GB of heap, in all five runs. With 4 GB it gave 8 answers a second on 27 December.

- **The same words.** Elasticsearch got every text already split into words by sic, so both look for the same ones.
- **Counts.** *By default* the two don't do the same work, and count differently for every question. With typos both count the same for 138 of 200 questions, as spelled for 173 and with a filter for 192. sic also finds two neighbouring words written as one.
- **Warming up.** Each kind is asked over and over until its typical time stays within 3% from one three seconds to the next, for at most 30 seconds. All had settled by then, in every run.
- **All records by author.** With 16 clients Elasticsearch ran out of its 2 GB of heap in all five runs.
- **A close row.** *All words, typos allowed* counts as level with one client: sic's typical time is 4.6% shorter.

### Both were slower the day before

In the same race with sic 23d108fb, from 22:23 UTC on 28 December to 00:55, both engines took longer. Elasticsearch was the same program with the same files. Each number says how many times faster the newer race was, with files in memory, for the kinds that both had:

| | one client, typical | 16 clients |
|---|---:|---:|
| Elasticsearch, lowest to highest | 1.21 to 1.52 | 1.23 to 1.42 |
| Elasticsearch, the middle one | 1.37 | 1.35 |
| sic, lowest to highest, without authors | 1.17 to 1.70 | 1.32 to 1.57 |
| sic, the middle one | 1.27 | 1.39 |

- **What was different.** On the 28th five to eight other jobs ran meanwhile, on cores of their own, and this time none did. Runs of the same engine also differed more then: for Elasticsearch the slowest took 1.1 to 1.8 times as long as the fastest, now 1.0 to 1.2 times.
- **What speaks for that as the reason.** With nothing in memory the race of the 28th had only two or three small jobs beside it, and there Elasticsearch gained at most 15%.
- **What we don't know.** Cores of their own still share the memory, a cache and the processor's limits for power and heat with the others. We didn't measure which of them it was, or repeat the old race without the other jobs. sic's gain also contains its own changes since then.
- **So** only how the two compare within one race counts, not milliseconds of one race beside those of another. The long questions below come from 29 December, with other jobs beside them while files were in memory.

### Long questions

sic 23d108fb and Elasticsearch 9.5.5, five runs of each in turns from 03:38 to 05:12 UTC on 29 December 2026, measured like the kinds above. The words come from abstracts, each only once in a question, and a paper needs 10% of them. There are 50 questions of 40 words and 30 of 200.

| one client, ms | Elasticsearch, typical | sic, typical | Elasticsearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 40 words | 110 | **5.09** | 198 | **7.34** |
| 200 words | 363 | **15.1** | 398 | **22.1** |

| 16 clients, answers a second | Elasticsearch | lowest and highest run | sic | lowest and highest run |
|---|---:|---:|---:|---:|
| 40 words | 122 | 110 to 132 | **414** | 360 to 430 |
| 200 words | 36.3 | 32.7 to 37.8 | **93.0** | 84.4 to 102 |

With nothing in memory it's sic 1e0f8c1a, three runs of each in turns from 05:20 to 05:43 UTC on 29 December, 50 questions of each length:

| nothing in memory, ms | Elasticsearch, typical | sic, typical | Elasticsearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| 40 words | 113 | **18.9** | 253 | **23.0** |
| 200 words | 486 | **41.2** | 537 | **46.3** |

With files in memory again, sic 23d108fb:

| one client, for a question | Elasticsearch, processor time | threads busy | sic, processor time | threads busy |
|---|---:|---:|---:|---:|
| 40 words | 121 ms | 1.1 | **55.9 ms** | 10.3 |
| 200 words | 351 ms | 1.0 | **215 ms** | 11.6 |

- **Threads.** With one client sic spreads a long question over threads that have nothing else to do, and Elasticsearch uses one. So sic's lead in time is much larger there than its lead in processor time. The 8 cores have 16 threads, and two that share a core each get less done, which counts against sic's processor time. That time is the middle of the last three runs, as the first two didn't record it.
- **Counts.** Elasticsearch got its quickest way at each length: no count for 40 words, and all counted for 200. sic reports up to 1,000, its default, but both versions here go through all matches anyway. For 40 words 1e0f8c1a does the same work with a limit of 1,000, of 10,000 and with none.
- **Nothing in memory.** Everything was measured as [below](#with-nothing-in-memory), right after the rest but with a newer version. It looks up fewer lengths of records when it ranks. What that does to these questions wasn't measured. Elasticsearch takes about as long for 40 words as with files in memory, so there it's the processor's work that counts and not the disk. 6 of its 300 answers were disturbed by others and are left out, none of sic's. Each question counts with the middle of its undisturbed runs.
- **The same records.** For 10 questions of each length both gave the same records with the same scores, except where scores tie.
- **Warming up.** Elasticsearch hadn't settled after 30 s in one of its five runs at each length. Questions of 2,000 words aren't here: it settled in none of the five, so they are being measured again.

### Why 16 clients change the order

The number of answers a second goes with the mean time, and a few slow questions make up much of it. The last two columns say which part of all time the slowest 20% of the questions take:

| one client | Elasticsearch, mean ms | sic, mean ms | the slowest 20%, Elasticsearch | the slowest 20%, sic |
|---|---:|---:|---:|---:|
| by default | 4.02 | 7.19 | 35% | 48% |
| all words, typos allowed | 10.9 | **10.4** | 58% | 56% |
| all words, as spelled | 1.92 | 3.73 | 44% | 59% |
| the same with a filter | 1.72 | 2.79 | 58% | 64% |
| BM25, all words | 1.87 | **1.07** | 44% | 51% |
| BM25, any word | 3.24 | **1.81** | 37% | 47% |
| BM25, any word, all counted | 17.3 | **2.84** | 46% | 44% |
| BM25, any word, with a filter | 6.74 | **2.00** | 39% | 31% |
| how many match a filter asked before | 3.87 | **0.20** | 41% | 22% |

For *all words, as spelled* and *the same with a filter* sic's mean is 1.9 and 1.6 times as long, and with 16 clients Elasticsearch gives 1.8 and 1.5 times as many answers: the slow questions explain all of it. If sic's slowest 20% took as long as they take Elasticsearch, both means would be 1.2 times as long. *By default* the mean is 1.8 times as long, and Elasticsearch gives 1.9 times as many answers.

### With nothing in memory

sic 0.1.0-nightly.23 and Elasticsearch 9.5.5 on 30 December 2026, five passes of each in turns from 00:10 to 01:24 UTC, between the runs above. sic has the records in two segments and Elasticsearch in one, both have 8 GB of memory. 50 questions of a kind and 10 for authors, the same for both, each asked once in a pass. Each question counts with the mean of its passes. The times are in the table *nothing in memory* at the top. What each read from the disk for a question:

| read from the disk, MB | Elasticsearch | sic |
|---|---:|---:|
| by default | 16 | 33 |
| all words, typos allowed | 22 | 33 |
| all words, as spelled | 8 | 24 |
| the same with a filter | 5 | 22 |
| BM25, all words | 10 | 13 |
| BM25, any word | 16 | 13 |
| BM25, any word, all counted | 16 | 13 |
| BM25, any word, with a filter | 26 | 25 |
| how many match a new filter | 15 | 13 |
| all records by author | 102 | 90 |

- **What stays in memory.** Before each question the index's files are dropped from memory, and at most 106 KB of sic's stayed, nothing of Elasticsearch's. What a server keeps in memory of its own stays, on both sides: with sic that includes the document models. The programs stay too, 50 MB of sic's and about 200 of Elasticsearch's.
- **Left out.** An answer during which something else used the disk isn't counted: 32 of Elasticsearch's 2,300 and 3 of sic's. No question lost all of its answers.
- **Two kinds got slower.** sic 3c485caa took 9.6 ms for a new filter and 15.2 for all words with a filter, on 28 December. The bytes it reads are about the same, but in more pieces: 57 instead of 44, and 298 instead of 209. It had one segment then, which is probably why. We haven't tested that.
- **Less memory.** With 1 GB instead of 8, sic takes about the same time: between 6% less and 6% more typically, with one pass of 8 GB and two of 1 GB. Elasticsearch wasn't measured with 1 GB.

## Same answers

Elasticsearch was compared with a97d925. **8839ace finds as many records as a97d925**, summed over the same 1,000 questions, in each of the seven ways of `/search`, typos, filters and full counts included.

- **BM25, all counted:** for all words `/ask` finds 26,270,387 records over the 1,000 questions, Elasticsearch 24,896,700, for any word 1.87 and 1.81 billion. They differ because they split words differently, see below.
- **Filters, orders and groups** agree: 1,000 filters counted, 1,000 sorted, types and years, sources. Of the 100 largest groups of authors one differs, 68,509 to 68,499: ten names are "Unknown" with a space in front, which sic takes off like Meilisearch.
- **All words, both counting all:** the same number for 446 of 1,000 questions, sic more for 551, Elasticsearch more for 3. They split words differently. Elasticsearch keeps `changes.Here`, `object.jacq.org`, `glo_txt` and `Harper's` as one word each; sic also finds two neighbouring words written as one. The other way round, `N=50` and `18°C` are one word for sic, as for Meilisearch.
- **With a filter:** 841 the same, 157 and 2.
- **With typos:** 303 the same, 593 and 104. On top of the words, their limits differ: sic takes at most 150 spellings with one typo and 50 with two, Elasticsearch 150 in all, and only sic allows a typo in the beginning of an unfinished word. We didn't trace each difference.
- **sic against Meilisearch 1.60.1**, 20,000 of the records and the same 1,000 questions, with typos and beginnings and without: the same records for every question.

## What sic is missing for this over HTTP

- A way to say that the count isn't needed.
- Fast filters together with BM25: 1.6 to 6 times slower than Elasticsearch, and with 16 clients 3 to 6 times fewer answers.
- Reading less for a question when nothing is in memory: 24 MB for the middle one of all words, against 8 MB. Its slow questions suffer most from that.

## How it was measured

AMD Ryzen 9 9950X3D2 with Linux (Ubuntu 24.04 under WSL2), 8 cores with 16 threads for engine and clients together. Elasticsearch 9.5.5 with one shard, no copies, `best_compression` and asynchronous translog; sic with its defaults but for the fields. Only for the counts, orders and groups it had `rankingRules: ["sort"]`, the 100 largest groups and no limit to its count. Elasticsearch splits the text with `standard`, title, abstract and author names in one field.

- **Tuning.** Before the race Elasticsearch loaded five files with seven settings; heap, number of clients, size of requests and slowing of merges. The one that settled first was taken: 2 GB of heap, 8 clients, 10 MB, merges not slowed. Its searches ran with that heap in the tables of counts and of BM25, and with 4 GB in the others.
- **Segments.** After its load Elasticsearch was merged into one, which took 533 s and 313 s of processor time that aren't in the table of loads. sic stayed as it was.
- **Others on the disk.** The machine wasn't ours alone. [engines/disk.py](engines/disk.py) wrote down every 10 s what we moved and what others did. A load counts as disturbed if others moved over 60 MB/s on average, or over 20 while something had to wait for the disk more than 5% of the time.
- **Clock**: the processor's own counter for all times, and what Linux counts for the group of processes for processor time. Neither was corrected by a factor. Linux's usual clock ran 10% fast on this machine the day before; during the race it agreed with the counter to within 0.4%.

### Settings that aren't Elasticsearch's own

What Elasticsearch 9.5.5 has by itself comes from an empty index of its own. sic ran with its defaults, but for what the text above says.

| setting | by itself | here | why, and whom it helps |
|---|---|---|---|
| `translog.durability` | `request` | `async` | **Helps Elasticsearch load.** It answers an upload before it's safe on the disk, and a failure can cost up to five seconds of uploads it has answered. sic, like Elasticsearch by itself, writes each upload to the disk first. |
| `refresh_interval` | `1s` | off while loading, then once | Helps Elasticsearch load. Nobody searches meanwhile. |
| `merge.scheduler.auto_throttle` | `true` | `false` | Helps Elasticsearch settle. It was the quickest of the seven settings tried. |
| `translog.flush_threshold_size` | `10gb` | `2gb` | Helps Elasticsearch's size while it loads. We didn't measure what it costs in time. |
| `codec` | `default` | `best_compression` | Helps Elasticsearch's size on disk, and may slow its loads and the reading of records. |
| merging into one segment | never | after the load | Meant to help Elasticsearch's searches. The time it takes isn't in the loads. |
| heap | chosen from the memory there is | 2 GB, or 4 GB where that's said | The quickest load of those tried. A small heap also leaves more memory for cached files. |
| `request_cache`, with each search | on, if no records are asked for | off | **Helps sic** in groups that are asked for again, such as *all records by author*: Elasticsearch would answer them from memory, while sic works them out each time. We wanted to time the work. |
| `track_total_hits` | up to 10,000 | differs by row | See *Counts* above. |
| `number_of_replicas` | 1 | 0 | Helps nobody. With a single server there is no place for a copy. |
| security, machine learning, places of IP addresses, the watch on free disk space, the question to Amazon's cloud | on | off | Helps Elasticsearch start sooner and use less memory. None of it is needed here. |

To repeat it: [engines/race.py](engines/race.py) and [engines/same.py](engines/same.py) say how.
