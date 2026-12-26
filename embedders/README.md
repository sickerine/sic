# Embedders

Use `Dep { name: "sic.embedders" }` and the HTTP capabilities listed in [package.blood](package.blood). Errors use `sic.vector.Error`.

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
