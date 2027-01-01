# filter

Filters, facet counts, facet search, sorting by value and by distance, distinct values. It answers from columns, which
[`index/column.blood`](../index/column.blood) writes, merges and reads. That file starts with the format.

## Columns

Every field that's filterable, sortable or distinct has a column in each segment. What it says about a document:

| Fact | When |
|---|---|
| exists | the field was seen at all, even as `null`, `[]`, `{}` or inside an object in a list |
| null | the value itself is `null`, not one inside a list |
| empty | the value itself is `""`, `[]` or `{}` |
| numbers | each distinct number, as `f64`. `-0` is one of its own, right after `0` |
| texts | each distinct text by its *key*, with the spelling it had. `true` and `false` are texts. Empty ones aren't kept |

The key of a text is its decomposed form in lower case, without space around it and at most 468 bytes. If a document has two
texts with one key, the later one stays. `_geo` gives two columns, `_geo.lat` and `_geo.lng`.

A segment's distinct values are in order, numbers first, and a value's number in that order is its **place**. A document's
values are kept as places, once: there's no list of documents per value. Comparing a window with a value or a range
goes through the places of 128 documents at a time and gives bits.

## Filters

```blood
let .Some(f) = sic.filter.Filter.read(json, features)? else { ... }   // what the request says: text or lists
let found = f.prepare(snapshot, rules)?                               // checked, and made ready: a Finder
found.find(snapshot, window, mut room, mut bits)                      // one window of 65,536 documents as bits
```

Asking a window needs no bitmap of the whole index. `found.settled(snapshot)` looks for the documents once and keeps their numbers
if they're few, or a bit for each row; use it if a finder is asked several times.
For one page and a total that's cut off, `settled(snapshot, upto, false)` stops once it has `upto`. `Finder.of`, `among`, `and`, `or` and `without` make new ones.

Whether a place is in a circle is told by the parts of the two columns that its latitude and longitude are in (circle.blood). Only near
the edge the exact numbers are read. What's known of a distance without them comes from `Belt.across` alone, for sorting by it too.

Conditions on other indexes (`_foreign`) are asked first: `Filter.joins` says what to ask, `with_joins` puts in what was found.

## Lists

`found.list(snapshot, Page { rules, distinct, offset, limit, .. })` gives a page of what's found, how many there are and a
finder for them. If many are found it looks up the rows with the best values and asks the filter about those alone, then about
the next best ones. If the filter is about the value sorted by, it begins with the best one the filter allows, and if more have that
one than it would look up, the other rules choose among them. The same goes for such a value that comes after some rare ones. When it takes too long, as with a filter that none of the best fit,
it goes through everything: each segment keeps its best rows and passes over whole windows that have nothing better.

- Rules are written `price:asc` or `_geoPoint(1, 2):desc`. Documents without a value come last either way.
- As in Meilisearch, places count as equally far up to a metre from the first of them, and at most a thousand at a time.
- `distinct` keeps the first document of each value and goes on to the end of the last tie. The count is what's left
  when everything that has a value of a kept document is taken out. `whole` does this for all that's found, as pages with
  `hitsPerPage` need it.
  It asks for a few of the best rows, leaves out what has a value of a kept document, and goes on from the last value it met,
  for more rows each time. If it's sorted by the same field, each common value gives its one best document directly.
  If the page still isn't full after everything was gone through once, the best document of each value left is found in one pass.

`Seen` holds the values that were met. A segment knows them by their places, so a value's text is looked for at most once in
each segment. Ranking uses it for searches with words.

## Facets

`rules.count(snapshot, faceting, patterns, found)` counts the values of the documents found, and `find_values` looks for values
by their beginning, with typos. Both ask the windows from several threads.

- Values are counted by place. Names are read last, only for the values that are answered, and in the order of the column, so that
  no group of values is read twice.
- Values that are just as frequent come in the order in which Meilisearch's tree gives them. How many documents a group of its tree has
  is counted in one pass over the places, and only for the groups that can matter. For that the values that any document has are
  numbered. All of the large segments are numbered once and kept in order, and after a commit only those of new segments are looked
  up among them, and removed rows taken off. Nothing is numbered if no two values that are answered are just as frequent.
  If the documents found can be in an eighth of the large segments' places and values, their counts are added up by value in one pass,
  and each value gets its number once.
  `Numberings` keeps the numbers of the fields asked for last, 32 MB for all indexes, some 6 bytes for a value and more for a long
  text. If several segments have more than 65,536 places to number, no search waits for it: whoever has the `Numberings` calls
  `next` and `number` in a thread of its own. Until then, and as long as a field has no room, values that are just as frequent go by
  themselves, the greatest first. So do those of fields with more than 1,048,576. Once there are numbers, what counts is what's in
  the documents, and joining segments doesn't change an answer.
- For all documents and in the order of names the counts are those stored with the values, less the removed rows. Whoever has the
  `Numberings` keeps how often each value is in those, in the same 32 MB, and after a commit reads only the rows that it removed. If more
  than 65,536 values are to be read for that, the search counts all documents instead and leaves them to the same thread. The server asks
  for them after a batch and after a start already, see `look_at_removed`.
- What was counted for a filter is kept as well, for the filters asked for last, when nothing but the filter decides what's found (filtered.blood).
- Facets by name are kept always, facets by count only if no row has several values of the field and it has at most a batch of values.
- A column's counts are kept in four bits a place, with the larger ones beside, when that takes less than a whole table.
- The next search for the filter takes off the rows removed since that the filter finds, because a filter's nodes hold removed rows too.
- It counts only new segments and new columns, and everything as before if more than half of the rows are in those.
- Kept counts share the 32 MB, are the first to make room, and no filter gets more than an eighth of it.
- On fields with too many places to number, a distribution by count keeps a page of winners and one more to detect ties.
  Above 32 million places the walk uses the counts stored with the values for a whole segment, or counts matching rows again
  for each stretch of places. The tables then hold at most 32 Mi entries across the columns, plus rounding.
- `find_values` walks the sorted texts of each column, long ones in parts at once. Once the beginning of a text is too far from the
  query, it goes on with the next letter that could still fit, or after a whole block of characters, such as all Chinese ones.
- By count it leaves out values too rare to be listed before it puts together what the columns have.
- With a filter it looks for values among those of all documents first, and then counts only the ones that fit in the documents found.
  By name it looks for no more than are likely to be enough, and for all if they weren't.

## Comparing with Meilisearch

The scripts in [`conformance/filter`](../conformance/filter) send random documents and questions to both servers over HTTP.
What's deliberately different is noted where the code does it.
