# Which model, and how small its vectors can be

Measured to choose how to search all of OpenAlex by meaning. The choice: [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) for documents in English, 384 numbers, kept in 64 bytes for finding and 96 more for a second look at the best 200, together with words. Other languages need another model: [bekko-embedding-v1-a8m](https://huggingface.co/hotchpotch/bekko-embedding-v1-a8m). Both are built in, see the [README](../README.md).

## How it was measured

Five public sets with questions that people judged: scifact (300 questions), nfcorpus (323), scidocs (1,000), litsearch (597) and trec-covid (50). Their documents were hidden among one million, then ten million records of OpenAlex. All were compared with every vector, so what an index misses by looking at some of its lists comes on top. "Words" is BM25 by Lucene with stemming, not our own ranking.

A number is nDCG@10, from 0 to 100, averaged over the five sets, each counting the same. ± is what a difference between two rows has to exceed to mean something (95%, the same questions compared in pairs). trec-covid has few questions, and makes much of it.

Records of the crowd that answer a question weren't judged and count as wrong. So the numbers are too low, more so in the larger crowd, and only differences within one crowd say something. At ten million, copies of the judged papers were taken out of the crowd; at one million they weren't.

"0.3" means that the scores by words count 0.3 and those by meaning 0.7, each scaled from 0 to 1 over its best 1,000.

## Words and meaning

| | 1 million | 10 million |
|---|---|---|
| words | 36.5 | 25.8 |
| leaf-ir | 42.9 | 36.0 |
| both, words 0.5 | 45.1 | 35.5 |
| both, words 0.3 | 45.2 | 37.2 |
| both, words 0.3, against words | +8.7 ±1.4 | +11.4 ±1.6 |
| both, words 0.3, against leaf-ir | +2.4 ±0.7 | +1.2 ±0.6 |

Words lose more than meaning as the crowd grows, so they should count less than half.

## Mixed in one search

The table above adds up two long lists. A search with `hybrid` does what Meilisearch does instead: it takes the best 20 of each, multiplies the scores by words with 1 − `semanticRatio` and those by meaning with `semanticRatio`, and sorts. Its words are ranked by Meilisearch's rules, not by BM25. Every question was asked of the server, one million, 20 results; the rows with BM25 were computed:

| | scifact | nfcorpus | scidocs | litsearch | trec-covid | mean | against added up |
|---|---|---|---|---|---|---|---|
| BM25 and leaf-ir added up, words 0.3 | 60.6 | 16.2 | 14.3 | 52.1 | 82.9 | 45.2 | |
| words alone, Meilisearch's rules | 25.2 | 12.1 | 3.0 | 0.9 | 15.5 | 11.3 | −33.9 ±1.8 |
| words alone, BM25 | 56.2 | 13.3 | 10.9 | 41.3 | 61.1 | 36.5 | −8.7 ±1.4 |
| ratio 0.3 | 35.2 | 13.2 | 6.6 | 1.6 | 15.5 | 14.4 | −30.8 ±1.8 |
| ratio 0.5, the default | 52.9 | 17.6 | 12.7 | 37.5 | 50.2 | 34.2 | −11.0 ±1.8 |
| ratio 0.7 | 56.0 | 15.4 | 13.5 | 48.9 | 80.5 | 42.9 | −2.4 ±0.7 |
| ratio 0.5, `distribution` 0.70 and 0.02 | 56.1 | 18.0 | 13.5 | 47.9 | 76.7 | 42.4 | −2.8 ±1.0 |
| ratio 0.7, `distribution` 0.78 and 0.15 | 56.1 | 17.7 | 13.5 | 48.6 | 80.3 | 43.2 | −2.0 ±0.7 |

- The two kinds of score can't be compared. leaf-ir's best 20 lie between 0.7 and 0.8 whatever the question, and scores by words go from 0 to 1. From ratio 0.6 on, all 20 results come from the vectors and words no longer count.
- A `distribution` hardly helps. The two in the table are the best of 117 tried, chosen on these same questions.
- Meilisearch leaves the vectors out when all 20 scores by words are good enough. That's so for 28% of the questions at ratio 0.3 and 8% at 0.5.
- Adding up long lists wouldn't help either with these words: with Meilisearch's ranking instead of BM25 it reaches 42.7, no more than the vectors alone.
- For whole sentences `matchingStrategy: frequency` finds more than the default `last`: by words alone 36.2 instead of 25.2 on scifact, 5.2 instead of 3.0 on scidocs, 15.1 instead of 11.3 on average.
- The row for ratio 0.3 was worked out from the server's lists. Asked with other work on the computer, the server gave 24.9 on trec-covid: searches stopped by `searchCutoffMs` have lower scores by words, so vectors come in. With the cutoff at 50 ms it's 57.7. For all other rows the server and the lists agree within 0.1.

## The built-in models in the server

Four of the sets, each in an index of its own without a crowd (5,183, 3,633, 25,657 and 64,183 papers), asked of the server over HTTP with vectors in 72 and 100 bytes. "Exact" is what full vectors find without a server. These are smaller collections than above, so the numbers are higher.

| | words | `english` 0.5 | `english` 1 | exact | `multilingual` 0.5 | `multilingual` 1 | exact |
|---|---|---|---|---|---|---|---|
| scifact | 37.7 | 70.0 | 70.9 | 70.7 | 70.2 | 69.8 | 70.1 |
| nfcorpus | 25.7 | 36.0 | 36.3 | 36.6 | 34.0 | 33.1 | 33.2 |
| scidocs | 4.7 | 18.9 | 19.4 | 19.7 | 18.6 | 19.1 | 19.3 |
| litsearch | 1.1 | 42.7 | 49.4 | 50.1 | 39.1 | 45.5 | 46.2 |
| mean | 17.3 | 41.9 | 44.0 | 44.3 | 40.5 | 41.9 | 42.2 |

Without a server and in single precision, the same 172 bytes against full vectors, by meaning alone:

| | full | 72 bytes | 172 bytes | difference |
|---|---|---|---|---|
| `english`, the four sets | 44.3 | 41.6 to 42.0 | 43.9 to 44.2 | −0.1 ±0.3 to −0.5 ±0.3 |
| `multilingual`, the four sets | 42.2 | 40.6 | 42.0 | −0.2 ±0.2 |
| `multilingual`, Wikipedia in Arabic, Chinese, German, Japanese, Russian and Swahili | 59.5 | 56.0 | 59.1 | −0.4 ±0.5 |

The first row was computed twice, with the vectors turned in two ways before they were made small. The tokenizer that comes with mdbr-leaf-ir stops at 128 tokens, and the model was made for 512. The built-in one reads 512. In single precision, 128 instead of 512 took scifact from 70.2 to 65.1 and litsearch from 48.7 to 44.6.

## Numbers of 8 bits

The built-in models multiply [numbers of 8 bits](README.md#numbers-of-8-bits), questions and documents alike. This is what that does to nDCG@10, by meaning alone with full vectors, each set without a crowd. Everything else on this page but the table of the server was computed in single precision.

| | questions | `english` | in 8 bits | difference | `multilingual` | in 8 bits | difference |
|---|---|---|---|---|---|---|---|
| scifact | 300 | 70.56 | 70.66 | +0.10 ±0.67 | 69.95 | 70.11 | +0.16 ±0.41 |
| nfcorpus | 323 | 36.53 | 36.55 | +0.02 ±0.31 | 33.16 | 33.19 | +0.03 ±0.41 |
| scidocs | 1,000 | 19.77 | 19.72 | −0.05 ±0.19 | 19.43 | 19.33 | −0.10 ±0.12 |
| litsearch | 597 | 50.27 | 50.08 | −0.19 ±0.53 | 46.38 | 46.25 | −0.13 ±0.39 |
| trec-covid | 50 | 81.97 | 81.30 | −0.67 ±0.88 | 53.43 | 53.97 | +0.54 ±0.91 |
| mean | | 51.82 | 51.66 | −0.16 | 44.47 | 44.57 | +0.10 |

No difference in the table is larger than its margin. The largest is trec-covid's with `english`, 0.67 lower: with 50 questions that can be chance, and a small real loss can't be ruled out.

Other languages, `multilingual` only, with the questions and passages described [below](#other-languages): 18 of MIRACL's languages and NeuCLIRTech in Chinese and in English, 20 sets. Their mean is 58.33 in single precision and 58.35 in 8 bits. Persian loses more than its margin, 0.88 ±0.84; among 20 sets one such result is expected by chance. The next largest changes are Yoruba +0.79 ±1.08 and Swahili −0.51 ±0.99.

## Smaller vectors

With words at 0.3, against both with full vectors:

| found by | second look | 1 million | 10 million |
|---|---|---|---|
| 64 bytes | none | −2.0 ±0.6 | −2.3 ±0.7 |
| 64 bytes | best 50, 160 bytes | −0.2 ±0.3 | −0.4 ±0.4 |
| 64 bytes | best 200, 160 bytes | −0.2 ±0.3 | −0.4 ±0.4 |
| 64 bytes | best 200, full vectors | 0.0 ±0.2 | 0.0 ±0.2 |
| 128 bytes | none | −0.4 ±0.4 | −0.3 ±0.4 |
| 128 bytes | best 200, 224 bytes | 0.0 ±0.2 | −0.1 ±0.2 |

The best 200 rather than 50 matter for what's found at all: of the judged papers, 40.2% are among the first 100 instead of 39.1% (10 million; 40.3% with full vectors).

From one to ten million the loss by small vectors hardly moves. For 465 million that's a hint and not a measurement: it's as far again from ten million, and more.

## Other models

One million, against leaf-ir's 42.9 alone and 45.1 with words at 0.5:

| | alone | licence |
|---|---|---|
| bge-small-en-v1.5 | 41.2 | MIT |
| multilingual-e5-small | 37.4 | MIT |
| bekko-embedding-v1-a25m | 37.1 | MIT |
| bekko-embedding-v1-a8m | 35.7 | MIT |
| lattice-retrieval, a table of vectors without a transformer | 31.8 (38.9 with words) | MIT |

leaf-ir has the Apache 2.0 licence.

## Documents with only a title

About half of OpenAlex has no abstract. With all abstracts taken from the judged papers, leaf-ir with words at 0.3 goes from 46.5 to 33.7, and to 39.8 when 54 in 100 of them lose it (one million, a crowd with as many bare titles as OpenAlex has).

## Other languages

leaf-ir is a model for English. In most other languages it finds little, and mixed in it pushes out what words found. Of the 18 below it helps words only in English, French, German, Spanish, Finnish and Yoruba, and bekko does better in all of those but English.

NeuCLIRTech has 110 questions about 395,927 abstracts of Chinese papers, judged at NIST and asked in Chinese or in English. MIRACL has passages of Wikipedia judged by native speakers; here 200 questions for each language (119 for Yoruba), among at most 50,000 passages. The mean is over its 17 languages other than English. Words are BM25, with pairs of characters for Chinese, Japanese and Thai. "+" means with words at 0.3.

| | Chinese papers | the same, asked in English | Wikipedia, 17 languages |
|---|---|---|---|
| words | 31.6 | 1.3 | 39.4 |
| leaf-ir | 1.5 | 5.8 | 17.2 |
| leaf-ir + | 2.3 | 6.0 | 22.3 |
| multilingual-e5-small | 22.7 | 4.7 | 67.5 |
| multilingual-e5-small + | 29.4 | 3.3 | 69.1 |
| bekko-a8m | 30.2 | 20.4 | 62.1 |
| bekko-a8m + | 34.4 | 20.3 | 64.0 |
| bekko-a25m | 32.7 | 21.5 | 67.7 |
| bekko-a25m + | 36.0 | 21.4 | 68.5 |

bekko-a8m with words is better than words by 2.8 ±2.5 on Chinese papers and by 24.6 ±1.1 on Wikipedia, there in every language. bekko-a25m is about three times as large; with words it adds 1.6 ±1.9 and 4.6 ±0.7. multilingual-e5-small was trained on other questions of MIRACL, and bekko on articles of Wikipedia in some of these languages, which helps them there. On the papers multilingual-e5-small is far behind.

So documents in other languages need a second model, and most questions in other languages shouldn't go to leaf-ir. Using bekko for everything would cost English: 37.1 instead of 42.9 (bekko-a25m, one million). How to choose the model for a question, and how to join the lists of two models, hasn't been measured. Chinese is the only language other than English with judged papers here.

An easier test covers more languages with papers: the question is a title and the answer its own abstract, among 100,416 records of OpenAlex, about 400 questions for each of 15 languages. A number is how often the answer is among the first ten.

| | English | mean of 14 others | with words |
|---|---|---|---|
| words | 87.5 | 57.8 | |
| leaf-ir | 85.5 | 47.5 | 63.1 |
| multilingual-e5-small | 83.0 | 73.9 | |
| bekko-a8m | 88.8 | 80.9 | 79.5 |
| bekko-a25m | 90.2 | 84.1 | 82.0 |

leaf-ir finds next to nothing in Ukrainian (7.0) and Arabic (11.5), and little in Russian (25.5), Korean (26.1) and Japanese (30.2). A title and its abstract share words more than a question and its answer do, so words do better here than with real questions.
