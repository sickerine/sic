# At rest and with many clients

What sic, Meilisearch and Elasticsearch take while nobody asks, how long they take to start, and how many clients at once they serve. [load.py](load.py) measures it, and [readme.py](readme.py) writes the tables. How sic loads 93 million papers is [further down](#93-million-papers), and a million in 256 MB [after that](#a-million-papers-in-256-mb).

1,000,000 Hacker News records on [one of GitHub's machines](https://github.com/sickerine/sic/actions/runs/53091231877) with 4 cores, each server on 3 of them with 8 GB of memory and the clients on the fourth, medians of 5 rounds in turns. These are short titles, so the answers a second can't be compared with those of the 10.3 million papers in [elasticsearch.md](elasticsearch.md), searched on 8 cores. *At rest* is a server that has loaded them, answered one search and waits. Its memory is what only it has, without files that the system keeps in memory. Most of Elasticsearch's is the 2 GB heap that it was given, which it takes whole when it starts.

<!-- load -->
sic nightly.36, Meilisearch 1.60.2 and Elasticsearch 9.5.5, 2027-01-01.

| sic takes | than Meilisearch | than Elasticsearch |
|---|---:|---:|
| memory at rest | **2.3× less** | **537× less** |
| memory at rest right after loading 1M records | **2.7× less** | **22× less** |
| processor time at rest, a minute | **nothing** | **nothing** |
| size of the program | **11× smaller** | **46× smaller** |
| start to first answer | **3.4× faster** | **1,788× faster** |
| the same, nothing in memory | **2.5× faster** | **491× faster** |
| 4,000 silent connections | **5.3× less** | **2.2× less** |

| sic answers a second | than Meilisearch | than Elasticsearch |
|---|---:|---:|
| 1 client | **3.8× more** | **6.2× more** |
| 4 clients | **4.5× more** | **6.8× more** |
| 16 clients | **4.5× more** | **6.3× more** |
| 64 clients | **4.6× more** | **6.4× more** |
| 256 clients | **4.8× more** | **6.4× more** |
| 4,000 clients | **4.7× more** | **6.0× more** |
| 256 clients, words as spelled | **5.8× more** | **5.3× more** |

<details>
<summary>All numbers</summary>

|  | Meilisearch | Elasticsearch | sic |
|---|---:|---:|---:|
| memory at rest | 10.6 MB | 2,524 MB | **4.70 MB** |
| memory at rest right after loading 1M records | 323 MB | 2,586 MB | **119 MB** |
| processor time at rest, a minute | 18.7 ms | 481 ms | **0.0 ms** |
| size of the program | 356 MB | 1,503 MB | **32.8 MB** |
| start to first answer | 27.0 ms | 14,308 ms | **8.0 ms** |
| the same, nothing in memory | 113 ms | 22,095 ms | **45.0 ms** |
| 4,000 silent connections | 86.9 MB | 35.5 MB | **16.4 MB** |

| answers a second | Meilisearch | Elasticsearch | sic |
|---|---:|---:|---:|
| 1 client | 985 | 605 | **3,754** |
| 4 clients | 2,083 | 1,385 | **9,356** |
| 16 clients | 2,197 | 1,553 | **9,785** |
| 64 clients | 2,130 | 1,541 | **9,835** |
| 256 clients | 2,058 | 1,535 | **9,892** |
| 4,000 clients | 2,026 | 1,614 | **9,604** |
| 256 clients, words as spelled | 2,782 | 3,000 | **16,016** |

| a slow answer, ms | Meilisearch | Elasticsearch | sic |
|---|---:|---:|---:|
| 1 client | 1.50 | 3.27 | **0.72** |
| 4 clients | 3.28 | 5.94 | **1.17** |
| 16 clients | 10.4 | 17.5 | **6.94** |
| 64 clients | 34.3 | 52.0 | **12.8** |
| 256 clients | 144 | 180 | **32.4** |
| 4,000 clients | 1,994 | 3,458 | **446** |

</details>
<!-- end -->

sic is ahead in every row, but right after loading it holds 25 times as much memory as after a fresh start. That's still too much.

GitHub's machines have a helper that reads how much memory the largest processes use, once a second. It costs Meilisearch and sic about 1% ([measured](meilisearch.md#small-shops)). What it costs Elasticsearch wasn't measured, but no row here is within 5% of it.

Starting times differ from the older ones in [engines.md](engines.md): the clock now starts with the program instead of the script's own preparations, and stops at the first search that finds something in 1,000,000 records, not at the first sign of life with 31,944.

After a crash sic reads from its log which prices and other numbers changed. In a shop with 2 million products and the longest log, 279,000 changes, the first search by price then took 119 ms instead of 62 ms, once.

## 93 million papers

Every fifth file of OpenAlex's snapshot of 14 October 2026, 135 GB as OpenAlex packs them, so a fair part of all 465 million works. They have all their fields. Titles, abstracts and the names of authors are searched. There's also [an index with all of them](all-of-openalex.md).

<!-- large_load -->
sic nightly.29, 2026-12-30.

| 93,036,792 papers | sic |
|---|---:|
| ready to search | 3,153 s |
| of these it had nothing to do | 242 s |
| processor time | 11,324 s |
| most memory | 1,484 MB |
| most on disk while loading | 56.8 GB |
| on disk | 56.3 GB |
| on disk per paper | 605 bytes |
| segments | 93 |

| joined with | segments | it took | most memory | most on disk |
|---|---:|---:|---:|---:|
| 256 MiB | 91 | 11 s | 46.2 MB | 56.4 GB |
| 512 MiB | 13 | 647 s | 434 MB | 71.6 GB |
| 2 GiB, stopped early | 23 | 1,231 s | 556 MB | 62.4 GB |

| a typical search in | nothing in memory | read from the disk | files in memory | over 1.5 s |
|---|---:|---:|---:|---:|
| 13 segments | 724 ms | 243 MB | 14.3 ms | 5 of 50 |
| 23 segments | 843 ms | 286 MB | 16.0 ms | 10 of 50 |
| 91 segments | 1,307 ms | 357 MB | 19.2 ms | 25 of 50 |
<!-- end -->

- **The load** ran on 16 cores of an AMD EPYC 7313 with `--max-indexing-memory 2GiB`. The papers came in 3,027 uploads, up to three of which waited while sic worked on another. They had been sorted by subject before, which took 13 minutes and isn't in the table.
- **sic was killed once,** after 65 million papers, and started again. It went on where it was: in the end every upload had been taken once, and the number of papers was right. We didn't compare their contents. The 96 seconds before it had papers again aren't in the table either.
- **Joining.** sic writes new papers into segments of their own and joins these, while it loads and when it has nothing else to do. How many are left depends on the memory it may use for that. Each row began with a copy of the 93 segments, on 4 cores. The last one was stopped before a join of 38.9 million papers.
- **The searches** are ten questions of two to five words, five times each, on 9 cores of an AMD EPYC 7713P with 32 GB of memory, cached files included. *Nothing in memory* is a server that has just started, with none of the index's files in memory, and has shown one page of papers. *Files in memory* is the third time that the same is asked. *Over 1.5 s* counts those with nothing in memory that took longer. There sic [normally stops](goals.md#100-million-papers) and answers with what it has. Here they could take as long as they needed. Each question found the same ten papers in all three.

**With nothing in memory these searches take too long, and the more segments there are, the longer.** We haven't measured fewer than 13 with this version.

It's one load, and others used the computers and their disks too.

## A million papers in 256 MB

A million whole papers from OpenAlex, sent in uploads of 5,000, to sic in a memory group of 256 MB without swap that holds the server and the files it reads. Started without settings, sic takes a quarter of that for loading, 64 MiB. Beside it the same sic with 1 GiB for loading and no limit. sic 534331510, the memory change of nightly.35 on its base, 31 December 2026, on one of GitHub's Arm64 machines with 4 cores and 16 GB.

| 1,000,000 papers | in 256 MB | 1 GiB, no limit | in 256 MB it takes |
|---|---:|---:|---:|
| ended for want of memory | never | never | |
| instructions to load | 2,097 billion | 2,225 billion | **6% fewer** |
| files | 47 | 3 | 16× as many |
| on disk | 2,205 MB | 2,007 MB | 10% more |

Both gave the same answers to 200 searches, one word from a title each. Searching is what the small machine pays for: 47 files take 1.8 times the instructions of 3, and 2.2 GB of files don't fit into 256 MB, so most of the time goes to the disk. The 200 searches took 131 s there and 2.6 s with room. With the usual `searchCutoffMs` of 1.5 s, 22 of them stopped early in 256 MB and gave other answers, so both ran with 60 s.

## Repeat it

On Ubuntu 24.04 on x86-64, as root, with [uv](https://docs.astral.sh/uv/) installed, 8 GB of memory and 8 GB of disk to spare, and sic [built](../CONTRIBUTING.md) as `sic-server`:

```sh
export WORK=/var/tmp/load
bash bench/engines/setup.sh load                             # Meilisearch, Elasticsearch, a Python
$WORK/env/bin/python bench/load.py all $PWD/sic-server       # about half an hour
$WORK/env/bin/python bench/readme.py write
```

`load.py` has a step for each part. `--rounds 1` gives a first look.

## Setup

- **Engines:** Meilisearch 1.60.2 with its defaults, Elasticsearch 9.5.5 with one shard, no replicas, a heap of 2 GB and without its security, machine learning and GeoIP parts. Each may use 8 GB of memory, cached files included.
- **Records:** 1,000,000 Hacker News records of Meilisearch's own benchmarks, 460 MB of JSON. Titles are searched. Each engine keeps the whole record and returns it. Elasticsearch gets the words lowercased and cut beforehand, so that all three index the same ones.
- **Machine:** one of GitHub's `ubuntu-24.04` machines with 4 x86-64 cores and 16 GB. The servers have 3 of the cores, the clients the fourth. Nothing else ran.
- **In turns:** five rounds, each with the engines in another order. The tables show medians.

## Starting and at rest

Each server starts twice in a round. The first time neither its program nor its data is in memory. The second time what it needs still is. The clock runs from starting the process to the first search that gives records.

Elasticsearch is told not to ask Amazon's cloud where it runs (`AWS_EC2_METADATA_DISABLED`). Outside that cloud it otherwise waits about seven seconds for an answer at every start.

sic may not have anything left to join (`segmentsToMerge` in its statistics), or the run stops: that goes for every step.

Then all three are left alone. After 25 seconds their memory is noted and their processor time counted for a minute. *Memory* is heap, stacks and shared memory. Files that the system keeps in memory aren't in it, since it can take them back at any time.

*Right after loading* is measured apart, five times for each: a server takes in all records in an empty folder, has nothing to do for 25 seconds, answers one search, and its memory is noted 5 seconds later.

**Elasticsearch's memory is mostly its Java heap,** which it takes whole when it starts. Its size is up to whoever sets it up.

*4,000 silent connections* have each had one answer and then say nothing. The number is what the server and the system need for them on top of what was there before.

## Many clients

Each client has a connection of its own and asks the next question when it has the answer. The questions are 10,000 different ones, two to four words that stand together in a title. All words have to be in a record, and an answer has ten records. After 40 seconds of searches to warm up, each number of clients is measured for 3 seconds, 4,000 of them for 5.

- **Typos and an unfinished last word** are allowed, which is what sic and Meilisearch do without being told. Elasticsearch is asked for the same.
- **Words as spelled** is what Elasticsearch does without being told. In sic and Meilisearch typos and unfinished words are switched off for it.

sic and Meilisearch have to give the same records and totals for the first 300 questions, or the run stops. They found something for 297 of these, Elasticsearch for all 300. A refused client waits a second and asks again; refusals aren't answers. In the rounds of 1 January 2027 nobody was refused.

**The clients aren't the limit.** Asked for something that's no work, sic gives them 77,100 answers a second, about eight times as many as in any row above.
