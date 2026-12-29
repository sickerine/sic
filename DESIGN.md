# Design

## What it has to do

1. **Be a drop-in for Meilisearch 1.60.1.** The same routes, settings, tasks, errors and results, so that its SDKs and its own test suite can't tell the difference.
2. **Be as fast and as small as possible.** Indexing, searching, starting cold and running warm all count, and so does disk space.
3. **Scale to all of OpenAlex on a modest machine.** That's roughly half a billion records, on something like 4 cores, 8 to 16 GB of memory and an SSD.
4. **Search by meaning as well as by words**, alone and combined, at that same scale and on that same machine. That takes our own embedding on the processor and nearest neighbours that are read from disk.
5. **Pass every engine, not just Meilisearch.** `bench/` holds the numbers to beat, from the engines that are best at each part.

Where 1 and 2 pull apart, results win: anything a client can see stays the same, everything behind it is ours to choose.

The third goal rules out a lot:

- **Memory is a budget, not a function of the data.** Indexing works in runs of a fixed size and merges them as streams. Nothing holds a number per document in memory unless it's a bit or a byte.
- **Queries go through documents a window at a time** (65,536 documents), segment by segment, and keep only the best so far. Small sets are lists. Only where groups of documents are ranked one after the other, or a sort or a count needs all that's found, does a search hold bits for every window that has some of them.
- **A cold query should need a handful of reads.** What's needed first is together and small, and says what can be skipped.
- **Nothing is stored twice.** Meilisearch keeps every fact in the form each ranking rule wants: word to documents, word to fields, word to positions, pairs of words by distance. All of those follow from one list of where each word is.

## Parts

Each folder is a package of the workspace, and each may use only those above it.

| Package | What it does |
|---|---|
| `dictionaries` | The words of languages that don't put spaces between them. |
| `text` | Splits text into words the way charabia does: normalizing, scripts and languages, separators, dictionaries, stop words. Also finds words again in the original text, for highlighting and cropping. |
| `packed` | Four interleaved lanes of integers in 128-value blocks, for the lists of `index`. |
| `geo` | Shapes on Earth: what GeoJSON says, which of them meet an area, and the part of a segment that finds them. |
| `documents` | Stored documents: a model learned from a sample, and each document as one short string of bits that can be read alone. |
| `vector` | Vector storage, quantization and nearest neighbours. |
| `index` | One index on disk: segments, the dictionary of words, postings with positions, columns for filtering and sorting, stored documents, writing, merging, snapshots. |
| `filter` | The filter language, facet counts, facet search, sorting by value and by distance, distinct. |
| `format` | Marks what matched in the fields of a document, and crops them. |
| `rhai` | Reads and runs scripts in Rhai, the language in which a function edits documents. |
| `liquid` | Reads and fills in templates in Liquid, the language in which a document becomes a text for an embedder. |
| `embed` | Turns text into vectors on the processor. |
| `embedders` | Embedder settings, templates, fragments and calls to embedding services. |
| `rank` | From a query to an ordered list: query parsing, typos, synonyms, split and joined words, matching strategies, the ranking rules and their scores. |
| [`bm25`](bm25/README.md) | Optional question search and Boolean search over `index` postings. One scorer handles exact words and English word families, with block bounds and live collection statistics. |
| [`boolean`](boolean/README.md) | Boolean searches as people write them for databases of literature: the language, and a plain way to answer them that checks the one in `bm25`. |
| `tasks` | Tasks and batches, index management, settings, keys, dumps, snapshots, webhooks. |
| `server` | HTTP: routes, validation, error messages, multi-search, the command line. |

`conformance/` holds the comparison with Meilisearch and `bench/` the measurements. They may use other languages; the engine may not.

## Documents and numbers

- Every document has an internal number, a `u32`, that it keeps when it's replaced. The first mention of each missing key reserves the lowest number free at the start of the batch. Even a missing delete or skipped create reserves a number. Only the next batch can reuse these holes. Meilisearch orders otherwise equal results this way, so we need it too.
- Fields have a number each, a `u16`, given in the order they're first seen. Nested fields are flattened with dots.
- A word's position is its place in its field, at most 65,535, where a hard separator (a full stop, the next element of a list) counts for 8. Distances of 8 or more are all the same to the ranking rules.

## Segments

An index is a few immutable files, plus a manifest that says which of them count. A write makes a small segment; merging keeps their number low. What a segment has:

- **Dictionary**: each block of 32 spellings starts with a whole word. The others keep only the suffix that changed. Within a block the lengths and letters of all spellings come before what is known of their lists, so a search for typos reads only the former. Exact lookup compares suffixes in place. The first word of every 128th block stays in memory so a lookup can go straight to a small group on disk. Each block records the letters and range of word lengths it covers. A typo search skips a block only when no spelling in it can match. This keeps the dictionary order that decides which spellings survive the cutoff.
- **Postings**: each block of up to 128 documents stores packed gaps or a bitmap, whichever takes less room. A skip gives the last row and the offsets of the block and its positions. The two list lengths tell the reader whether the offsets need two, four or eight bytes each. A count or an intersection can leave positions unread.
- **Positions**: fields lie end to end, starting with the first searchable field. Lengths include holes left by punctuation, stop words and arrays, so the index keeps the word count separately when it differs. With several searchable fields a byte per row gives the first field's length or marks a longer value in the row. A search can then check the highest priority field with just the first occurrence, even if a word appears many times.
- **Columns**: per filterable or sortable field, the distinct values in order and which documents have them.
- **Documents**: compressed, and readable one at a time. They keep their own text, although the postings hold most of the same words: taking titles and abstracts from there would read 4.8 GB for 20 scattered hits among 50 million papers, and taking positions from the documents instead would cost a search with a phrase or `NEAR` about as much as 100 whole ones (both calculated).
- **Vectors**: lists of short codes, each list with rows near each other, and not a graph with links from vector to vector. Among a million vectors of papers the lists found 99.0% of the nearest 20 and read 18 MB for a question, while a graph (HNSW) found 96.2% at the most, reads 30 MB for that one step after another, takes 312 bytes a vector instead of 58 beside the original, and about 60 times as long to build.
- **Keys**: a segment of consecutive decimal keys needs only the first number, the count and any shared prefix. Otherwise the index stores sorted numbers in Elias–Fano form and a permutation relating the sorted order to the rows. Sparse links let a lookup follow that permutation backwards. Keys with leading zeros, mixed prefixes or longer numbers keep their exact text. Small segments use the shorter representation.

## Ranking

Meilisearch goes through its ranking rules bucket by bucket: a rule splits the documents still tied into buckets, best first, and the next rule splits each of those. In effect every document gets a list of costs, one per rule, and documents are in the order of those lists. We compute that per document, and only as far as it can still matter: a document whose first costs are already worse than the worst of the best so far needs no more work.

A search that turns out long goes on with cores that have nothing to do. One thread goes through the first windows, which fill the page and tell how long the rest takes. Then each takes a few windows at a time, and they show each other their best hits. A thread only uses hits of documents before its own window, because ties go to the earlier document. So each page is one that a single thread could have too, and the best of all pages are the same every time.

What matches at all has to be exactly the same too, including the limits Meilisearch has on typos, prefixes, synonyms and joined words, because they're visible in the results.

## Writing

- Tasks are answered at once and done in the background, one batch at a time, in order.
- A write is durable once its task says `succeeded`. For a few documents that takes two syncs, both of the log of tasks: one when the task is enqueued and one when its batch ends. The log has small documents and small segments itself.
- Readers use a snapshot: they never wait for a writer and never see half a batch.
- Bulk loading uses all cores and a fixed amount of memory.

## When something breaks

A bug that traps, such as an index out of bounds, ends the whole process and with it every open request, where Meilisearch fails only the one; that goes away when Blood can contain traps ([#3113](https://github.com/anomalyco/blood/issues/3113)). Until then `server` runs as the child of a small process that holds no data and starts it again, unless it never got as far as answering or keeps breaking down at once.

## How we know it's right

- **Meilisearch's own integration tests**, run against our binary over HTTP. Their pass rate is the score of the project.
- **Random comparison**: the same documents, settings and queries go to a real Meilisearch and to sic, and every part of the answers has to agree.
- **Our own tests** compare each part to the plainest possible implementation of the same thing on random input.

## Reading through a write

A search borrows one immutable set of mapped files for its whole lifetime. Blood's read-only
mappings can move between threads but cannot be held directly in a shared handle. The store
therefore keeps a pool of open sets behind a mutex. Taking or returning one needs a short lock.
Reading a word or a document needs none. A writer prepares the next set independently and
exchanges the pool at publication. A reader still using the previous set can finish on it.
A returned set gives up the files that are gone and waits for the next reader, which only maps
what's new. A shared file is read through once, when it's first opened. Two kinds aren't: a model of documents is read through
when the first of them is asked for, and the details of vectors have a checksum for each block, compared when a join or an edit copies from it.

A word's alternatives are chosen from the live dictionary of the **whole snapshot**. Taking
the first 150 or 50 in each segment, or counting a word whose last document was removed, would
change answers after a merge. See [the index interface](index/README.md) for the limits and
the two ways to read matches, by skipping to a document or by taking a window.

## Releasing

The program contains Blood's library and some of its packages, so a release ships Blood's `LICENSE`, `THIRD-PARTY-NOTICES.md` and `UNICODE-LICENSE.txt` along with our own licence and notices.
