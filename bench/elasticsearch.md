# sic and Elasticsearch on 10 million documents

10,300,310 works of OpenAlex with title, abstract, authors, source, field, year, type, language and citations, 8.2 GB packed with zstd. Both on the same machine, one at a time, each with 8 GB of memory, cached files included.

**With everything in memory and one client, sic is typically faster in eight of eleven kinds of search, level in one and slower in two:** *by default* and all words with a filter. With 16 clients it gives more answers in eight and fewer in three. In three kinds its slow searches take 1.7 to 2.9 times as long as Elasticsearch's. With nothing in memory sic is [typically faster in eight of ten kinds](#with-nothing-in-memory-again), but its slow searches take up to 2.7 times as long. **sic wins the load**: everything can be searched in 73% of the time and is settled in 53%, in 38% of the room and with 54% of the processor time.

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

- **The same words.** Elasticsearch got every text already split into words by sic, so both look for the same ones. The older comparisons below left that to Elasticsearch.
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
- **Nothing in memory.** Everything was measured as [below](#with-nothing-in-memory-again), right after the rest but with a newer version. It looks up fewer lengths of records when it ranks. What that does to these questions wasn't measured. Elasticsearch takes about as long for 40 words as with files in memory, so there it's the processor's work that counts and not the disk. 6 of its 300 answers were disturbed by others and are left out, none of sic's. Each question counts with the middle of its undisturbed runs.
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

## The first two comparisons

27 December 2026. Milliseconds, over HTTP to both, 200 questions of 2 to 5 words taken from titles, 10 results with their titles. For each question the middle of five rounds, then the middle, the 95th of 100 and the worst over the questions. sic a97d925 is the one of the first comparison, 8839ace is from later the same day. It loaded the records again and was measured by itself, so Elasticsearch's numbers are those of the first comparison. sic ends a search after 1.5 s with what it has, and no reply says so. With nothing in memory and with 16 clients every reply of 8839ace came sooner, the slowest after 1.03 s, so none was cut short. With everything in memory only the middle of each question's five rounds was kept, at most 0.23 s. a97d925 may have cut some short under *Counts, orders and groups*: all records by author took it 3 s, and of the searches with words there the slowest times weren't kept. In the other tables its slowest reply took 1.34 s with 16 clients and 1.06 s with nothing in memory, and with everything in memory the highest of those middles was 1.16 s.

Commits have other names since then: a97d925 is 4e5bcca1 in today's history and 8839ace is f4f8447a, with the same files.

### How long Elasticsearch takes to get warm

In the first two comparisons each row was asked for 5 s before it was measured. That's too short for Java, which compiles what it runs often a little at a time, most of all in the first row after a start. On 28 December both, sic at 3c485caa, were asked the same 200 questions for 25 s a row, by one client, in the order of this table and after a single start each. Typical times of a round in milliseconds:

| | the first round | after 3 s | the last 10 s |
|---|---:|---:|---:|
| Elasticsearch, by default | 40.0 | 6.4 | 4.2 |
| all words, typos allowed | 24.2 | 8.0 | 7.3 |
| all words, as spelled | 2.6 | 2.2 | 2.0 |
| the same with a filter | 2.2 | 1.2 | 1.1 |
| BM25, any word | 4.0 | 3.7 | 3.4 |
| BM25, any word, with a filter | 27.2 | 6.9 | 6.8 |
| how many match a filter asked before | 5.4 | 3.9 | 3.7 |
| sic, by default | 22.2 | 7.1 | 7.0 |

After three seconds means the first round that began then, which was after 8.5 s in the first row, for its first round alone took that long. So of the numbers in this part the 5.1 ms of *as it comes* are too high, the first row after a start: warm it's about 4.2, and sic's 14.4 are 3.4 times as much, not 2.8. The 5.9 ms for new filters are too high as well. They were measured right after a start with 20 filters to warm up, and after other rows it was 4.3 ms, so sic's 1.6 ms are 2.7 times faster, not 3.7. The other rows here were as fast as in this check or up to a tenth slower. All words by BM25, the same with all counted and all records by author weren't checked.

The other two columns began with a start of their own. With 16 clients each of them only asked 20 questions before it was measured, so there the same two rows are too low for Elasticsearch: *as it comes* had 2,594 answers a second, and 2,770 to 3,359 on 28 December after all rows with one client. New filters had 2,495, and 3,001 to 3,259 then. That's 3.9 to 4.7 times sic's 716, and level with sic's 2,972. With nothing in memory a row had 3 s of other questions first. How much warmer Elasticsearch would have been in its first row there we haven't checked.

The [five runs in turns](#five-runs-in-turns) were measured differently: `race.py` now asks a row until its typical time changes by less than 3% from one three seconds to the next, for at most 30 s, both engines alike. In this check that would have ended after 7 to 24 s, at most 11% above the last 10 s. Where a row hasn't settled after 30 s it says so.

### The same work: Elasticsearch's

All words, spelled as they are. sic had typos and beginnings of words switched off for it. By itself it counts up to 1,000 records, so Elasticsearch did the same, and once each counted all. sic can't leave the count out.

| warm, ms: middle / p95 / worst | sic a97d925 | sic 8839ace | Elasticsearch |
|---|---:|---:|---:|
| counted up to 1,000 | 21.6 / 133 / 510 | 6.0 / 31.6 / 151 | 1.9 / 7.6 / 26.1 |
| all counted | 22.1 / 137 / 574 | 6.0 / 37.1 / 149 | 1.9 / 11.6 / 104 |
| not counted | – | – | 1.7 / 6.9 / 22.9 |
| with a filter, up to 1,000 | 26.3 / 85.8 / 220 | 10.2 / 29.4 / 160 | 0.9 / 8.1 / 19.6 |
| with a filter, all counted | 25.9 / 97.6 / 233 | 9.2 / 31.1 / 177 | 0.9 / 6.8 / 18.5 |

| | cold, ms: sic a97d925 | sic 8839ace | Elasticsearch | 16 clients, a second: sic a97d925 | sic 8839ace | Elasticsearch |
|---|---:|---:|---:|---:|---:|---:|
| counted up to 1,000 | 188 / 306 | 160 / 259 | 25.8 / 52.5 | 276 | 1,569 | 6,460 |
| all counted | 176 / 293 | 250 / 416 | 25.6 / 51.2 | 283 | 1,102 | 4,601 |
| not counted | – | – | 24.5 / 43.4 | – | – | 6,160 |
| with a filter, up to 1,000 | 203 / 322 | 171 / 276 | 15.9 / 95.0 | 302 | 1,183 | 7,472 |
| with a filter, all counted | 192 / 342 | 219 / 433 | 16.8 / 88.0 | 312 | 993 | 7,995 |

Cold and counting all, sic got **slower**. It reads less, 111 MB instead of 171 for the middle question, but in 1,109 pieces instead of 824. Elasticsearch reads 6 MB in 85 pieces.

### The same work: sic's

All words, with one typo from 5 letters and two from 9, and the last word may be unfinished. Elasticsearch: `fuzziness: AUTO:5,9` with the first letter fixed, and for the last word that or a `prefix`.

| warm, ms: middle / p95 / worst | sic a97d925 | sic 8839ace | Elasticsearch |
|---|---:|---:|---:|
| counted up to 1,000 | 36.6 / 237 / 1,159 | 17.3 / 59.2 / 207 | 7.7 / 72.9 / 147 |
| all counted | 35.7 / 237 / 1,111 | 20.8 / 75.1 / 195 | 8.1 / 77.9 / 450 |

| | cold, ms: sic a97d925 | sic 8839ace | Elasticsearch | 16 clients, a second: sic a97d925 | sic 8839ace | Elasticsearch |
|---|---:|---:|---:|---:|---:|---:|
| counted up to 1,000 | 319 / 561 | 241 / 463 | 68.3 / 119 | 144 | 640 | 905 |
| all counted | 323 / 538 | 295 / 467 | 63.5 / 119 | 143 | 529 | 789 |

### As people use them

This isn't the same work. sic wants all words and drops some from the end until it has enough records. Elasticsearch takes records with any of the words and counts up to 10,000.

| warm, ms: middle / p95 / worst | sic a97d925 | sic 8839ace | Elasticsearch |
|---|---:|---:|---:|
| as it comes | 28.9 / 207 / 864 | 14.4 / 54.9 / 171 | 5.1 / 13.7 / 26.1 |
| Elasticsearch counting all | – | – | 20.8 / 87.5 / 125 |

| | cold, ms: sic a97d925 | sic 8839ace | Elasticsearch | 16 clients, a second: sic a97d925 | sic 8839ace | Elasticsearch |
|---|---:|---:|---:|---:|---:|---:|
| as it comes | 252 / 600 | 193 / 451 | 43.8 / 65.9 | 171 | 716 | 2,594 |
| Elasticsearch counting all | – | – | 48.5 / 112 | – | – | 456 |

### Ranked by BM25

`POST /indexes/{uid}/ask` of sic 8839ace, which needs `--experimental-ask`, against `match` of Elasticsearch: the same rule of ranking on both sides, 10 whole records, sic without its word forms. Where it doesn't say that all were counted, sic counted up to 1,000 and Elasticsearch had its count switched off. a97d925 couldn't rank this way.

| ms, middle / p95 | sic, warm | Elasticsearch | sic, cold | Elasticsearch | sic, 16 clients, a second | Elasticsearch |
|---|---:|---:|---:|---:|---:|---:|
| all words, with a filter | 5.2 / 14.8 | 0.9 / 6.7 | 61.1 / 80.1 | 13.5 / 76.5 | 1,675 | 9,496 |
| any word, with a filter | 9.9 / 30.7 | 6.2 / 17.8 | 69.9 / 94.0 | 73.0 / 97.8 | 713 | 2,168 |
| all words, all counted | 1.1 / 11.5 | 1.6 / 10.6 | 39.7 / 64.3 | 26.7 / 54.4 | 4,418 | 5,159 |
| all words | 0.8 / 3.3 | 1.8 / 6.7 | 40.9 / 60.2 | 27.3 / 49.6 | 8,270 | 6,420 |
| any word | 1.6 / 8.3 | 3.8 / 11.3 | 48.5 / 64.4 | 43.2 / 65.7 | 4,050 | 2,761 |
| any word, all counted | 2.9 / 11.2 | 17.7 / 75.6 | 48.9 / 59.7 | 48.0 / 112 | 2,618 | 477 |

An empty request takes 0.6 ms with Elasticsearch and 0.15 ms with sic. The first question after a start makes files with the lengths of all records, 21 MB in 2.4 s. The load ran without the option, so its time doesn't include them.

### Counts, orders and groups

Here sic got each word in quotes. Milliseconds in the middle and the 95th of 100.

| warm, ms | sic a97d925 | sic 8839ace | Elasticsearch |
|---|---:|---:|---:|
| all words, grouped by type and year | 5.1 / 621 | 3.4 / 8.9 | 0.9 / 8.0 |
| filter, sorted by citations | 13.8 / 19.9 | 10.8 / 14.9 | 4.2 / 8.9 |
| all words: how many | 4.5 / 629 | 0.8 / 3.3 | 0.6 / 2.2 |
| all words, sorted by citations | 5.7 / 1,367 | 1.8 / 10.8 | 1.4 / 5.1 |
| filter: how many | 4.5 / 7.8 | 2.0 / 2.4 | 3.3 / 13.9 |
| all records by source | 291 / 296 | 62.2 / 68.0 | 114 / 126 |
| all records by author | 3,086 / 3,131 | 215 / 234 | 1,137 / 1,219 |
| all records by type and year | 2.2 / 2.4 | 2.4 / 2.5 | 169 / 177 |

| | cold, ms: sic a97d925 | sic 8839ace | Elasticsearch | 16 clients, a second: sic a97d925 | sic 8839ace | Elasticsearch |
|---|---:|---:|---:|---:|---:|---:|
| all words, grouped by type and year | 66.0 / 992 | 17.0 / 29.0 | 20.3 / 77.9 | 97 | 1,588 | 7,635 |
| filter, sorted by citations | 42.6 / 58.0 | 42.8 / 48.7 | 52.5 / 91.8 | 804 | 994 | 4,293 |
| all words: how many | 34.1 / 888 | 4.5 / 20.1 | 8.8 / 17.9 | 92 | 10,684 | 28,066 |
| all words, sorted by citations | 48.5 / 1,406 | 14.3 / 34.0 | 21.9 / 71.4 | 56 | 4,175 | 8,753 |
| filter: how many | 19.6 / 22.7 | 17.8 / 21.7 | 21.9 / 31.9 | 1,719 | 2,231 | 25,928 |
| all records by source | 300 / 319 | 98.5 / 110 | 130 / 171 | 31 | 137 | 122 |
| all records by author | 3,042 / 3,197 | 494 / 559 | 1,414 / 1,530 | 3 | 26 | failed; 8 with 4 GB of heap |
| all records by type and year | 10.6 / 11.0 | 13.4 / 19.2 | 162 / 197 | 2,327 | 2,398 | 82 |

Elasticsearch keeps the records of a filter in memory once it has been used a few times. That's why it answers filters so much more often with 16 clients, where questions come back.

### Counting a filter again, or a new one

Since 5f951b95 sic keeps how many records a filter found in each segment, but not which. So a filter asked before and a new one are different work for both engines, and "filter: how many" above is only the first. For the second every filter was sent once, the same ones in the same order to both, for 5 s with one client and then with 16. Elasticsearch had one segment, its best case, and sic its 6.

| | one client, ms: sic 8839ace | sic 5f951b95 | Elasticsearch | 16 clients, a second: sic 8839ace | sic 5f951b95 | Elasticsearch |
|---|---:|---:|---:|---:|---:|---:|
| asked before | 2.0 / 2.4 | 0.25 / 0.28 | 3.3 / 13.9 | 2,231 | 45,368 | 25,928 |
| new | – | 1.6 / 2.7 | 5.9 / 13.5 | – | 2,972 | 2,495 |

These are the middle ones of three rounds in turns, for new filters only two of sic with one client and four with 16. Elasticsearch did worse in these rounds than in the race above, so for filters asked before its numbers are those of the race: this time it had 6.1 / 16.3 ms and 18,093 a second. For new filters with 16 clients the rounds of the two overlap, 2,186 to 2,952 a second for Elasticsearch and 2,751 to 3,159 for sic, so that lead is small and not certain. With nothing in memory every filter in the table above was new.

With 2 GB of memory instead of 8, and half the heap for Elasticsearch, little changed in these for sic a97d925 or Elasticsearch. 8839ace wasn't measured that way.

### With nothing in memory, again

sic 0.1.0-nightly.23 and Elasticsearch 9.5.5 on 30 December 2026, five passes of each in turns from 00:10 to 01:24 UTC, between the runs above. sic has the records in two segments and Elasticsearch in one, both have 8 GB of memory. 50 questions of a kind and 10 for authors, the same for both, each asked once in a pass. Each question counts with the mean of its passes.

| middle / p95 | sic, ms | Elasticsearch, ms | sic reads, MB | Elasticsearch |
|---|---:|---:|---:|---:|
| by default | 40.8 / 96.3 | 34.9 / 45.1 | 33 | 16 |
| all words, typos allowed | 39.7 / 201 | 53.3 / 122 | 33 | 22 |
| all words, as spelled | 22.2 / 121 | 27.1 / 45.3 | 24 | 8 |
| the same with a filter | 16.2 / 97.2 | 11.1 / 95.3 | 22 | 5 |
| BM25, all words | 7.83 / 10.9 | 28.4 / 38.5 | 13 | 10 |
| BM25, any word | 8.12 / 10.9 | 34.0 / 43.7 | 13 | 16 |
| BM25, any word, all counted | 8.16 / 12.1 | 42.4 / 68.4 | 13 | 16 |
| BM25, any word, with a filter | 16.1 / 18.7 | 51.1 / 78.2 | 25 | 26 |
| how many match a new filter | 12.2 / 13.3 | 21.5 / 26.4 | 13 | 15 |
| all records by author | 181 / 231 | 1,378 / 1,466 | 90 | 102 |

- **What stays in memory.** Before each question the index's files are dropped from memory, and at most 106 KB of sic's stayed, nothing of Elasticsearch's. What a server keeps in memory of its own stays, on both sides: with sic that includes the document models. The programs stay too, 50 MB of sic's and about 200 of Elasticsearch's.
- **Left out.** An answer during which something else used the disk isn't counted: 32 of Elasticsearch's 2,300 and 3 of sic's. No question lost all of its answers.
- **Two kinds got slower.** sic 3c485caa took 9.6 ms for a new filter and 15.2 for all words with a filter, on 28 December. The bytes it reads are about the same, but in more pieces: 57 instead of 44, and 298 instead of 209. It had one segment then, which is probably why. We haven't tested that.
- **Less memory.** With 1 GB instead of 8, sic takes about the same time: between 6% less and 6% more typically, with one pass of 8 GB and two of 1 GB. Elasticsearch wasn't measured with 1 GB.

## Loads

29 December 2026, one after the other from 01:56 to 02:23 UTC, one load each:

| | everything can be searched | settled | processor time | on disk | most on disk | memory besides files |
|---|---:|---:|---:|---:|---:|---:|
| sic 129870fd | **298 s** | **346 s** | **1,056 s** | **5.5 GB** | **14.2 GB** | **1.4 GB** |
| sic 4e5bcca1, the build of the first comparison | 330 s | 444 s | 2,106 s | 6.5 GB | 15.9 GB | 1.3 GB |
| Elasticsearch 9.5.5 | 406 s | 655 s | 1,948 s | 14.6 GB | 42.6 GB | 3.0 GB |

*Settled* is when merging is done. We kept every other job of ours away, but one still ran on ten cores from 01:59:50 to 02:02:26, during Elasticsearch's load, and read and wrote a few GB. Meanwhile Elasticsearch took in records about 15% slower than before and after, so without it the load may have been about 25 s shorter. sic would then be ready 1.3 times as fast instead of 1.4. During sic's two loads others moved 9 and 12 MB/s on average.

The old build took 330 s here and 312 s two days before, so 5% between two loads is chance. Since then sic has a new file format.

### The loads of 27 December

| | everything can be searched | settled | processor time | on disk | most on disk | memory besides files |
|---|---:|---:|---:|---:|---:|---:|
| sic 8839ace | 332 s | 444 s | 1,884 s | 6.5 GB | 15.5 GB | 1.4 GB |
| sic a97d925 | 312 s | 424 s | 2,136 s | 6.5 GB | 15.9 GB | 1.3 GB |
| Elasticsearch 9.5.5 | 456 s | 723 s | 1,841 s | 14.7 GB | 52.3 GB | 3.0 GB |

These are the loads that nobody else disturbed. Elasticsearch and sic 8839ace had the machine to themselves; during a97d925's load others still moved 15 MB/s. Processor time depends on that: Elasticsearch needed 2,032 s in both loads where others were at work, and 1,841 s alone. So we can't say how much of what 8839ace saves is its own, nor whether its 20 s more mean anything. All of them:

| | searched | settled | processor time | most on disk | others on the disk | |
|---|---:|---:|---:|---:|---:|---|
| sic a97d925, first | 398 s | 524 s | 2,230 s | 15.7 GB | 41 MB/s | disturbed |
| sic a97d925, second | 312 s | 424 s | 2,136 s | 15.9 GB | 15 MB/s | |
| sic 8839ace | 332 s | 444 s | 1,884 s | 15.5 GB | 7 MB/s | |
| Elasticsearch, first | 474 s | 738 s | 2,032 s | 45.8 GB | 31 MB/s | disturbed |
| Elasticsearch, second | **416 s** | **661 s** | 2,032 s | 45.1 GB | 48 MB/s | disturbed, and still its fastest |
| Elasticsearch, third | 726 s | 856 s | 4,362 s | 40.9 GB | 863 MB/s | other jobs of ours ran out of memory for 6 minutes; not used |
| Elasticsearch, fourth | 456 s | 723 s | 1,841 s | 52.3 GB | 9 MB/s | |

Of 8839ace's 632 bytes for a record (129870fd takes 536) 380 are the record itself, 211 the words and 34 the fields to filter, sort and group by. Of Elasticsearch's 1,398, once merged into one segment, 1,118 are records and 238 words.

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
- **Segments.** After its load Elasticsearch was merged into one, which took 533 s and 313 s of processor time that aren't in the table of loads. sic stayed as it was, with 6.
- **Cold**, but for the times measured again: all files out of the cache before each question, with the engine running. 43 MB of sic's 6.5 GB stayed in it, probably because they're mapped twice. That helps sic a little.
- **Others on the disk.** The machine wasn't ours alone, and during the searches of 8839ace others moved some 70 MB/s, which may have slowed its cold ones a little. [engines/disk.py](engines/disk.py) wrote down every 10 s what we moved and what others did. A load counts as disturbed if others moved over 60 MB/s on average, or over 20 while something had to wait for the disk more than 5% of the time.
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
