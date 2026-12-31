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
  `endpoint.embed_with(inputs, deadline, tally, loading)?` also counts requests and
  failures in a `Tally`, which a batch shows as its `embedderRequests`, and
  gives up once too many are turned away.
  A text that OpenAI finds too long is sent again cut to 32,764 bytes, then
  to half and a quarter of that.
  Store the returned rows with regenerate true.
- `url_flaw(url)` tells what keeps a text from being an address, for every
  setting and option that takes one. `request_to(method, url)?` starts a request
  to such an address, with the name and password in it as its authorization.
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

The source `builtIn` is ours and not in Meilisearch. No index uses it unless
its settings name it, and until then nothing of it is fetched, kept or shown.
`model` chooses one of two, each at one revision:

| `model` | runs | licence |
|---|---|---|
| `english`, if none is given | [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) | Apache 2.0 |
| `multilingual` | [bekko-embedding-v1-a8m](https://huggingface.co/hotchpotch/bekko-embedding-v1-a8m) | MIT |

[embed/quality.md](../embed/quality.md) says how they were chosen. Vectors
have 384 numbers and length 1. mdbr-leaf-ir is used in full here: with its last
layer and with its prefix in front of questions. The 768 numbers of that layer
only have 384 directions, so 384 numbers keep the angles between them.
Besides `model` only `documentTemplate` and `documentTemplateMaxBytes` can be
set. The index keeps these vectors in [172 bytes](../vector/README.md) and
runs the model again for `retrieveVectors`, with the same numbers every time. The
server keeps the last 1,024 made that way in memory. Another `model` makes all of them
again.

A question finds 84% of the exact best 10 without a filter, and 79 to 84% with one, because the 172 bytes are
short codes in place of the 1,536 that the whole vector takes. That's from 1,250 questions among a million papers with `english`.
Filters let through between one paper in 2 and one in 1,000.

On Linux x86-64 the release carries a second build of the encoder for processors
with x86-64-v4 and AVX-512 VNNI. The server starts it on the first question
of up to 2,048 bytes including any prefix, or the first document being loaded.
Longer questions run in the server so a slow calculation does not have to
start over after a timeout. For longer documents during loading, the server
sends only the pieces the model reads. A document with many pieces takes
more of the available streams' memory allowance and has longer to finish.
When a multilingual batch includes a document over 2,048 bytes, at most
twelve documents from that batch run at once to bound peak memory.
The encoder starts in a private directory under `/tmp` and removes the program
and socket names once connected. No shell or second installation is needed.
The encoder maps the same files as the server and releases them when it exits
after a minute idle. Moving the data to a different processor needs no change.

If the processor or operating system lacks the instructions, the server
computes the vectors itself. It also does so when `/tmp` is read-only or
mounted `noexec`, all streams are busy, or the encoder stops answering.
A failed encoder is stopped and reaped. A new text can start it again after
a minute.

## What the built-in models cost

| `model` | runs | for | licence | file |
|---|---|---|---|---|
| `english`, if none is given | [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) | English | Apache 2.0 | 27 MB |
| `multilingual` | [bekko-embedding-v1-a8m](https://huggingface.co/hotchpotch/bekko-embedding-v1-a8m) | many languages | MIT | 129 MB |

The first index that names a model fetches it from the Hugging Face Hub into the folder `models` of the database. After that nothing leaves the computer. Until then, nothing is fetched, kept or shown.

What to expect, with titles and abstracts of papers in English. In brackets: how many times as much as without a model.

| | without | `english` | `multilingual` |
|---|---|---|---|
| 1,000 abstracts on one core | 0.43 s | 54 s (130×) | 42 s (99×) |
| 1,000 abstracts on eight cores | 0.06 s | 7.6 s (130×) | 5.0 s (82×) |
| a question | 0.7 ms | 7.5 ms (11×) | 6.0 ms (9×) |
| a question, nothing in memory yet | 7.1 ms | 49 ms (7×) | 67 ms (9×) |
| more on disk per document | | 200 bytes | 200 bytes |
| nDCG@10, words alone | 17.3 | | |
| nDCG@10, `semanticRatio` 0.5 | | 42.0 (2.4×) | 40.5 (2.3×) |
| nDCG@10, by meaning alone | | 44.2 (2.6×) | 42.0 (2.4×) |

- sic nightly.1 on 29 December 2026, the program that runs on any x86-64 processor with AVX2, on Zen 5 with other work going on. Loading on one core: medians of ten runs over 150 abstracts, from 51 to 61 s with `english` and from 36 to 56 s with `multilingual`. On eight cores: medians of five runs over 1,000 abstracts, from 7.2 to 7.9 s and from 4.8 to 5.3 s. Without a model a load is so short that the factors are rough. A question has `semanticRatio` 0.5: the median of 100, and of 15 with nothing in memory. With a model a document takes 185 to 223 bytes more, depending on the set.
- [Built for AVX-512](../CONTRIBUTING.md), it makes the same vectors in less time: 1,000 abstracts took 19 s with `english` and 13 s with `multilingual` on one core, and 4.5 and 2.0 s on eight. That was on 27 December with 38d36f27, a trial build, as were the times in the next line.
- The abstracts have about 310 tokens (pieces of words), and the time grows with the length: on one core a text of 32, 128 and 512 tokens took 5, 21 and 97 ms with `english`, and 4, 14 and 64 ms with `multilingual`.
- `documentTemplateMaxBytes` cuts nothing, as in Meilisearch: `english` reads at most 512 tokens of a text and `multilingual` 8,192. To have less read, shorten the text in the template: `{{doc.abstract | truncate: 400}}` takes about a third of the time for an abstract.
- Of the 200 bytes, 72 are read to find documents and 100 more for the best 200 of them. The rest is overhead.
- nDCG@10 goes from 0 to 100 and is the mean over four public sets of questions with judged papers. The words are ranked by Meilisearch's rules, which want most words of a question to be there. [embed/quality.md](../embed/quality.md) has every set, other languages and larger collections.
- In other languages than English use `multilingual`: `english` finds next to nothing in many of them.
- A search reads the 196,608 vectors that promise most, wherever they are in the index, 20 to 30 MB. With fewer documents it reads all of them. From 3.7 million documents on it reads more, 393,216 of 10 million.

Vectors that you send, or that any other embedder makes, are compared with every question as long as at most 65,536 documents may be found. With more, sic looks in lists for those that may be the nearest and compares only these, so the nearest are found approximately, as in Meilisearch: of the true nearest 20 among a million, sic finds 99% in 5 ms. Meilisearch finds 66% in 10 ms as it comes, and 95% in 143 ms if it's asked for 1,000 hits, the only way to make it look further (28 December 2026, sic's version not recorded; [how that was measured](../conformance/vector/clients.md)).
