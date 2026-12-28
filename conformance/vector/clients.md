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

What the lists cost: the same 100 uploads, until nothing was left to join, took 1,955 billion instructions with them and 1,838
billion without, 6% more, and the index 1,633 MB instead of 1,575. In processor time that was 176 s on a busy computer, against
160 s without. All of them then lay in one segment. An index from before gets them by itself while the server has nothing else to do, and until then compares
all vectors as it did.

A damaged file of lists isn't noticed. It can hide a hit until the next join makes the lists anew from the vectors, but
never give a wrong score or document.

## Longer vectors, and more of them

In memory, one core, without HTTP, with other work going on. The questions are real ones too. "Before" is the time until it's known which 2,400
vectors to compare, which then takes 1 to 2 ms. Bold is what a question reads.

| vectors | numbers | segments | rows read | found | before |
|---|---:|---:|---:|---:|---:|
| 1.25M papers and texts of five judged sets, `mdbr-leaf-ir` | 384 | 2 | **541,867** | 99.2% | 3.4 ms |
| 2.5M | 384 | 4 | 524,288 | 97.5% | 5.3 ms |
| | | | **931,778** | 99.0% | 7.9 ms |
| 5M | 384 | 8 | 1,000,000 | 97.6% | 8.0 ms |
| | | | **1,600,000** | 98.7% | 11.2 ms |
| 10M | 384 | 8 | 1,545,417 | 97.3% | 11.9 ms |
| | | | 2,097,152 | 98.1% | 15.7 ms |
| | | | **2,747,409** | 98.7% | 19.3 ms |
| | | | 3,000,000 | 98.9% | 19.9 ms |
| 1.25M passages of HotpotQA, `embed-english-v3` | 1,024 | 2 | **541,867** | 99.7% | 3.9 ms |
| 2.5M | 1,024 | 4 | **931,778** | 99.6% | 7.2 ms |
| 5M | 1,024 | 8 | 900,000 | 98.9% | 7.9 ms |
| | | | **1,600,000** | 99.6% | 13.1 ms |

One million need fewer. Before each row was moved to its nearest list, 524,288 rows found 99.0% of papers in 8 segments, 99.8% of
passages of NQ (`embed-english-v3`, 1,024 numbers) and 99.8% of those of MS MARCO (`text-embedding-ada-002`, 1,536 numbers).

So a question reads 1.6 million rows of 5 million, 1.7 times as many whenever there are twice as many vectors (their number to the power of 0.78), and
at least 524,288. That is set for the papers, which need more than the passages. More than 10 million weren't measured.

While vectors are being loaded they lie in more and smaller segments, and the same rows find a little less. With 125,000 in each segment:

| vectors | segments | rows read | found | before |
|---|---:|---:|---:|---:|
| 1.25M | 10 | 541,867 | 98.8% | |
| 2.5M | 20 | 931,778 | 98.4% | |
| 5M | 40 | 1,600,000 | 98.0% | 13.2 ms |
| 10M | 80 | 2,747,409 | 97.1% | 22.5 ms |

Once the server has joined them, it's as in the table above.
