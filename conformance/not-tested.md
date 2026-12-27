# What these tests don't check

Meilisearch 1.60.1 itself gets 100% of what's counted. This is what isn't counted, and why.

## 1. Skipped when running

`run.sh` leaves out the tests in [official/left-out.txt](official/left-out.txt) (add `--left-out` to run them anyway):

| Tests | Reason |
|---|---|
| `network::`, `search::multi::proxy::` | Sharding, replication and searching other servers. Not part of sic. |
| `upgrade::` | Opens databases written by older Meilisearch versions. |
| `search::search_queue::` | Takes and drops permits of the queue for searches in a set order, as a library. What a client sees of it, a 503 when too many searches wait, has no test. |
| `milli::search::query_criteria::criteria_ascdesc` | Its documents have no `id`, so nothing gets indexed and nothing is tested. |

Meilisearch's authors have switched off five more (`#[ignore]`): `settings::vectors::bad_parameters` and `bad_parameters_2`, `vector::fragments::set_fragments_then_document_template`, `search::errors::search_with_personalization_invalid_api_key` and `dynamic_search_rules::search_distinct_deduplicates_pinned_documents`.

[js-left-out.txt](js-left-out.txt) has the tests of the JavaScript SDK that need the Enterprise Edition, which the SDK's authors test with, and those that need a key for Voyage.

## 2. Changed or not built

In the integration tests:

- `dashboard`: only that `/` answers. The files of Meilisearch's own dashboard aren't ours to have.
- `logs`: go through the HTTP route instead of the subscriber inside the process.
- Options without a flag on the command line, which some tests set to other values than a real server has: the largest size of an index and of the task database, the budget for indexing, and indexing without a memory limit. Those tests run with the defaults.

Of milli, the library inside Meilisearch, the tests that index documents and look at search results run over HTTP. What doesn't:

| Tests | Reason |
|---|---|
| `search/new/tests/cutoff.rs` | Stops a search after an exact number of steps of milli's own loop. |
| `search/new/tests/integration.rs`, `test_stop_words_not_indexed` | Dumps of the database. |
| Every `db_snap!` inside a test | The same. The rest of the test runs. |
| `search/new/matches/` | Calls the highlighter with words and text and no index. `compare.py` covers cropping and highlighting. |
| `test_redacted` | Its documents don't display their `id`, by which the translation tells them apart. |
| `facet/facet_distribution.rs` | Counts within a given set of documents, which a client can't give. |
| `from_array`, `filter_depth`, `empty_filter`, `test_serialize_index_filter_to_filter_string` | The filter parser as a library. |
| `test_index.rs` (all but three), `update/settings` | Read the database or settings by functions of the library. The settings routes have tests of their own. |
| Ranking scores | Compared as the score of each hit, to 12 digits, instead of the internal rank and its maximum. |

Not looked at: the unit tests of the other crates (the task scheduler, the parser for filters, the tokenizer, dumps, key-value stores), which test parts of a program and not a server, and the Enterprise Edition.

## 3. Not in the random comparison

`compare.py` asks for everything a search or an index can do, except:

- keys and tenant tokens, dumps, snapshots, webhooks, logs, metrics, batches, cancelling and deleting tasks: only the integration tests;
- embedders that need a server (`rest`, `ollama`, `openAi`) or a model (`huggingFace`, which [embed/servers.py](embed/servers.py) compares), fragments and media, personalization, chat: the integration tests have the ones with a server;
- search rules, foreign keys, editing documents by function, network, and other experimental features than `containsFilter`;
- several vectors that point the same way: Meilisearch's search for the nearest loses some of them, and different ones each time. With the varied vectors that `compare.py` makes, 2,880 searches among up to 450 documents found exactly the nearest, and the same ones in two runs. `--large` leaves vectors out;
- values of a field that could be sorted by, or was the `distinctAttribute` or in a ranking rule, or had `facetSearch: false`, before its values could be searched: Meilisearch's `/facet-search` finds none of them until documents are added;
- a change of `disableOnNumbers` once there are documents: Meilisearch then finds some of them by words in fields that aren't searchable any more;
- `documents/fetch` sorted by a field that's empty in some documents (`[]`, `{}`, `null`, `""`): Meilisearch leaves these out, though its `total` counts them;
- `_geoRadius` with a radius of 0: Meilisearch misses the documents at exactly that place;
- words that become stop words after they got synonyms: Meilisearch keeps the synonyms, but not when both are set together or the other way round;
- CSV, and the time it takes until a search gives up (`searchCutoffMs` is only set to long times).

What it lets differ, because Meilisearch itself isn't consistent there:

- times and durations, `requestUid`, `showPerformanceDetails`, and the version's commit;
- the numbers of tasks, and how many there are, because they differ from the first request on that only one of the two accepts;
- which of several equally frequent values a facet shows, when it's sorted by `count`, has more than `maxValuesPerFacet`, and documents came in several times. Meilisearch goes through groups of values, and the groups depend on how the documents came in;
- which embedder is named, when several have missing or bad vectors: Meilisearch goes through them in random order;
- all answers where Meilisearch panics. It does that for some crops of a few words, such as `"attributesToCrop": ["*:1"]`. These are counted and shown at the end.

And because it's up to a program: the sizes in statistics. The order of names in objects is only compared with `--order`.

## 4. Where sic differs on purpose

The tests named here count as failures in the scores.

- `documents::geojson::geo_bounding_box` expects Canada in a box that ends at 148° W, though Canada begins at 141° W. Meilisearch compares map cells for `_geojson`, and also finds shapes that only share a cell with the area. sic compares the shapes. It also takes a `_geoBoundingBox` that goes more than half around the world for the part outside it. Leave these out of the random comparison with `--skip _geojson`.
- What `documents/fetch` and `/facet-search` lose in Meilisearch (see part 3), sic returns.
- In a federated search with `distinct`, when an index has no facets in `facetsByIndex`, Meilisearch leaves values out of the others' `facetDistribution`, even those of documents it shows. sic counts them.
- `search::locales::german_search` expects `kulturalität` to find `Interkulturalität`. The list of words Meilisearch splits German compounds with is under the LGPL, so sic doesn't have it. Searches with `locales: ["de"]` differ for the same reason: Meilisearch splits `hause` in two, and doesn't find `house`.
- `retrieveVectors` with `_vectors` among the `displayedAttributes`: Meilisearch shows the vectors until a document brings its own, and never again after that. sic shows them again when no document has its own any more.

In what the server itself does:

- Chat completions: a token whose filter doesn't fit the index makes Meilisearch drop the connection, and sic answers with a 400 that says why. An unusable `baseUrl` ends Meilisearch's stream without a word, and sic's with an error event. A message written as a list instead of an object is refused in other words, and a redirected request has no `Referer`. sic answers at most 64 chats at once, then 503, and drops a client that takes nothing for a minute.
- Searches in other instances: one that sends its answer too slowly ends in `remote_timeout`, not `bad_response`, and a hit from it whose `indexUid` is `null` isn't shown.
- Bodies: sic also takes `Content-Encoding: zstd`, which Meilisearch ignores. It refuses a deflate or Brotli body that's cut off, where Meilisearch goes on with what it could read.
- `/tasks/stream` sends each change once.
- `/mcp`: the tools are described in other words and without `inlineRule`, and the last digits of a number may differ.
- `/version` doesn't know its commit, `internalDatabaseSizes` has one part, and the steps in `showPerformanceDetails` and in batches have names of their own.

Copied on purpose, though it looks like a fault: words that start like the last word of a search aren't marked if 100 or more words of the index share that beginning, which has up to four bytes, unless the beginning is a word itself. Typing `st` in a large index then marks nothing.

## Tests that fail on a machine whose clock steps

In WSL the time of day can step back by a second or two every half minute (compare `time.time()` with `time.monotonic()` for a while to see it). Whatever measures a wait with it then fails now and then, against Meilisearch as well as sic: in the Python SDK `wait_for_task` takes a step back for a wait of a day, and three to five tests of a run end in `MeilisearchTimeoutError`, others each time.
