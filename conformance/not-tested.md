# What these tests don't check

Meilisearch 1.60.1 itself gets 100% of what's counted. This is what isn't counted, and why.

## 1. Skipped when running

`run.sh` leaves out the tests in [official/left-out.txt](official/left-out.txt) (add `--left-out` to run them anyway):

| Tests | Reason |
|---|---|
| `upgrade::` | Opens databases written by older Meilisearch versions. |
| `search::search_queue::` | Takes and drops permits of the queue for searches in a set order, as a library. What a client sees of it, a 503 when too many searches wait, has no test. |
| `milli::search::query_criteria::criteria_ascdesc` | Its documents have no `id`, so nothing gets indexed and nothing is tested. |

Meilisearch's authors have switched off nine more (`#[ignore]`): `settings::vectors::bad_parameters` and `bad_parameters_2`, `vector::fragments::set_fragments_then_document_template`, `search::errors::search_with_personalization_invalid_api_key` `dynamic_search_rules::search_distinct_deduplicates_pinned_documents`, and of `search::multi::proxy`: `error_remote_404`, `error_remote_does_not_answer`, `error_remote_timeout` and `remote_search_distinct_deduplicates_pinned_documents`. Those four fail against Meilisearch too, two of them because they expect the network as an older version showed it. sic gives the same answers as Meilisearch where they stop.

[js-left-out.txt](js-left-out.txt) has the tests of the JavaScript SDK that need the Enterprise Edition, which the SDK's authors test with, and those that need a key for Voyage.

Four tests of the Go SDK, those of `TestIndex_GetStats`, expect the few documents of an index to take 4,096 bytes, a page of Meilisearch's database on most machines. sic gives the size of its own files, 1,381 bytes there. (Meilisearch fails them too where a page has 16 KiB, as on a Mac.)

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

- keys and tenant tokens, dumps, snapshots, webhooks, logs, batches, cancelling and deleting tasks: only the integration tests, and `server/metrics.py` and `server/logs.py` for the metrics and the stream of logs;
- embedders that need a server (`rest`, `ollama`, `openAi`) or a model (`huggingFace`, which [embed/servers.py](embed/servers.py) compares), fragments and media, chat: the integration tests have the ones with a server;
- search rules, foreign keys, personalization and editing documents by function, which `server/rules.py`, `server/foreign.py`, `server/personal.py` and `tasks/scripts.py` compare; other experimental features than `containsFilter` and, with `--network`, `network`;
- `documents/fetch` with `useNetwork`, sorted by distance: putting together what the servers send, Meilisearch takes the farther document first, also when the nearest are asked for, and goes by the type of `_geo` when some coordinates are strings. sic does the same for numbers, and goes by the distance for strings too;
- networks of more than two servers, and servers that stop while they answer. What an error, a wrong or late answer or a stopped server leads to, `server/network.py` compares;
- `not_leader`, `network_version_too_old`, `network_version_mismatch`, `unprocessed_network_task`, `unknown_remote` and the errors about tasks that one server imports from another: they only come up in a network with a leader, which needs the Enterprise Edition;
- searches in which rules pin every document that the filter and words with a `-` leave: Meilisearch then ranks nothing, so it doesn't notice that a field to sort by isn't sortable, and marks no words with typos in the pinned hits. As soon as one more document is there, it does both, as sic always does;
- a pinned hit that several queries of a federated search find: it's shown for the first of them, but Meilisearch sorts more than 20 pinned hits in a way that may put another one first;
- several vectors that point the same way: Meilisearch's search for the nearest loses some of them, and different ones each time. With the varied vectors that `compare.py` makes this is rare: 2,880 searches among up to 450 documents found exactly the nearest, but in the 145,000 requests of two longer runs one search with a filter left out the nearest document, and found it when asked again. `--large` leaves vectors out;
- `distinct` among documents with several vectors of an embedder: Meilisearch then ranks some by a vector that isn't their nearest, and which depends on `limit`;
- `rankingScoreThreshold` with such documents: `totalHits` then depends on `hitsPerPage` in Meilisearch, 11 for one per page and 26 for sixty. With one vector each it doesn't;
- dates before 1970 in filters of tasks: Meilisearch takes them for the far future, so that `beforeEnqueuedAt=1960-01-01` finds, cancels or deletes every task. In sic none is that old;
- values of a field that could be sorted by, or was the `distinctAttribute` or in a ranking rule, or had `facetSearch: false`, as a rule with `attributePatterns` has when it doesn't say, before its values could be searched: Meilisearch's `/facet-search` finds none of them until documents are added;
- `IS EMPTY` for such fields: Meilisearch finds no document with `[]` or `{}` there;
- a field whose first rule in `filterableAttributes` allows no filter while a later one does, such as `[{"attributePatterns": ["m"], "features": {"filter": {"equality": false}}}, "m"]`: with a document `{"m": {"n": 1}}`, Meilisearch accepts `m.n = 1` but finds nothing, and `facets: ["*"]` doesn't list the value. sic finds and lists it;
- ranking rules that sort by an object and by something inside it, such as `["m:asc", "m.n:desc"]`, when they're set after the documents came: Meilisearch ignores the second one. sic sorts by it;
- another number of `dimensions` for an embedder with documents: Meilisearch goes on searching and counting the old vectors, sic doesn't (see part 4);
- a change of `disableOnNumbers` once there are documents: Meilisearch then finds some of them by words in fields that aren't searchable any more;
- searches right after a change of settings that changes the words, when 100 words or more begin the same way: Meilisearch keeps the documents and positions it noted for that beginning. With no searchable field left it still counts 1,000 hits, and shows none. `--large` switches `prefixSearch` off and on again after such a change, which puts it right;
- searches whose last word is a beginning that 100 words or more had until a deletion left fewer: Meilisearch keeps what it noted for that beginning, and goes on using it. In three cases found, all with exactly 100 words before, documents came in another order or got another score. Once the same documents are loaded into a new index, Meilisearch answers as sic does all along;
- the last word of a search as a beginning, when more than 1,000 words start with it and fewer than 100 of those may have typos, because of `disableOnNumbers` or `disableOnAttributes`: Meilisearch then finds the first 1,000 words only. Of 2,500 numbers from 10000 up, `1` finds 1,000, but all of them if the setting came after the documents, or without it. sic finds them all. Beginnings of more than four bytes always stop at 1,000 words, in sic too;
- documents with both `"deep": {"key": …}` and `"deep.key"`: Meilisearch counts the words of `deep.key` in the order of the document, until settings or a part of the document change. Then both start at the first position. sic does the same with documents as they're sent, but doesn't keep their order. When a stored one is updated or its index is rebuilt, it goes by which form the index saw first;
- numbers that two or three words of the query make together, with `disableOnNumbers`: Meilisearch doesn't find documents by such a number, but ranks those it finds otherwise by where the number is. With `1.2` it doesn't find `12`, but among the documents with `12a` it puts those first that have `12` in an earlier field. sic goes by `12a` alone. In 78 of 9,200 searches made to provoke this;
- which of two wrong `_foreign` filters in one multi-search the error names: in Meilisearch that changes from one time to the next, sic always names the same;
- which part of a text is cropped in a search by words and vector with a threshold of about 0.9 or more, when a word of the query is in the `dictionary`: Meilisearch may give up before it looks for two words of the query written as one with a typo, and then that word doesn't count for two. Seen once in 40,000 requests;
- a `maxValuesPerFacet` of 0 with thousands of documents: Meilisearch then shows some values anyway;
- `documents/fetch` sorted by a field that's empty in some documents (`[]`, `{}`, `null`, `""`): Meilisearch leaves these out, though its `total` counts them;
- `disableOnAttributes` with `proximity` before other rules, in a search with words that can be joined: Meilisearch counts a document that only has the joined word, in such a field, but doesn't show it. With `overview` switched off, `fool re-e` counts two documents and leaves out the one with `fool ree` there. With `words` or `typo` first it shows both;
- hits that a rule leaves out: Meilisearch can count a document that it doesn't show, for example with `attributesToSearchOn`, when a rule goes on with a way to match that this document only has in other fields. Of 16,080 random searches with a page large enough for every hit, 28 showed fewer than their total, and sic showed as many as Meilisearch in each of them. With synonyms sic can show more: with `map` as a synonym of `sea`, one typo from three letters on, and a search for `mad sea r` in `body`, both count a document with `se mad r` and one with `r map sea` that has `mad` in its title, but Meilisearch shows the first alone. sic shows both;
- `proximity` in some of the fields, before `typo` or without it, when a word of the search is also a typo of another one (`rivers river rivers`): Meilisearch only looks up two words next to each other once a document that isn't placed yet also fits the words before them, and by then no document may have the first of the two in these fields. sic looks earlier, so a document can get a better score for `proximity` than Meilisearch gives it. Of 45,400 searches made of such words 21 did, all of them the same search in the same three documents. None was lost, and none of 44,320 with `typo` first differed. The same happens with a synonym of one word: with `hose` as a synonym of `water`, Meilisearch looks up how near the two are in `water water h` only once the best document is placed;
- `typo` after `wordPosition` and `proximity`, when a document has the words in two ways that cost the same, one of them with two words of the search joined (`ordinarily s ordinarily w` in `w ordinarily s`, which has `ordinarily` twice or `ordinarilyw` once): Meilisearch goes by the way that it comes across first. After `wordPosition` that's up to the order in which a hash table gives the places that the word has in all documents. A document that isn't found by the search can so change the score of another one. In sic only documents that are found do;
- `disableOnNumbers` with a rule that goes by place, such as `attributeRank`, before `words` and `typo` does the same to numbers that words join to: with `proximityPrecision: "byAttribute"` and `matchingStrategy: "all"`, `20 23 2023` counts a document that only has `2023` and doesn't show it;
- `_geoRadius` with a radius of 0: Meilisearch misses the documents at exactly that place;
- `documents/fetch` sorted by distance, beyond the first 1,000 documents: Meilisearch then begins again with the first ones. Asked for 3,000, it gives 1,002 different ones. sic gives each of them once;
- a search sorted by distance where a rule that reads the places of words, such as `proximity`, comes before the sort: Meilisearch orders the documents that are equal so far by their exact distance if there are 1,000 or more, and otherwise by whole metres. sic estimates how many there are of those that these rules put first, and goes by whole metres for the others. So documents within about a metre of each other can change places, above all near 1,000 and among the others;
- a search sorted by distance with 1,000 documents or more, when several exactly as far away lie across the 1,000th, 2,000th and so on: Meilisearch takes a thousand at a time from a tree, whose order decides which of these are still among them. Filled twice with the same documents, it differs from itself there. sic takes them by their numbers;
- words that become stop words after they got synonyms: Meilisearch keeps the synonyms, but not when both are set together or the other way round. Then they stay off when the word stops being a stop word, until the synonyms are set again;
- CSV, and the time it takes until a search gives up (`searchCutoffMs` is only set to long times). Once time is up, Meilisearch gives what isn't ranked yet in the order of the documents, and sic the best first as far as it knows: with `searchCutoffMs` 0 that's documents with fewer typos before others. With `--large` it's the usual 1.5 seconds, and an answer that sic had to cut short counts as a difference, unless Meilisearch needed as long.

What it lets differ, because Meilisearch itself isn't consistent there:

- times and durations, `requestUid`, `showPerformanceDetails`, and the version's commit;
- the numbers of tasks, and how many there are, because they differ from the first request on that only one of the two accepts;
- the order of equally good hits when documents are deleted and added without waiting for each task. A new document takes the lowest place that was free when its batch began, in both, but which tasks share a batch depends on timing. `compare.py` waits for every task, and then the order has to be the same. With a million documents, of which three rounds replaced a tenth and deleted a twentieth, it was;
- which of several equally frequent values a facet shows, when it's sorted by `count`, has more than `maxValuesPerFacet`, and documents came in several times or settings changed after them. Meilisearch goes through groups of values, and the groups depend on how the documents came in;
- which embedder is named, when several have missing or bad vectors, and which document, when several have none or some of a wrong length: Meilisearch goes through them in random order;
- whether `facets: ["*"]`, or `facetsByIndex` of a federated search, lists `_geo.lat` and `_geo.lng` without values: Meilisearch does once a document had them, even if `skipCreation` kept it out;
- the place shown for a sort by distance, when several documents are equally far away. The distance has to agree;
- all answers where Meilisearch panics. It does that for some crops of a few words, such as `"attributesToCrop": ["*:1"]`. These are counted and shown at the end.

And because it's up to a program: the sizes in statistics. The order of names in objects is only compared with `--order`.

## 4. Where sic differs on purpose

The tests named here count as failures in the scores.

- `documents::geojson::geo_bounding_box` expects Canada in a box that ends at 148° W, though Canada begins at 141° W. Meilisearch compares map cells for `_geojson`, and also finds shapes that only share a cell with the area. It misses some points inside a `_geoPolygon` that have exactly the latitude of one of its corners: `[-2.5, 4.75]` in `_geoPolygon([0.5, 5], [4.75, -5], [7, 5])`, though it finds it with a corner at 4.8. It also misses points well inside an area at some latitudes, whatever their longitude: in `_geoBoundingBox([6, 1], [5, 0])` it finds the ones at 5.13 and 5.87, but none at 5.5. A shape can be missed as a whole when its lower side has the latitude of the box's lower side. sic compares the shapes. It also takes a `_geoBoundingBox` that goes more than half around the world for the part outside it. Leave these out of the random comparison with `--skip _geojson`.
- Which mistake in a filter is told, or whether one is, when areas and `_geojson` come before it with `AND`: Meilisearch stops at the first part that finds nothing and never looks at the rest, so `_geoBoundingBox([5, 5], [5, 5]) AND _geoBoundingBox([5, 0], [6, 0])` is fine as long as nothing is in the first area. As the two find different shapes, they also stop at different places.
- What `documents/fetch` and `/facet-search` lose in Meilisearch (see part 3), sic returns.
- In a federated search with `distinct`, Meilisearch still counts a document whose value another index already shows in `facetDistribution` when the facet is asked for by its parent (`["o"]`), the document writes it with a dot in the name (`"o.v": 1`), and `attributesToRetrieve` leaves it out. sic takes it out, as Meilisearch does everywhere else.
- In a federated search with `distinct`, when an index has no facets in `facetsByIndex`, Meilisearch leaves values out of the others' `facetDistribution`, even those of documents it shows. sic counts them.
- In a federated search with `distinct`, when `displayedAttributes` names an object and `filterableAttributes` a field in it, or the other way round, Meilisearch takes the values of each document that it leaves out off the counts in `facetDistribution` twice. So some are missing there or too low. sic takes them off once.
- `/fields` of an index to which nothing but an upload with `skipCreation` brought `_geo`: Meilisearch lists `_geo.lat` and `_geo.lng` if `_geo` became filterable or sortable after that upload, and not if it was before. sic lists them once a document has a place.
- sorting documents by a place in such an index: Meilisearch allows it, and sic says that `_geo` isn't sortable, as both do in an index that never had a place;
- an area in a filter in such an index, when the first rule in `filterableAttributes` fits every name (`{"attributePatterns": ["*"]}`) and `"_geo"` comes later: Meilisearch says that `TO` isn't allowed for `_geo.lat`. sic finds nothing, as both do without that upload;
- a wrong `_geo` that a document brought while it was neither filterable nor sortable: in Meilisearch every later change of settings that indexes the documents again fails because of it, even one of `prefixSearch`. In sic they succeed;
- `search::locales::german_search` expects `kulturalität` to find `Interkulturalität`. The list of words Meilisearch splits German compounds with is under the LGPL, so sic doesn't have it. Searches with `locales: ["de"]` and fields with German in `localizedAttributes` differ for the same reason, in what's found, in order and in scores: Meilisearch splits `hause` in two, and doesn't find `house`.
- `retrieveVectors` with `_vectors` among the `displayedAttributes`: Meilisearch shows the vectors until a document brings its own, and never again after that. sic shows them again when no document has its own any more.
- `tasks::webhook::` (three tests) read the body of a webhook only if it comes as `transfer-encoding: chunked`. sic sends it with a `content-length`, which every other receiver takes. Address, headers, compression and lines are the same.
- `vector::openai::tokenize_long_text`: when OpenAI refuses a text, Meilisearch counts its tokens and sends the first 8,191 as numbers. sic doesn't have OpenAI's vocabulary. It sends the first 32,764 bytes, then the first 16,382, then 8,191, until one is taken. English has about 4 bytes to a token, so the cut is close there, and in other languages more of the text goes.
- A tenant token that isn't made of a JSON object is refused with the same status and code, but another text after `Could not decode tenant token`.
- A batch that one of its tasks makes fail, for example with a vector of the wrong length, a filter that can't be read or a bad `_geo`: in sic only that task fails, and the others end as they would by themselves. In Meilisearch all of them fail, so whether a good upload succeeds depends on what else is waiting. When the reason is none of the tasks, such as a full disk or an embedder that doesn't answer, all of them fail in sic too.
- Several tasks that each set embedders and end up in one batch: Meilisearch only does what the last of them says, and an embedder that an earlier one added is gone though its task succeeded. In sic each of them counts, as when they come one by one.
- An upload of more than about 128 MB with vectors that has a document twice: sic checks and embeds both versions, Meilisearch only the last.
- When the `dimensions` of an embedder change, the vectors that documents brought themselves don't fit any more. Both servers keep and show them. sic doesn't search or count them until the embedder has their length again, and starts from a dump that has them. Meilisearch goes on counting them, refuses searches of the new length until a document with such a vector comes, then gives the documents with old ones a score too, and doesn't start from such a dump.
- A value that Meilisearch can't read, which is half of a surrogate pair (`"\ud800"`) or a number beyond a double (`1e999`), fails the task in both, with the same message. In `_geo`, when that isn't filterable or sortable, Meilisearch stores it and then answers every request that shows the document with an internal error; sic fails the task there too. In a document's id Meilisearch's task crashes, and sic says that the id is invalid. In `_vectors` a number beyond a double crashes Meilisearch's task too, and sic says that it's out of range.
- After a start from a dump, `canceledBy` in a question about tasks finds nothing in Meilisearch, though the tasks still show it. In sic it finds them.
- After a start from a dump, Meilisearch numbers batches from the ones the dump still has. If tasks were deleted before, it gives numbers again that remaining tasks have, and the old batch and the new one become one. sic goes on after the highest number that a task has.
- `/batches` with `indexUids`, or with a key for some indexes only: Meilisearch leaves out a batch if the task that has the same number is a swap, a cancelation, a deletion of tasks, a dump or a snapshot, though `total` counts it. `batches::list_batches_type_filtered` fails there too if other tests' tasks come in that order. sic only leaves out batches that are such tasks themselves.
- When waiting uploads are too large for one batch, it may end at another upload: the limit counts documents without needless spaces and escapes in sic, and in Meilisearch with those inside nested values.
- The column in a message about wrong `_vectors`: Meilisearch counts in the text as it was sent. sic takes out needless spaces and shortens numbers while an upload arrives, and counts in what's left. Code, document, field and mistake are the same, but the column can be smaller, and a number that the message quotes can be shorter (`1e+20` for `100000000000000000000`).
- A file with a wrong `_geojson` and a document without a vector that it had to bring: both servers refuse it. Meilisearch tells of the missing vector (`vector_embedding_error`), and sic of the wrong shape (`invalid_document_geo_field`), as it checks shapes before it looks at vectors. Once that's repaired, sic tells of the vector too.
- `GET /documents` with `sort`: Meilisearch leaves out the documents whose value is `""`, `null`, `[]`, `[""]` or `{}`, though it counts them in `total`. Its search with the same `sort` shows them. sic shows them in both.
- `GET /documents` and `documents/fetch` sorted by a field in which a document has both numbers and texts, such as `[1, "x"]`: Meilisearch goes through the numbers and then through the texts, and lists that document in both, though it counts it once in `total`. Its search with the same `sort` shows it once. sic lists it once.
- Deleting a document whose id is an empty string, which no document can have: Meilisearch's task fails with an internal error of its database, and deletes none of the others. sic's succeeds and deletes the others.
- A number as the id of a document, such as `9e91`: the message that refuses it says `9.000000000000001e+91` in Meilisearch, which reads some numbers with a mistake in the last digit, and `9e+91` in sic.
- An endless loop in a function that edits documents ends in both with `Too many operations`, but sic may name another position in it.
- A template that writes out a whole object, such as `{{doc.meta}}`: Meilisearch puts its members in any order, another one each time, so the same document may get another embedding. sic keeps the document's order.
- `/logs/stream` refuses `"mode": "profile"`, which is about the inside of Meilisearch, and has no lines about the parts of a batch.
- While the service for personalization is down, Meilisearch asks it again for weeks, and the search has no answer. sic shows the hits as they are once `searchCutoffMs` is over, as Meilisearch means to.
- A task during which the server broke down twice fails in sic, so that it can't keep the server from starting. Meilisearch tries it at every start. Kills from outside don't count.

In what the server itself does:

- Chat completions: a token whose filter doesn't fit the index makes Meilisearch drop the connection, and sic answers with a 400 that says why. An unusable `baseUrl` ends Meilisearch's stream without a word, and sic's with an error event. A message written as a list instead of an object is refused in other words, and a redirected request has no `Referer`. sic answers at most 64 chats at once, then 503, and drops a client that takes nothing for a minute.
- Searches in other instances: one that sends its answer too slowly ends in `remote_timeout`, not `bad_response`, and a hit from it whose `indexUid` is `null` isn't shown.
- Bodies: sic also takes `Content-Encoding: zstd`, which Meilisearch ignores, and gzip in several parts, which it refuses. It refuses a deflate or Brotli body that's cut off, where Meilisearch goes on with what it could read. Of deflate it takes one that stops right after a flush, or before the end of its checksum, for nothing is missing then; of Brotli it can't tell.
- Heads of requests, which `server/heads.py` compares: sic answers a method it has never heard of with 400 instead of 405, takes more than 96 headers, and knows no `Connection: upgrade`. It waits for a body even where it doesn't need it.
- `/tasks/stream` sends each change once.
- More searches at once than may run and wait (`--experimental-search-queue-size`): those that are refused get the same 503, but when that happens differs. Meilisearch refuses at once in a sudden burst of slow searches, and leaves to chance which ones. With quick ones it refuses hardly any, whatever the size: asked by 1,000 clients over and over with a size of 0, it answered every time. The reason is that it loses count: whenever a search ends while others wait, it takes one off the running ones without adding the next, so that more and more may run. sic refuses a search when its turn comes, if it has waited for 5 seconds and more than the size still wait. In a burst of 200 slow requests with a size of 5, Meilisearch refused 185 at once, and sic 129 after 5 seconds, having answered 71. `server/overload.py` shows both.
- The folder of the data: sic refuses one that Meilisearch has used, any other that isn't empty or its own, and one that another sic is using. Two Meilisearch can share one.
- Starting, which `server/start.py` compares: sic refuses to start with the options for snapshots in S3 (`--s3-…`) and for certificates of clients (`--ssl-auth-path`, `--ssl-require-auth`), which it doesn't have. The options that change nothing in sic are named at the start; [server/README.md](../server/README.md#starting) lists them. A mistake in the configuration file is told with the name of the option instead of its line, and one that isn't UTF-8 is refused, where Meilisearch goes on without it. An unknown word in `--experimental-config-embedder-failure-modes` is refused like any wrong value, where Meilisearch panics. Messages about a wrong command line have no `Usage:` line and no tip. `MEILI_IGNORE_MISSING_DUMP=false` without a dump is taken, where Meilisearch asks for the dump.
- HTTPS, which `server/secure.py` tries: sic only knows TLS 1.3, where Meilisearch also has TLS 1.2. Neither has HTTP/2. Keys are agreed on with X25519 or P-256, so that a client which only offers P-384 can't connect. It has no tickets to go on with an earlier session and sends no OCSP answer, nor does it notice that the file for one is missing. It refuses a certificate that says it's an authority's (`CA:TRUE`), as `openssl req -x509` makes them, and other certificates than those of the issuers in their order. A bad file is told in other words.
- A start that's refused because of a dump or a snapshot leaves an empty folder for the data in sic, and none in Meilisearch, where it's the other way round with an address that can't be listened at. A certificate that can't be used also leaves none in sic, and one in Meilisearch. Dumps and snapshots that can't be written fail with another message.
- A dump that was changed on its way, so that its checksum is wrong: sic refuses it, and Meilisearch starts with whatever it could read. Both take one that lacks only the last bytes, behind its last file.
- A start that was killed while it read a dump: Meilisearch's next start without `--import-dump` succeeds with only a part, even with no index at all, and so does one with `--ignore-dump-if-db-exists`. sic refuses the first, and with the same dump it begins again.
- A dynamic search rule with `scale`, `proximityPrecision` set to `byAttribute` and a search of two words with a typo: Meilisearch ranks the scaled documents first and keeps what it learnt of the word pairs in them, so the other documents lose proximity, and two with the same text can get different scores. sic scores them alike.
- `schedule_snapshot = -5` in the configuration file is refused. Meilisearch starts.
- A folder of data in which nobody may make files is taken if the files in it can be written. Meilisearch doesn't start.
- Ending: sic ends with 0 after a SIGTERM, not by the signal.
- The log has the lines of Meilisearch about requests, their errors, batches of tasks and what failed in them. It doesn't have the others, such as those about the threads of the server, about finding a primary key, or any at the levels `DEBUG` and `TRACE`. Control characters that a client sent are always written as escapes. Meilisearch writes a tab and U+0080 to U+009F in a user agent as they are, and those in an error that repeats what was sent, where sic leaves only tabs and line breaks.
- On macOS, when a few dozen clients take answers of nearly 100 MB at the same time, the kernel runs out of buffers and doesn't say how much of an answer it took. sic closes the connection then, since going on could garble the answer.
- Stored secrets are left as Meilisearch has them: a key that may only change webhooks, the network or chat settings can change a URL alone, and the headers or keys stored with it then go to the new address.
- `/mcp`: the tools are described in other words and without `inlineRule`, and the last digits of a number may differ.
- `writeChannelCongestion` in the statistics of a batch is there when documents were written, always without waits. Meilisearch also has it for a change of settings that makes it index again.
- `/version` only knows its commit if it was built through `version.sh`, and also tells `sicVersion`, sic's own version. `internalDatabaseSizes` has parts of its own (for one index `segmentsToMerge` says how many bytes are merged next, and is 0 once searches are as fast as they get), and the steps in `showPerformanceDetails` and in batches have names of their own.

Copied on purpose, though it looks like a fault: words that start like the last word of a search aren't marked if 100 or more words of the index share that beginning, which has up to four bytes, unless the beginning is a word itself. Typing `st` in a large index then marks nothing.

## Tests that fail on a machine whose clock steps

In WSL the time of day can step back by a second or two every half minute (compare `time.time()` with `time.monotonic()` for a while to see it). Whatever measures a wait with it then fails now and then, against Meilisearch as well as sic: in the Python SDK `wait_for_task` takes a step back for a wait of a day, and three to five tests of a run end in `MeilisearchTimeoutError`, others each time.

Lists that are sorted by time have another order then, such as rules in `dynamic_search_rules::list_many_rules`. The saved requests show it: an `enqueuedAt` that's earlier than the one before.

## Tests that fail when the server is quick

Two tests of the JavaScript SDK named `Get task documents` add documents and then ask for them by the number of the task, which only works until the task is done. With its databases in memory sic is done before that, and they fail. On a disk they pass.
