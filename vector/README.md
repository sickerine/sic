# Vector parts

Use `Dep { name: "sic.vector" }`. Keep one part per embedder per segment.
Pass the segment attachment bytes to `Part.open(bytes)?` for the life of
the mapping. For bounded segments, call `writers(embedders_json)?` with
resolved dimensions, then `writer.add(number, key, doc.root())?` in global
document order and `writer.finish([], mut out)?`. Store the result under
`writer.name`. The document must contain each embedder's materialized
`_vectors` value. For each materialized object tasks set `generated: true` only
when the source is the embedder, independently of `regenerate`. A supplied
row with `regenerate: true` matches both userProvided and regenerate until
generation replaces it. Set `renderingError: true` or `embeddingError: true`
for a failure even when no rows are present. Omit false flags. Tasks must
validate client input with `Vectors.parse` first. It rejects all three
internal names. Only `Writer.add` consumes them. `Part.retrieve` returns
only embeddings and regenerate. Exclude the internal flags from raw document
exports as well.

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
  end, or `search.list(part, docs)?` for a small set of unique live numbers.
  `search.results(distribution)` returns the ordered prefix of `Hit` values.
- `enough(words, ratio, offset + limit)` tells rank when to skip semantic lookup.
  `hybrid(words, vectors, ratio, offset, limit) { doc => accept(doc) }` merges
  organic score prefixes. Pass only the relevant source at ratio zero or one.
  Count hits with `semantic` on the returned page. Pin placement and comparisons
  involving interleaved sort rules belong with the other rules in rank.

- Parse a supplied value with `Vectors.parse(external_id, name, raw, dimensions)?`.
  A present null opts out, an object without embeddings leaves `supplied`
  false. Keep existing vectors on partial writes when appropriate. A missing
  value on a new document requires generation or a userProvided error.
  `vectors.write(format, doc, slots, mut out)?` appends the rows. Pass an
  empty list of slots for positional vectors. `part.retrieve(doc)` gives the
  corresponding JSON for retrieveVectors.

See [embedders](../embedders/README.md) for settings, templates and HTTP.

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
