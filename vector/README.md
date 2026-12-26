# Vector parts

Use `Dep { name: "sic.vector" }`. Keep one part per embedder per segment.
The index contract does not yet expose attachments. Pass the bytes to
`Part.open(bytes)?` for the life of the mapping.

- `Format { dimensions: 384, binary: false }.begin(mut buffer)?` writes the
  header. Call `format.append(Entry { doc, fragment, regenerate }, values, mut buffer)?`
  in increasing global document order. Number the vectors of a document from
  zero, using stable slots for named fragments. Empty values record an explicit
  empty list. Flush and clear the byte buffer between rows as needed.
- Merge parts of the same format by writing one header and calling
  `source.copy_document(doc, mut buffer)` on the winning version of each live
  document, in number order. `part.lower(doc)`, `part.len()`, `part.entry(i)`
  and `part.values(i)` read back the rows. `part.has(doc, .None)` tests
  existence. Supply `.Some(slot)` for a fragment.
- `Search.new(vector, offset + limit)` or `part.similar(doc, offset + limit)`
  starts a search. For each disjoint live window use
  `search.scan(part, first, end) { doc => live(doc) }?` with an exclusive u64
  end, or `search.list(part, docs)?` for a small set of unique live numbers.
  `search.results(distribution)` returns the ordered prefix of `Hit` values.
- `enough(words, ratio, offset + limit)` tells rank when to skip semantic lookup.
  `hybrid(words, vectors, ratio, offset, limit) { doc => accept(doc) }` merges
  organic score prefixes. Pass only the relevant source at ratio zero or one.
  Count hits with `semantic` on the returned page. Pin placement and comparisons
  involving interleaved sort rules belong with the other rules in rank.
