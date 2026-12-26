# filter

Filters, facet counts, facet search, sorting by value and by distance, distinct.

## What it needs from `index`

### Columns

Every field that's filterable, sortable, or the distinct field has a column in each segment. The format, its writer, its merge and its reader are one file, `index/column.blood`, which works on plain bytes and knows nothing about segments or files. `filter` supplies it; `index` calls it and stores what it returns as one piece of a segment.

What a column says about a document:

| Fact | When |
|---|---|
| exists | the field was seen at all, even as `null`, `[]`, `{}` or inside an object in a list |
| null | the value itself is `null` (not one inside a list) |
| empty | the value itself is `""`, `[]` or `{}` |
| numbers | each distinct number, as `f64`; `-0` is `0` |
| strings | each distinct string by its *key*, with the text it was written as. `true` and `false` are strings. Empty strings aren't kept |

The key of a string is `text`'s compatibility decomposition of the trimmed text, lowercased, cut at a character to at most 468 bytes. If a document has two strings with one key, the later text stays.

`_geo` gives two columns, `_geo.lat` and `_geo.lng`, with a number each.

Writing, for one segment, documents in ascending order of their number in it:

```blood
let w = ColumnWriter.new()
w.begin(doc)                  // a document that has the field; others are left out
w.null()  w.empty()           // at most once each
w.number(x)                   // any number of times, any order, repeats allowed
w.text(text)                  // the text as written; the key is derived. Empty texts are ignored
w.size()                      // bytes of memory so far
w.finish(docs, mut out)       // docs: how many the segment has, with or without the field
```

Merging: `merge_columns(parts, docs, mut out)`, where a `Part` is an open column and, for each of its documents, the number in the new segment, or `std.u32.MAX` if it's gone. It holds one column at a time in memory, about 12 bytes per entry and 24 per distinct value.

Reading: `Column.open(bytes)`, once per segment and query. It copies nothing.

### Documents' numbers

Columns count documents from 0 within a segment, in the order of the global numbers, without gaps: that's what lets them have no list of documents. If postings use the global numbers instead, then `index` needs a way to go from one to the other for a whole window; it's best if both use the segment's.

### Calls on a snapshot

- the segments; per segment, how many documents it has, the live ones as bits for a window of 65,536, and the global number of a document,
- the bytes of field `f`'s column in a segment, if it has one,
- the number of a field by name and the names of all fields,
- the stored `_geojson` of a document.

## The column format

Values are the distinct numbers in order, then the distinct strings by key and then by text. A document's values are kept as places in that order, once:

- **Places**, bit by bit: 128 documents' lowest bits, then their next bits, and so on. Comparing a window with a value or a range takes as many steps as a place has bits, for 128 documents at a time, and gives the matching documents as bits. Reading one document's place touches one short run of bytes.
- With several values per document, the same over all values one after another, plus a bit that marks each document's last.
- **Where a value is**, only as blocks of 4,096 documents: enough to skip, and the block itself has the rest. A value that's in most blocks has no list.
- **The values**: numbers as whole numbers over a power of ten where that's exact, strings front-coded, texts as their difference from the key.
- The documents without the field, with `null` and with an empty value, as bits, left out where there are none.

So nothing is there twice: there's no list of documents per value besides the places.
