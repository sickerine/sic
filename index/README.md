# One index

Use `Dep { name: "sic.index" }`. [index.blood](index.blood) defines the types passed between packages.
These signatures are the contract for callers. Document numbers are global to a snapshot, even in
a segment. All ranges start at zero and exclude their end.

## Lifetime and writes

```blood
let store = sic.index.Store.open(dir)?
defer sic.index.Store.close(move store)
let b = sic.index.Batch.new()
b.primary = .Some("id")
b.settings = .Some(sic.index.Settings { searchable: ["title"], filterable: ["year"] })
b.load(file, false)
let change = store.write(b, 256 * 1024 * 1024)?
let s = store.snapshot()?
defer sic.index.Snapshot.close(move s)
```

Open a directory once, creating it if absent. Give each worker a `store.share() -> Store`, closing
each handle once. The store serializes writes. A snapshot sees the whole of a committed batch or
none of it. Searches borrow the snapshot. It remains valid across writes and even after closing the
store. A snapshot and its segment views must stay together with any cursors made from them.

- `Store.open(dir: str) -> Store` and `store.snapshot() -> Snapshot` need `std.sys.Fs`, fail with `sic.index.Error`.
- `Store.open_logged(dir: str, records: [std.bytes.Bytes], lost: bool = false) -> Store` is for a caller with a log of its own, and spares
  small commits their four syncs. After each write and each `merge` that did something, `store.records()` returns what
  the log must have before the change counts as safe, or nothing if the index is safe by itself, which makes older
  records needless. Give all others back in order when you open the index again, for most only say what changed since
  the one before. `store.settle()` makes it safe
  without them. While `store.is_large()`, call it before `merge`: files that a large commit made aren't in the records. When a sync has failed, `store.is_lost()` may say that the files of small commits can't be relied on: then
  close the store, and open it again with the records and what `store.has_failed()` says as `lost`. That has to be
  asked whenever a store is closed that will be opened again, as the disk may refuse to note it. See [late.blood](late.blood).
- `store.write(b: Batch, memory: u64) -> Change` also needs `std.tasks.Tasks`. Memory is a working budget
  in bytes, excluding the caller's batch, mapped files and a single oversized record. Use `b.load`
  for bulk writes. Keep its file unchanged until the call returns.
- Call `store.merge(memory)?` between writes. Each call publishes a new model or
  merges a group of segments. Pass a `std.sync.WaitFlag` as the second argument to
  interrupt the merge when a write arrives. It returns false if interrupted or no
  group can merge. Document numbers and old snapshots stay valid.
  An index of up to 100,000 documents ends up in one segment if there's memory for it. That copies all of it, so
  `merge_with_room` can leave it out in short pauses, unless it has just got its first model and is written anew anyway.
  In others no segment stays before a larger one.
  After ninefold growth, training samples live rows across every segment
  once the new sample fits at least four times as many rows as the last one.
  A sample has at most 200,000 rows, so after one of more than 50,000 only large merges learn again.
  With `store.expected`, the number of documents that are going to come here or into slices that begin with this index, it learns once
  for so many, as soon as it has four times as many as `rows_for_announced` says, or 400,000, and not again before there are nine times as many as expected.
  If the memory only allows fewer, it learns again once it can from at least four times as many.
  `store.beside(.Learning, …)` learns that on another thread while the store writes on, and `swap_in` gives the model to what comes next.
  Segments from before are written anew by the first merge without `more`.
  Each segment keeps its model until a merge rewrites its records.
- A merge of 1.5 million documents or more first learns from up to 56,500 of them, from all over. It takes the new model if that
  makes a thousand of them at least 20% smaller. To find out cheaply, it learns from a tenth of these first, and stops there
  unless that already saves 5%. That's a call of its own: it publishes the model, the next one merges. So an
  interrupted merge doesn't learn again, and learning has given its memory back before the merge takes any. Documents that come
  sorted need this, since the first ones say little about the last. What was already learned from this way has to grow 4.5-fold
  before it's learned from again, so up to 30 million documents each is rewritten for a new model at most twice.
- Every merge writes its records with one model: the latest, or the one most of them have, whichever makes a thousand of them
  smaller. [refit.blood](refit.blood) decides all of this.
- `b.put(json: str)` replaces, `b.update(json: str)` replaces supplied top-level fields, including null.
  Both insert on a miss. A new key reserves the lowest number free at the start of the batch. A deletion
  or skipped create also reserves that key’s number until the next batch. `b.load(path: str, partial: bool, create: bool = true)` does the same for a file of JSON lines.
  `b.delete(key: str)` and `b.clear()` remove one or all. With `create` false, missing keys are counted but skipped.
- `change.durability` is normally empty. If the directory sync fails twice after the
  manifest rename, the write is already visible. Report this warning while using
  the returned outcomes. A crash may lose the change until `store.settle()` or the next write succeeds.
- `change.outcomes` has one result per operation. Each file counts distinct keys. A rejected
  document rejects its whole file. The rest commit together. `store.stop()` on any handle requests
  cancellation of the current write, which fails with `aborted` before publication.
- Leave `b.primary` unset to keep the current key or infer it from the first object.
  `b.settings` replaces all indexing settings if supplied. The writer reindexes as needed. If only columns are to come
  or go, it writes each segment once more with the same keys, documents, words and vectors, and reads the documents
  only for the new columns. See [recolumn.blood](recolumn.blood).
  If there are other searchable fields or another one comes first, [refield.blood](refield.blood) writes each segment's words
  once more from its lists. Documents are only read for the words of new fields, see [reread.blood](reread.blood). Any other
  order only matters to searches. If embedders may see the difference and `write_with`
  isn't told that they don't, or there's too little memory for the words of the largest segment, the writer reindexes.
  For other separators, stop words, dictionaries or languages it reads the texts once, and writes only those rows again that get
  other words. If these are more than a quarter, the texts are read again as those of new fields are. See [resplit.blood](resplit.blood).
  Numbers that changed without their documents go into these the same way once their field has no column any more, see [renewed.blood](renewed.blood).
  `filterable` has legacy field names, `patterns` has attribute patterns from rules.
  Other settings and validation of settings belong to the caller.

## Reading a snapshot

```blood
s.generation() -> u64
s.primary() -> Option<str>
s.settings() -> view Settings
s.fields() -> [str]
s.field(name: str) -> Option<u16>
s.len() -> u64
s.number(key: str) -> Option<u32>
s.numbers(keys: [str]) -> Vec<Option<u32>>  // In request order, including duplicates and misses.
s.sound_numbers(keys: [str]) -> Vec<Option<u32>> fails  // The same, but fails if anything that it goes by is damaged.
s.key(doc: u32) -> Option<str>
s.document(doc: u32) -> Option<str> fails { Error }
Selection.new(names: [str]) -> Selection
s.selected(doc: u32, mut pick: Selection, mut out: std.bytes.Bytes, components: bool = true) -> bool fails { Error }
s.attachment(name: str) -> Option<[u8]>
s.segments() -> u64
s.segment(i: u64) -> Segment
s.windows() -> u64
s.documents(w: Window) -> Vec<u32>
s.word_count(doc: u32, field: u16) -> u32
s.distribution() -> Vec<(str, u64)>
s.bytes() -> u64
```

Field numbers index `s.fields()` in discovery order. Nested names use dots. Search priority follows
`s.settings().searchable` in order, with `["*"]` for discovery order. Word counts exclude stop words
and include repeats. Top-level fields follow discovery order. Nested objects retain their input order.
If a document has a field both ways, as `"a.b"` and as `"a": {"b": ...}`, its words come in the order in
which the document was sent, a partial update before what was there, as in Meilisearch. If both came in the
same write, the update's new fields come last. That order isn't stored:
when such a document is updated later or its index is rebuilt, its fields come in discovery order.
Reuse a `Selection` across the page to fetch only the requested top-level names, including
the primary key only when named. A missing document clears the output and returns false.
A live document with no selected fields returns true and writes `{}`.
`Window.new(i)` covers the ith group of 65,536 numbers. Iterate `0..s.windows()` for a full scan.
`s.documents(w)` returns live numbers in ascending order. Holes and empty windows are possible.

### When the files aren't in memory

Every page that a search touches would be a wait of its own, so the pages are requested ahead, many at once. That costs
time too, so first a search reads three pages of the dictionaries. If one takes more than 8 µs, each step looks at up to 48 of the
pages it's about to read, and at places in long lists. If one takes more than 20 µs, the next few decide: Linux says in `/proc/thread-self/stat` how many
pages this thread has had to wait for. If that's two or more, all of the step's are requested, and those of all later steps.
A page can also take long because another program had the core, which that number doesn't count. Where it can't be read, two
pages that took long are enough. `s.prefetch(page, maximum) { words }` does this for the lists of the words as written.
For one word it also requests field ends, except when ranking can use the starts of a common word in several fields.
Then only the stored sample of starts can ask for records ahead of ranking. Pass zero for the page when a filter or
another query decides which rows can win.
It returns true if at least a third of what it had looked at was missing. Finding out what comes next takes as much work as the
search itself, so these are for that case only:

```blood
s.prefetch_spellings(words: [ReadWord], pairs: bool)  // What looking up edits and splits reads.
s.prefetch_counts(docs: [u32])                        // The word counts of a few documents.
s.prefetch_places(words: [Postings], docs: [u32])     // Where words are in a few documents, and their word counts.
s.prefetch_all_counts()                               // Those of all documents, in fewer, longer reads.
s.prefetch_documents(docs: [u32])                     // The stored records of a page.
```

`prefetch_documents` requests the records once their numbers are known. These only ask the kernel and never change what a search finds. Opening an index does the same for what it checks. Where one read tells the place of the next,
they do one step for all words in all segments before the next step, and ask for at most 128 MB in one. `sic.rank.ahead` says which of the first
three a search needs.

Ranking can't reach the disk, but only it knows which rows are read last. It says so with these, which look at a few places
and, if one of them took long, leave a note for another thread:

```blood
s.expect_lists(words: [Postings], some: [u64], docs: [u32], positions: bool, counts: bool) -> bool
s.expect_records(docs: [u32]) -> bool
p.waits(s, docs: [u32]) -> bool                      // Only looks, at where these documents have the word.
p.expect(s, n: u64, bits: [u64]) -> u64           // The word counts of rows with this word, and from which window on to call it again.
ahead.reach(s, piece: u64, from: u32, rows: u64)     // A `LengthsAhead`: ranking goes on from this row of a segment.
columns.reach(s, window: u64, piece: u64) { => fields }  // A `ColumnsAhead`: a filter, sort or count looks at these columns there.
Store.hinting(store, sink: Sink<Upcoming>) -> Store  // Where the notes go. Without it nothing is said.
store.follow(note, useless: mut u64)              // Requests it all. After eight in a row about nothing that was missing,
                                                  // only if one of a few other places is.
```

A note that's late, dropped or about an older generation changes nothing but the time.

`s.expect_models()` leaves another kind of note: this search shows records. Whoever follows it checks the
[fronts](../documents/README.md#record-layout) of the index's document models and copies them into the memory of the process,
where they stay for all readers. The texts behind them are requested for the records of a page once these are there. Only writing
reads through a whole model. `store.model_bytes()` tells how much is copied and how much of the fronts isn't,
`store.forget_models()` gives the copies up, and `note.keeps()` tells these notes from the others. sic keeps at most a sixteenth
of `--max-indexing-memory` for all indexes together, and no more than 256 MB (`tasks/shelf.blood`). Fronts that take more than
that alone stay in the mapping, whose pages the system can take back. Each block behind a front is compared with its sum the first
time a record needs it, and then never again while the index is open.

## Words and matches

```blood
s.df(word: str) -> u64
s.adjacent(left: str, right: str, together: Option<Vec<u16>>, limit: u64 = std.u64.MAX) -> u64
s.prefix(word: str, numbers: bool = true, limited: bool = false) -> Vec<str>
s.frequent_prefix(word: str, exact: [u16] = [], numbers: bool = true) -> bool
s.typos(word: str, prefix: bool, max: u8, numbers: bool = true) -> Typos
s.typo_postings(word: str, prefix: bool, max: u8, numbers: bool = true) -> Postings
s.postings(word: str) -> Postings
s.union(words: [str]) -> Postings
s.prefix_postings(word: str, numbers: bool = true, how: Extensions = .Stored) -> Postings
s.initial_extensions(word: str, field: u16) -> Option<Postings>
s.opening_minimum() -> u64
s.prefix_use(word: str, earlier: u64, common: () -> bool) -> Extensions
s.positions(word: str, doc: u32) -> Vec<Position>
s.starts(word: str, finished: bool = false, visit: (Window, [u64], [u64]) -> bool) -> bool
s.field_starts(word: str, finished: bool = false) -> Option<FieldStarts>
FieldStarts.bitmap(s: Snapshot, w: Window, whole: bool = false) -> Vec<u64>
s.stored_starts(word: str) -> StoredStarts           // For `Fitting.starts`.
s.replay(docs: [u32], word: str, prefix: bool, budget: u64, emit: (u32, u32, u16, u16, u32) -> ()) -> bool

p.is_empty() -> bool
p.summarized() -> bool
p.nearly_stored() -> bool                          // With at most 4,096 rows left to lists.
p.has_field_set() -> bool
p.df() -> u64
p.select(tag: u32)
p.many() -> bool
p.bitmap(s: Snapshot, w: Window) -> Vec<u64>
p.bitmap_until(s: Snapshot, w: Window, stop: () -> bool) -> Vec<u64>
p.may_start(s: Snapshot, w: Window, field: u16) -> bool
p.possible_whole(s: Snapshot, w: Window) -> Vec<u64>
p.possible_starts(s: Snapshot, w: Window, field: u16) -> Vec<u64>
p.starts_in(s: Snapshot, w: Window, field: u16, max: u16 = 0, bits: [u64] = [], length: u32 = 0) -> Vec<u64>
p.first_two(s: Snapshot, w: Window, field: u16, bits: [u64], length: u32 = 0) -> Vec<u64>
p.may_fill(s: Snapshot, w: Window, field: Option<u16>, at: u64, count: u64, mut bits: Vec<u64>)
p.keep_whole(s: Snapshot, w: Window, x: Fitting, sized: bool, mut bits: Vec<u64>)
p.field_bitmap(s: Snapshot, w: Window, field: u16, bits: [u64] = []) -> Vec<u64>
p.first_bitmap(s: Snapshot, w: Window, field: Option<u16>, single: bool, bits: [u64] = [], last: u16 = 0) -> Vec<u64>
p.first_in(s: Snapshot, w: Window, field: u16, bits: [u64] = [], emit: (u32, u32, u16) -> ())
p.filtered(s: Snapshot, w: Window, bits: [u64], emit: (u32, u32, u16, u16) -> ())
p.filtered_until(s: Snapshot, w: Window, bits: [u64], stop: () -> bool, emit: (u32, u32, u16, u16) -> ()) -> bool
p.combined(s: Snapshot, w: Window, bits: [u64], emit: (u32, u32) -> ())
p.counted(s: Snapshot, w: Window, bits: [u64], emit: (u32, u32, u16, u16, u32) -> ())
p.ids(s: Snapshot, w: Window, mut out: Vec<u32>)
p.mark_ids(s: Snapshot, ids: [u32], mut keep: Vec<u64>)
p.seek(s: Snapshot, min: u32) -> Option<u32>
p.positions(s: Snapshot, mut out: Vec<Position>)
p.window(s: Snapshot, w: Window) -> Hits
p.visit(s: Snapshot, w: Window, emit: (u32, u16, u16) -> ())
p.tagged(s: Snapshot, w: Window, emit: (u32, u32, u16, u16) -> ())
```

Pass normalized words. Zero frequency means absent. Prefix expansion excludes the exact word,
in byte order, up to 1,000 other words except for indexed prefixes (up to four bytes with at
least 100 words outside exact-only fields). With `limited` the same 1,000-word cap
applies even to short prefixes. Use it when the query rules exclude enough spellings
to rule out the indexed prefix. `prefix_postings` includes the exact word and avoids allocating the list of
spellings. With `tagged`, the literal gets 0 and every extension gets 1. `adjacent` counts
live documents containing the two words in order one position apart. In attribute mode
it only requires both words to occur in one field. Counting stops at `limit`.

For a word of at least two letters, `initial_extensions` returns the proper extensions
of its first letter if every segment has their bitmap for the given field. These
include the word itself and all its completions. Use the bitmap to rule out rows
before looking for the word in that field.

A short beginning can have so many words that looking into each of their lists takes most of a search. In a segment where those are
more than 3 MB they're laid out by document once for all searches that run at the moment ([commons.blood](commons.blood),
[compact.blood](compact.blood)). The first one that needs them does it, and the last one lets go of them. All indexes together have an eighth of
`--max-indexing-memory` for that, and no more than 128 MB. If there's no room for all lists, those of up to 256 rows are laid out alone, or of up
to 128 and so on, and searches look into the others for every window. Where not even the shortest have room each search goes on by itself.

Typo expansion excludes zero edits. Its maximum is 0, 1 or 2 as decided by the caller.
A change to the first character costs an additional edit. At most 150 one-edit and 50 two-edit
derivations survive, in byte order across all live words in the snapshot.

`typo_postings` and `typos` share up to 128 lookups per generation in 252 KiB,
including unused vector capacity. Each word, prefix flag, edit limit and number
setting identifies one entry. Readers reuse spellings and list offsets with
their own cursors. A new entry displaces the oldest until it fits. One too large
for an empty cache is skipped. Publishing a write or merge discards the cache.
Older snapshots use their own dictionaries.

`typo_postings` tags lists by edit cost. Clone a cursor and use `select` to keep one
tag. `is_empty` tests for no live lists and `df` gives the sum of their physical lengths
as an upper bound. `bitmap` returns all matching documents in a window, low bit first
relative to its start. Pass bits in the same layout to `filtered` to read only selected
occurrences. The callback gets document, tag, field and position in any order of traversal.
`counted` also passes the number of words in that field.

For a short list, `ids` fills a reusable vector with sorted, unique document numbers.
It can hold up to `df()` numbers before combining spellings. Pass sorted unique numbers
to `mark_ids` to test another list. Every match sets bit i for the ith number, leaving
other bits unchanged. Supply one u64 for every 64 candidates, rounding up. Neither
call reads positions, expands a stored prefix or moves the cursor.

`combined` gives just the document and position with all its fields laid
end to end. It preserves every gap within a field. Check the fields before
treating any close pair as a match.
`field_bitmap` restricts matches to one field and, with a mask, to selected rows.
`first_bitmap` checks for position zero in
one field or any field (`.None`). With `single`, that field must contain only one word. For any field
that can be another one with the same spelling, where a stop word comes before it.
`may_start` can rule out a start in a given field across the whole window.
A positive answer still needs checking. `first_in` visits the first occurrence
of each matching spelling in that field. With a selection of rows it can
also visit later occurrences.
These calls ignore the cursor position and leave it unchanged.

`many` signals a large number of lists. For those, ranking can read up
to 16 consecutive windows at once, spending at most 128 KiB per bitmap
to avoid reopening every list in every window. `bitmap_until` and
`filtered_until` poll the caller between groups of lists. If interrupted,
the former returns an empty vector and the latter returns false, in which
case the caller discards the occurrences already received.

`possible_starts` keeps candidates for a match in the requested field and
at position zero in any field. Two different occurrences can supply these,
even when one is a prefix extension. `starts_in` checks both conditions
exactly, optionally accepting positions up to and including `max`.
`first_two` looks for a repeated word in the requested field and at
positions zero and one. With a length it also needs the word in a field
of that many words. A different occurrence may supply each condition.
With several spellings in one segment it can leave extra starts.
`possible_whole` keeps blocks that may contain a match in a one-word
field. `may_fill` tells from the first offset of a row and the span of its
first field that the word can't be at the requested position, in a field of
that length or in the optional field. It leaves the mask alone for several
spellings in one piece. `keep_whole` keeps exactly the rows with all of
these. A different occurrence can supply each one. It looks at the places
first and at the word counts last, which are stored apart and are only read
for the few rows left. In a segment whose rows list their fields the two are
together, and the word counts come first. They also do in a cold store, where
only they are asked for early. A `Fitting` says what to look for. Its `starts`,
from `stored_starts`, also rule out rows without a field that begins with
another word, in the segments that store that. In a cold store they aren't read.
With `sized` the caller says that every row has a field of that length.

At 4,096 documents a list has four bytes before the form byte. Subtract
them before deriving skip widths from the dictionary. The first two
bound the positions within a field. The lower end is capped at 255.
An upper end of 255 allows any higher position. With one searchable
field a repeated word leaves this end open, since only the first
occurrence is stored as a position and the others are gaps. Then come a mask of
possible field numbers and one of field lengths in words, with bit zero
for lengths above seven. A zero field mask means the range is unknown.

A group of 128 position steps can reserve its highest codes for large
steps. Widths 0 through 32 are plain. For a header of 64 or more, the width
is 3 plus the high three bits. The low four bits give the number of reserved
codes less one. The four lanes are followed by the excess over the lowest
reserved code for each large step in order, one byte each or two little-endian
bytes if bit 4 is set. A reserved code minus the lowest one is the index
of that excess. Prefix gaps and short groups always have a plain width.
The writer reserves codes only if the group gets smaller.

On uploads and joins the writer collects the bounds while checking fields
or packing the steps and marking repeated occurrences. Joins take ranges
directly from lists that keep all rows. A block across two input lists
is checked again.
Each column in row order stands for every field and length seen there,
including when another field is missing. Once fewer than one in eight
rows so far have the word at a block boundary, tracking ends for that list.
`include_range` widens the caller's range across lists, including removed
rows. If it returns false, discard the result.

For lists of at least 128 documents, the writer uses spare codes in each block's
width byte. With one searchable field a block can rule out position zero.
With more fields a block can rule out whole fields, or matches in both the
first field and at position zero. When row ranges don't overlap, a new
block inherits each exclusion shared by all contributing blocks with the
same field layout. The writer checks the rest again. Readers check all candidates in
blocks without these facts.

`frequent_prefix` answers the proximity rule. It counts distinct live spellings, including
the literal, across the snapshot. A prefix qualifies at 100 spellings and at most four UTF-8 bytes.

`summarized` tells the caller when a broad prefix has stored membership for the extensions. A segment stores a letter if the words that begin with
it have 128 places between them, or 16 for each 64 rows of the segment if that's less, and nothing with fewer than 32 rows.
Lists of segments without it are read beside the sets of the others, up to half as many rows as those have.
`has_field_set` tells whether the first searchable field can be checked from the stored
sets as well. The literal retains its own posting list. The writer samples the vocabulary
to choose initial letters. An upload fills their sets from all its places before it writes the lists, and a join from the sets of its
inputs, or exactly as occurrences pass through the merge.
Dense maps use one bit per row. Sparse maps use 16-bit row numbers within pages of 65,536 rows.
The writer budgets 16 bytes per row for initial letters and another two for common literals.
The sets don't hold positions. The first read that needs them opens the extensions once, and the
snapshot keeps them until it closes, so reading more windows or fewer rows doesn't open them again.
Unrepresented prefixes use the ordinary lists. If another searchable field comes first the sets are made anew.

Joins also store some two-character prefixes of at most four UTF-8 bytes. The writer takes
the 12 with the greatest summed document frequency and chooses among them by distinct rows,
including the literal. The longer spellings alone must cover at least one eighth of the rows
and cost more as lists than as a bitmap, whatever the size of the segment. Each bitmap holds
only these longer spellings.
It takes one bit per row, rounded up to a whole u64, plus 12 bytes in the directory.
At most three fit in the budget of 38 bytes per hundred rows.

By default each segment uses its bitmap where present and the ordinary lists elsewhere.
After two or more common terms the search may need positions right away. Both ranking
and read-ahead call `prefix_use` to choose the lists in that case. The callback tests
the preceding terms against `opening_minimum`. Passing `.Lists` also asks for the lists
when the search needs them for a phrase.

A sparse single-letter set can choose between bits, low row numbers and packed gaps
for each page of 65,536 rows. The writer keeps this form only when the pages and
their directory together are smaller than the plain list of low row numbers.

For some common short words, `starts` gives the documents where the literal occurs at
position zero in any field. A second bitmap narrows these to possible whole-field matches.
Check the field and word count before ranking. Return false from the callback to stop early.
Segments that lack the maps have few documents with the word, or had no room for them. There its list is read once
instead, for up to 4,096 documents in all, and for a finished word for up to a sixteenth of its documents. With more, or
if no segment has the maps, `starts` returns false without calling the visitor.
For individual windows, `field_starts` checks coverage once and returns the
list or none. On the same snapshot, `list.bitmap(s, w)` reads starts and
`list.bitmap(s, w, true)` reads the possible whole-field matches.
A join can concatenate these sets in row order, skipping deleted rows, when
every input with the word has both maps and enough documents remain.

For a short list of document numbers, `replay` reads just the searchable fields and runs the
indexer's tokenizer. The callback receives the same five values as `counted`, in input
document order, with tag zero for the literal and one for extensions. It emits nothing
and returns false if it can't cover the request or the projected JSON exceeds `budget` bytes.
In that case use the lists.

A cursor moves forward. `seek` parks on the first document at or after the requested number, or
stays on the current one if already there or beyond. `positions` replaces the output with its
occurrences, ordered by field then position, once each. `window` reads all remaining matches in
the window, parking at the next match. `hits.docs: Vec<u32>` is in ascending order and
`hits.positions(i: u64) -> [Position]` is for `hits.docs[i]`. Use `seek` to skip without decoding
positions, `window` to get a whole union with positions at once. For a stream of
(document, field, position) use `visit`. For distinct input words, `tagged` streams
(document, input word index, field, position) in document order. Both advance as for `window`.

### Counts of adjacent words

A segment with at least 200,000 rows may have a `\0pairs` attachment after the
word section. A missing pair says nothing. A listed pair with no rows rules out
that order of those words. Search can always fall back to positions. Each hit
counts places where the second word follows the first by one in the same
field. Positions already include the gaps between array entries. Repeated words,
fields specified by the query, alternative spellings and gaps still use positions.

The writer considers distinct words in decreasing order of the product of their
row counts. It keeps both orders for up to 14 pairs whose product divided by
the segment's row count is at least 200,000. It stops before the first pair that
would take more than one byte per row or 64 MiB in all. A join chooses and counts
again on the rows that survive it. A final join has at most 7/8 of 4 GiB and
needs at least 12 bytes per input row (`Generation.join_memory`), so it can have
up to about 310 million rows, and from 67 million on the 64 MiB limit is the tighter one. Later deletions leave the list and
its row count alone. Readers apply the snapshot's mask of live rows.

All numbers are little-endian. The first two u32s are version 1 and the number
of ordered pairs. Unknown versions mean no lists. Each 32-byte directory entry
has two u64 word list offsets (`docs` from the start of the word section),
a u64 offset from the start of the attachment, then the list length in bytes
and the number of matching rows as u32s. Entries are sorted by the two word
offsets. The length is zero exactly when the count is zero.

Each nonempty list begins with a u32 byte offset from the list and a u32 hit
count per 65,536 local rows. Each stretch ends at the next offset or the list
end. An empty stretch occupies no bytes. Below 4,096 hits, sorted u16 offsets
identify the rows within the stretch. Otherwise 1,024 u64s hold their bits,
with zeros past the last row. Then come u64s of unary counts, low bit first,
one terminal bit per hit and zero padding. For counts 2 and 3, bits 1 and 4
are set. The segment's block checksums cover the whole attachment.

### The order of fields

A segment has a `\0sent` attachment if some of its documents spell a field in two ways and sent them in another order than they're
stored in. [sent.blood](sent.blood) has the format. Only indexing again reads it. A join gives the rows their new numbers.

### Lists of near words

A segment with at least 32,768 rows and 64 times as many words of text
may have a `\0close` attachment. It says in which rows two very common
words come near each other, in either order and in one field, so `NEAR`
between them finds and counts its rows without positions. A missing pair
says nothing. Ordered `NEAR`, a word near itself other than with `NEAR/2`
or `NEAR/3`, prefixes and chosen fields still use positions.

Of the words that are in at least an eighth of the rows, the writer takes
up to four with the most positions, since `NEAR` without lists would
read those. It lists each pair of them and each of them with itself. The
eight lists have the rows by the least distance between the two words:
1, 2, up to 3, 4, 5, 6, 7 to 11, and 12 to 16. The third one repeats the
rows of the first two. A word with itself has rows only in the third and
the fourth. `NEAR/2` allows two words between, which is a distance of 3,
so it takes only that list. A distance between two of these limits needs
positions, but only in the rows of one list.

Rows are also in blocks of up to 64. For each pair, limit and block there is
a code for the most that the pair's occurrences within the limit, divided by
what makes half the BM25 score at the row's length, come to. The code is 0
for none, or 96 plus eight times the binary logarithm, rounded up, between
1 and 255. A word with itself has codes for its two lists only, each for
four blocks together. The lengths count by the average in the footer. If
a search has a larger average, it multiplies by the quotient of both.

A join copies the lists of inputs whose rows stay together and that have all
the pairs, without removed rows. Blocks move as they are and only shrink, or
are joined while both fit into 64 rows. A block at the edge of a stretch is
split, and both parts keep the code. The footer gets the smallest average of
those inputs. The rows of other inputs are read from the joined positions.
Later deletions leave the lists alone. Readers apply the mask of live rows.

All numbers are little-endian. Each stretch of 65,536 rows has the first
rows of its blocks as u16s, then for each pair the eight lists and after them
the codes, by limit and then by block or four blocks. A list with fewer than
4,096 rows has them as u16s, others are a bitmap of 8,192 bytes. The table
behind the stretches has for each a u64 offset, the number of blocks as a
u32, and for each pair a u32 offset from the start of the stretch and the
eight row counts as u32s. Then come two u64 word list offsets for each pair,
and the footer: the table's offset as a u64, the average length as an f32,
and the number of pairs, the number of stretches and version 1 as u32s.

## Columns

```blood
segment.documents(w: Window) -> Vec<u32>
segment.docs: u32
segment.global(local: u32) -> u32
segment.lower_bound(doc: u32) -> u32
segment.live(w: Window) -> Vec<u64>
segment.column_bytes(field: u16) -> Option<[u8]>
```

Column rows are numbered locally from zero to `segment.docs`, sorted by global number. The lower
bound is the first row at or after a global number, including deleted rows, or `segment.docs`.
`segment.live` returns 1,024 words of bits **local** to this segment starting at `w.start`, low
bit first. The other window methods use global numbers. A document is live in at most one segment.
The [column reader](../filter/README.md) takes a field's bytes directly.

### Numbers that change

A price or a stock can change without its document being written again. An update takes this way if it only changes fields
that are filterable or sortable but not searchable, and if each has exactly one value before and after, a number, `true`
or `false`, written as sic writes it. Fields within objects and an index with embedders are left out, and so is every field
as long as `searchable` has `*`. All other updates write the document again, also in the same batch.

- **Files:** the segment stays as it is. All its fields that changed have a new column in one file next to it, which the next
  change replaces. Each batch writes these columns whole, so its cost grows with the segment's rows and hardly with the
  number of changes. [renewed.blood](renewed.blood) describes the file.
- **Reading:** `segment.column_bytes` gives the new column if there is one. The columns' rows are those of the segment.
  A document that's shown gets its changed values from the columns, wherever it's read.
- **Log:** a commit record has only the row and the number of each change. The file isn't synced for it. A start makes the
  columns again from the records if the file isn't the one the manifest names.
- **Joins and settings:** a join writes the changed values into the documents and drops the file. If a field stops having a
  column, or becomes searchable, the documents get its values too.
- **Damage:** the file has a checksum of each 16 KB and its format's version. Its end, directory and names are compared when
  the index is opened, and all of it before anything is computed from it or copied. An index with a version it doesn't know
  isn't opened. If a segment's own column is damaged while the log still has numbers for it, the index can't be opened either.

After a start the first changes need the table of keys and the columns of their fields. Both are requested at once then, and
not before, so a server without changes doesn't read them.

A search holds a mapping of all files, which the next one takes over: it maps only what's new. If there are more searches at once
than mappings, one of them maps all files, and the others wait for that or for one that comes back. Of the mappings that nobody has
used for 15 seconds one is closed after each small commit, so that a commit doesn't have to wait for all of them.

Merging follows the same order of surviving documents as the stored records and
embeddings. A segment can omit a field. When a segment contains deletions, only
values still used by live rows enter the merged dictionary. A heap orders those
values once and remembers one source per distinct value. After counting the
rows in each block, the encoder revisits just those sources in order.

## Embeddings

Give `settings.embedders` as a JSON object of effective settings keyed by embedder name,
with dimensions resolved and secrets omitted. For stored vectors alone use `store.write`.
To generate vectors from merged documents call
`store.write_with(batch, memory) { rows => try complete(rows) }?`. The function takes a
slice of `Pending { key, old, new }` and returns a `Result<Vec<Option<str>>, Error>`.
Each answer is the complete JSON object for `_vectors`, or none to omit that field.
Errors leave the whole batch unpublished.

`write_with` reads the files of `batch.load` from the service `Files`, so its caller says where they
are: `provide { Disk }`, or a layer of your own for documents that aren't in a file, such as those in an
archive. It's read once from beginning to end. From a long one the parts that `samples(size, memory)`
names are asked for besides, to learn the compression from. `store.write` always reads from disk.

The old document includes stored vectors. The merged document includes any vectors
the user supplied. On an embedder settings change the existing documents are passed
through with identical old and new versions. Each `segment.attachment(name)` borrows
a part for one embedder. Read ordinary parts with `sic.vector.Part.open` and
clustered parts with `sic.vector.Lists.open`. Their document numbers
are global. Apply the same live-row checks as for column data.

For exact and binary embedders, only the part holds the numbers. The stored
document preserves the shape of each nonempty array with a boolean and keeps
its flags, nulls, empty lists and unconfigured vectors. Reads restore the
components from the part. HTTP reads the part directly so the document reader
can skip that work. Merges copy the live vector rows in document order.

## Stored documents and shared tables

Each row can be read on its own. A compact list of lengths locates it in the
segment. A document may have any fields. If the model hasn't seen them together,
its record [lists them](../documents/README.md#record-layout). On the first substantial write the index learns a document model
from a bounded sample. Smaller writes use the codec without a learned model, and so do files of fewer than 512 documents
each, however many of them go into one segment. From 512 documents
and 512 KB of them on, `merge` learns one if it may take its time (`full`, and `learn` is `.First`). Then their segments are
written with it, by a join or, if nothing is left to join, one by one. `snapshot.learns(memory)`
tells that learning is due, so that a caller can wait until nothing has been written for a moment. It takes seconds, but
ends within a few hundredths of one when the flag is set. If the process ends meanwhile, however that comes, the next one tries
again, but after three times in a row none does ([joining.blood](joining.blood)): learning may be what it's killed for. Segments
are joined all the same.
The immutable model file belongs to the generation and all its segments.
Before writing one, the index checks its decoding tables and takes a checksum of the entire file,
header included. The first reader compares the bytes with that checksum from the manifest or log.
Thus the checks of the tables survive a restart without the reader walking them again.

A segment has a checksum of each 16 KB of it. The manifest and log keep the checksum of the segment's
end, including those checksums, so opening the wrong file fails even when its number and size match.
A join compares all it copies and fails with
the segment's number and the damaged place, so damage never gets into a new segment. The
damaged one is left out of joins until the index is opened anew, and the others are joined. Opening
one compares its end, the checksums themselves and the starts of its directories, not the rest:
that would mean reading the whole index. Searches compare only the documents they show: each has a
checksum, and of a long one with the wanted fields near its start only the blocks with these are read and compared. Of a document model
they compare the front, and behind it the texts that these documents have. So a damaged
segment can still give wrong answers or end the server. Shared files and the manifest have one checksum each.
The lists beside exact vectors (near.blood) end with one too, but it only shows that the file belongs
to the segment: nothing compares it with the rest. A changed byte there can hide a vector. It can't
change a score, because those come from the vectors in the segment, and a join makes the lists anew.

The manifest and whole log records name a single numbered `.bits` file for removed rows and list the
rows removed since it was written. Each segment with removals has a bit per row. A new file and its
directory entry are synced before either the manifest or the log can name it. See [removed.blood](removed.blood).

One number says how all files of a folder are written, `FORMAT` in [manifest.blood](manifest.blood). It goes up with every
change to a file that the version before can't read, and is in the file `VERSION`, in the title of the log and in each
manifest. A folder, a snapshot or an index with another number isn't opened, and the documents have to be loaded again. The
titles within the files only tell what kind they are: a segment ends in `SIC.S9.6`, or in `SIC.N9.6` if its keys are numbers.

Use `b.attach(name, bytes)` to supply a shared table before writing lists.
The built-in embedder trains one automatically when none has been supplied.
A table cannot change while any lists depend on it. Each detail file belongs
to one segment and is published in the same manifest with its checksum, which
covers those of its blocks. Opening it doesn't read the rest.
A small commit leaves its syncs to the caller's log too, and room for a
merge counts it.
Updates with unchanged text reuse both records. A merge drops removed
rows in both files in the same order, and gives a segment that outgrew the
shared lists its own. For these vectors the document
reader returns empty component lists internally. The server regenerates
the actual values from the stored document only when requested.
`s.attachment(name)` on the snapshot borrows the shared table. Its bytes and
those of each `segment.attachment(name)` stay valid for the snapshot's lifetime.

## Idle merges

The writer takes consecutive segments that fit the working memory budget, up to 4 GiB.
It counts keys, row maps, column ranks, field starts and a spelling cursor per input
and worker. For a large join it counts each step by itself and takes the one that holds most (`JoinCost` in [merge.blood](merge.blood)). Stored records stream from their mappings. Large posting lists pass through
three temporary streams. The input mappings have already closed their file descriptors.
Vectors of clients pass from file to file a megabyte at a time, and aren't counted against the budget. What is counted for
them are the lists beside them. So with 1 GB of memory, a million vectors of 384 numbers settle in one segment.

Use `store.merge_with_room(memory, bell) { bytes => ... }?` to check disk space
before writing. After a no it asks for a smaller group, and if there's none left
the job waits. The estimate covers the larger
of the output with a new manifest and the unfinished segment with its temporary
streams. Training uses the size of the new model. Both include a 10% allowance.
Compression and other writers can still change what fits. A failed write or
`merge` releases its unpublished files before returning `no_space_left_on_device`.
With `join_for`, a waiting batch can start as soon as the mappings and files are
closed. The caller gives the temporary names in `Abandoned` to a disk worker to
remove. If space runs short, the writer finishes that cleanup before trying again.
The next open removes any temporary files left by a process exit.

The largest segment in a group must cost at most four times the rest of the group
together. A few edits can therefore merge with one another while leaving a large
segment alone. Between small batches, if all the remaining segments fit, the writer first looks for
a group at the end with at least twice as many bytes as its largest segment. If there
is none, the original group still joins. A bulk load that fits can settle in one pass even with dozens of runs.

Segments also stay apart if a joined one would need more than 32 bits for some of its numbers: 4 GB of keys as text or of
counts per field, or 4,294,967,295 values in a column ([together.blood](together.blood)). They're searched together as they are.

## Dictionaries

The words are a tree, which [table.blood](../spellings/table.blood) describes bit by bit.

Lists of more than 128 rows start with skips. Each skip holds the last row, the ends of the two
blocks and a byte bounding the word's BM25 score, as described in [lists.blood](lists.blood).
The rounded lengths and segment totals come just before the count table, as described in
[word_stats.blood](word_stats.blood).

Damage inside a node shows only when it's read or joined: if its sizes can't be right, a search finds no
words below it.

## Space on disk

Bytes per live document. The last number in each heading is the segment count.
The first five columns use SEG7 and the settings in [bench.py](../bench/bench.py).
They cover 31,944 movies, the first 100,000 OpenAlex records and one million
Hacker News records. OpenAlex and Hacker News each show sizes after loading
and after calling `merge` with a 1 GiB budget until it returned false.
Movies already fit in one segment.

The last two columns cover the same 100 OpenAlex files, 10,300,310 records
in 93,479,410,815 bytes of JSON lines. Both loads used a 1 GiB indexing budget.

- The five SEG7 segments, one model and manifest took 6,799,509,360 bytes.
  Each upload waited for the previous one's merges to finish.
- The six SEG8 segments, one model and manifest took 6,511,292,574 bytes.
  The server took uploads while merging, with up to eight files waiting.
  Two more fields were filterable, `primary_location.source.display_name`
  and `authorships.author.display_name`. This run used a larger document model.

SEG8 uses spare codes in existing block headers. The loads differ in more
than the format, so their totals don't isolate the effect of that change.

| Part | Movies 1 | OpenAlex 8 | OpenAlex 1 | Hacker News 10 | Hacker News 1 | OpenAlex 10M, 5 | OpenAlex 10M, 6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Manifest | 0.022 | 0.081 | 0.073 | 0.002 | 0.001 | 0.001 | 0.001 |
| Document models | 12.507 | 23.884 | 23.884 | 0.918 | 0.918 | 1.343 | 2.418 |
| Keys and numbers | 2.921 | 4.953 | 5.083 | 3.803 | 3.903 | 5.213 | 5.130 |
| Stored documents | 166.183 | 483.202 | 483.202 | 149.804 | 149.804 | 432.530 | 377.844 |
| Record lengths | 1.610 | 1.937 | 1.937 | 1.709 | 1.708 | 1.840 | 1.819 |
| Columns | 4.300 | 10.864 | 10.547 | 7.346 | 7.902 | 8.897 | 34.094 |
| Prefixes and literal starts | 9.280 | 11.165 | 11.168 | 2.304 | 2.309 | 11.095 | 10.737 |
| First-field spans | 1.125 | 1.125 | 1.125 | 0 | 0 | 1.125 | 1.125 |
| Word counts and other fields | 3.092 | 5.052 | 5.052 | 0.437 | 0.437 | 4.701 | 4.701 |
| Count offsets | 0.876 | 1.001 | 1.000 | 0.798 | 0.798 | 0.984 | 0.984 |
| Posting lists and skips | 58.992 | 69.826 | 72.734 | 2.502 | 2.562 | 84.935 | 84.728 |
| Positions | 60.423 | 85.378 | 85.496 | 0.935 | 0.886 | 96.172 | 96.161 |
| Spellings and list lengths | 9.707 | 46.496 | 24.371 | 0.996 | 0.365 | 9.790 | 10.755 |
| Block heads | 1.423 | 6.609 | 3.581 | 0.144 | 0.051 | 1.489 | 1.636 |
| Directory | 0.012 | 0.054 | 0.027 | 0.002 | 0.000 | 0.011 | 0.012 |
| Segment footer | 0.001 | 0.003 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| **Total** | **332.474** | **751.631** | **729.280** | **171.700** | **171.645** | **660.127** | **632.145** |

Totals use file lengths before rounding. Count each file in the manifest once, plus the
manifest itself. [cold.py](../bench/cold.py) gives the section boundaries in `parts`.
The task log, HTTP uploads and optional BM25 files are outside these totals.
These loads have no embeddings.
On OpenAlex, merging removes repeated spellings but increases the gaps in the lists.
Hacker News keeps its first model. A 50,000-row sample would only be 2.5 times
the original sample of 20,000 rows.
