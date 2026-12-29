# At rest and with many clients

What sic, Meilisearch and Elasticsearch take while nobody asks, how long they take to start, and how many clients at once they serve. [load.py](load.py) measures it, and [readme.py](readme.py) writes the tables into the [README](../README.md#at-rest-and-with-many-clients). The numbers there are from sic c9d9038f, Meilisearch 1.60.1 and Elasticsearch 9.5.5, 28 December 2026.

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

- **Engines:** Meilisearch 1.60.1 with its defaults, Elasticsearch 9.5.5 with one shard, no replicas, a heap of 2 GB and without its security, machine learning and GeoIP parts. Each may use 8 GB of memory, cached files included.
- **Records:** 1,000,000 Hacker News records of Meilisearch's own benchmarks, 460 MB of JSON. Titles are searched. Each engine keeps the whole record and returns it. Elasticsearch gets the words lowercased and cut beforehand, so that all three index the same ones.
- **Machine:** Linux on an AMD Zen 5. The servers have 6 cores with 12 threads, the clients 2 others with 4. Other work ran on the remaining ones.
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

sic and Meilisearch have to give the same records and totals for the first 300 questions, or the run stops. They found something for 297 of these, Elasticsearch for all 300. A refused client waits a second and asks again; refusals aren't answers. In the rounds of 28 December 2026 nobody was refused.

**The clients aren't the limit.** Asked for something that's no work, sic gives them 497,000 answers a second.
