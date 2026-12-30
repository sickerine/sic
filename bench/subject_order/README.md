# Subject order for an ordinary sic load

Use Python 3 and NumPy. Supply uncompressed UTF-8 NDJSON, one paper per line, in a fixed file order. Keep these inputs unchanged across the three loads. Use a new empty store for each load. The first takes the unmodified input. For the other two, run the following commands with the same input.

```sh
python3 order.py --labels leaves.bin papers.ndjson > subject.ndjson
python3 order.py --use-labels leaves.bin --window 256 papers.ndjson > window.ndjson
```

The first command learns 4,096 subjects, saves one little-endian unsigned 16-bit leaf per input row in arrival order and emits a global stable sort. The second uses the high eight bits of each 12-bit leaf and sorts each consecutive group of 65,536 rows independently, including the last partial group. The window accepts 16, 64, 256 or 4,096 subjects. Ties on the chosen bits keep input order. A missing newline at the end of a file is supplied on output. The script reads the original bytes for output and never reserializes a paper.

For compressed files, use the same decompression command for each pass. A dash means standard input. For example, with the optional external zstd utility and a shell that supports pipefail, run

```sh
set -o pipefail
zstd -dcq *.ndjson.zst | python3 order.py --labels-only leaves.bin -
zstd -dcq *.ndjson.zst | python3 order.py --use-labels leaves.bin - > subject.ndjson
zstd -dcq *.ndjson.zst | python3 order.py --use-labels leaves.bin --window 256 - > window.ndjson
```

The saved labels cost two bytes per paper. Row count is checked on reuse. Matching the order is the caller’s responsibility. For the global pass, allow temporary space for the uncompressed input and the largest of 128 partitions, in addition to the destination. Use `--tmp DIR` to choose a disk. With standard input and simultaneous learning and sorting, the program also spools the input once. The three-pass example avoids that extra copy. The window pass with existing labels buffers one window in memory.

Training uses up to the first million papers. Each word counts once per paper. Words in more than 2% of those papers are excluded. Every tenth paper on a million is used for balanced recursive bisection with seed 1 and a minimum of eight sample appearances. A second sample halfway between those papers sets thresholds. The tree stays fixed through the remainder of the input. Unseen words cast no vote. It reads title, abstract and author names from OpenAlex, or just the title if that is all there is. Pass `--title-only` when learning to ignore other fields. Do not reuse the full-text labels for that experiment.

The tokenizer case-folds Unicode and splits at punctuation and whitespace. The portable tree differs from the original sic experiment in tokenization, initial split, numeric precision, threshold ties and removal of frequent words before learning. The order is an experiment with ordinary stores. Equal ranking scores can produce different hits because sic assigns document numbers during loading. Compare sets and ties as well as bytes and read rounds.

## All of OpenAlex

`order.py` works in one process and needs its input unpacked. For the whole snapshot, `sort.py` and the program in `main.blood` do the same in one pass over the packed files, on many cores. `../all_papers.py --sorted` loads what comes out.

```sh
blood build --release sic.subjects.main -o subjects
python3 sort.py subjects manifest.json FILES SORTED
python3 ../all_papers.py WORK SERVER --sorted SORTED
```

- **Order:** 3 million papers from all subjects come first, in files of 125,000, so that sic learns from all kinds how to pack papers. The others follow by subject, in files of 30,000. After larger ones sic joins 1.5 million papers and more at once and learns from them, and then packs the next subjects like these few.
- **Time:** 689,031 papers in two files, 508 MB packed, take 21 to 24 seconds of one core of a Ryzen 9 9950X3D2, reading and writing included. The same papers sorted have 388 MB.
- **The subjects aren't quite those of `order.py`:** words are split as sic does, and the papers to learn from come from all over the files. The first papers of a file aren't like the rest.
- **The papers are those of `../openalex.py`,** compared one by one, except where an abstract lists a word twice. Python keeps only the last entry then, and `sort.py` all. That was so in 43 of 16,061 papers.

## Compare both orders

`pair.py` compares searches in arrival order and in the global order, for the 10,300,310 papers of `openalex.py --sample 10000000`. It needs the 103 packed files in `arrival/papers`, a server, and `bench` in `PYTHONPATH` with the folder `conformance` beside it, whose `engine.py` it uses too.

```sh
gzip -dc arrival/papers/*.ndjson.gz | python3 order.py --labels-only leaves.bin -
python3 pair.py pack
python3 ../large.py arrival SERVER
python3 ../large.py global SERVER
python3 pair.py compare SERVER
```

`pack` writes the sorted papers to `global/papers`, in as many files with as many papers each, and checks every line against its original. `compare` leaves `results/summary.json`: instructions and milliseconds with the whole store in memory, and milliseconds, bytes and pages read with nothing of it in memory. It goes on after a stop. Both need Linux, `compare` also the processor's counters.

## Questions

Pass `--questions questions.json` to `bench/large.py`. The 1,000 requests return up to ten titles each. The texts come from `bench/engines/race.py` at sic 13ede5648. With seed 1 it samples ASCII OpenAlex titles, splits them with sic, selects contiguous spans of two to five words from alphanumeric titles and keeps the first 1,000 distinct spans. No search logs were used. The requests omit the race’s separately generated filters.

## Checks

For order.py 45905494efac with NumPy 2.5.5, both orders of the first 100,000 OpenAlex papers preserved every NDJSON line byte for byte. The sequence of SHA-256 hashes in each output matched the stable permutation calculated independently from arrival numbers and labels. The 256-subject run included a partial final window. The 1,000 request texts match the original benchmark in order.

The title-only run also produced 100,000 labels, using 3,207 leaves. On the complete 10,300,310 papers, order.py 45905494efac learned 40,689 words on the first million and used 3,611 leaves. **Learning and labeling took 1,300.21 seconds elapsed and 1,083,264 KiB peak resident memory** (1.03 GiB). This measures the Python process reading decompressed input from a pipe, including time waiting for input. Its processor time was 914.81 s user and 107.08 s system. The binary labels occupy 20,600,620 bytes.

The two full output passes are additional and depend on disk speed. Only the 100,000-paper checks wrote sorted NDJSON, on memory-backed storage. Global learning plus output took 21.83 s with 405,292 KiB peak resident memory. Reusing labels for window output took 2.85 s with 906,484 KiB peak. Longer individual papers can raise the window peak.

## Which order to use

**Use 256 subjects per window.** It saved the most list bytes among the three window sizes tested. The global sort has a much larger effect.

| Order | Frozen groups | Portable groups | Frozen B saved per paper | Portable B saved per paper |
|---|---:|---:|---:|---:|
| Global, 4,096 leaves | 3,430 | 3,596 | 17.803 | 17.966 |
| Window, 16 | 256 | 256 | 2.638 | 2.597 |
| Window, 64 | 1,007 | 1,013 | 3.396 | 3.661 |
| Window, 256 | 3,903 | 3,920 | 3.810 | 4.040 |

Calculated with sic nightly.13 b740633f6 ranked list lengths and order.py 45905494efac. The held-out million starts at zero-based input row 9,019,214. Every OpenAlex ID in the containing 1,281,096-row segment matched the original input at the same position. Both trees learned from the first million. Groups count occupied leaves globally or occupied subject and window combinations over 16 windows starting at the beginning of the held-out sample.

Arrival order took 185,127,824 bytes for rows, frequencies, positions, ranked skips and list headers. Global order took 167,324,475 bytes with the frozen tree and 167,162,182 with the portable tree. These are recalculated lengths for identical postings, excluding all other store sections. The actual ordinary loads will also change record clustering, keys, segment boundaries and possibly the order of tied hits. Neither tree nor labels need to be installed on the server.
