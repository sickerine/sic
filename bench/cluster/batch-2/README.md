# Batch 2: small uploads, and how much one machine serves

Ten jobs for sic (https://github.com/sickerine/sic), each a file with what it decides, its cores, memory, hours and SU at the top. All engines of a job run on one node in turns, with instructions beside the times. The jobs stop themselves, use the node's own disk and public data only, need no internet and no special rights, and never start another job.

| order | job | decides | cores, GB | hours | SU at most | when |
|---|---|---|---:|---:|---:|---|
| 1 | `uploads-6.sh` with one case, alone | whether a job of full size ends well and in its time | 8, 16 | 0.35 | 2.1 | first, once nightly.31 is out |
| | `uploads-1.sh` to `uploads-6.sh`, side by side | what the README says about small uploads | 8, 16 | 1 to 1.4 each | 42.5 together | after that has been read |
| 2 | `capacity-1.sh`, 1M papers | how much one machine serves; whether step 2 has room for Meilisearch | 16, 32 | 1.75 | 21 | after 1 |
| 3 | `capacity-2.sh`, 10.3M | the same, ten times the papers | 16, 32 | 5.75 | 69 | after 2 has been read |
| 4 | `capacity-3.sh`, 50M, sic and Elasticsearch | the same, more papers than fit into memory | 16, 32 | 6.75 | 81 | after 3 has been read |
| 5 | `seekstorm.sh`, 10.3M | the SeekStorm rows of the README | 16, 32 | 3.25 | 39 | last, after its small try has been read |

**268.6 SU at most:** 44.6 for the uploads with their first run, 171 for the capacity and 5 for its small try, 39 for SeekStorm and 9 for its small try. SU are reckoned as 0.75 for a core and hour with 2 GB.

## A shop whose products change
Four jobs in the same folder, sent apart from the ten above and not in their sum. sic, Meilisearch and Elasticsearch on one node in turns, with 6 processors for the server and 2 for the clients, 2 million public products, 100 searches a second and changes beside them.

| order | job | decides | cores, GB | hours | SU at most | likely |
|---|---|---|---:|---:|---:|---:|
| 1 | `products-try.sh`, 100,000 products | whether the others are sent, and how long the warm-up is | 8, 16 | 0.5 | 3 | 2 |
| 2 | `products-b.sh`, ten minutes of new prices | whether anybody gets slower with time | 8, 16 | 2.75 | 16.5 | 10 |
| 2 | `products-a.sh`, beside b or before it | the rates for c, and Elasticsearch's better way to refresh | 8, 16 | 4 | 24 | 16 |
| 3 | `products-c.sh`, after a has been read | the README's rows on changing products | 8, 16 | 6 | 36 | 28 |

**79.5 SU at most.** Hours are reckoned from runs on another machine with two million products, not measured here.

    ./fetch.sh 31 && ./products-fetch.sh           # where there's internet
    sbatch products-try.sh                         # read it, then
    sbatch products-b.sh; sbatch products-a.sh     # read a, then
    sbatch products-c.sh

- **Right is** a text that ends with `RIGHT`, no engine with wrong answers, and in the try a warm-up that's level from the 60th second on, for each engine. If one still gets quicker then, `WARM=SECONDS` goes in front of all three others, the same for every engine.
- **`INCOMPLETE`:** the same command goes on. Whole rounds count. One that was stopped in the middle is run again by all engines, and so is, once, one in which others had 5% or more of our processors' time or we were made to wait. The text says how many were thrown away.
- **`WRONG`:** nothing more is sent. If sic loses a change or shows a wrong one, the job stops by itself.
- **`*` at an engine is a result:** its changes pile up at that rate.
- **Losses are published too.** "Quicker" is only said where the slowest round beats the other's quickest.
- **b by itself is one round.** The README's row needs the five rounds of c.

## Before
`SHARE` is lasting storage, `NODE` the node's own disk if neither `$SLURM_TMPDIR` nor `$TMPDIR` is, `OPENALEX` the folder with the 103 files of 10,300,310 papers, `PAPERS` the one with Semantic Scholar's papers-000.jsonl.gz to papers-127.jsonl.gz. `LIBRARIES` is only needed on nodes with a glibc older than 2.39, for Meilisearch: the folder with Ubuntu 24.04's libraries, `ld-linux-x86-64.so.2` among them, the same as for batch 1. The jobs make their own wrapper from it. All are exported and whole paths. In this folder, where there's internet:

    ./fetch.sh 31 && CASES=default,1000,8 MINUTES=14 sbatch --time=00:21:00 uploads-6.sh
    for i in 1 2 3 4 5 6; do sbatch uploads-$i.sh; done    # once that has been read
    sbatch capacity-1.sh                           # then
    ./seekstorm-fetch.sh && mkdir -p $SHARE/batch-2/one && ln -sf "$(ls "$OPENALEX"/*.ndjson.* | head -1)" $SHARE/batch-2/one/
    OPENALEX=$SHARE/batch-2/one TURNS=1 MINUTES=13 sbatch --time=00:45:00 seekstorm.sh
    sbatch seekstorm.sh                            # last, once that has been read

The numbers are for nightly.31, which has to be out before `fetch.sh 31`. To prove the scripts earlier: `./fetch.sh 30`, and `NIGHTLY=30` in front of `sbatch`; nothing from that is published.

## First: at most 2.1, 5 and 9 SU, each read before the others of its kind go out

| | right is |
|---|---|
| `CASES=default,1000,8 MINUTES=14 sbatch --time=00:21:00 uploads-6.sh`: the quickest case at full size, 100,000 papers | ends with `RIGHT`, three rows with 100,000 papers each, none "stopped by time". Tried like this elsewhere, 6 processors and 10 GB, with nightly.30: all three took the 100,000 papers in 12 (sic), 22 (Elasticsearch) and 71 seconds (Meilisearch), and wrote 4.4, 18.0 and 37.8 KB for each. On the cluster expect about twice the time. Its instructions couldn't be counted there |
| `COUNT=100000 TURNS=1 MINUTES=20 sbatch --time=00:25:00 capacity-1.sh` | ends with `RIGHT` |
| `seekstorm.sh` with one of the 103 files, as above | ends with `RIGHT`, and no row of SeekStorm says more than 20 GB of memory: its memory with 12 parts and with 10.3M papers hasn't been measured. With 4 parts it took 5.0 GB for only 20,000 papers |

Tried on a PC, six of the cases in one job, with 3,000 papers, 6 processors, 2 GB and 8 seconds a run: ends with `RIGHT`. For each paper sic needed 0.7 to 2.3 million instructions, Elasticsearch 10 to 20, Meilisearch 9 to 15. Written: 100 at a time sic 49 to 53 KB, Elasticsearch 15, Meilisearch 171 to 210; 1,000 at a time sic 8 to 11, Elasticsearch 12, Meilisearch 25 to 29. So the full jobs should show sic ahead in instructions everywhere, and behind Elasticsearch in bytes with small uploads. Two rounds were up to 39% apart with so few papers (Elasticsearch's bytes); instructions up to 18%. With 100,000 papers, `default,10,8` alone: sic 1.2 million instructions and 31 KB, Elasticsearch 3.9 and 23, Meilisearch 11.6 and 109, all done within 103 s. `NOT FINISHED IN THE TIME` for Meilisearch is likely with one paper at a time.

`capacity-1.sh` as it is, with 100,000 papers, one turn, 3 processors for the servers, 2 GB and nightly.30: ends with `RIGHT`, all nine rows there. Million instructions for an answer at the highest rate held (typos, exact, usual): sic 6, 1, 7; Elasticsearch 37, 17, 42; Meilisearch 31, 5, 33. sic and Meilisearch counted the same for all 100 questions in each kind, sic and Elasticsearch for 65 (typos) and 89 (exact), since they split words and forgive mistakes differently. The rates of that PC say nothing about the cluster.

`seekstorm.sh` as it is, with 20,000 papers, one turn, 4 processors for the servers and nightly.30: ends with `RIGHT`, every total the same, 48 lines. With so few papers sic answered sooner in 9 of 10 kinds when one asks, SeekStorm in all 10 with one core, and with 16 who ask SeekStorm gave more answers a second in 6 of 10. That says nothing about 10.3M.

## What would make us stop early
- **`NOT FINISHED IN THE TIME` is a result,** not a fault: an engine was too slow for the case. Likely with one paper at a time.
- **`INCOMPLETE` names what never ran.** What's there counts; the rest is sent again alone (`CASES="seen,10,1" sbatch uploads-4.sh`), after somebody has read why.
- **Any `WRONG`, `FAILED` or `NOT STARTED`:** nothing more of that kind is sent before somebody has read why.
- **uploads:** a second round (in uploads-5 and uploads-6) that's over 10% away from the first. Then the counts don't say enough, and nothing is published from them.
- **capacity:** a rate with `+` is at least that, and `under` at most: the time ended before the highest was found. If that's so in every turn, the job is `INCOMPLETE` and names it. Below each rate stands the first one that wasn't held, and how busy the server's processors were, by the server and all together. If they were under 80% busy all together for more than one engine, something else was the limit: the next step waits until somebody knows what.
- **capacity-2 isn't sent** if in capacity-1 the people were the limit ("THE CLIENTS WERE THE LIMIT") for more than one engine.
- **capacity-3 isn't sent** if at 10.3M sic or Elasticsearch holds fewer than 10 searches a second in `typos` or `exact`: then one such machine serves 10 million papers and not 50.
- **Meilisearch isn't in capacity-3.** If it doesn't take 10.3M papers within three hours or on that disk, how many it took is its answer.
- **seekstorm:** totals that differ. The times aren't published before the reason is known. The full job isn't sent if its small try shows over 20 GB for SeekStorm.

## What makes it fair
- Each engine as its makers advise, with the same processors and memory: Elasticsearch with half of the memory as heap, one shard and, once nothing changes any more, one segment; Meilisearch with its own defaults for that much memory; sic with its defaults. Elasticsearch confirms an upload once it's safe on the disk, its default.
- `typos` and `exact` count every match in all three. `usual` is each as it comes and not the same work; it stands beside them and says so.
- The rule for "holds" was written before any number: 95 of 100 answers within 200 ms, 99 of 100 within a second, none failed. Answers count from the moment they were due.
- What an engine puts off until later counts too: bytes and instructions are read again ten seconds after all can be searched, and a case in which that changes who's ahead is named and published as such.
- Every row is published, whoever wins.
- **Not comparable with the PC's numbers:** other processors, and up to 20% between two starts.

## What comes back
`$SHARE/batch-2/results/JOB-NUMBER.txt`, at most 50 lines, and the `.json` beside it, under 400 KB each. NUMBER is Slurm's, so no run overwrites another. They're copied every two minutes and at the end, also when a job is ended from outside: then its servers and its folder on the node are gone within 20 seconds. Folders and the machine's name are taken out of them. A job ends with 0 if it's `RIGHT`, 1 if `WRONG`, 3 if `INCOMPLETE`, and with 2 and `NOT STARTED` if a file or room on the disk is missing.
