# Vector parts

Use `Dep { name: "sic.vector" }`. Keep one part per embedder per segment.
Pass the segment attachment bytes to `Part.open(bytes)?` for the life of
the mapping. For bounded segments, call `writers(embedders_json)?` with
resolved dimensions, then `writer.add(number, key, doc.root())?` in global
document order and `writer.finish(mut out)?`. Store the result under
`writer.name`. The document must contain each embedder's materialized
`_vectors` value. For each materialized object tasks set `generated: true` only
when the source is the embedder, independently of `regenerate`. A supplied
row with `regenerate: true` matches both userProvided and regenerate until
generation replaces it. Set `renderingError: true` or `embeddingError: true`
for a failure even when no rows are present. Omit false flags. Tasks must
include `slots` on generated rows when earlier indexing fragments are
absent. Its indices use byte order of the configured fragment names.
Validate client input with `Vectors.parse` or `writer.check(key, root)?`.
Both reject these private fields. Use `check(key, root, true)?` only for
materialized tasks and trusted dump input. `Part.push_shown` writes
only embeddings and regenerate. Exclude the internal flags from raw document
exports as well.

The segment writer puts the document number, fragment slot, flags and
presence byte of every exact row together before the norms and vectors.
An existence filter can read just this eight-byte column. Streaming
`Format.append` still emits complete rows for bounded flushes. `Part.open`
accepts both layouts and `copy_document` emits complete rows from either.

- `Format { dimensions: 384, binary: false }.begin(mut buffer)?` writes the
  header. Call `format.append(Entry { doc, fragment, regenerate }, values, mut buffer)?`
  in increasing global document order. Number the vectors of a document from
  zero, using stable slots for named fragments. Empty values record an explicit
  empty list. Flush and clear the byte buffer between rows as needed.
- Merge parts of the same format by writing one header and calling
  `source.copy_document(doc, mut buffer)` on the winning version of each live
  document, in number order. `part.lower(doc)`, `part.len()`, `part.entry(i)`
  and `part.values(i)` read back the rows. `part.has(doc, .None)` tests
  existence. Supply `.Some(slot)` for a raw slot. Resolve the embedder and
  fragment names before calling `part.matches(doc, condition, fragmented)`
  for an EXISTS filter. Set `Entry.provided` independently of regeneration
  when writing manual rows. An empty entry can carry a rendering or embedding
  error even if the document has no searchable vectors.
- `Search.new(vector, offset + limit)` or `part.similar(doc, offset + limit)`
  starts a search. For each disjoint live window use
  `search.scan(part, first, end) { doc => live(doc) }?` with an exclusive u64
  end. For a short sorted list of unique document numbers use
  `search.scan_selected(part, docs) { doc => live(doc) }?`. When you already
  know the numbers are live and need each cosine use `search.list(part, docs)?`.
  `search.results(distribution)` returns the ordered prefix of `Hit` values.
- `enough(words, ratio, offset + limit)` tells whether the hits by words are so good that the server needn't look by
  meaning. The server joins the two lists itself, since pins and sort rules take part in that.

- Parse a supplied value with `Vectors.parse(external_id, name, raw, dimensions)?`.
  A present null opts out, an object without embeddings leaves `supplied`
  false. Keep existing vectors on partial writes when appropriate. A missing
  value on a new document requires generation or a userProvided error.
  `vectors.write(format, doc, slots, mut out)?` appends the rows. Pass an
  empty list of slots for positional vectors. `part.push_shown(doc, mut out)`
  adds the corresponding JSON for retrieveVectors.

See [embedders](../embedders/README.md) for settings, templates and HTTP.

## Lists beside exact vectors

An index with at least 65,536 documents gives every segment of 4,096 or more exact vectors
a second file with lists of short codes ([near.blood](near.blood)). It only finds the
vectors that may be the nearest. Those are then compared by their original floats, so
each score is as exact as without it, but one of the nearest may be missed, as in Meilisearch.
With at most 65,536 documents that may be found, all are compared as before.

- `write_near(part, known, mut out) { => pending() }?` makes the file from the exact part, when a
  segment is written and anew when segments are joined. The vectors themselves then pass from file to file, a megabyte at a
  time ([joined.blood](joined.blood)), so a join needs memory for the lists but not for them. `known` is any other such file of the
  index. It writes nothing if a document has several vectors or fragments, if they're
  binary, shorter than 32 or longer than 4,096 numbers, or if more than one in 17 is so short, long or infinite that
  its direction is uncertain. `write_none` notes that, so that nobody looks again. Such segments are always
  compared as a whole. A few uncertain vectors are named in the file and always compared.
- A code is the signs of 384 numbers and a factor, 56 bytes with the number of the document. Vectors
  with fewer numbers are filled up with zeros and rotated. Of longer ones the 384 directions are kept that say the most about
  up to 16,384 of the index's own vectors (its "turn").
- The lists are cut like those of [built-in models](#lists-of-a-segments-own), about 128 rows
  each. The rows of one lie in blocks of up to 32, side by side ([blocks.blood](blocks.blood)), so that
  one instruction looks at all of them.
- `read_near(files, query, rows)?` picks the most promising lists of all segments together, until they
  have so many rows. Then `reading.scan(files, kept) { part, doc => live(part, doc) }` finds the best by their codes.
  `first(most)` names the best of those to compare with `Search.list`. They tell how far the codes are off for this question,
  so that `rest(most, scores, search.least())` can leave out others that wouldn't come onto the page. A question about all documents reads at least 131,072 rows. From 375,000 vectors on it's more, 1.35 million of
  5 million and 1.87 times as many whenever there are twice as many vectors, because the nearest 20 lie in more lists of a larger index
  ([measured](../conformance/vector/clients.md#longer-vectors-and-more-of-them)). It keeps the best 2,400, or ten times as many as it wants, and compares about 1,700 of them. With a filter it reads 1.6 times as many rows and keeps 5,000 (`near_effort`).

No score comes from this file, so damage to it can only hide a vector, and the next join writes it anew.
Opening it checks where its lists are, and `check()?` all of them.

## Search projections

The full part is sufficient by itself. For large scans, write a second part
using `Format { dimensions, projection: true }` from the same rows. Scan that
part with an enlarged prefix (the comparison uses 100 for the best 10), then
call `search.rescore(full, limit)?` before reading results. Do this per segment.
The projection is approximate. Never serve its quantized components as source
vectors. Sparse filters and similar-document seeds can read the original
directly. Binary parts need neither projections nor original vectors.

See the [comparison and reproduction steps](../conformance/vector/README.md)
for the size of each part and the limitations of the scan.

## Clustered search for generated directions

Use this path only for one nonzero generated vector per document, when the
caller accepts approximate scores. The exact parts above remain the source
of retrievable manual vectors and the path for small live sets.

- Train once per embedder generation with `train(sample, dimensions, groups,
  leaves, rounds)?`. Supply a bounded sample of unit float32 rows in a flat
  slice. Open the returned bytes with `Centers.open(bytes)?`. Keep the table
  in the snapshot, shared by all its segments.
- Use `centers.buckets(bits)?`, then `buckets.add(centers, doc, row)?` once
  per document in global number order. Flush a bounded run with
  `buckets.finish(mut out)`. The caller controls how many codes fit a run.
  Use the same table when opening its bytes with `Lists.open(centers, bytes)?`.
- `centers.plan(query)?` orders the leaves. Call `lists.spans(route, probes)?`
  to get disjoint ranges in file order, then
  `lists.scan(route, spans, mut search) { doc => live(doc) }?` to score the
  matching rows into the same search used by recent exact segments.
  Retain each segment's table while a reader can see its codes. Replacing a
  table means starting a new generation and rerouting from the source
  embeddings. A different table with the same shape is not interchangeable.
- For compaction pass runs of the same table and precision to
  `merge_lists(centers, parts, details, live, mut lists, mut second)?`.
  Rows keep their codes. The live predicate takes the run number and global
  document number and must select only the winning version. Newly indexed
  documents can be searched as a small exact segment before compaction.
- New tables at 256, 384 and 512 dimensions encode 64 bytes plus a
  document number and two 16-bit correction factors (8 bytes). Each
  list adds one 8-byte offset. Each group and leaf center adds dimensions
  + 4 bytes. The mean projection adds four bytes per leaf. No original
  vectors are retained in this mode.

With a `{"source":"builtIn"}` embedder, the index trains one table from
up to 98,304 generated vectors in the first run. Only its two models use
paired lists (`SCL5`). The list count
depends on that sample, up to 4,096. The table stays until the embedder is removed
or gets another `model`.

### Lists of a segment's own

The shared table says what the codes mean, but it may come from very few
documents. So when a segment is written or joined with 4,096 rows or more, and
more than 256 for each shared list that has any, it's cut into lists of its own,
of about 128 rows. They follow from its rows alone, not from how these arrived.
Each row names the shared center its code belongs to, so it moves without
being encoded again.

Rows are decoded to signed bytes and parted by k-means into at most 16 parts at a time, until
a part has no more than 16 lists. That leaves many rows in the part they fell into first, though a list of another
is nearer. So each row is moved to the nearest list it can find: among the four nearest groups of lists,
by a third of the numbers of each center, and the best eight of those in full. Every join does all of it anew. That lets a question
find as much in a fifth fewer rows. From a million rows on, the lists then get new centers from the rows they hold and each row is
moved once more, which saves another sixth. A third time gained nothing with 1.25 million papers. In smaller joins the second time isn't
worth it: with 1.25 million vectors in 100 uploads, each joined before the next came, it made 9% more work of the load if all joins did it,
and 2.6% if only the large ones do.
The centers of the lists are kept as a small file of four-bit lists themselves,
with a byte for each that says how far its rows reach along it
(see [own.blood](own.blood)).

`choose(centers, parts, route, rows)?` takes the most promising lists of all segments
together until they have so many rows. A list whose rows lie far apart comes before a
dense one whose center is as near, because its best rows may be nearer. `budget(among, all)` says how many a question
should read when it's about `among` of `all` documents.

A join also cuts all lists anew, those beside exact vectors too. It could keep the lists of its largest input if that has
half of the rows or more, and only find places for the others. That was estimated, not built. With a million vectors in 100
uploads each one is cut 3.4 to 6.9 times, depending on how joins and uploads fall together, and 28 to 66% of that would go.
A load whose joins all come at its end saves nothing. Lists grow with each such join, so they need a new cut at
twice their size, which these numbers leave out. And making lists beside exact vectors is a tenth of the instructions of such a load.

The index keeps user-supplied vectors, remote results, binary values
and failed rows in ordinary parts. It separates those rows even when
they arrive with local results in the same batch. Check `clustered`
before opening a part with `Lists.open` or `Part.open`.

For local results the server reads the lists nearest to the question until it
has seen 196,608 rows, or more in an index of over 3.7 million (`budget` in [own.blood](own.blood)):
393,216 of 10 million, and 5 times as many of 100 million. It refines the best
200 vector hits before the standard hybrid merge, or 400 for whoever wants more than 100 (`depth` in [search.blood](search.blood)).
The first 100 always come from the first 200, so that each page of a question goes on where the one before it ended. A small filter
selects all matching rows directly. Similarity reconstructs a query
direction from both parts. Public vector retrieval runs the local
model again on the original prompt, in batches for document pages.
Dumps carry `regenerate: true` for these rows. Snapshots keep both
files. The model cache is separate and may need to be restored too.

For explicit disk reads, pass the sorted ranges from `lists.spans` or
`lists.filtered` to `lists.nearest(route, spans)?`. A range covering
several leaves goes out with the closest one. Issue a batch together.
As each response arrives a worker can call
`lists.scan_read(route, spans, blocks, mut local) { doc => live(doc) }?`
on just its own range. Keep the requested number of hits in each worker.
Combine those disjoint results with `search.include(local.results(.None))`
and shift scores only on the final result.

The release fixture issues up to 16 ranges at once. Linux receives
WillNeed for the whole batch before any worker waits for bytes, and
Random on the readers to avoid fetching adjacent ranges. On macOS
the readers use F_NOCACHE for the disk measurement.

### Searching a live filter

The second file of paired lists says where the vectors are:
`lists.row(second, n)?` is the row of a segment's nth document. That takes one
to four bytes per vector, three up to 16.7 million. Nothing is
held in memory. Pass the rows of a filter's documents to `lists.select(rows)`. A selection
stores four bytes per row and eight per list boundary. Reuse it while the filter
and segment are unchanged.

For paired lists `lists.scan_selected(route, signs, selection, first, mut search, accept)?`
scores the selected rows and no others.

Pass `lists.filtered(route, selection, target)?` to either scan method.
The target counts selected rows. If the selection fits, the spans cover
all its rows. Otherwise the nearest populated lists contribute all their
selected rows until at least the target is reached. Adjacent rows share
a span. The spans exclude unselected rows, so an unchanged filter needs
no second membership check. This removes routing loss for small filters.
It still scores compressed codes. Use `Search.list` on exact parts for
full-precision scoring.


### Residual codes

At 256, 384 and 512 dimensions a newly trained table includes the mean of each
leaf projected onto its routing direction. A signed Walsh-Hadamard rotation
spreads the remaining variation over the coordinates. For two bits the
encoder checks every transition between magnitudes one and three, keeping
the direction with the largest cosine to the residual. For one bit only
the sign remains. Use two bits throughout at 256 dimensions and one at 512.

At 384 dimensions the rotation operates on three blocks of 128. Reflect
the three corresponding coordinates across the plane perpendicular to
(1,1,1) to mix the blocks without changing lengths. Keep two bits in the
first block and signs of magnitude two in the other two. Include all
three blocks when choosing the threshold for the first.

For unit row x, mean c, residual r = x − c and signed code z in rotated
coordinates, store s = (r·r)/(r·z) and b = c·r − s(c·z) as rounded bfloat16
values. Use zero for a zero residual. The estimated cosine is q·c + b +
s(q·z). The first term is shared across segments and computed once per
list. Clamp to the cosine range before mapping to the public score.
Neither lookup nor compaction may mix layouts in a single list file.

### Refining a mixed ranking

For 384-dimensional unit vectors, `centers.buckets(2, true)?` makes two
files in the same list order. Write the ordinary lists with `finish` and
the second file with `finish_details`. Publish both in the same generation.
Each input pair of a join needs the same centroid table.

The second file ends with a checksum for every 16 KiB of both files, and one of
those. `lists.check(second)?` compares the last one and reads the directory when
a segment is opened, no vectors. Joins compare every block before they copy, and an
edit that keeps a vector compares the blocks it's in. Searches don't, but no
damage makes them fail.

A list row takes 72 bytes. Up to 32 rows lie side by side in a block, as in the lists beside exact vectors, and the
same loop scans both. These blocks go on from one list into the next. The first 128 rotated coordinates keep a
sign and one magnitude bit. The remaining 256 keep only their signs.
The other file stores two more magnitude bits per coordinate and its own
two bfloat16 factors. That adds 100 bytes per row. The first pass reads
only the lists. Neither file holds the original vector.

Pass the rows of the best hits of a segment, `DEEPEST` at most, to
`lists.details`. Fetch each returned range from the second file, then call
`lists.refine_read` on what was read. Documents found only by words can be
among them. Only these can change places. Later ranks stay put.

With one live physical row per document, the second file receives a
100-byte read for each of them. A record can straddle two pages, and a word-only
hit can also fault in the upper bits from the primary lists. The server refines
this way. The program in `embedders/cluster.blood` that measures it can also
add up the scores of both lists, with `blend`.
