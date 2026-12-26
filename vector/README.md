# Vector parts

Use `Dep { name: "sic.vector" }`. Keep one part per embedder per segment.
Pass the segment attachment bytes to `Part.open(bytes)?` for the life of
the mapping. For bounded segments, call `writers(embedders_json)?` with
resolved dimensions, then `writer.add(number, key, doc.root())?` in global
document order and `writer.finish([], mut out)?`. Store the result under
`writer.name`. The document must contain each embedder's materialized
`_vectors` value. Tasks mark generated rows with regenerate set. For a
generative source this convention cannot distinguish explicit user inputs
that also carry regenerate. Manual embedders always mark inputs as provided.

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

## Tasks and settings

Call `settings(name, previous, patch, features.composite, features.multimodal)?`
with the JSON of one embedder. Pass null for a new embedder. The result holds
the full private `config`, a `quantize` flag for the one-way transition to
binary, and a `change` decision. Keep the secret in storage. The tasks package
owns redaction on output. The caller handles deletion of an embedder and the
map of embedder names. Errors carry `code` and `why`, before any index prefix.

- `.All` means recompute generated vectors. For `.Prompts`, compare old and
  new renderings and regenerate where different. For `.Fragments`, compare
  the named indexing fragments. Changes to secrets, search fragments and
  score distributions alone leave indexing alone.
- Parse a supplied value with `Vectors.parse(external_id, name, raw, dimensions)?`.
  A present null opts out, an object without embeddings leaves `supplied`
  false. Keep existing vectors on partial writes when appropriate. A missing
  value on a new document requires generation or a userProvided error.
  `vectors.write(format, doc, slots, mut out)?` appends the rows. Pass an
  empty list of slots for positional vectors. `part.retrieve(doc)` gives the
  corresponding JSON for retrieveVectors.
- For text, pass the indexing child's documentTemplate and documentTemplateMaxBytes
  to `Prompt.parse` once per batch, then call `prompt.document(doc) { key =>
  searchable(key) }?`. For multimodal data use `render_fragments(config,
  context, search)?` with a doc object in the context for indexing, or q
  and media for search. Each result pairs a settings name with a JSON input.
- `Endpoint.new(config, search)?` selects the correct child. Call
  `endpoint.discover()?` before using an endpoint without explicit dimensions.
  Use `check_composite(config)?` when activating a pair of HTTP providers.
  The caller supplies Env at construction and http.Client, Clock and Tasks
  at embedding time. The HTTP provider decides which addresses are allowed.
  `endpoint.embed(inputs, deadline)?` accepts JSON values, one per prompt or
  fragment. The deadline is an optional absolute monotonic time in nanoseconds.
  Batches contain up to ten inputs for repeated templates, one otherwise.
  Up to forty requests share a rate limit decision per indexing call.
  Store the returned rows with regenerate true.
- `distribution(config)` returns an explicit distribution or the appropriate
  model default. Pass it to `search.results` only after combining live rows.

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

## Local models

Hugging Face settings have a model, revision, pooling and distribution. There
is no local inference yet. Start with the default English BGE model and a
pinned local tokenizer, model config and safetensors. Compare WordPiece ids,
attention masks, intermediate tensors, pooling and final vectors against
fixed examples. Implement the encoder with the official pure Blood BLAS
provider and SIMD, loading weights from a read-only mapping. Reuse the
activation buffers across layers. Reject unsupported architectures explicitly.

For a 12-layer, 768-wide BERT with 3,072-wide feed-forward layers and a 30,522
token vocabulary, the main weights are roughly 109 million parameters, about
436 MB in float32 or 218 MB in float16. A batch of eight 128-token inputs
needs about 3 MiB for one float32 hidden buffer, 12 MiB for one expanded
buffer and 6 MiB for 12 attention heads. Allow 64–100 MiB for working
buffers plus weights. Estimate two to four engineer weeks for this first
encoder and parity tests, before other tokenizers, ModernBERT or XLM-R.
