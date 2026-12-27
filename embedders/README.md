# Embedders

Use `Dep { name: "sic.embedders" }` and the HTTP capabilities listed in [package.blood](package.blood). Errors use `sic.vector.Error`.

## Tasks and settings

Call `settings(name, previous, patch, features.composite, features.multimodal)?`
with the JSON of one embedder. Pass null for a new embedder. The result holds
the full private `config`, a `quantize` flag for the one-way transition to
binary, and a `change` decision. `check(name, patch)?` refuses what's wrong with a
patch alone, before there's a task, and `listed(config)` puts the fields in the
order Meilisearch shows them. Keep the secret in storage. The tasks package
owns redaction on output. The caller handles deletion of an embedder and the
map of embedder names. Errors carry `code` and `why`, before any index prefix.

- `.All` means recompute generated vectors. For `.Prompts`, compare old and
  new renderings and regenerate where different. For `.Fragments`, compare
  the named indexing fragments. Changes to secrets, search fragments and
  score distributions alone leave indexing alone.
- For text, pass the indexing child's documentTemplate and documentTemplateMaxBytes
  to `Prompt.parse` once per batch, then call `prompt.document(doc, now) { key
  => searchable(key) }?`. For multimodal data use `render_fragments(config,
  context, now, search)?` with a doc object in the context for indexing, or q
  and media for search. Each result pairs a settings name with a JSON input.
- `Endpoint.new(config, search, models)?` selects the correct child. `models`
  is the folder where models that run here are kept. Call
  `endpoint.discover()?` before using an endpoint without explicit dimensions.
  Use `check_composite(config, models)?` when activating a pair of providers.
  The caller supplies Env at construction and Fs, http.Client, Clock and Tasks
  at embedding time. The HTTP provider decides which addresses are allowed.
  `endpoint.embed(inputs, deadline)?` accepts JSON values, one per prompt or
  fragment. The deadline is an optional absolute monotonic time in nanoseconds.
  Batches contain up to ten inputs for repeated templates, one otherwise.
  Up to forty requests share a rate limit decision per indexing call.
  `endpoint.embed_with(inputs, deadline, tally)?` also counts requests and
  failures in a `Tally`, which a batch shows as its `embedderRequests`, and
  gives up once too many are turned away.
  A text that OpenAI finds too long is sent again cut to 32,764 bytes, then
  to half and a quarter of that.
  Store the returned rows with regenerate true.
- `distribution(config)` returns an explicit distribution or the appropriate
  model default. Pass it to `search.results` only after combining live rows.

## Local models

The source `huggingFace` runs in this process, by [embed](../embed/README.md).
The first call that needs a model fetches it from the Hugging Face Hub and
makes one file of it, `OWNER--NAME--REVISION.model` in the folder `models`.
Later calls only map that file, so nothing stays in memory between them but
pages that the system can drop. Calls that come while a model is being fetched
wait for it. To move a model to a computer without internet, copy its file.

- `model` can be of the kind `bert`, `xlm-roberta` or `modernbert`, with the
  tokenizers that [embed](../embed/README.md) lists. Others are refused with a
  message, and so are models that need an account.
- `revision` is a commit, a branch or a tag, `main` if none is given. What a
  branch pointed to when the model was fetched stays until its file is deleted.
- Vectors are those of Meilisearch: not scaled to length 1, without the
  `2_Dense` layer that some models have, one text at a time. What a model
  wants in front of questions is not added.
- The file is as large as the weights: 0.4 GB for the model used when none is
  named, 2.3 GB for bge-m3. Twice that is needed on disk while it is made.
- On a computer that can't reach the Hub, whatever needs the model fails with a
  message that names the file to copy, a start with `--import-dump` included.
  Dumps and snapshots don't have the models in them. Something half fetched is
  never used: after a crash it's deleted and fetched again. So is a file from
  another version of this program that keeps models differently.
- Fetching takes about 80 MB of memory for any model, since it comes in pieces.

The source `builtIn` is ours and not in Meilisearch. It always runs
mdbr-leaf-ir at one revision, the model that did best in
[embed/quality.md](../embed/quality.md) and that is for English. Here the model
is used in full: with its last layer, with its prefix in front of questions,
and scaled to length 1. The 768 numbers of that layer only have 384 directions,
so its vectors have 384 numbers with the same angles between them. Only
`documentTemplate` and `documentTemplateMaxBytes` can be set.
