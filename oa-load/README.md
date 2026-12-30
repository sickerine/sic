# The next load of 93 million papers, with nightly.29

These are the job scripts as they'll run. We only replaced what belongs to our cluster:

- `ACCOUNT`, `PARTITION`, `QOS` and `LOGS` say where a job is booked and where its log goes.
- `$W` is our folder on the shared storage, and `$NODE_DISK` is the node's own disk.
- `$W/jobs/env.sh` sets `$PY`, which is Python 3.12, and two functions. `say` prints a line with the time. `contained` runs a command in a Debian container, which has the job's folder on the node's disk as `/work`.

| Script | What it does | Cores | At most, SU |
|---|---|---|---|
| `43-oa-apart.sbatch` | fetches nightly.29, loads with 2 GiB and one kill, and keeps the store | 16 | 28.3 |
| `44-oa-rest.sbatch some` | joins a copy at rest to 13 to 17 segments | 4 | 2.9 |
| `44-oa-rest.sbatch many` | joins a copy to 23 to 31 segments | 4 | 2.9 |
| `44-oa-rest.sbatch apart` | joins only the last small segments, which leaves 92 to 97 | 4 | 1.3 |
| `45-oa-many.sbatch` | asks the ten and the fifty searches in one of the three copies, so it runs three times | 8 | 9.4 |

That's at most 44.8 SU, and we expect about 27. The comment at the top of `43-oa-apart.sbatch` has the plan and what we left out. The numbers of segments are reckoned from sic's rules for joins, not measured.

Before the load, `try.sh` runs all of these parts on made-up papers with 4 cores. It costs at most 0.63 SU a run and isn't part of the 44.8.

The jobs run `oa-apart.sh` and `oa_apart.py` inside of the container. The loader and the searches are `bench/all_papers.py` and `bench/few_searches.py` of commit 07e1fbee4a8f49066578b90339dc3aaffcc648c4.
