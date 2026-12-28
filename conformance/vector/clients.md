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

Since then a question about all documents reads 317,000 rows of these vectors instead of 524,288, and the lists are better. That wasn't timed again.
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

What the lists cost: the same 100 uploads, until nothing was left to join, took 1,996 billion instructions with them and 1,838
billion without, 9% more, and the index 1,633 MB instead of 1,575. In processor time that was 186 s on a busy computer, against
160 s without. All of them then lay in one segment. Since then the joins of less than a million vectors do a little less work. An index from before gets them by itself while the server has nothing else to do, and until then compares
all vectors as it did.

A damaged file of lists isn't noticed. It can hide a hit until the next join makes the lists anew from the vectors, but
never give a wrong score or document.

## Longer vectors, and more of them

How many rows of the lists a question about all documents has to read, and how many of the true nearest 20 are then found.
The vectors are 384 numbers of papers and of texts of five judged sets (`mdbr-leaf-ir`), the 1,250 questions real ones, and each segment has
1.25 million vectors. 2,400 of them are compared by their original numbers.

| vectors | rows read | found |
|---|---:|---:|
| 1.25M | 300,000 | 98.6% |
| | 400,000 | 99.1% |
| 2.5M | 650,000 | 98.7% |
| | 780,000 | 99.0% |
| 5M | 1,200,000 | 98.6% |
| | 1,350,000 | 98.8% |
| | 1,600,000 | 99.0% |
| 10M | 2,300,000 | 98.6% |
| | 2,747,409 | 98.8% |

So a question reads 1.35 million rows of 5 million, 1.87 times as many whenever there are twice as many vectors (their number to the power of 0.9), and
at least 131,072. That finds 99.0% among 1.25 million, and 98.8% among 2.5 and 5 million. More than 10 million weren't measured.

### With a filter

The same 5 million vectors and questions, with filters on what the papers say about themselves. "Needed" is how many rows of the
lists have to be read until they hold 98% of the true nearest 20. "Found" is what 2.1 million rows give, about 120 MB, when the 5,000 best of them that
the filter leaves are compared by their original numbers.

| filter | leaves | needed | found |
|---|---:|---:|---:|
| none | 100% | 0.86M | |
| by chance | 20% | 1.00M | 99.4% |
| | 4% | 1.15M | 99.4% |
| | 1% | 1.32M | 99.3% |
| | 0.1% | 1.82M | |
| some authors | 20% | 1.09M | |
| | 4% | 1.20M | 99.3% |
| | 1% | 1.30M | 99.3% |
| | 0.1% | 1.72M | |
| years, the newest or the oldest | 20% | 1.21M, 1.25M | 99.0%, 99.3% |
| | 4 to 5% | 1.33M, 1.58M | 99.1%, 99.0% |
| | 1% | 1.69M | 99.0% |
| | 0.1% | 1.97M | |
| the domain of physical sciences | 28% | 1.39M | 99.0% |
| the domain of social sciences | 30% | 1.79M | 98.0% |
| the field of social sciences | 13% | 1.84M | 98.0% |
| the domain of life sciences | 12% | 1.32M | 99.1% |
| one of four fields | 3 to 4% | 1.49M to 1.85M | 98.5 to 98.9% |
| one of four smaller fields | 1% | 1.54M to 1.99M | 98.3 to 99.1% |
| one of four topics | 0.1% | 1.70M to 2.39M | |

What matters is which part a filter leaves, not how large it is. The nearest papers of a subject that the question isn't about lie in
lists far from it. If a filter leaves the question's own field, 1.06 million rows are enough. So a question with a filter reads 1.6 times as many rows as one
without and compares 5,000 vectors, whatever the filter. If it leaves at most 65,536 documents, 100 MB of these vectors, all of them are compared
and nothing is missed.

While vectors are being loaded they lie in more and smaller segments, and the same rows find a little less. 388,000 rows of 1.25 million vectors
find 97.9% in ten segments, 723,000 of 2.5 million 98.4% in four, and 1.35 million of 5 million 97.2% in forty. Once the server has joined them
into segments of a million or more, it's as above. Moving each row to its nearest list twice in small joins too would find 0.2 to 0.4 points more
until then, for 9% more work of a load in small uploads.

Passages need fewer rows than papers. These were counted when each row of a list was moved to its nearest list once and not twice, in segments of 625,000 or
1.25 million vectors. "Before" is the time until it's known which vectors to compare, in memory on one core, with other work going on:

| vectors | numbers | rows read | found | before |
|---|---:|---:|---:|---:|
| 1.25M passages of HotpotQA, `embed-english-v3` | 1,024 | 541,867 | 99.7% | 3.9 ms |
| 2.5M | 1,024 | 931,778 | 99.6% | 7.2 ms |
| 5M | 1,024 | 900,000 | 98.9% | 7.9 ms |
| | | 1,600,000 | 99.6% | 13.1 ms |
