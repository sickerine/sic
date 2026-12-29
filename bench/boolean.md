# Boolean searches in sic and Elasticsearch on 10 million documents

10,300,310 works of OpenAlex, the same as in [elasticsearch.md](elasticsearch.md), both on the same machine, one at a time, each with 8 GB of memory, cached files included. 28 December 2026, sic c9d9038f in one segment and Elasticsearch 9.5.5. Elasticsearch in 14 segments is from the day before.

**Both find the same, with five exceptions.** Of 2,613 searches both counted 2,591 exactly alike. Five that reviews published differ:

- In four Elasticsearch takes one word for both sides of a NEAR and finds more: three times 252 records instead of 244, and once 10 instead of 9.
- One has phrases with a `*` and a comma, where its `intervals` can't say at which place the gap is. It finds 34,802 records, sic 34,425.

In these parts we looked at the words of up to 400 records that only Elasticsearch finds, and none fits the search. There was none that only sic finds.

**Elasticsearch refuses 17 searches**, 16 because the beginning of a word stands for too many terms and one because it's nested too deep. They are left out of its times. sic answers them, and its times include them.

**Elasticsearch counts at its best.** It was measured in one segment and in the 14 that its load leaves. One is quicker for some kinds with nothing in memory, 14 for most kinds with files in memory, as it can search several segments at the same time. What follows compares sic with the better number of the two.

**With files in memory sic is faster in all 13 kinds**, 2.1 to 6.3 times in the middle. The time that 95 of 100 stay under is 1.9 to 22 times shorter. For that it spreads a search over up to 8 cores.

**On a single core** the middle of sic is ahead of Elasticsearch in one segment in all 13 kinds, and of the better number in 12, though two of those are level, long searches of reviewers that are counted or filtered. Phrases of common words take 1.7 times as long as in 14 segments. The time for 95 of 100 is longer than Elasticsearch's better one in 6 of 13 kinds, most for long searches of reviewers (34.6 ms against 20.7) and NEAR (27.8 against 18.2). The worst search of another database takes 802 ms, Elasticsearch's 685.

**Phrases of two words that sic hasn't stored as a pair** were raced later, only with files in memory and only against one segment, so they aren't among the 13 kinds. sic stores which records have up to 14 pairs of very common words side by side, and such phrases say little about others. Both engines count the same for each of the 200 others. On 8 cores sic is quicker with 199 of them, 2.6 times in the middle and 5 times in the time for 95 of 100. On a single core it's quicker with 186, 1.9 times in the middle. The time for 95 of 100 is level with Elasticsearch's (28.2 ms against 27.5) and longer than when that stops counting at 10,000 (20.6).

**With nothing in memory Elasticsearch leads in 9 of 13 kinds** in the middle: 1.1 to 2.3 times for eight of them and 3.8 times for NEAR. sic leads for long searches of reviewers that are ranked, counted or filtered, and phrases of common words are level. The time for 95 of 100 is shorter with sic in only five kinds. It's far behind there with NEAR (343 ms against 65), NOT a common word (220 against 54) and the newest 100 (803 against 269). sic reads more from the disk for a question than Elasticsearch in one segment in 12 of 13 kinds, up to five times as much for NEAR.

**With 16 clients sic answers more in all 13 kinds**, 1.7 to 3.2 times as many.

**Since f66bc12, the version compared before** (its name in today's history isn't recorded), sic got slower with nothing in memory for phrases, NEAR, beginnings and the newest 100. The old times may have been too good, as other programs had its files open then. It also takes more memory: up to 425 MB with one client, before 55.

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

| | Elasticsearch, one segment | 14 segments | sic | sic on one core |
|---|---:|---:|---:|---:|
| 2 to 4 words joined by AND | 34.6 / 115 / 355 | 42.8 / 165 / 228 | 62.4 / 98.8 / 115 | 63.4 / 145 / 170 |
| groups of OR joined by AND | 57.5 / 254 / 350 | 71.8 / 92.2 / 95.4 | 76.9 / 108 / 122 | 93.4 / 257 / 366 |
| NOT a common word | 45.7 / 70.2 / 87.2 | 38.3 / 54.2 / 118 | 68.5 / 220 / 322 | 79.0 / 412 / 588 |
| a phrase | 32.7 / 258 / 433 | 40.0 / 98.2 / 133 | 62.3 / 277 / 428 | 73.4 / 455 / 708 |
| two words with NEAR/3 | 21.8 / 244 / 657 | 36.8 / 65.3 / 129 | 82.3 / 343 / 554 | 99.9 / 464 / 521 |
| a beginning of a word and a word | 44.6 / 108 / 112 | 42.9 / 64.9 / 87.1 | 97.5 / 137 / 216 | 92.2 / 170 / 199 |
| phrases of common words | 309 / 6,480 / 6,480 | 146 / 1,493 / 1,493 | 144 / 240 / 240 | 293 / 801 / 801 |
| search for a review, 5 to 19 terms | 45.0 / 150 / 277 | 69.6 / 156 / 289 | 63.2 / 94.5 / 144 | 72.3 / 140 / 201 |
| search for a review, 20 to 183 terms | 106 / 448 / 963 | 117 / 200 / 226 | 87.5 / 180 / 199 | 93.5 / 176 / 264 |
| the same, only counted | 62.0 / 159 / 684 | 80.6 / 154 / 207 | 19.3 / 71.2 / 100 | 19.7 / 132 / 196 |
| the same with a filter | 101 / 644 / 1,858 | 113 / 193 / 302 | 52.8 / 215 / 502 | 72.2 / 546 / 929 |
| the same, newest 100 | 94.3 / 269 / 454 | 241 / 528 / 884 | 103 / 803 / 1,028 | 154 / 402 / 815 |
| searches of other databases | 65.1 / 375 / 815 | – | 112 / 403 / 524 | 140 / 646 / 988 |

50 questions of each kind, 12 phrases of common words. All files were taken out before each. sic's index was a copy that no other program had open, with `searchCutoffMs` at 60,000, so that no search was cut short.

What was read from the disk for a question, on average, and in how many reads:

| | Elasticsearch | sic |
|---|---:|---:|
| 2 to 4 words joined by AND | 8.9 MB, 108 | 25.9 MB, 254 |
| groups of OR joined by AND | 17.2 MB, 192 | 40.6 MB, 448 |
| NOT a common word | 12.5 MB, 151 | 27.0 MB, 279 |
| a phrase | 11.3 MB, 174 | 25.6 MB, 593 |
| two words with NEAR/3 | 7.4 MB, 113 | 35.8 MB, 858 |
| a beginning of a word and a word | 14.0 MB, 165 | 32.7 MB, 338 |
| phrases of common words | 73.8 MB, 645 | 111.7 MB, 651 |
| search for a review, 5 to 19 terms | 10.4 MB, 133 | 23.4 MB, 377 |
| search for a review, 20 to 183 terms | 22.7 MB, 279 | 37.9 MB, 775 |
| the same, only counted | 17.4 MB, 190 | 13.1 MB, 472 |
| the same with a filter | 22.7 MB, 227 | 31.5 MB, 515 |
| the same, newest 100 | 28.6 MB, 430 | 41.3 MB, 796 |
| searches of other databases | 22.1 MB, 379 | 38.6 MB, 878 |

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
- **One after the other.** Elasticsearch in 14 segments was measured on 27 December in turns with an older sic, in one segment the day after, and sic c9d9038f some hours later, each alone on the 8 cores. Others were using the machine's other cores. A kind only counted if at most 1 in 100 questions read from the disk; otherwise it was measured again.

To repeat it: [boolean/race.py](boolean/race.py) says how. The numbers are in [boolean.json](boolean.json).
