# sic and Elasticsearch on 10 million documents

10,300,310 works of OpenAlex with title, abstract, authors, source, field, year, type, language and citations, 8.2 GB packed with zstd. Both on the same machine, one at a time, each with 8 GB of memory, cached files included. 27 December 2026.

**Elasticsearch wins nearly every kind of search**, for ordinary questions by 4 to 30 times. sic wins grouping by fields with few values, and in the middle some filters when nothing is in memory. **sic wins the load**: ready in two thirds of the time, in less than half the room, for more processor time.

## Searches

Milliseconds, over HTTP to both except in the last table, 200 questions of 2 to 5 words taken from titles, 10 results with their titles. For each question the middle of five rounds, then the middle, the 95th of 100 and the worst over the questions. sic afebd5e is from later the same day. No answer of sic was cut off at its limit of 1.5 s.

### The same work: Elasticsearch's

All words, spelled as they are. sic had typos and beginnings of words switched off for it. By itself it counts up to 1,000 records, so Elasticsearch did the same, and once each counted all. sic can't leave the count out.

| warm, ms: middle / p95 / worst | sic a97d925 | sic afebd5e | Elasticsearch |
|---|---:|---:|---:|
| counted up to 1,000 | 21.6 / 133 / 510 | 23.3 / 114 / 239 | 1.9 / 7.6 / 26.1 |
| all counted | 22.1 / 137 / 574 | 22.7 / 114 / 235 | 1.9 / 11.6 / 104 |
| not counted | – | – | 1.7 / 6.9 / 22.9 |
| with a filter, up to 1,000 | 26.3 / 85.8 / 220 | 26.2 / 89.9 / 197 | 0.9 / 8.1 / 19.6 |
| with a filter, all counted | 25.9 / 97.6 / 233 | 25.6 / 89.7 / 183 | 0.9 / 6.8 / 18.5 |
| only the count, words in quotes | 4.5 / 623 / 1,813 | 0.9 / 3.6 / 5.2 | 0.6 / 2.5 / 5.3 |

| cold, and with 16 clients | sic, cold ms | Elasticsearch | sic, answers a second | Elasticsearch |
|---|---:|---:|---:|---:|
| counted up to 1,000 | 188 / 306 | 25.8 / 52.5 | 276 | 6,460 |
| all counted | 176 / 293 | 25.6 / 51.2 | 283 | 4,601 |
| not counted | – | 24.5 / 43.4 | – | 6,160 |
| with a filter, up to 1,000 | 203 / 322 | 15.9 / 95.0 | 302 | 7,472 |
| with a filter, all counted | 192 / 342 | 16.8 / 88.0 | 312 | 7,995 |
| only the count, words in quotes | 37.4 / 919 | 9.9 / 19.5 | 94 | 26,560 |

### The same work: sic's

All words, with one typo from 5 letters and two from 9, and the last word may be unfinished. Elasticsearch: `fuzziness: AUTO:5,9` with the first letter fixed, and for the last word that or a `prefix`.

| warm, ms: middle / p95 / worst | sic a97d925 | sic afebd5e | Elasticsearch |
|---|---:|---:|---:|
| counted up to 1,000 | 36.6 / 237 / 1,159 | 37.2 / 242 / 1,161 | 7.7 / 72.9 / 147 |
| all counted | 35.7 / 237 / 1,111 | 38.0 / 235 / 1,144 | 8.1 / 77.9 / 450 |

| cold, and with 16 clients | sic, cold ms | Elasticsearch | sic, answers a second | Elasticsearch |
|---|---:|---:|---:|---:|
| counted up to 1,000 | 319 / 561 | 68.3 / 119 | 144 | 905 |
| all counted | 323 / 538 | 63.5 / 119 | 143 | 789 |

### As people use them

This isn't the same work. sic wants all words and drops some from the end until it has enough records. Elasticsearch takes records with any of the words and counts up to 10,000.

| warm, ms: middle / p95 / worst | sic a97d925 | sic afebd5e | Elasticsearch |
|---|---:|---:|---:|
| as it comes | 28.9 / 207 / 864 | 27.7 / 212 / 904 | 5.1 / 13.7 / 26.1 |
| Elasticsearch counting all | – | – | 20.8 / 87.5 / 125 |

| cold, and with 16 clients | sic, cold ms | Elasticsearch | sic, answers a second | Elasticsearch |
|---|---:|---:|---:|---:|
| as it comes | 252 / 600 | 43.8 / 65.9 | 171 | 2,594 |
| Elasticsearch counting all | – | 48.5 / 112 | – | 456 |

### Counts, orders and groups

Here sic got each word in quotes. Milliseconds in the middle and the 95th of 100. sic afebd5e has the first row down to 0.9 / 3.6.

| ms, middle / p95 | sic, warm | Elasticsearch | sic, cold | Elasticsearch | sic, 16 clients, a second | Elasticsearch |
|---|---:|---:|---:|---:|---:|---:|
| all words: how many | 4.5 / 629 | 0.6 / 2.2 | 34.1 / 888 | 8.8 / 17.9 | 92 | 28,066 |
| all words, sorted by citations | 5.7 / 1,367 | 1.4 / 5.1 | 48.5 / 1,406 | 21.9 / 71.4 | 56 | 8,753 |
| all words, grouped by type and year | 5.1 / 621 | 0.9 / 8.0 | 66.0 / 992 | 20.3 / 77.9 | 97 | 7,635 |
| all records by author | 3,086 / 3,131 | 1,137 / 1,219 | 3,042 / 3,197 | 1,414 / 1,530 | 3 | failed; 8 with 4 GB of heap |
| all records by source | 291 / 296 | 114 / 126 | 300 / 319 | 130 / 171 | 31 | 122 |
| filter, sorted by citations | 13.8 / 19.9 | 4.2 / 8.9 | 42.6 / 58.0 | 52.5 / 91.8 | 804 | 4,293 |
| filter: how many | 4.5 / 7.8 | 3.3 / 13.9 | 19.6 / 22.7 | 21.9 / 31.9 | 1,719 | 25,928 |
| all records by type and year | 2.2 / 2.4 | 169 / 177 | 10.6 / 11.0 | 162 / 197 | 2,327 | 82 |

Elasticsearch keeps the records of a filter in memory once it has been used a few times. That's why it answers filters so much more often with 16 clients, where questions come back.

With 2 GB of memory and half the heap for Elasticsearch little changes:

| ms, middle / p95 | sic, warm | Elasticsearch | sic, cold | Elasticsearch |
|---|---:|---:|---:|---:|
| all words: how many | 4.4 / 623 | 0.7 / 2.4 | 34.5 / 877 | 9.0 / 18.2 |
| all words, sorted by citations | 5.4 / 1,367 | 1.7 / 6.0 | 40.6 / 1,403 | 21.0 / 59.1 |
| all words, grouped by type and year | 5.0 / 617 | 1.0 / 10.7 | 58.3 / 924 | 19.9 / 72.9 |
| all records by author | 2,884 / 3,008 | 1,366 / 1,471 | 3,047 / 3,066 | 1,492 / 1,572 |
| all records by source | 288 / 295 | 120 / 128 | 300 / 314 | 128 / 153 |
| filter, sorted by citations | 11.1 / 16.3 | 5.0 / 10.3 | 40.5 / 54.4 | 52.1 / 88.6 |
| filter: how many | 3.6 / 6.9 | 3.3 / 12.4 | 18.8 / 22.1 | 21.0 / 34.5 |
| all records by type and year | 2.3 / 2.4 | 175 / 182 | 10.2 / 10.6 | 174 / 225 |

### Index only, not the sic server

A program of our own over sic's files, ranked by BM25 like Elasticsearch, inside one process and **without HTTP**, while Elasticsearch's times include it. An empty request takes 0.6 ms with Elasticsearch and 0.15 ms with sic's server. The rows with a filter mostly measure that this program makes a set of all records that pass the filter before it looks at the words. sic's server can't rank this way yet.

| ms, middle / p95 | sic, warm | Elasticsearch | sic, cold | Elasticsearch | sic, 16 clients, a second | Elasticsearch |
|---|---:|---:|---:|---:|---:|---:|
| any word, with a filter | 8.5 / 24.7 | 6.2 / 17.8 | 92.1 / 113 | 73.0 / 97.8 | 1,285 | 2,168 |
| all words, with a filter | 5.0 / 11.1 | 0.9 / 6.7 | 34.4 / 99.3 | 13.5 / 76.5 | 2,479 | 9,496 |
| any word | 1.4 / 6.6 | 3.8 / 11.3 | 56.5 / 80.4 | 43.2 / 65.7 | 9,293 | 2,761 |
| all words | 0.7 / 2.6 | 1.8 / 6.7 | 39.5 / 63.4 | 27.3 / 49.6 | 19,883 | 6,420 |
| any word, all counted | 2.7 / 8.2 | 17.7 / 75.6 | 56.6 / 65.1 | 48.0 / 112 | 5,523 | 477 |
| all words, all counted | 0.8 / 13.9 | 1.6 / 10.6 | 42.7 / 68.5 | 26.7 / 54.4 | 5,948 | 5,159 |

## Loads

| | everything can be searched | settled | processor time | on disk | most on disk | memory besides files |
|---|---:|---:|---:|---:|---:|---:|
| sic a97d925 | 312 s | 424 s | 2,136 s | 6.5 GB | 15.9 GB | 1.3 GB |
| Elasticsearch 9.5.5 | 456 s | 723 s | 1,841 s | 14.7 GB | 52.3 GB | 3.0 GB |

*Settled* is when merging is done. These are the loads that nobody else disturbed. Elasticsearch's had the machine to itself; during sic's others still moved 15 MB/s, so that favours Elasticsearch a little. It shows in the processor time too: Elasticsearch needed 2,032 s in both loads where others were at work, and 1,841 s alone. All of them:

| | searched | settled | processor time | most on disk | others on the disk | |
|---|---:|---:|---:|---:|---:|---|
| sic, first | 398 s | 524 s | 2,230 s | 15.7 GB | 41 MB/s | disturbed |
| sic, second | 312 s | 424 s | 2,136 s | 15.9 GB | 15 MB/s | |
| Elasticsearch, first | 474 s | 738 s | 2,032 s | 45.8 GB | 31 MB/s | disturbed |
| Elasticsearch, second | **416 s** | **661 s** | 2,032 s | 45.1 GB | 48 MB/s | disturbed, and still its fastest |
| Elasticsearch, third | 726 s | 856 s | 4,362 s | 40.9 GB | 863 MB/s | other jobs of ours ran out of memory for 6 minutes; not used |
| Elasticsearch, fourth | 456 s | 723 s | 1,841 s | 52.3 GB | 9 MB/s | |

Of sic's 632 bytes for a record 380 are the record itself, 211 the words and 34 the fields to filter, sort and group by. Of Elasticsearch's 1,398, once merged into one segment, 1,118 are records and 238 words.

## Same answers

- **Filters, orders and groups** agree: 1,000 filters counted, 1,000 sorted, types and years, sources. Of the 100 largest groups of authors one differs, 68,509 to 68,499: ten names are "Unknown" with a space in front, which sic takes off like Meilisearch.
- **All words, both counting all:** the same number for 446 of 1,000 questions, sic more for 551, Elasticsearch more for 3. They split words differently. Elasticsearch keeps `changes.Here`, `object.jacq.org`, `glo_txt` and `Harper's` as one word each; sic also finds two neighbouring words written as one. The other way round, `N=50` and `18°C` are one word for sic, as for Meilisearch.
- **With a filter:** 841 the same, 157 and 2.
- **With typos:** 303 the same, 593 and 104. On top of the words, their limits differ: sic takes at most 150 spellings with one typo and 50 with two, Elasticsearch 150 in all, and only sic allows a typo in the beginning of an unfinished word. We didn't trace each difference.
- **sic against Meilisearch 1.60.1**, 20,000 of the records and the same 1,000 questions, with typos and beginnings and without: the same records for every question.

## What sic is missing for this over HTTP

At the commits measured here:

- Ranking by BM25, and with it searching for any of the words with a rank that knows rare words.
- A way to say that the count isn't needed.

## How it was measured

AMD Ryzen 9 9950X3D2 with Linux (Ubuntu 24.04 under WSL2), 8 cores with 16 threads for engine and clients together. Elasticsearch 9.5.5 with one shard, no copies, `best_compression` and asynchronous translog; sic a97d925 with its defaults but for the fields. Only for the counts, orders and groups it had `rankingRules: ["sort"]`, the 100 largest groups and no limit to its count. Elasticsearch splits the text with `standard`, title, abstract and author names in one field.

- **Tuning.** Before the race Elasticsearch loaded five files with seven settings; heap, number of clients, size of requests and slowing of merges. The one that settled first was taken: 2 GB of heap, 8 clients, 10 MB, merges not slowed. Its searches ran with that heap in the tables of counts and of the program, and with 4 GB in the others.
- **Segments.** After its load Elasticsearch was merged into one, which took 533 s and 313 s of processor time that aren't in the table of loads. sic stayed as it was, with 6.
- **Cold**: all files out of the cache before each question, with the engine running. 43 MB of sic's 6.5 GB stayed in it, probably because they're mapped twice. That helps sic a little.
- **Others on the disk.** The machine wasn't ours alone. [engines/disk.py](engines/disk.py) wrote down every 10 s what we moved and what others did. A load counts as disturbed if others moved over 60 MB/s on average, or over 20 while something had to wait for the disk more than 5% of the time.
- **Clock**: the processor's own counter for all times, and what Linux counts for the group of processes for processor time. Neither was corrected by a factor. Linux's usual clock ran 10% fast on this machine the day before; during the race it agreed with the counter to within 0.4%.

To repeat it: [engines/race.py](engines/race.py) and [engines/same.py](engines/same.py) say how.
