# Which model, and how small its vectors can be

Measured to choose how to search all of OpenAlex by meaning. The choice: [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) for documents in English, 384 numbers, kept in 64 bytes for finding and 96 more for a second look at the best 200, together with words.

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

About a third of the records isn't marked as English. Here the question is a title and the answer its own abstract, among 100,416 records, about 400 questions for each of 15 languages. A number is how often the answer is among the first ten.

| | English | mean of 14 others | with words |
|---|---|---|---|
| words | 87.5 | 57.8 | |
| leaf-ir | 85.5 | 47.5 | 63.1 |
| multilingual-e5-small | 83.0 | 73.9 | |
| bekko-a8m | 88.8 | 80.9 | 79.5 |
| bekko-a25m | 90.2 | 84.1 | 82.0 |

leaf-ir finds next to nothing in Ukrainian (7.0) and Arabic (11.5), and little in Russian (25.5), Korean (26.1) and Japanese (30.2). A title and its abstract share words more than a question and its answer do, so this test is an easy one, and it doesn't replace questions judged by people in those languages.
