# Boolean searches in sic and Elasticsearch on 10 million documents

10,300,310 works of OpenAlex, the same as in [elasticsearch.md](elasticsearch.md), both on the same machine, one at a time, each with 8 GB of memory, cached files included. 27 December 2026, sic f66bc12 and Elasticsearch 9.5.5 as it was after its load, in 14 segments.

**Both find the same.** All 1,612 questions were counted exactly by both, and every count is the same, up to searches of reviewers with 183 terms.

**With files in memory sic is faster in the middle for 7 of 12 kinds, and level in one. It loses four:**

- **phrases of common words**, by 3 times in the middle and 10 in the worst case: `(the OR of) NEAR/2 (and OR in)` takes 11.0 s, Elasticsearch 1.1 s. `of NEAR/3 the` takes 3.6 s against 0.37 s and `"and the"` 0.73 s against 0.16 s, so sic's worst times are also far behind for phrases and NEAR in general, where its middle is faster.
- **long searches of reviewers**, by a tenth when ranked, a quarter with a filter and a third when only counted. Ranked, 5 of 100 take more than 48 ms, with Elasticsearch 22 ms.

**sic's slow questions are slower.** The time that 95 of 100 stay under is longer than Elasticsearch's in 11 of 12 kinds, by 1.1 to 3.4 times without the phrases of common words.

**The columns for asked once and nothing in memory are being measured again.** Other programs had the files of sic's index open, which keeps them in memory, so sic's times there may be too good. Elasticsearch's aren't affected.

**With nothing in memory Elasticsearch leads** for words, groups, NOT, NEAR and beginnings, by 1.5 to 1.9 times. sic leads when long searches are counted, filtered or sorted by year.

**With 16 clients sic answers more** in nine kinds, 1.2 to 3.8 times as many, and fewer with phrases (0.9), NEAR (0.7) and phrases of common words (0.4).

## Times

Milliseconds over HTTP: the middle, the 95th of 100 and the worst. 200 questions of each kind, 12 phrases of common words. Both return 10 whole records, best first, and the exact number of all.

### Asked once

| | Elasticsearch | sic |
|---|---:|---:|
| 2 to 4 words joined by AND | 13.3 / 28.0 / 64.0 | 5.59 / 16.8 / 107 |
| groups of OR joined by AND | 17.1 / 39.5 / 104 | 10.2 / 23.3 / 117 |
| NOT a common word | 13.5 / 37.9 / 123 | 7.39 / 16.9 / 229 |
| a phrase | 17.9 / 83.7 / 351 | 6.57 / 61.1 / 772 |
| two words with NEAR/3 | 13.9 / 47.2 / 411 | 18.0 / 109 / 3,812 |
| a beginning of a word and a word | 15.7 / 26.3 / 47.3 | 9.17 / 40.1 / 221 |
| phrases of common words | 130 / 1,440 / 1,440 | 263 / 10,797 / 10,797 |
| search for a review, 5 to 19 terms | 12.9 / 37.8 / 98.8 | 7.62 / 30.9 / 146 |
| search for a review, 20 to 183 terms | 26.3 / 146 / 286 | 30.1 / 177 / 812 |
| the same, only counted | 11.6 / 56.2 / 122 | 8.86 / 58.5 / 192 |
| the same with a filter | 25.1 / 184 / 330 | 12.8 / 77.0 / 153 |
| the same, newest 100 | 87.9 / 321 / 424 | 25.3 / 84.9 / 280 |

### Files in memory

| | Elasticsearch | sic |
|---|---:|---:|
| 2 to 4 words joined by AND | 2.79 / 5.63 / 28.9 | 1.67 / 8.71 / 60.8 |
| groups of OR joined by AND | 4.21 / 12.6 / 52.2 | 4.20 / 14.6 / 30.2 |
| NOT a common word | 3.73 / 7.51 / 25.5 | 2.67 / 8.46 / 46.7 |
| a phrase | 2.19 / 12.4 / 155 | 0.94 / 19.8 / 726 |
| two words with NEAR/3 | 3.61 / 18.2 / 372 | 2.74 / 61.8 / 3,604 |
| a beginning of a word and a word | 3.94 / 11.9 / 28.7 | 3.35 / 25.6 / 204 |
| phrases of common words | 72.1 / 1,118 / 1,118 | 218 / 10,967 / 10,967 |
| search for a review, 5 to 19 terms | 4.03 / 9.22 / 18.0 | 2.64 / 10.2 / 39.8 |
| search for a review, 20 to 183 terms | 7.17 / 22.1 / 96.1 | 7.93 / 47.9 / 135 |
| the same, only counted | 3.93 / 15.2 / 84.1 | 5.18 / 18.3 / 43.3 |
| the same with a filter | 5.32 / 18.7 / 82.7 | 6.66 / 33.2 / 79.1 |
| the same, newest 100 | 16.9 / 50.9 / 211 | 11.6 / 28.0 / 62.6 |

### Nothing in memory before each question

| | Elasticsearch | sic |
|---|---:|---:|
| 2 to 4 words joined by AND | 42.8 / 165 / 228 | 77.0 / 383 / 436 |
| groups of OR joined by AND | 71.8 / 92.2 / 95.4 | 108 / 290 / 571 |
| NOT a common word | 38.3 / 54.2 / 118 | 71.7 / 116 / 211 |
| a phrase | 40.0 / 98.2 / 133 | 36.4 / 264 / 358 |
| two words with NEAR/3 | 36.8 / 65.3 / 129 | 65.5 / 262 / 661 |
| a beginning of a word and a word | 42.9 / 64.9 / 87.1 | 78.5 / 215 / 339 |
| phrases of common words | 146 / 1,493 / 1,493 | 297 / 10,906 / 10,906 |
| search for a review, 5 to 19 terms | 71.8 / 156 / 289 | 75.8 / 115 / 310 |
| search for a review, 20 to 183 terms | 122 / 200 / 226 | 127 / 324 / 416 |
| the same, only counted | 82.5 / 154 / 207 | 23.1 / 213 / 247 |
| the same with a filter | 113 / 193 / 302 | 65.1 / 252 / 291 |
| the same, newest 100 | 242 / 528 / 884 | 80.4 / 276 / 287 |

### Sixteen at once, answers a second

| | Elasticsearch | sic |
|---|---:|---:|
| 2 to 4 words joined by AND | 3,650 | 5,564 |
| groups of OR joined by AND | 1,453 | 2,965 |
| NOT a common word | 2,658 | 4,992 |
| a phrase | 1,613 | 1,507 |
| two words with NEAR/3 | 436 | 294 |
| a beginning of a word and a word | 1,770 | 2,069 |
| phrases of common words | 27 | 11 |
| search for a review, 5 to 19 terms | 2,108 | 4,440 |
| search for a review, 20 to 183 terms | 422 | 1,117 |
| the same, only counted | 413 | 1,563 |
| the same with a filter | 368 | 1,155 |
| the same, newest 100 | 315 | 851 |

*Asked once*: a server that has just answered 300 other questions, whose files are then all taken out of memory. After that each question is asked a single time, so later ones find some of the files in memory that earlier ones read. This is closest to what a person sees, but each time is a single one, and those of the same kind measured again differed by up to 2.4 times in the middle (NEAR: 7.5 and 18.0 ms for sic, 19.1 and 13.9 for Elasticsearch). So don't read much into differences below that. *Nothing in memory*: all files taken out before each of 50 questions. *Files in memory*: for each question the middle of five rounds.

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
| on disk | 14.99 GB | 6.65 GB |
| most memory, one client | 2,826 MB | 55 MB |
| most memory, 16 clients | 2,913 MB | 335 MB |
| both, with cached files | up to 8 GB | up to 8 GB |

*Memory* is what the processes hold besides cached files: anonymous and shared memory of their control group, looked at 20 times a second, the most in any kind of question. It includes everything the server starts. For Elasticsearch most of it is the heap that it was given, 2 GB, which it takes whole at the start; it was the quickest heap for its load. With 16 clients it now and then refused an answer because that heap was full, 120 times in one of the kinds; only real answers count in the table. sic reads its files through the cache, which isn't counted here, and neither is that of Elasticsearch. With cached files, sic used at most 1.9 GB in any kind of question, and Elasticsearch 4.9 GB.

Elasticsearch's index has the text twice over, whole and in the title alone, to answer questions limited to the title. Without that it's 14.65 GB.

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
| searches for reviews | published by reviewers of medicine and computer science, 20 to 183 terms, half up to 29, and another 200 with 5 to 19 |

The searches for reviews come from the [collection of seed studies](https://github.com/ielab/sysrev-seed-collection) (MIT) and [SR4CS](https://doi.org/10.5281/zenodo.17163932) (CC BY 4.0). They aren't in this repository; [boolean/questions.py](boolean/questions.py) makes the questions from them and takes out the codes of the databases they were written for, so the counts say nothing about the reviews. 6 of 100 can't be read by sic even then and were left out for both.

## How it was measured

As in [elasticsearch.md](elasticsearch.md), on 8 cores with 16 threads. In addition:

- **The same words.** Elasticsearch got its text already split by sic, one word for each of sic's places. So it has the same phrases, and the numbers have to be equal. That includes sic's gaps: we gave it empty places where sic leaves seven, after a comma, a semicolon or the end of a sentence and between two values, such as the names of two authors. Left to itself it would leave none and a hundred there. None of the questions has a NEAR/7 or above, which could reach across such a gap. This also saves it the work of splitting a question.
- **Its questions** are what somebody who knows it would write: `bool` with `term`, `prefix`, `wildcard`, `match_phrase`, and `intervals` for NEAR and for phrases with a `*`. What needn't count for the score is in `filter`. Its own cache of whole answers is off, its cache of filters on. It counts exactly with `track_total_hits`. `intervals` take a phrase or a NEAR as one term for the score and sic does too, but not with the same numbers, so only counts were compared here, not the order.
- **sic's order** is checked elsewhere, [record by record](../boolean/README.md#how-its-checked): 200 searches over 10.1 million of these records, with others deleted and changed, by the version after f66bc12, and none was answered wrongly.
- **Turns.** Both sides took turns, kind by kind. Others were using the machine's other cores. The last three kinds with 16 clients were measured an hour after the rest.
- **The first ranked search** makes files with the lengths of all records, 21 MB in 3.3 s, and is kept out of the times. Counting and sorting don't need them. A search after it took 3 ms.

To repeat it: [boolean/race.py](boolean/race.py) says how. The numbers are in [boolean.json](boolean.json).
