# All of OpenAlex in one index

31 December 2026. All 464,765,468 works of OpenAlex's snapshot of 14 October 2026, with all their fields, are in one index on one machine. Titles, abstracts and the names of authors are searched.

**It fits, but it isn't fast yet.** Loading took 5.9 hours on 8 cores, in two parts, and the index takes 595.8 bytes a paper. With 4 cores and the files in memory, 135 of 200 searches took over 50 ms. Those 200 were mostly picked to be hard. **None of them is a fair sample of what people look for among papers,** which we still have to measure.

## Loading

| 464,765,468 papers | sic |
|---|---:|
| ready to search, both parts together | 21,340 s |
| processor time | 58,000 s |
| most memory, files not counted | 1.6 GB |
| most on disk while loading | 278.2 GB |
| segments when all could be searched | 446 |
| on disk after joining them to 64 | 276.88 GB |
| on disk per paper | 595.8 bytes |
| the same papers as OpenAlex packs them | 675.3 GB |

- **The 5.9 hours are the two parts that count, not one run from start to end.** The first 247,758,464 papers took 6,819 s with nightly.30, until sic was killed on purpose. The rest took 14,521 s with a build that has one more change. Each part had a machine of its own, of the same kind.
- **What went wrong in between:** after the kill nightly.30 went on by itself for about 1.8 hours, up to 365.5 million papers. On the way it learned how to pack from the papers that had just come in, and used that for all that followed. New papers then took 1,650 to 2,060 bytes each, and the disk would have filled up. We stopped it, threw that part away and went on from the copy with 247.8 million, with a build that keeps what it learned first. Since nightly.31 sic avoids this in another way (8ed9f8f58), which hasn't been tried on this many papers.
- **Not in the time:** downloading OpenAlex's files and turning them into uploads, gathering the papers before each start (78 and 74 s), copying the first part to the second machine (270 s with the start), and joining at the end.
- **Joining** 446 segments to 64 took another 53 minutes, with 512 MiB allowed for it. sic held up to 729 MB and needed at most 21 GB more on the disk.
- **Later papers are larger.** Up to 334.7 million a paper takes 355 bytes, after that 1,215. They're longer, their abstracts above all. The second part of the load took 174 s of processor time a million papers, the first 81.

**Is everything there?** The number of papers is the one in OpenAlex's own list. We drew 10,000 papers by chance and compared 51 fields of each with OpenAlex's files: no value differed. Some numbers are written in another way, such as `1.0E-4` as `0.0001`, in 2,797 of the 10,000. We drew 300 papers with a DOI, looked for each by every indexed field it has a value in, and found them all. In 12 of the 10,000 OpenAlex's own files have the same JSON key twice in the abstract. That's about 1 in 470 abstracts.

## Searches with the files in memory

200 searches, one at a time, on 4 cores. **sic normally stops after 1.5 s and answers with what it has. We lifted that limit here,** and 32 of the 200 went past it. With the limit people get an answer sooner, but not the whole one.

| kind of search | searches | middle | longest | over 50 ms |
|---|---:|---:|---:|---:|
| short searches made for shops, such as `up 3` | 74 | 84 ms | 1,568 ms | 41 |
| ten short questions | 10 | 20 ms | 141 ms | 4 |
| two very common words, most cited first | 3 | 1,548 ms | 1,621 ms | 3 |
| two words, nearly always a common one first, such as `de with` | 8 | 571 ms | 16,212 ms | 8 |
| hardly more than common words, such as `the by` | 5 | 429 ms | 2,268 ms | 4 |
| phrases of common words | 4 | 1,699 ms | 2,794 ms | 4 |
| one very common word with counts per value, or four in `OR` | 3 | 1,228 ms | 1,800 ms | 3 |
| known to be slow, such as `of AND the`, one a year | 5 | 4,498 ms | 15,441 ms | 5 |
| the two slowest | 2 | 17,491 ms | 18,891 ms | 2 |
| a slow and a middling one of 43 other kinds | 86 | 176 ms | 6,689 ms | 61 |

- **The 74 short searches are the wrong ones for papers.** Until 31 December, 13:20 UTC, this page called them the usual mix. Their words come from the names of products, such as `Kids 4`, whole or half-typed, so they say how sic does with odd short searches and not how fast people get papers.
- **The slowest took 18.9 s:** `The World Bank research observer Vol 13 no 1`, where words may be left out, the most frequent first. `analysis of co`, sorted, with one paper of each type, took 16.1 s, and `the NEAR/3 of` 8.7 s.
- **58 of the 200 still waited for the disk each time,** 16 of those made for shops among them, so their times are too high. The machine has 48 GB of memory, and the index has 277.
- **Totals stop at 1,000,** as they do by default. Only the 27 Boolean searches count everything.
- Each was asked three times, or four if it still waited for the disk. The best time after the first counts.
- **More cores help some.** Those three with one very common word or four in `OR` took 1,771, 2,758 and 4,919 ms on one core, and 640, 1,509 and 397 ms on 13.

## The first search, with nothing in memory

The ten short questions, each asked of a server that has just started and shown one page of papers. The middle of three rounds, on 13 cores:

| question | time | read from the disk |
|---|---:|---:|
| `ball bedding` | 42 ms | 8 MB |
| `order statistics via wavelet transforms` | 161 ms | 41 MB |
| `maps of generalized inverses` | 323 ms | 144 MB |
| `b schwitzer c ratsimbazafy j` | 711 ms | 239 MB |
| `a s monin` | 761 ms | 267 MB |
| `set1 184463 1 analyzed` | 2,281 ms | 616 MB |
| `the headache` | 3,004 ms | 987 MB |
| `hydraulic properties of` | 3,813 ms | 1,166 MB |
| `kallion kallipolis inscribed` | 4,146 ms | 1,032 MB |
| `disease a` | 4,736 ms | 1,830 MB |

**That's far too long.** Five of the ten would have reached the limit of 1.5 s.

## Which sic, which machines

- **Loading:** nightly.30, then a84aab925, which is nightly.30 with one more change and was never published. Each on 8 cores of an AMD EPYC 7313 with 24 GB of memory. Reading one page of 4 KB from the disk takes 0.105 ms.
- **Searches:** 93407ca1, a build between nightly.30 and nightly.31, on an AMD EPYC 7713P with 48 GB of memory and 13 cores. One page takes 0.104 ms.
- **Cheaper since,** counted in processor instructions among 10.3 million papers, with the same answers: nightly.32 needs 16% fewer for usual searches, 23% fewer for half-typed ones, 28% fewer for those with typos and 51% fewer for long Boolean ones with pairs of common words in `OR`. 16 of about 5,700 got over 5% dearer, 17% at most. **We haven't measured what that gives among 465 million.**
- nightly.31 and later write their files in a new form, so for them everything has to be loaded again.

It's one load, and others used the computers and their disks too.
