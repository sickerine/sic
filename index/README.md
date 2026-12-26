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
- `store.write(b: Batch, memory: u64) -> Change` also needs `std.tasks.Tasks`. Memory is a working budget
  in bytes, excluding the caller's batch, mapped files and a single oversized record. Use `b.load`
  for bulk writes. Keep its file unchanged until the call returns.
- `b.put(json: str)` replaces, `b.update(json: str)` replaces supplied top-level fields, including null.
  Both insert on a miss. `b.load(path: str, partial: bool)` does the same for a file of JSON lines.
  `b.delete(key: str)` and `b.clear()` remove one or all. Operations count in order.
- Leave `b.primary` unset to keep the current key or infer it from the first object.
  `b.settings` replaces all indexing settings if supplied. The writer reindexes as needed.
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
s.key(doc: u32) -> Option<str>
s.document(doc: u32) -> Option<str> fails { Error }
s.segments() -> u64
s.segment(i: u64) -> Segment
s.windows() -> u64
s.documents(w: Window) -> Vec<u32>
s.word_count(doc: u32, field: u16) -> u32
s.values(doc: u32, field: u16) -> Vec<Value>
```

Field numbers index `s.fields()` in discovery order. Nested names use dots. Search priority follows
`s.settings().searchable` in order, with `["*"]` for discovery order. Word counts exclude stop words
and include repeats. Documents are JSON objects with the input values and field order.
`Window.new(i)` covers the ith group of 65,536 numbers. Iterate `0..s.windows()` for a full scan.
`s.documents(w)` returns live numbers in ascending order. Holes and empty windows are possible.

## Words and matches

```blood
s.df(word: str) -> u64
s.prefix(word: str) -> Vec<str>
s.typos(word: str, prefix: bool, max: u8) -> Typos
s.postings(word: str) -> Postings
s.union(words: [str]) -> Postings
s.prefix_postings(word: str) -> Postings
s.positions(word: str, doc: u32) -> Vec<Position>

p.seek(s: Snapshot, min: u32) -> Option<u32>
p.positions(s: Snapshot, mut out: Vec<Position>)
p.window(s: Snapshot, w: Window) -> Hits
```

Pass normalized words. Zero frequency means absent. Prefix expansion excludes the exact word,
in byte order, up to 1,000 other words except for indexed prefixes (up to four bytes with at
least 100 words). `prefix_postings` includes the exact word and avoids allocating the list of
spellings. Typo expansion excludes zero edits. Its maximum is 0, 1 or 2 as decided by the caller.
A change to the first character costs an additional edit. At most 150 one-edit and 50 two-edit
derivations survive, in byte order across all live words in the snapshot.

A cursor moves forward. `seek` parks on the first document at or after the requested number, or
stays on the current one if already there or beyond. `positions` replaces the output with its
occurrences, ordered by field then position, once each. `window` reads all remaining matches in
the window, parking at the next match. `hits.docs: Vec<u32>` is in ascending order and
`hits.positions(i: u64) -> [Position]` is for `hits.docs[i]`. Use `seek` to skip without decoding
positions, `window` to get a whole union with positions at once.

## Columns

```blood
segment.documents(w: Window) -> Vec<u32>
segment.column(field: u16) -> Option<Column>
column.len() -> u64
column.value(i: u64) -> Value
column.documents(i: u64, w: Window) -> Vec<u32>
```

Each segment has its own dictionary of distinct raw values. Documents occur in at most one live
segment. A value's document numbers are unique and in ascending order. `s.values` looks in the
other direction, returning the document's values for one column. Absent fields give an empty list.
Null, an empty string, an empty array and an empty object are distinct.
