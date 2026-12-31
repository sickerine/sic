# Lists of a segment's own

A segment with many vectors of a built-in model is cut into lists of its own, and a question reads the 196,608 rows
(more from 3.7 million documents on) that promise most, wherever they are ([how](../../vector/README.md#lists-of-a-segments-own)). Before, all segments had
the same lists, made from the first documents, and a question read the 128 nearest of every segment.

One million real vectors of `english` (mdbr-leaf-ir, 384 numbers): the papers of five judged sets, then records of
OpenAlex. 1,250 questions from these sets, the best 200 asked for, directly in the index without HTTP or the model.
One Zen 5 core of a Linux PC. "Before" is commit b4959a54. The million came in 100 uploads of 10,000 (three segments
afterwards) or in one (one segment).

| | 100 uploads | before | one upload | before |
|---|---:|---:|---:|---:|
| of the true best 10 among the first 10 | 84.7% | 82.7% | 85.9% | 83.1% |
| nDCG@10 | 43.78 | 43.70 | 43.66 | 43.27 |
| ms, half of the questions | 9.1 | 31.1 | 9.7 | 23.2 |
| ms, 95% of the questions | 12.8 | 43.0 | 18.2 | 32.4 |
| ms from the disk, half | 19.8 | 52.8 | 23.8 | 40.0 |
| ms from the disk, 95% | 133 | 164 | 270 | 258 |
| MB read from the disk | 19.0 | 38.4 | 27.3 | 29.4 |
| bytes on disk per vector | 199 | 195 | 200 | 196 |

With exact vectors nDCG@10 is 43.87. It's the mean over scifact, nfcorpus, scidocs, litsearch and trec-covid. Papers
of the crowd that answer a question weren't judged and count as wrong, so only differences say something.
Question by question, nDCG@10 is 0.08 ±0.57 above the version before for 100 uploads and 0.38 ±0.56 for one, so more of
the nearest are found, but the answers aren't measurably better.

A store of the version before gives the same 200 papers in the same order as it did, for all 1,250 questions. Once its
segment of a million is joined, 86.4% of the true best 10 are found, and nDCG@10 is 0.20 ±0.36 lower.

The times in memory are the means of two rounds in turns with the version before, those from the disk are one round:
before each question the system was asked to forget the files. Other jobs used the same disk, which the slowest 5% show.

## Rows read

How many of the true best 20 are among the rows that the first look keeps, on the same million.

| rows read | one upload: 800 kept | 1,600 kept | 100 uploads: 800 kept | 1,600 kept |
|---:|---:|---:|---:|---:|
| 65,536 | 91.9% | 92.4% | 89.6% | 90.5% |
| 98,304 | 94.0% | 94.6% | 92.0% | 93.0% |
| 131,072 | 95.2% | 95.8% | 93.5% | 94.5% |
| 196,608 | 96.5% | 97.1% | 95.0% | 96.1% |
| 262,144 | 97.2% | 97.9% | 95.7% | 96.9% |
| all | 98.4% | 99.2% | 97.1% | 98.3% |

The index keeps 200 for the second look, which hold 92.9% and 90.1% at 196,608 rows.

## Stopping early

The first look scores a third of a row and leaves the rest if that can't well be enough. On this million it saves
an eighth of the time (9.9 instead of 11.4 ms) and changes the first 20 of 15 of the 1,250 questions, with the same
share of the true ones. It isn't used when a question reads all that it may find.
