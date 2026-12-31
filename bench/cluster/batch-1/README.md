# Batch 1: is a candidate as good as its base, and what do searches cost at 93 million papers

Eight jobs for sic (https://github.com/sickerine/sic), each a file with its cores, memory, hours and SU at the top. They stop themselves, leave nothing on the node, use public data only and never start another job. Commits are whole hashes that are on GitHub.

| | job | decides | cores, GB | hours | SU at most, each | likely | when |
|---|---|---|---:|---:|---:|---:|---|
| 1 | `1-check.sh NEW BASE` | may this commit go into the next nightly: 560 searches, and with a line of their own the 100 half-typed ones of `searches/half-typed-fields.json`, most of them in chosen fields. NOT ASKED if that file is missing | 8, 20 | 1.5 | 9.8 | 3, with two loads 6 | for each candidate |
| | `BUILT=both … NEW NEW --load` | how much of a nightly's gain comes from its profile alone | 8, 20 | 1.5 | 9.8 | 7 | once, for nightly.32 |
| 1b | `1b-count.sh NEW BASE 10 [SEARCHES]` | does a change make these searches cheaper or dearer, with the same replies. Loads nothing | 4, 16 | 0.75 | 3.1 | 1 | for each count that waits |
| | `… NEW BASE 93 [SEARCHES]` | the same among 93 million papers | 4, 32 | 1.25 | 8 | 4 | |
| 2 | `2-random.sh HASH SEED` | does it answer anything differently from Meilisearch 1.60.2 | 8, 20 | 1.25 | 8.2 | 7 | once a nightly, a new SEED each time |
| 3 | `3-load93.sh HASH` | the size of all of OpenAlex in the closed format; makes the store for 4 | 16, 32 | 2.5 | 31 | 20 | once, when the commit is named (31 December, evening) |
| 4 | `4-survey93.sh NEW BASE` | which search is mended next, and what got dearer only at this size | 8, 48 | 1.75 | 18.4 | 11 | when searches changed |
| 5 | `5-first465.sh NEW BASE STORE` | which searches among all 464.8 million papers miss 50 ms, and what joining the segments changes | 8, 48 | 2.5 | 26.2 | 13 | twice: before and after the segments are joined |
| 6 | `6-singles.sh NEW BASE [COMMIT...]` | which searches that a check found over 5% dearer still are, and since which commit | 8, 20 | 1 | 6.6 | 2 | after a check that's NOT GOOD |
| | `6-slices.sh HASH [--all] [--model]` | whether an index put together from slices answers like one load, and with it whether many machines can load one index | 8, 24 | 1.35 | 9.5 | 1 to 5 | once, in three steps |

**There's no daily number.** Whatever is worth running goes out when it's ready, at most 100 SU an hour altogether. SU are reckoned as 0.75 for a core and hour with 2 GB and 0.14 for each further GB and hour. "Likely" is reckoned from earlier loads and searches there, not measured.

## Before
`SHARE` is lasting storage, `OPENALEX` the folder with the 103 files of 10,300,310 papers, `NODE` the node's own disk if neither `$SLURM_TMPDIR` nor `$TMPDIR` is. All are exported and whole paths. Where there's internet, in this folder:

    ./fetch.sh NEW BASE && sbatch 1-check.sh NEW BASE

`fetch.sh` only downloads. The first job that needs a commit builds it, with Clang 16, `lld` and `perl`, and keeps the program. **It's built like the ones people download,** with `version.sh` and `--lto thin`, some 5 minutes each, in `$SHARE/sic-batch/nightly`. The programs in `$SHARE/sic-batch/programs` were built more plainly and aren't used any more, and results from now on end with `-lto`, so nothing is mixed. NOT BUILT: please send what it says. A program that GitHub built can only be put there if `--version` says that it was `built with --lto thin`, and then for both sides. Without Slurm the same files run with `bash`.

**`BUILT` says what a comparison is about,** and the first line of each result says how both sides were built. Each version builds its own download differently: up to nightly.30 with `--lto` alone, nightly.31 also with marks that build for size what seldom runs, from nightly.32 on with a profile, which marks too. A program with counters loads and searches made-up documents for that first, and what it did often is built to be fast.

| `BUILT=` | how | says | for |
|---|---|---|---|
| `alike` | all with `--lto` alone, without profile and without marks | what the change does | single changes. 1, 1b, 4 and the slices do it by themselves |
| `download` | each like its own download | what people get | the last check before a release. 2, 3, 5 and `6-singles.sh` do it by themselves |
| `both` | one commit twice: the base like `alike`, the new one with its profile | what the profile alone does. NOT GOOD isn't a failure there: it names the searches that the profile makes dearer | once a nightly at most |

- **A profile adds some 7 minutes to a commit, once: 0.7 SU** with 8 cores and 20 GB. That's reckoned from GitHub's builds, not measured here. Two in one job still fit into the 1.5 hours of `1-check.sh`. It also needs `python3`, `pgrep`, `shasum`, and of Clang `llvm-profdata` and the runtime for counters. The job looks for them first, and says NOT STARTED if one is missing.
- Programs are kept in `$SHARE/sic-batch/nightly`, `plain` (without the marks that a version would make by itself) and `profiled`, results in folders that end with `-alike`, `-download` or `-both`, or with `-lto` if no side has a profile.

**Meilisearch's program needs glibc 2.39,** as in Ubuntu 24.04. Only `2-random.sh` uses it, and says NOT STARTED at once if it can't start. On an older system: put Ubuntu 24.04's libraries in a folder, name the program `meilisearch-1.60.2.program`, and put this in its place, executable. `fetch.sh` leaves it alone.

    #!/bin/sh
    exec LIBRARIES/ld-linux-x86-64.so.2 --library-path LIBRARIES "$0.program" "$@"

**Before anything is loaded: `./stores.sh`.** It lists every finished store under `$SHARE` with its format, its papers and the commit that wrote it. **A store belongs to the commit that wrote it,** since two commits can write the same format differently: `1-check.sh` keeps each under its format and commit, like `stores/sic-9-f52e0da2`, the five that were used last, 6 GB each. A job asks the store that BASE wrote, else 1b and 4 NEW's, else the one of the format that was finished last, marked LAST here. The result names it, and says so if neither side wrote it. For a certain one, give 1b its name or its whole path instead of `10` or `93`. A store of 93,036,792 papers in format 8 was made with nightly.29 (`d2a2672d`) on 30 December. If it's still there, it isn't loaded again. If it's gone, please say so: another load costs up to 31 SU, and that's the lead's word.

## First, small: 4 SU
In this order, each read before the next one starts. The last one waits for job 3.

| | right is |
|---|---|
| `MINUTES=5 CASES=10 sbatch --time=00:30:00 2-random.sh BASE 1` | `RIGHT: … 0 new differences`, nothing under "broke off", nine kinds |
| `TRY=yes sbatch --time=00:40:00 1-check.sh BASE BASE --load` | second line `GOOD`: the same program against itself, 200,000 papers loaded twice |
| `FIRST=200 sbatch --time=00:30:00 4-survey93.sh BASE BASE` | `200 searches: +0.0…% instructions together`, all replies the same |

If a try says anything else, please send its output and start nothing more of that job.

## Then
0. **6, before everything else:** `./fetch.sh 258ee76bff151634feb472b985f27b27178cecb1 7163247a03c0b48276957b0289929139dfa50d16 && sbatch 6-singles.sh 258ee76bff151634feb472b985f27b27178cecb1 7163247a03c0b48276957b0289929139dfa50d16`. LEVEL: a whole search for the commit can stop. STILL DEARER: the same command with up to three commits between them behind it counts these too, a column each.
1. **2**, before the release of nightly.31: `2-random.sh 258ee76bff151634feb472b985f27b27178cecb1 31`.
2. **1b, the first count that waits,** if `stores.sh` shows the store in format 8: `sbatch --mem=32G --time=01:15:00 1b-count.sh e8d8a5ca925b9e7ef98841d9548c5d12e1f93cd6 911dbc8c2a58f3d510a3266eb033db9862472c1c 93 searches/hunt-years.json`. Decides whether distinct by year goes into nightly.32 as it is.
3. **1**, once alone: `1-check.sh 258ee76bff151634feb472b985f27b27178cecb1 7163247a03c0b48276957b0289929139dfa50d16`. It says what the joined state costs against nightly.30, and leaves a store of 10.3 million papers in each format, 6 GB each. NOT GOOD is a likely answer.
4. **Three more counts that wait,** all for nightly.32:
   - `SEARCHES=searches/near.json sbatch 1-check.sh 406de915429f69411543c3410bf584fc7193ef05 3f6d02d7ea314b7155b0a72c0e83a0e442c91074 --load`: whether NEAR between very common words gets lists of its own. Two loads, likely 7 SU. A second result stands below the first.
   - `sbatch 1b-count.sh ed856082d2f711aa7b6884b78b0bfc2438322f3f 258ee76bff151634feb472b985f27b27178cecb1 10 searches/at465.json`, once 3 has left a store in format 9: whether reading stored starts before places goes on. Its `replies.ndjson` is needed too.
   - What an exact total costs, one program against itself, so `N=258ee76bff151634feb472b985f27b27178cecb1` twice. **Please send `counts.json` of each**, and stop after the first until somebody has read it: `sbatch 1b-count.sh $N $N 10 searches/total-full.json`, at most 3.1 SU, then `… 10 searches/total-capped.json`, at most 3.1, and only then `sbatch --mem=32G --time=01:15:00 1b-count.sh $N $N 93 searches/total-full.json`, at most 8. If the only store of 93 million is in format 8, the last one is for `44de44c3d7e7993a79599e8c16ba972d0262702a` twice.
5. **1b and 1** for all else, any number side by side. Stores from before that are only named by their format, like `stores/sic-9`, still work, under the commit that wrote them.
   - **Three counts for nightly.32, one after the other,** in the store that nightly.31 wrote. `./stores.sh` has to show `stores/sic-9`, 10,300,310 papers, written by 031a5045. If nightly.31's store has another name, put that name in place of `sic-9`. Likely 4 SU together, at most 9.3. Each goes out whatever the one before said, and each result is wanted, with its `counts.json`:

         P=8cacfbb4fea5b7f4d744d9aee2e6c98ba1daaf92 Y=acd25d53521975326cf7b09da5f1c9ab3a04cce1
         B=031a504536da2a5d9eaa7eb20cb2802cdb789446 A=aa0b826ded52312bf7cdd16cf2b64cb6ffd5c72e; ./fetch.sh $P $Y $B $A
         next() { j=$(sbatch --parsable ${j:+--dependency=afterany:$j} "$@"); echo $j; }; j=
         next 1b-count.sh $P $B sic-9 searches/pairs-in-or.json      # whether pairs in OR go into nightly.32
         next 1b-count.sh $P $B sic-9 searches/reviews.json          # the same, for 1,823 searches of published reviews
         next 1b-count.sh $Y $A sic-9 searches/typos3.json           # whether a typo costs nothing extra
   - **Half-typed searches,** 1,648 texts as somebody types them: `./fetch.sh 8e601423b17ec510ed48411df922b297f286c8d7 5555cc9c076d5dd453663533183100434eff481b`, then `sbatch 1b-count.sh 8e601423b17ec510ed48411df922b297f286c8d7 5555cc9c076d5dd453663533183100434eff481b sic-9 searches/half-typed.json`: whether filling the page from titles first goes into nightly.32. At most 3.1 SU. If time runs out, the same command goes on where it stopped.
   - **Very common words, three ways,** for nightly.34: `F` never uses the stored classes of common words, `W` asks them window by window, `S` makes the sets of all documents first. All three write the same files, so one load does for all. Likely 5 SU together, at most 16. It decides whether the classes go in, and which way: `W` does if all replies are the same and no search takes over 5% or 3 million instructions more. `S` may be dearer in some, it shows what's left to gain. Each `counts.json` is wanted, and the second and third go out whatever the first said:

         F=93e530ce979282095e141168865e3790f2d3d1f4 W=60a00456cd4fb3ee98b7af4e583c18a1df2429c4 S=b59c71693a6ac824ca861877ebb22c2a8d2e13dd; ./fetch.sh $F $W $S
         j=$(sbatch --parsable 1-check.sh $W $F); echo $j            # loads 10.3 million papers with F, then the usual searches
         for n in $W $S; do j=$(sbatch --parsable --dependency=afterany:$j 1b-count.sh $n $F sic-10-93e530ce searches/common-classes.json); echo $j; done

     If the first says `THAT ISN'T THE BASE'S OWN STORE`, it took one of another nightly, which has no such classes. The other two then say NOT STARTED: please send that and wait.
   - `QUIET=yes` is for a build that prepares something when it opens the store: counting starts once each server has nothing left to do, and the result says how long that took.
   - What a build refuses over HTTP stands in a line of its own, apart from replies that differ, and isn't counted.
6. **3** once the lead names the commit, then **4**. **2** again for each nightly: `… HASH SEED large` and `… random` are the older kinds.

## Can many machines load one index: `6-slices.sh`
Loads papers in slices, one server each, and once more in one go, puts the slices together and compares the whole replies. Three steps, one after the other, each at most 9.5 SU. `OPENALEX` as above.

    H=4bab3db5b25f99fe7791c8ff8a31b6334e25bbd0; ./fetch.sh $H && TRY=yes sbatch 6-slices.sh $H    # 200,000 papers in 2 slices, likely 2 SU with building
    sbatch 6-slices.sh $H            # 10.3 million in 6 slices, likely 5
    sbatch 6-slices.sh $H --model    # instead of the line before: the same, and then what one good model for all slices saves, likely 6, at most the same 9.5
    sbatch 6-slices.sh $H --all      # a million, every field searchable, vectors, places and shapes, likely 2

The job's first line says whether files can be linked at all on the node's own disk: `LINKS: …` or `NO LINKS …`. That's before it builds or loads anything.

The next step goes out only if the one before ended with 0 and its `proof.txt` has all of these:
- `sic 4bab3db5b, … papers, 2 slices, …` at the top with some 200,000 papers (10,300,310 and 6 slices in the second step), and a line for each slice.
- `put together in … s: … papers` with the same number: no paper is missing or there twice.
- `the slices' … segments were linked, not copied`. If it says copied, the proof still counts, but please say so and wait: then putting all of OpenAlex together takes a copy of the whole index.
- `at-once, … segments: … searches, 0 answered otherwise` and the same for `at-rest`. At once there are at least as many segments as slices, as `apart.sh` keeps the servers from joining any, with their usual memory.
- With `--all` also `at-once, near vectors: …`. Those searches may be answered otherwise before the joins: among many papers sic doesn't compare all vectors, and finds a little fewer of the nearest in several segments than in one. The line says how many each found, and `WRONG` follows if it's over 2 points fewer. `differ.json` has these replies with the nearest papers beside them; please send it back too.
- The last line `RIGHT: the same replies as one load`.

**With `--model` a second answer follows,** in `model.txt` too. All slices begin with one model, which a small sample taught. At nine times as many papers as the sample had a slice learns a new one and packs all it has again: after some 930,000 papers here. So the first and the last slice are loaded once more from a sample of over a ninth of a slice. Four lines say what each took with both samples: time, processor time and bytes a paper, and `packed by what … of … papers taught`. Where the second number is that of the sample, the slice didn't learn again. This decides whether the next load of all papers begins with a larger sample. The proof is written before that and doesn't depend on it.

The sizes and times of the first step say nothing: so few papers are packed worse in slices. Each slice's server has ended before they're put together, since some shared disks have no file locks, and the job looks for that itself. The slices' folders have to be writable. Here both are on the node's own disk; whether files can be linked on shared storage is not shown by this.

## All 464.8 million papers, right after 2: from the separate 1,000
`5-first465.sh` asks 200 searches of a copy on the node, so it needs the store's size and 10 GB more there, some 300 GB. The copy should take some 13 minutes, reckoned from the 395 MB/s of your downloads. After one minute the job knows, and ends if it would take over 55. It never starts sic on the store itself.

**The servers have sic's usual memory for indexing, and still join nothing**, by [apart.sh](apart.sh). A folder `data/room` in the copy stands where sic asks the disk for room before each join, so it takes the disk for full. A file `joining` keeps it from learning a model anew each minute, in vain. Until 31 December the job held joins back with 16 MiB of memory for them instead. Searches share an eighth of that, so some half-typed ones took three to four times as long as with the usual 1 GiB. Results of `5-first465.sh` from before that say too much for those.

    H=93407ca11f19ccf2ff94b6ec8b6c067c847f41c1 B=7163247a03c0b48276957b0289929139dfa50d16; ./fetch.sh $H $B
    W=$SHARE/sic-oa/load-…                   # the load's folder. When the load has ended and nothing runs on it:
    ./keep.sh $W/store $W-before             # seconds, no room: links that stay as they are. Then the segments of $W/store may be joined
    sbatch 5-first465.sh $H $B $W-before
    sbatch 5-first465.sh $H $B $W/store      # once `load.txt` is there, so nothing is left to join and nothing runs on it

- If `keep.sh` says NOT LINKED, the storage can't link. Then the first of the two jobs has to have ended before anything is joined.
- If the load already joined everything, there's no state before: one job is enough. Please say so.
- **First, small,** if `stores.sh` shows a store of 10.3 or 93 million papers in format 8: the same job on that one, `MINUTES=65 sbatch --time=01:15:00 5-first465.sh $H $B STORE`, at most 13.1 SU, likely 5. The times and counts are smaller there, nothing else differs.
- **At most 52.4 SU for both, likely 26.** Right is a result without MISSING and with all replies the same. $W-before can go when both have ended.

## What comes back
The output of each job is its result, at most 50 lines. All else is in `$SHARE/sic-batch/results`: every count, the 100 dearest searches (`dearest.tsv`), and each difference from Meilisearch as a small file that `compare.py --replay` runs again.

- **NOT GOOD** isn't a failed job. It means over 1% more instructions for a kind of search or for loading, over 5% for one search, another reply, or more read when cold. A few more rounds alone are told but don't count, as that can be the disk's doing.
- **NO ANSWER, NOT STARTED, NOT BUILT, MISSING** are. Please don't send such a job again before somebody has read why. After MISSING, jobs 1b and 4 go on where it stopped.
- **Times mean nothing here,** only counts, bytes and rounds. If others use the node's disk, the rounds are missing and it says so.
