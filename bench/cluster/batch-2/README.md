# Batch 2: small uploads, and how much one machine serves

Eight jobs for sic (https://github.com/sickerine/sic), each a file with what it decides, its cores, memory, hours and SU at the top. All engines of a job run on one node in turns, with instructions beside the times. The jobs stop themselves, use the node's own disk and public data only, need no internet and no special rights, and never start another job.

| order | job | decides | cores, GB | hours | SU at most | when |
|---|---|---|---:|---:|---:|---|
| 1 | `uploads-1.sh` to `uploads-4.sh`, side by side | what the README says about small uploads | 8, 16 | 1.4 each | 34 together | first, once nightly.31 is out |
| 2 | `capacity-1.sh`, 1M papers | how much one machine serves; whether step 2 has room for Meilisearch | 16, 32 | 1.75 | 21 | after 1 |
| 3 | `capacity-2.sh`, 10.3M | the same, ten times the papers | 16, 32 | 5.75 | 69 | after 2 has been read |
| 4 | `capacity-3.sh`, 50M, sic and Elasticsearch | the same, more papers than fit into memory | 16, 32 | 6.75 | 81 | after 3 has been read |
| 5 | `seekstorm.sh`, 10.3M | the SeekStorm rows of the README | 16, 32 | 3.25 | 39 | last |

**244 SU at most, 171 of them for the capacity, and 7.5 for the two small tries.** SU are reckoned as 0.75 for a core and hour with 2 GB.

## Before
`SHARE` is lasting storage, `NODE` the node's own disk if neither `$SLURM_TMPDIR` nor `$TMPDIR` is, `OPENALEX` the folder with the 103 files of 10,300,310 papers, `PAPERS` the one with Semantic Scholar's papers-000.jsonl.gz to papers-127.jsonl.gz. All are exported and whole paths. In this folder, where there's internet:

    ./fetch.sh 31 && for i in 1 2 3 4; do sbatch uploads-$i.sh; done
    sbatch capacity-1.sh                           # then
    ./seekstorm-fetch.sh && sbatch seekstorm.sh    # last

The numbers are for nightly.31, which has to be out before `fetch.sh 31`. To prove the scripts earlier: `./fetch.sh 30`, and `NIGHTLY=30` in front of `sbatch`; nothing from that is published.

## First, small: at most 2.5 and 5 SU, each read before the full jobs go out

| | right is |
|---|---|
| `PAPERS_SENT=1000 MINUTES=20 sbatch --time=00:25:00 uploads-4.sh` | ends with `RIGHT` |
| `COUNT=100000 TURNS=1 MINUTES=20 sbatch --time=00:25:00 capacity-1.sh` | ends with `RIGHT` |

Tried on a PC, `uploads-4.sh` as it is, with 3,000 papers, 6 processors, 2 GB and 8 seconds a run: ends with `RIGHT`. For each paper sic needed 0.7 to 2.3 million instructions, Elasticsearch 10 to 20, Meilisearch 9 to 15. Written: 100 at a time sic 49 to 53 KB, Elasticsearch 15, Meilisearch 171 to 210; 1,000 at a time sic 8 to 11, Elasticsearch 12, Meilisearch 25 to 29. So the full jobs should show sic ahead in instructions everywhere, and behind Elasticsearch in bytes with small uploads. Two rounds were up to 18% apart with so few papers. `NOT FINISHED IN THE TIME` for Meilisearch is likely with one paper at a time.

The capacity try on a PC is still to come; `capacity-*` and `seekstorm.sh` are not to be sent before it stands here.

## What would make us stop early
- **`NOT FINISHED IN THE TIME` and `NOT MEASURED` are results,** not faults: an engine was too slow for the case.
- **Any `WRONG`, `FAILED` or "the programs aren't there":** nothing more of that kind is sent before somebody has read why.
- **uploads:** a second round (in the full uploads-4, not in the small try) that's over 10% away from the first. Then the counts don't say enough, and the other three aren't repeated.
- **capacity-2 isn't sent** if in capacity-1 the people were the limit ("THE CLIENTS WERE THE LIMIT") for more than one engine.
- **capacity-3 isn't sent** if at 10.3M sic or Elasticsearch holds fewer than 10 searches a second in `typos` or `exact`: then one such machine serves 10 million papers and not 50.
- **Meilisearch isn't in capacity-3.** If it doesn't take 10.3M papers within three hours or on that disk, how many it took is its answer.
- **seekstorm:** totals that differ. The times aren't published before the reason is known.

## What makes it fair
- Each engine as its makers advise, with the same processors and memory: Elasticsearch with half of the memory as heap, one shard and, once nothing changes any more, one segment; Meilisearch with its own defaults for that much memory; sic with its defaults. Elasticsearch confirms an upload once it's safe on the disk, its default.
- `typos` and `exact` count every match in all three. `usual` is each as it comes and not the same work; it stands beside them and says so.
- The rule for "holds" was written before any number: 95 of 100 answers within 200 ms, 99 of 100 within a second, none failed. Answers count from the moment they were due.
- Every row is published, whoever wins.
- **Not comparable with the PC's numbers:** other processors, and up to 20% between two starts.

## What comes back
`$SHARE/batch-2/results/JOB.txt`, at most 80 lines, and `JOB.json` beside it, under 400 KB each. They're copied every two minutes, so a job that's stopped leaves what it had.
