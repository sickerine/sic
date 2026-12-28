# Lists beside the vectors of clients

An index with at least 65,536 documents finds the nearest vectors of a `userProvided`, `rest`, `openAi`, `ollama` or
`huggingFace` embedder in lists of short codes ([how](../../vector/README.md#lists-beside-exact-vectors)). It compares only
the vectors that may be the nearest, but those by their original numbers. So the score of a hit is exact, and now and then
one of the nearest isn't found. It's the same with Meilisearch, which finds fewer of them.

## Beside Meilisearch

One million real vectors of 384 numbers (papers of OpenAlex and of five judged sets, `mdbr-leaf-ir`) in 100 uploads, then
1,250 real questions from these sets, 20 hits each, one after the other over HTTP. Servers and client on one Zen 5 core
of a Linux PC with other work going on, 28 December 2026. "Found" is how many of the true nearest 20 were among the 20.

| documents that may be found | sic: found | half within | 95% within | Meilisearch 1.60.1: found | half within | 95% within |
|---|---:|---:|---:|---:|---:|---:|
| all | 99.0% | 5.0 ms | 9.5 ms | 66.1% | 9.8 ms | 52.6 ms |
| a tenth, by a filter | 99.9% | 12.9 ms | 15.8 ms | 100.0% | 81.6 ms | 98.5 ms |
| a hundredth | 99.9% | 5.3 ms | 7.7 ms | 99.9% | 14.7 ms | 17.9 ms |

The first row of sic is from the same turn as Meilisearch. In three more turns half of the questions took at most 5.4 to 6.4 ms, as
other programs used the processor. Up to 65,536 documents that may be found, all are compared. What's missing to 100% then are vectors that are as near as
the last of the 20.

Meilisearch has no setting for search effort. It looks at ten candidates for every hit that's asked for, at least 100, so it
finds more of the true nearest 20 if more hits are asked for. These are its answers to the first questions of the same
sets, about all documents:

| hits asked for | questions | found among the first 20 | half within | 95% within |
|---|---:|---:|---:|---:|
| 200 | 400 | 84.3% | 32 ms | 73 ms |
| 500 | 200 | 93.0% | 91 ms | 553 ms |
| 1,000, the most by default | 200 | 95.3% | 143 ms | 368 ms |

So at the quality that comes nearest to sic's, 95% against 99%, half of its answers take 143 ms, and of sic's 5 ms.

What the lists cost: the same 100 uploads, until nothing was left to join, took 173 s of processor time with them and 160 s
without (means of two loads each), 11% more instructions, and the index 1,633 MB instead of 1,575. An index from before gets them by itself while the server has nothing else to do, and until then compares
all vectors as it did.

A damaged file of lists isn't noticed. It can hide a hit until the next join makes the lists anew from the vectors, but
never give a wrong score or document.

## Longer vectors, and more of them

In memory, one core, without HTTP. The questions are real ones too. "Before" is the time until it's known which 2,400
vectors to compare, which then takes 1 to 2 ms.

| vectors | numbers | segments | rows read | found | before |
|---|---:|---:|---:|---:|---:|
| 1M papers | 384 | 1 | 524,288 | 99.5% | 3.3 ms |
| the same | 384 | 8 | 524,288 | 99.0% | 3.8 ms |
| 1M passages of NQ, `embed-english-v3` | 1,024 | 1 | 524,288 | 99.8% | 3.8 ms |
| 1M passages of MS MARCO, `text-embedding-ada-002` | 1,536 | 2 | 524,288 | 99.8% | 3.6 ms |
| 1.25M passages of HotpotQA, `embed-english-v3` | 1,024 | 2 | 524,288 | 99.6% | 3.5 ms |
| 2.5M | 1,024 | 4 | 524,288 | 98.8% | 4.2 ms |
| | | | 786,432 | 99.4% | 5.2 ms |
| | | | 1,048,576 | 99.6% | 6.7 ms |
| 5M | 1,024 | 8 | 524,288 | 96.9% | 5.9 ms |
| | | | 786,432 | 98.2% | 6.7 ms |
| | | | 1,048,576 | 98.8% | 8.4 ms |
| | | | 1,572,864 | 99.4% | 11.0 ms |

A question reads 524,288 rows, or a fifth of them in an index with more than 2.6 million, to find about as many there.
