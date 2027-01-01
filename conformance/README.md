# Conformance

Four ways to find out how close a program is to Meilisearch 1.60.2. All take the path of a server program that understands Meilisearch's command line, and start it themselves, with folders and ports of their own. [not-tested.md](not-tested.md) says what they don't check.

| Command | What it does | Meilisearch 1.60.2 itself |
|---|---|---|
| `./run.sh BINARY [FILTER]` | Meilisearch's integration tests, and the tests of its search library, over HTTP | 1180 of 1180, 1 minute |
| `./js.py BINARY [FILTER]` | the tests of the JavaScript SDK | 1765 of 1765, 1 minute |
| `./clients.py BINARY [CLIENT ...]` | the tests of the other SDKs and of integrations | [the table below](#client-test-results), an hour |
| `./compare.py BINARY` | the same random questions to Meilisearch and the program | no new differences |

`python3 markers.py MEILISEARCH BINARY` compares the byte limits on crop markers and highlight tags, including the errors when several things are wrong at once.

They need Python 3.9, git, and `cargo` (for `run.sh`), Node and `pnpm` (for `js.py`) or Docker (for `clients.py`: Docker Desktop, or Docker on Linux). The first run fetches the tests and builds them, which takes several minutes and 10 GB for `run.sh`. It does so again after a change in `official/`, in a new folder; old ones can be deleted.

| Variable | For |
|---|---|
| `SIC_CONFORMANCE_DIR` | where sources, builds and results go, instead of `~/.cache/sic-conformance` |
| `MEILISEARCH_SOURCE`, `MEILISEARCH_JS_SOURCE` | a folder with a clone to fetch from, instead of GitHub |
| `MEILISEARCH_BINARY` | the Meilisearch 1.60.2 that `compare.py` compares with |
| `SIC_START_SECONDS`, `SIC_REQUEST_SECONDS`, `SIC_TASK_SECONDS`, `SIC_TEST_SECONDS` | how long `run.sh` waits: 20, 60, 60 and 120. Lower ones save time while much is missing. |

## Results

| [Tests passed](https://github.com/sickerine/sic/actions/runs/53164930335) | Meilisearch 1.60.2 | sic nightly.37 | skipped by both |
|---|---:|---:|---:|
| Meilisearch's own tests¹ | 1,180 | 1,174 | 22 |
| tests of its JavaScript SDK | 1,765 | 1,763 | 11 |

| Same answers as Meilisearch 1.60.1 | sic | matches | compared |
|---|---|---:|---:|
| [ordinary searches](#ordinary-searches) | nightly.13 | **54,000** | 54,000 |
| random hard searches, right and in time² | nightly.36 | 1,125 | 1,128 |

- ¹ Of the 22 [tests left out](not-tested.md#1-skipped-when-running), 12 need Meilisearch's own files or its search queue, one tests nothing and Meilisearch's authors switched off nine. The goal is to pass all but the [differences on purpose](not-tested.md#4-where-sic-differs-on-purpose). The [JavaScript tests left out](js-left-out.txt) need the Enterprise Edition or a paid service.
- ² Many features at once, on a million books, with sic nightly.36. None is wrong: in the other 3 Meilisearch is the slow one, so that there's no whole answer to compare with.
- Meilisearch's own tests and the JavaScript SDK ran on nightly.37 with `--search-mode=meilisearch`, ordinary searches on nightly.13, hard searches on nightly.36.

### Client test results

The tests of Meilisearch's SDKs and integrations [ran against both servers](https://github.com/sickerine/sic/actions/runs/52645124572/job/162921193743), Meilisearch 1.60.1 and sic nightly.25, on GitHub's Linux machines on 30 December 2026. **Bold** means as many tests passed with sic. The [count](#other-clients) leaves out 34 skipped tests on each server, including JavaScript tests that [need the Enterprise Edition or a paid service](js-left-out.txt).

| Client | tests | pass with Meilisearch | pass with sic |
|---|---:|---:|---:|
| JavaScript | 1,765 | 1,765 | 1,763 |
| Python | 407 | 405 | 404 |
| PHP | 734 | 720 | **720** |
| Ruby | 467 | 467 | 463 |
| Go | 955 | 951 | 946 |
| Java | 358 | 358 | **358** |
| .NET | 580 | 580 | **580** |
| Rust | 406 | 406 | **406** |
| Swift | 273 | 273 | **273** |
| Dart | 235 | 235 | **235** |
| command line | 103 | 103 | **103** |
| InstantSearch, autocomplete | 282 | 282 | **282** |
| Rails | 175 | 175 | **175** |
| Laravel Scout | 17 | 17 | **17** |
| Symfony | 500 | 500 | **500** |

Of 7,257 tests, 20 failed with both servers. Sixteen need the Enterprise Edition and four need a template feature missing from 1.60.1.

Twelve more failed with sic. Four Go tests and their parent expect [4,096 bytes on disk](not-tested.md#1-skipped-when-running) where sic used 1,281. Two JavaScript tests ask for the documents of a task [after it has finished](not-tested.md#tests-that-fail-when-the-server-is-quick). One Python test expects to wait for a second poll and four Ruby tests expect a timeout.

## The tests of others

`run.sh` and `js.py` print the score per area, what the failures have in common, and what's newly broken since the last full run of the same program, or since `--against RUN`. The folder they name at the end has:

- `failures.jsonl`: for each failure the last request, what was expected and what came;
- `logs/TEST.txt` (`run.sh`): all requests and answers of the test;
- `results.json`: the state of every test.

`--jobs N` says how many tests run at a time, 4 if it isn't given.

Nothing leaves the machine but downloads of models from Hugging Face: `js.py` replaces the services that the SDK's tests name, such as OpenAI, by [one of its own](elsewhere.py), and `compare.py` doesn't send settings with an embedder that calls one. With the models downloaded, Meilisearch passes everything without a network.

How it works: [official/prepare.py](official/prepare.py) takes a checkout of Meilisearch, applies [a patch](official/meilisearch.patch) and adds [app.rs](official/app.rs) and [external.rs](official/external.rs), which send to a process what the tests used to send to a library. The folder [official/milli](official/milli) is a stand-in for Meilisearch's search library that does its work over HTTP, and milli's tests are translated to it.

## Other clients

    ./clients.py BINARY
    ./clients.py BINARY php laravel

Each client's tests run in a container, at the commit and with the command and settings that [clients.py](clients.py) lists, which are those of the client's own checks on GitHub. The server gets port 7700, because some tests have it send documents to itself there. Ruby's client waits only a second for an answer, so its failed tests run again, twice at most, for every server alike. It prints how many passed; what the tests said is in the folder it names. Some fail against Meilisearch too: their authors test with the Enterprise Edition. `docker volume ls -q -f name=sic-clients-` lists what it leaves in Docker besides images.

[clients.yml](../.github/workflows/clients.yml) does this on GitHub for a nightly as people download it, and for Meilisearch 1.60.2, with a machine for each client and the JavaScript SDK too. It's started by hand:

    gh workflow run clients.yml -f version=0.1.0-nightly.1

Its summary is [the table above](#client-test-results) with both versions. What the tests said is kept for 30 days with the run.

## Random comparison

    ./compare.py BINARY --seconds 60
    ./compare.py BINARY --documents movies.json
    ./compare.py BINARY --documents movies.json --whole --cases 1
    ./compare.py BINARY --large --seconds 600
    ./compare.py BINARY --often legacySearch --cases 1
    ./compare.py BINARY --network both --seconds 600
    ./compare.py BINARY --changes --seed 1 --cases 20
    ./compare.py BINARY --replay FAILURE.json

`--changes` asks the same sorted searches with distinct values and a score threshold on five versions of one index. It changes one document at a time, takes a field out of search, edits it again and puts the field back. Each time it also asks for facet values that came and went. This is the `changes` round of `batch.sh random`.

Each failure is made as small as possible and written to a file, which `--replay` runs again. The same `--seed` gives the same cases. `--nested` asks for fields inside other fields ([nested.py](nested.py)), among up to 9,000 documents. `--large` has 10,000 documents that come in several parts, and `--large 1000000` a million, for what a program only does then. Above 20,000 it makes only the question small and not the documents; `--seed SEED --case NUMBER` runs one case again. An answer also counts as different if it takes more than 3 seconds and 50 times as long as Meilisearch's. `--network` compares two networks of two servers: `both` puts Meilisearch's against the program's, `near` has the program ask a Meilisearch, and `far` has a Meilisearch ask the program. [cases.py](cases.py) has the words and makes the cases. `--tolerance 1e-6` lets scores be a little different, and `--skip embedders,vector,hybrid,similar,_vectors` leaves out what a program can't do yet. `--often rankingScoreThreshold,page,facets` puts these in most searches, to try what they do together. It also takes settings, such as `stopWords`, and with `synonyms` or `stopWords` most searches ask for one of them. It takes `languages` (words of several in one document), `beginnings` (of 100 words or more), `far` (texts of 300 to 1,500 words, and searches for words that only they have), `federation` and `settings` (changed between searches). If a server breaks down, also while a failure is made small, the requests go to `ended-1.json` and what it wrote last to `ended-1.log`, one pair for each place in the code.

[known.txt](known.txt) describes the differences that are known, most of them Meilisearch's own, by what the request, the ones before it and the differing places look like. `compare.py` makes such a case small too, and if what's left fits an entry it only counts it: `19  known: maps, Meilisearch's`. The rest is new, and only that makes it end with 1. An entry can hide a new fault that looks the same, so keep its lines narrow and take it out when its cause is gone; [filter/shapes.py](filter/shapes.py) checks the maps against the true answer.

## Ordinary searches

    ./ordinary.py BINARY MEILISEARCH movies.json --seed 1
    ./ordinary.py BINARY MEILISEARCH papers.ndjson --text abstract --documents 3000 --seed 1

The random comparison above looks for rare things. [ordinary.py](ordinary.py) says how often people would see them: it takes two to five words from a real document, misspells or joins some, leaves the last one unfinished in 40% of the searches, and compares the whole answers, scores and totals too.

sic 0.1.0-nightly.13 and Meilisearch 1.60.1, 29 December 2026, 5,000 of the movies from Meilisearch's documentation with title and overview, and 3,000 works of [OpenAlex](https://openalex.org) with title and abstract. Two thirds of the searches use the default ranking rules, the others put nearness before typos:

| | searches | other documents or order | only other scores | only another total |
|---|---|---|---|---|
| default settings, seeds 1 to 3 | 54,000 | 0 | 0 | 0 |
| `proximityPrecision: "byAttribute"`, `matchingStrategy: "all"`, seed 4 | 18,000 | 0 | 2 | 0 |
| the same without typos in titles, half of the searches in one field, seed 5 | 18,000 | 1 | 0 | 0 |
| in one field with a `rankingScoreThreshold`, seed 6 | 18,000 | 0 | 0 | 1 |

An earlier run with other searches found one more, also with default settings: for `danis in`, two of 5,000 movies came too early, because `danis` can be `dan is` and more than 100 words begin with `in`. The total that differs is [described with the other differences](not-tested.md#3-not-in-the-random-comparison).

## Ten everyday uses

    ./everyday.py MEILISEARCH BINARY papers.ndjson --seed 1
    ./everyday.py MEILISEARCH BINARY papers.ndjson shop keys --seed 2 --out FOLDER

[everyday.py](everyday.py) does what people do who move over, with 20,000 works of [OpenAlex](https://openalex.org), as `bench/openalex.py --first 20000 FOLDER` writes them, and a made-up shop. Two Meilisearch get the same requests, so what Meilisearch answers in two ways isn't counted. Where a search differs, a new Meilisearch and a new sic get the same documents and are asked too. All parts take about three minutes. It ends with 1 if anything differs. Each push to main does the shop, CSV, the lists of tasks and words with meaning, and each nightly all of it, on x86, ARM and macOS.

sic c5eeeccc4 and Meilisearch 1.60.2 on [an ARM machine at GitHub](https://github.com/sickerine/sic/actions/runs/52857094634), 30 December 2026, one to six seeds a part:

| | requests compared | sic otherwise | Meilisearch right only in a new index¹ |
|---|---:|---:|---:|
| papers in 59 languages in one index, default settings | 11,148 | 0 | 0 |
| a shop: filters, facets, pages, what InstantSearch sends, prices and stock that change | 2,816 | 0 | 0 |
| whole papers, with marks and cuts in every field² | 1,264 | 0 | 0 |
| many searches in one request, by index and as one list | 1,204 | 0 | 0 |
| CSV | 1,110 | 0 | 0 |
| settings that change while documents come in, and nobody waits³ | 3,024 | 0 | 18 |
| lists of tasks and batches, page by page, canceling and deleting | 842 | 0 | 0 |
| keys and tenant tokens, and what a browser asks before | 1,595 | 0 | 0 |
| dumps both ways, snapshots, and going on from there | 1,497 | 0 | 0 |
| words and meaning together⁴ | 5,097 | 0 | 0 |

- ¹ It keeps what words once began with, [as described](not-tested.md#3-not-in-the-random-comparison). A new Meilisearch with the same documents answers as sic does.
- ² But for [the last digit of long numbers](not-tested.md#4-where-sic-differs-on-purpose), which Meilisearch misreads.
- ³ Against a Meilisearch that gets each request once it's done with the one before. One that isn't waited for had other documents in four of six runs, since [a task that fails takes others with it](not-tested.md#4-where-sic-differs-on-purpose).
- ⁴ But for the last bits of the scores of vectors, up to 0.00000025.

## Indexes made for one fault

    ./aimed.py distance MEILISEARCH BINARY --seed 1 --seconds 60
    ./aimed.py distance MEILISEARCH BINARY OTHER --distinct .6
    ./aimed.py numbers MEILISEARCH BINARY --documents 70000

Some faults need thousands of documents of one shape, or a search and an index that `compare.py` hardly ever has together. [aimed.py](aimed.py) makes them, for five ways to go wrong: `distance` for a sort by distance after a rule about words, `letter` and `uneven` for a word or a letter that thousands of documents have, and `numbers` for many small uploads that change numbers, with `kill -9` in between. `rivals` is for `distinct` on a field with several values: it asks many indexes, most of them small. What each can notice, and what it can't, is at its top, tried with versions broken on purpose. It takes several programs at once, prints the first differences of each and ends with 1 if there are any. `distance` also works out the answer from Meilisearch's rule, so it says if it's Meilisearch that doesn't follow it. `letter` and `uneven` load 440,000 and 1.5 million documents first, most of the latter empty, so they take minutes to begin.

## On a machine of its own

    CORES=8 MINUTES=60 ./batch.sh random 7001
    CORES=8 MINUTES=60 ./batch.sh large 7001

[batch.sh](batch.sh) is for a machine that has nothing of ours, such as a node of a cluster. It gets Meilisearch, builds sic and compares until the time is over: `random` with `compare.py` in six ways, `aimed.py rivals`, `lives.py` in short and long lives, `everyday.py` and `hurried.py`, `large` with [large.py](large.py) and [filter/distinct.py](filter/distinct.py) in indexes of 200,000 documents. The summary counts what's new and what's known. The same command again goes on where it stopped, and another number gives other cases. If the machine is held still during a round, what differs in it is asked again, up to twice.

    ./hurried.py BINARY --seed 1 --indexes 4 --seconds 120

[hurried.py](hurried.py) needs no Meilisearch. It fills indexes of 70,000 to 200,000 documents and asks 13 kinds of searches when little of what they need is at hand: from many clients at once, while the time limit changes between 1 and 60 ms, and then each right after a start, with the server's files put out of memory. Nothing says what a search that's cut off has to find, so it only counts servers that go away and answers that are errors. A search that waited for the disk has to give the same answer when it's asked again. The databases are in `TMPDIR`, which has to be on a disk for that.

## Whole lives

    ./lives.py MEILISEARCH BINARY --seconds 600
    ./lives.py MEILISEARCH BINARY --long 3000 --lives 3
    ./lives.py MEILISEARCH BINARY --replay FAILURE.json
    ./lives.py MEILISEARCH BINARY --guides
    ./lives.py MEILISEARCH BINARY --guides tenant_token settings

`compare.py` tries every kind of search on one or two indexes. `lives.py` tries what happens to a server over time: both start empty and get the same long list of requests, with up to four indexes that are swapped, renamed and deleted, documents as JSON, lines and CSV, edits by function, settings before, between and after them, keys and tenant tokens, tasks that wait and are done together, restarts, `kill -9` while sic works, and starts from dumps and snapshots, also from each other's dumps. After each write it compares everything there is, with the numbers of tasks and batches, and in between whole answers. What it leaves out is listed at its top. It makes failures small as `compare.py` does, and says whether one of the two answers otherwise after a start from its own dump, which tells a fault of sic from a Meilisearch that contradicts itself. If only Meilisearch changes its answer to a question, and then to sic's, that's counted under a name of its own, and only the first one is written to a file. A server that breaks down is reported as `compare.py` does it. With `--long 3000` a life has one index of about 3,000 documents, which 300 changes come to, and earlier searches are asked again after each.

With `--guides` it goes through [guides.json](guides.json) instead, which isn't random: what Meilisearch's documentation tells people to do, with every value it names, the wrong ones too, and also twice, halfway, before something it needs, or with the names of older versions. `pages/` has the settings and searches that the pages show, the others are written for what the pages say in words. A guide is a list of steps as `--replay` takes them, so what's found elsewhere can be put there. What needs somebody else's server stays out: embedders that are asked for vectors, chats, exports and pages about Meilisearch Cloud.

## Many clients at once

    server/held.py BINARY --held 200

It holds that many uploads open that send a little at a time, and answers that aren't read, with searches, uploads and changes of settings in between that have to stay quick. It ends with clients that hang up and a server that's killed, which may leave no files behind.

    server/overload.py BINARY --clients 200 --waiting 5

It asks for more searches at once than may run and wait, and counts who is refused. Run it for both programs on the same machine: the refusals have to be the same. When they come and how many there are differs, see not-tested.md.

    server/parked.py BINARY

It holds up the disk while many more uploads wait for it than there are threads, plainly and with TLS. Nobody may hear of a task before it's safe, and everything else has to be answered meanwhile. Then some clients hang up, the disk refuses or is full, or the server is killed or stopped, after which everyone has to have heard of their own task and every task that was promised has to be there. It runs on Linux and needs `cc`, `openssl`, `unshare` and `nsenter`.

## Searches while the index changes

    filter/beside.py BINARY --seconds 60 --seed 1

Six clients search with `distinct` while values move between documents, documents come and go, and two indexes change places or are made again. Every change leaves the same values in the index, so each has to come exactly once, whatever state a search sees. It finds a search that uses what was kept for another state. It needs nothing but the program, and works for Meilisearch too.

## Memory for joins

    server/joins.py BINARY
    server/joins.py BINARY --memory 64 --only distinct

It loads records with one very large column, with sixty small ones, or with a value of its own in each, and has a server that may only use so much memory join the segments. It looks all the time at what the server holds, which may be 4 MB more than that, until nothing is left to join. An estimate that's eight times too low is found with the large column. It takes about ten minutes and runs on Linux.

## HTTPS

    server/secure.py MEILISEARCH BINARY

It gives both programs good and bad certificates, sends the same requests with TLS and without, whose answers have to be the same to the byte, and then clients that say nothing, know only old versions or vanish. It needs `openssl` 3.0.

## Folders that aren't its own

    server/folders.py MEILISEARCH BINARY

It starts sic on Meilisearch's data, on a folder of something else, on data that has lost its log and on data that another server is using, plainly and with every kind of import, and compares each file before and after. It also imports files that break off, and starts again after `kill -9`.

## Every way to start

    server/start.py MEILISEARCH BINARY
    server/start.py MEILISEARCH BINARY --only dump --show

It starts both programs some 480 times, with each option, variable and entry of the configuration file, good and bad, on data, dumps and folders of every kind, and ends them with each signal. It compares whether they run, what they end with, what they answer and which files they leave, and prints where that isn't the same. [not-tested.md](not-tested.md) says where it isn't to be.

## Heads of requests and the log

    server/heads.py MEILISEARCH BINARY
    server/logs.py MEILISEARCH BINARY

The first sends some 1,500 heads that are unusual or wrong, with every byte in each place, two hosts or two lengths, and compares the status and whether the connection ends. The second compares what `/logs/stream` tells of the same requests in both forms and for many targets.

## What clients and receivers see

    tasks/answers.py MEILISEARCH BINARY --seed 1
    tasks/answers.py MEILISEARCH BINARY --large

This compares headers, errors and new tasks for requests with repeated encoding offers, refused responses and uploads around a 64-byte limit. It tries fixed lengths and chunks with plain, gzip, deflate and Brotli bodies. With `--large` it also sends a gzipped request one byte over the default limit.

It subscribes while a task runs, takes date bounds from real tasks and compares the pages before and after cancellation and deletion. It checks document counts and average sizes after settings changes and deletes. A receiver refuses the first document upload and delays the first webhook response through an edit. It records the export sizes and IDs on every attempt, and the address, headers and tasks of each webhook call.

## Networks

    server/network.py MEILISEARCH BINARY

It asks a network of two servers while the other one has trouble: a wrong key, no such index, networks switched off, twelve kinds of wrong answers, one that comes too late, or nobody there. Errors that only come up in a network with a leader need the Enterprise Edition and [aren't tested](not-tested.md).

## Chats

    server/chat.py MEILISEARCH BINARY

Has random conversations with both. The model behind them is a script: it asks for searches, good ones and bad ones, several at once, and talks, sends errors or nonsense, or breaks off, in pieces cut anywhere. What the client gets has to be the same to the byte, apart from random ids, and so has everything that the model is asked: the prompts, the descriptions of the indexes and their facets, and the documents found. Settings, sources, keys and tenant tokens change from one conversation to the next. Meilisearch does several searches of one request in any order, so they're put in order before. At the end it looks whether each piece of an answer comes at once, and whether the model hears that a client has left.

## An hour of use

    server/endurance.py BINARY --minutes 60 --records 50000

Eight clients search in every way while records come and go, settings change, indexes swap places, dumps and snapshots are made, and other clients vanish halfway. How much there is stays the same, so whatever keeps growing is a leak. Every minute it prints memory, open files, connections, threads, disk and the time of 100 fixed searches, and in the end it compares every document with what was sent. A second server that's left alone gets the same minute of searches at the start and at the end, to tell its age from a busy machine. It works for Meilisearch too.

## Two versions of sic, and kills

    versions/searches.py OLD NEW WORK --seeds 1-16
    versions/kills.py SIC WORK --seeds 1-16

`OLD`, `NEW` and `SIC` are commits, which they build, folders with a commit checked out, or paths of programs. They need Blood as [CONTRIBUTING.md](../CONTRIBUTING.md) installs it, with Clang 16 or newer and lld, git and Python 3.9, `kills.py` a C compiler too. Everything goes into the folder `WORK`. Blood fetches sic's libraries with git and the network. Where one of them is missing, give folders for them and do that part before, with the same `WORK`: `--fetch` only fetches, `--prepare` builds too. After that the same command without them needs neither.

`searches.py` puts papers from [OpenAlex](https://openalex.org) into three folders with each version and compares the answers to the same random searches. `kills.py` has a version go on with folders that it wrote, kills it at a chosen change of a file, before, after or in the middle of it, and looks for documents or answers that changed. Then it damages bytes of files: no document may come back changed without an error.

After each round they write `searches-OLD-NEW.json` or `kills-SIC.json`, with every fault and what's needed to see it again, and a short `.txt` of it. The `.jsonl` of `searches.py` has the time of each search with both versions. Started again with the same `WORK`, they go on after the last round. They end with 1 if there's a fault.

## Checking the checks

`faulty.py` is Meilisearch with a known fault. All three have to find it:

    FAULTY_ENGINE=$MEILISEARCH_BINARY FAULT=score ./compare.py ./faulty.py
