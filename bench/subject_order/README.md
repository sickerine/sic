# Preparing OpenAlex slices

Build with `python3 bench/subject_order/build.py ./subjects`. The sorter uses the same JSON reader
as the server. It needs a list of local OpenAlex gzip files, one per line, each preceded by its
paper count and one space. Order matters. The classifier also needs Python and NumPy.

```sh
mkdir fitted
./subjects words fitted/sample training-files 10
python3 bench/subject_order/learn.py fitted
```

Every tenth work in this example contributes both a line to the sample and hashes to the tree.
Choose the training files across the whole input and the interval to give the sample at least
400,000 works. Keep the sample files together. Load them by filename with the final index
settings and `--expected-documents` set to the full size. For the initial model, send the first
1,000 sample rows in a separate request. This keeps the first file's size from determining
how much the index learns before it sees a representative sample. Send the remaining rows
without repeating the first 1,000. Wait for the index to settle and
make a snapshot as described in [loading with several servers](../../server/README.md#loading-with-several-servers).
Use the settled index directory from that same snapshot for every sort.

For collections of at least 20 million documents, sic can learn from up to 200,000 rows.
Make the sample snapshot once for all slices. Each sorter process loads its model and
prepares the encoding tables once. Its workers share both.

```sh
BLOOD_THREADS=8 ./subjects sort fitted/tree files sample/indexes/0 scratch part0 8
./sic --db-path slice0 --import-snapshot sample.snapshot --slice-from 0 --slice-documents part0
```

Replace `sample/indexes/0` with the actual index folder containing the manifest. Keep it unchanged.
The last argument puts every eighth paper ahead of the subjects, preserving a mixed prefix.
Within a subject, papers keep input order. Use `-` instead of an index directory to produce the
same order as zstd-compressed NDJSON. Unsupported rows also take that path and come after all others. Use unique OpenAlex IDs.

Both steps write to a folder of the same name with `.unfinished` and rename it after the last file,
so a folder that's there is whole. To repeat a step, remove its folder first. What an interrupted run
left is removed by itself. Each input file gets one temporary file in scratch until the sort ends.
Allow room for both copies. Each thread holds up to 256 MiB of papers and 64 MiB to write them.
Keep the source files unchanged meanwhile. Use at least 256 MiB of indexing memory for the prepared
files. Give each slice its own range of document numbers.
