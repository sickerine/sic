# Stored documents

Use `Dep { name: "sic.documents" }`. Every fallible call below fails with
`sic.documents.Error`. Keep one model per index. Empty model bytes work from
the first write. Train on a bounded sample on a bulk load or full rebuild.
Changing models means rewriting the records.

```blood
let bytes = sic.documents.learn(sample)?
let model = sic.documents.Model.open(bytes)?
let records = std.bytes.Bytes.new()
let lengths: Vec<u32> = []
for row in rows {
    let before = records.len()
    model.encode(row, mut records)?
    lengths.push((records.len() - before).to_u32())
}
let table = std.bytes.Bytes.new()
sic.documents.write_lengths(lengths, mut table)
```

- `learn(sample: [str]) -> std.bytes.Bytes` takes a complete collection of JSON objects.
- `learn_for(sample: [str], expected_rows: u64) -> std.bytes.Bytes` uses the
  estimated collection size to decide which dictionaries and lookups earn
  space. An underestimate affects compression only.
- `Model.open(bytes: [u8]) -> Model` checks the model and borrows it. For a
  mapping use `Prepared.read(bytes: [u8]) -> Prepared` once, then
  `prepared.model(bytes: [u8]) -> Model` with the same immutable bytes on each read.
- `checked_sum(bytes: [u8]) -> u64` checks the whole model and gives a checksum
  of its head and front, which has the sums of the blocks behind it. Keep that
  result in the index's checked manifest. With this sum only,
  `Prepared.reopen(bytes: [u8], sum: u64, whole: bool = false) -> Prepared`
  compares the front without walking its tables again, and with `whole` also
  every block behind it, which a writer needs.
- To read a few records without reading all of a model, use its front:
  `prepared.reader(front, bytes, sound)` borrows the first `front_size(bytes)`
  bytes, which may be a copy, and the file. Each block behind the front is
  compared with its sum the first time a record needs it, and then has its bit
  in `sound` (`sound_words(bytes)` atomic words that all readers share).
  `model.texts(record, mut places)` tells which parts of the file the record
  needs besides, and reads none of them.
- `model.encode(json: [u8], mut out: std.bytes.Bytes)` appends one record.
  Concatenate workers' bytes and lengths in the same order. Records can move
  between segments unchanged as long as they use the same model.
- `model.encode_clean(json: [u8], mut out: std.bytes.Bytes)` skips validation and
  duplicate detection for objects the index has already checked and normalized.
- To write many, keep an `Encoder.new()` for each worker and share one
  `Symbols.new()`. Call `symbols.prepare(model, bytes)` with the bytes of
  JSON to come, then `encoder.encode(model, symbols, json, mut out)` for each.
  The bytes are the same as those of `encode_clean`.
- `write_lengths(lengths: [u32], mut out: std.bytes.Bytes, initial: u64 = 0)`
  appends the table. Pass the data prefix length as `initial` to include it in
  all returned offsets.
  `span(table: [u8], local: u32) -> (u64, u64)` gives the start and exclusive
  end in the concatenation. Check the end against its length before slicing.
  `Lengths.read(table: [u8], count: u32) -> Lengths` checks the count and
  directory bounds when opening a segment. Keep this layout to read ahead
  the range from `layout.block(local)`, followed by `length_bits(table, local)`.
  Record and word-count tables can have different layouts in one segment.
- `model.decode(record: [u8], mut out: std.bytes.Bytes)` replaces out with one
  JSON object. Walk the local numbers in order to scan a segment.
  `model.append(record: [u8], mut out: std.bytes.Bytes)` appends it instead,
  preserving earlier records and separators in a response buffer.
- `model.field(record: [u8], name: str, mut out: std.bytes.Bytes) -> bool`
  returns the JSON value of a top-level key, including null. Absence empties
  the buffer and returns false. The reader skips unrelated values and stops
  when it has the requested field.
- For a page of hits, build `let pick = sic.documents.Selection.new(names)`
  from the exact top-level names once. Call
  `model.fields(record, mut pick, mut out)?` for each hit. The result is an
  object in stored order with no extra fields. Empty selections and misses
  produce `{}`. The selection remembers what its fields depend on in the last
  model, and where they are in the last object layout. It can be reused with
  different models or with untrained records. Resolve dotted paths above this
  layer.

Before field discovery or key extraction, call
`normalize(root: std.json.DocNode, mut out: std.bytes.Bytes) -> bool`. True
means to reparse out. False leaves out empty and the existing root usable.
Repeated keys at any depth take the last value in the first position.
The index supplies top-level fields in field number order. Encoding preserves
that order and the input order of nested keys.

Inputs are limited to 100 MiB per object and the nesting limit of Blood's JSON
parser. Unpaired surrogate escapes are errors.
Checksums detect accidental damage. They do not authenticate files.

## Record layout

Each record ends with a checksum, the lowest two bytes of a hash of the
others. Without a model it's the whole hash of eight bytes.

Nothing says how long the JSON is until it has been read. The coder begins with
the lowest 16 bits of the length in its state, so the reader has to end up with
them. JSON that wouldn't get shorter is stored as it is, with a zero byte after
it, which no compressed body ends with.

A record begins with the document's names, as readers find the fields by them.
If one in 64 documents of the sample has the same names in the same order, they
have one symbol together, the shape. Others list their names: a symbol says so,
then comes one for each name, and one that ends the list. A name's odds depend
on the one before it, so the usual order costs next to nothing. A name that the
sample didn't have, or only once, is spelled out by letters, and its value as
words. The values follow in the order of the names. Objects inside others are
written the same way, but as words if more than a quarter of their names are
new and none of the shapes there begins with their first one (`names.blood`).

So it hardly matters which fields a document has. In stores of one upload, in
bytes a document:

| | documents | their JSON | records |
|---|---:|---:|---:|
| papers of OpenAlex | 50,000 | 7,982 | 345 |
| the same after an update that adds a field to all | 50,000 | 7,993 | 354 |
| papers with 5% of their fields left out | 50,000 | 7,585 | 334 |
| papers without what is empty, zero or false | 50,000 | 7,505 | 343 |
| made-up products with any of 30 optional fields | 90,000 | 595 | 113 |

To read a whole paper takes 134,000 instructions if all its names have one
symbol, and 138,000 if 5% of its fields are left out and the names are listed.

Without a model the first four bytes give the size of the JSON, which follows.

The compressed body ends with a four-byte rANS state, whose high byte is
dropped when zero. The rest of the stream consists of two-byte words, so odd
lengths identify three-byte states.

One symbol can stand for a whole object. A template has the text of an object
that comes up often, with holes for the values that vary, which follow as
symbols of their own. An object or list that's equal to an earlier one in the
record is written as a copy of it. `templates.blood` describes a template's
spelling. A list that comes up often can have a symbol of its own too.

Most symbols depend on what came before. Learning picks for each path the one
path, itself or another, whose last symbol says most about the next, and keeps
a short list of what usually follows each of its symbols. A symbol that isn't
on the list takes a mark and then its place in the path's whole alphabet
(`contexts.blood`).

A number of four digits or more that no alphabet has is written as a symbol for
the text around its digits, followed by the digits (`numbers.blood`). Where the
first digits aren't evenly spread, as in ids and scores, learning makes them
part of the symbol. In a time like `2026-10-14T06:00:48` all digits count.
The pattern of a time is kept even if all times of the sample are common and have
their own symbols, and so is one that two common strings share: others may come.

The previous word can select a short alphabet for the next one (`pairs.blood`).
On a miss, the writer can refer back to one of the last 64 less common
dictionary words in the record (`known.blood`). Learning writes about 500 rows
of the sample to see how often that happens, and leaves it out where it doesn't
pay.

A word that no alphabet has is spelled out. Each letter's odds depend on up to
two before it (`letters.blood`).

A model begins with its front: everything that decides what comes next in a
record, and the texts that are used most. Behind it are the other texts of
values, and then the tables that only a writer needs (`front.blood`). A text
behind the front has a short form in it, after which a record goes on just as
after the text itself, so a record can be read far enough to know all texts it
needs. No text is in two blocks of 4 KiB. The front ends with a CRC-32 of each
block behind it, the same sum as a segment's blocks have, and a reader compares
a block the first time it needs one. The checksum in the model's head covers the
front.

The length table uses one eight-byte directory entry per 32 rows when the
data offsets fit 34 bits and the table fits 128 MiB. Larger tables use
two words per entry. This choice belongs to each table, so
a merge can copy unchanged records and write a new directory.

## Training in chunks

Use `sample_size(expected_rows, mean_bytes, budget)` to estimate how many rows
to collect. The budget in bytes covers the trainer. Allow space separately
for reading the current chunk. The estimate is for values and keys that repeat.
Zero means the allowance is too small for training.

Start `let trainer = sic.documents.Trainer.new(n, expected_rows, budget)` with the
actual sample count, or `rows_to_learn(expected_rows)` if that's fewer. If the strings don't repeat, it learns only from
those that fit into the budget, of which the rows that it keeps whole take a quarter at most. Feed the sample in order with `trainer.add(rows)?` for
each chunk of JSON strings. Read the same rows in the same order again with
`trainer.replay(rows)?`. The chunk boundaries may differ. Finish with
`let bytes = sic.documents.Trainer.finish(move trainer, { => false })?`. Each pass must
have exactly n rows. The caller is responsible for replaying the same data.
Discard the trainer on error.

All of this can take seconds. If something else may have to be done meanwhile, give `finish` a closure that says so, and
`add_clean` and `replay_clean` as well. It's asked every few milliseconds. After it said yes the trainer learns
nothing more, and the model is empty.

The learner chooses its rules by about the first thousand rows it gets. If the
sample is sorted, those are all alike, so give it row `turns.row(i)` as the `i`th
in both passes, with `let turns = Turns.new(rows, mean_bytes)`: some from all over
the sample first, then the others. `learn` and `learn_for` do that themselves.
If you choose the sample from more rows, take row `turns.place(i, all_rows)`: one
of each equal share, but not at equal steps, which rows that repeat could line up
with. It's the same row each time.

When reading back records from a model, pass the decoded bytes directly to
`trainer.add_clean(bytes, stop)?` and `trainer.replay_clean(bytes, stop)?`, one object
per call. Both expect validated objects with duplicate keys resolved. Reuse
the decode buffer between calls.

When the sample already fits in memory, `learn_for` handles both passes. It
takes `rows_to_learn(expected_rows)` rows from all over the sample: 5% of the
expected collection, but at least 5,000 and at most 100,000, or the whole
sample if that's smaller.

An index learns from its first large write, and again after ninefold growth if
the new sample has at least four times as many rows. After a sample of more
than 50,000 rows only merges of 1.5 million documents or more learn again, from
what they merge. If a large collection arrives sorted, it still helps to send
documents from all over it first and let the merges finish: at least 1.2 million,
of which 125,000 in the first write, as its size decides when it learns again.
An index that's told how many documents are expected learns for all of them once it has four
times the rows it takes, or 400,000. `rows_for_announced(rows)` tells how many: as above, but 200,000 from 20 million documents on.
