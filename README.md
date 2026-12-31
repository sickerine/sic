# Searches with words of papers' titles among all of OpenAlex, 31 December 2026

The 478 searches of `papers-465.json` in a store of 464,765,468 papers: 64 segments, 276.9 GB, format 8. One search at a time on 4 cores of an EPYC 7713P, with 48 GB of memory, so not all files fit. sic's limit of 1.5 s was lifted, its memory for indexing was the usual one, and the segments were kept apart. `n` is the place in the list, from 1 on.

**times** is 93407ca11f19ccf2ff94b6ec8b6c067c847f41c1, timed by `bench/timed.py`.
- `result.txt`: the summary, with and without searches that waited for the disk each time.
- `searches.tsv`: a line for each search, `asks.ndjson` one for each single ask, `time-4.json` what `timed.py` wrote.
- `replies.ndjson.gz`: the whole replies of the 149 searches whose last word is cut.
- `pages.tsv`: how many titles on each of these pages have the words side by side. The details of the score also count abstracts and authors' names, so the titles are the count to trust. `differ.tsv` has the papers where the two disagree.
- `profiles/`: the four slowest of the 149, `perf script -F ip,sym` of every 4,000,037th instruction outside the kernel. `profiles.json` has the instructions a search, as downloaded and with the names of functions.

**four-threads** is 02afd223f4539192345313a466d34de17a609ca6 against a84aab925434172dd08774aa38499edfe229a959, the 149 searches in turns, three rounds. In `asks.ndjson.gz` round 0 doesn't count, and round 4 is only there if a build waited for the disk in all three.

**causes** is 93407ca1 again: 60 searches over 40 ms and ten fast ones, by `why465.py`. `why.ndjson` has a line for each, `stacks-N.txt.xz` the samples of four.
