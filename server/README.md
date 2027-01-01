# HTTP and the command line

The program people run. It reads the options, takes requests, checks them the way Meilisearch does, and
hands them to [`tasks`](../tasks/README.md) or, for searches, to `rank`, `filter`, `format` and `vector`.
Nothing depends on this package, so it has no interface other than HTTP.

[Download sic and try a search](../README.md#running-it). The examples use `data` for the database. Run the start command from the same folder each time.

## Word searches

Use `--search-mode=meilisearch` to keep Meilisearch's order throughout the server, or `"matchingStrategy":"last"` for one request. The option also works as `MEILI_SEARCH_MODE=meilisearch` or `search_mode = "meilisearch"` in the configuration file. The default is `sic`.

sic counts words with the index's tokenizer, including in languages written without spaces. Empty searches and single words keep their order. With two to four words, all results matching every word come first in their usual order, including prefix and typo matches. If those matches fill the first twenty places, the whole search keeps its usual order and total. Otherwise [question order](../bm25/README.md) fills the remaining places. Short searches with quotes or exclusions, or in only some of the searchable fields (`attributesToSearchOn`), keep their usual meaning and order.

From five words on, sic uses question order throughout. Documents matching every quoted phrase come first. Exclusions apply to both groups. A document with any matching question word can follow.

If the usual search would show more hits in the first twenty places, sic uses that search throughout. This can happen with typos. These decisions use twenty places even when you ask for another page size, or fewer if the index caps results below twenty.

While you type, the last word still works as a prefix for the all-word matches. For question ranking, sic waits until at least one in ten documents containing a word with that beginning has the exact word. It uses the word immediately if you add a space, no word begins that way, or leaving it out would give no results. Before that, sic estimates from the dictionary what counting would read: the entries of the lists of the word's spellings and a step for each list in each window of 65,536 documents, or for a single letter the entries alone. When the estimate passes 1,048,576, a search of two to four words keeps its usual order, total and facets, and a longer one uses the word as typed. Four-word questions starting with a question word or containing a question mark use the complete text for the fill.

In question order a word that no document has takes the spellings that the usual search accepts as typos, weighed down by one part in the word's length for each edit. So does a word in just one document, with its spellings one edit away if it has any, otherwise those two edits away, but only those in at least ten times as many documents. This happens only when typos count in every searched field, and never for a word no longer than its edits.

`estimatedTotalHits` and numbered pages’ `totalHits` count the different matching documents after filters and grouping up to `maxTotalHits`. Facets describe the same matches before that cap. The order applies to GET, POST and each separate result of multi-search. From five words on it also applies with field restrictions.

A distinct value is kept just once across both groups. Word matches score in the upper half of the range from zero to one and the fill in the lower half. Question scores use s / (1 + s), scaled to the same two halves when a phrase takes priority. Numbers can change even when every hit keeps its place. With `showRankingScoreDetails` the order stays the same: the all-word matches show their usual rules, and the others show `question` with the score that placed them.

Settings that make a space part of a word or a stop word, or that have a space inside a separator, non-separator or dictionary entry, keep the usual order, because question order needs spaces between words.

An explicit matching strategy, a custom ranking order, sort, a score threshold, search rules, personalization, federation, Boolean queries and vector or hybrid queries keep their own order.

## Moving from Meilisearch

sic can't read Meilisearch's own files, so moving takes a dump. Indexes, documents, settings, keys, tasks, webhooks, chats and search rules come along, and a dump of sic goes back into Meilisearch the same way, apart from [one case](../conformance/not-tested.md#4-where-sic-differs-on-purpose).

A dump misses any writes that come later. Keep Meilisearch serving reads until you switch.

Run these commands in one terminal with `curl` and `jq`. Put the unpacked `sic` program in the folder where you started Meilisearch. Work from there with its master key exported as `MEILI_MASTER_KEY`. This example uses port 7700 and the default `dumps` folder.

**Pause writes** from the shop, importers and background jobs. Count the tasks still queued or running.

```sh
meili_request() {
  curl -fsS -H "Authorization: Bearer ${MEILI_MASTER_KEY:?Set the existing master key}" "$@"
}
old=http://127.0.0.1:7700
meili_request "$old/tasks?statuses=enqueued,processing&limit=1" | jq .total
```

Repeat the last line until it prints `0`. Check that the last changes succeeded.

**Make the dump.** This prints the filename when the task succeeds or the task details if it fails.

```sh
dump=
uid=$(meili_request -X POST "$old/dumps" | jq -er .taskUid) &&
while task=$(meili_request "$old/tasks/$uid"); do
  case $(printf '%s' "$task" | jq -r .status) in
    enqueued|processing) sleep 1 ;;
    succeeded)
      dump=$(printf '%s' "$task" | jq -r '"dumps/" + .details.dumpUid + ".dump"')
      printf '%s\n' "$dump"
      break ;;
    *) printf '%s\n' "$task" | jq .; break ;;
  esac
done
```

**Import once.** When the filename appears, start sic on port 7701. Let it create a new `data` folder. Using the same master key keeps the shop's API keys working.

```sh
./sic --db-path data --http-addr 127.0.0.1:7701 --env production --import-dump "${dump:?Wait for the dump}"
```

**Check the result.** Once sic is listening, try the same search on both servers with the shop's usual key. Check the last item you changed, too.

**Switch the shop and every writer** to sic at `http://127.0.0.1:7701`. Resume writes only after they all point to sic.

On later starts, leave out `--import-dump`.

A cloned snapshot shares disk blocks with the index, so it protects against mistakes but only protects against disk failure once you copy it to another disk.

```sh
./sic --db-path data --http-addr 127.0.0.1:7701 --env production
```

## Your own file

You can upload directly to a new index. If you know which fields to search, filter or sort by, set them first so sic can build the index once. This example searches names, filters on category and sorts by price.

```sh
url=http://127.0.0.1:7700
uid=$(curl -sS -X PATCH "$url/indexes/products/settings" \
  -H 'Content-Type: application/json' \
  -d '{"searchableAttributes":["name"],"filterableAttributes":["category"],"sortableAttributes":["price"]}' |
  jq -er '.taskUid // error(.message)') && curl -fsS "$url/tasks/$uid" | jq .
```

If the status is `enqueued` or `processing`, repeat `curl -fsS "$url/tasks/$uid" | jq .` until it says `succeeded`. If it says `failed`, read `error.message`.

Then upload the file. This sends `products.json`, waits for the task and searches for `boots`:

```sh
url=http://127.0.0.1:7700
uid=$(curl -sS "$url/indexes/products/documents" -H 'Content-Type: application/json' \
  --data-binary @products.json | jq -er '.taskUid // error(.message)') &&
while task=$(curl -fsS "$url/tasks/$uid"); do
  case $(printf '%s' "$task" | jq -r .status) in
    enqueued|processing) sleep 1 ;;
    succeeded) curl -fsS "$url/indexes/products/search?q=boots" | jq .hits; break ;;
    *) printf '%s\n' "$task" | jq .; break ;;
  esac
done
```

Replace `@products.json` with `@` followed by your filename. If the key is `sku`, use `"$url/indexes/products/documents?primaryKey=sku"` for the upload. Replace `boots` in the search with a word from your file.

For `Content-Type`, use `application/json` for a JSON array, `application/x-ndjson` for one object per line or `text/csv` for CSV with a header. In CSV, write `price:number` in the header to sort prices as numbers.

Send a day's changes in one upload if they fit. Updating 100,000 of 10.3 million papers in nightly.22 wrote 0.26 GB and took 17.9 seconds of processor time. The same changes in 100 uploads, with a pause after each for merging, wrote 0.81 GB and took 29.1 seconds of processor time.

The default limit is **100 MB (100,000,000 bytes) per request after unpacking**. For a larger file, send smaller batches to the same index. Keep whole records together. Give each JSON batch its own brackets and each CSV batch its header. Once an upload's task succeeds, send the next batch. Merging can continue in the meantime.

## Loading with several servers

A very large set can be loaded in slices, each by a server of its own, also on other computers. In the end one server starts from their folders. It doesn't read the documents again and needs no more room on the disk.

First load a small sample with the settings you want, and [make a snapshot](https://www.meilisearch.com/docs/reference/api/snapshots). Take the sample from the whole set, so that it has every field and sic learns from all kinds of documents how to pack them. With a built-in embedder its vectors also decide how all others are found, so take 100,000 documents or more. sic refuses a sample that has none.

Start the sample's server with `--expected-documents` and the number of all documents that the slices will have together, and give it 400,000 or more. Once it has them it learns for that many how to pack them. Wait until it's idle before you make the snapshot. Then no slice has to learn again and pack all it has a second time.

Each server then starts from that snapshot, without the sample's documents:

```sh
./sic --db-path slice0 --import-snapshot sample.snapshot --slice-from 0
./sic --db-path slice1 --import-snapshot sample.snapshot --slice-from 8000000
```

`--slice-from` is the number of the slice's first document. Leave each slice room for at least as many documents as it gets: numbers that nobody uses cost next to nothing. Upload each server's documents, wait until its tasks are done, and stop it. Be sure that it has ended, as some shared disks have no locks to notice a server that still runs. Then name all folders in the order of their numbers:

```sh
./sic --db-path data --import-slices slice0,slice1
```

With **one index in the snapshot**, each server can instead read its slice from a folder as it starts:

```sh
./sic --db-path slice1 --import-snapshot sample.snapshot --slice-from 8000000 \
  --slice-documents part1 --ignore-snapshot-if-db-exists
```

For JSON use `.ndjson`, `.ndjson.gz` or `.ndjson.zst`. Put one object on each line, including in compressed files.
The server reads them by filename (`0002.ndjson` before `0010.ndjson`), following links to regular files. Concatenated gzip members
and zstd frames are allowed. Each zstd frame needs a window of at most 8 MiB. Keep the folder and its files outside the database
and unchanged until the import ends. The server only reads them. Empty files, blank lines and unexpected entries stop the import.
Each unpacked line may have up to 100,000,000 bytes, excluding LF or CRLF. A document larger than the batch budget gets
a batch of its own. Put each object on its own line and leave out the surrounding array brackets.

A trusted sorter can also write `.sicrun` files using the same settled sample index. The
[run format](../index/slice_run.blood) lets the sorter pack each record before sorting. Use unique keys
and keep each file within the slice batch budget (one quarter of indexing memory, at least 1 MiB and at most 512 MiB).
Leave unsupported records as separate NDJSON files in the same filename order. The loader checks the snapshot,
model and checksum before using a run. It trusts the sorter to give the same values for indexing as for display.

There are no upload tasks. The server answers once the whole slice is in. After an interruption, repeat the command to rebuild an
incomplete slice. With `--ignore-snapshot-if-db-exists` an already published database opens as it is. Use a separate, new database
folder for each slice. Once loaded, stop the server before joining its folder with the others.

On later starts, leave out `--import-slices`. If this one is cut short, run it again: the slices' folders stay whole until you delete them. They have to be writable, for sic first brings what their logs hold into their files. On one disk their files only get a second name. From another disk they're copied.

- It answers right away, and joins the slices' many segments in the background.
- **Equal results** are in the order of the slices, as if one server had got all documents in that order. If several slices have the same document, the one in the last of them counts, and it also takes its place there. In a single load it would keep the place of the first.
- Settings, API keys and all else come from the first folder. The tasks of the slices are left out.
- sic refuses folders that don't fit together: with other settings, numbers that overlap, or tasks that aren't done. If the sample didn't have the first of the searched fields, it refuses those in which another one comes first.
- Fields that the sample didn't have can stand in another order in replies than after a single load.

## Docker

```sh
docker run --rm -p 127.0.0.1:7700:7700 -v sic-data:/meili_data ghcr.io/sickerine/sic:nightly /usr/bin/sic --db-path data
```

The volume keeps `data` when the container stops. Run the same command to start it again.

## Starting

The options, their variables and the configuration file are Meilisearch's, and so are the rules for the master key, the
messages and the exit codes. `--help` lists what each option does. These are different:

| Option | In sic |
| --- | --- |
| `--upgrade-db` | does nothing: sic doesn't open the data of other versions |
| `--experimental-reduce-indexing-memory-usage` | does nothing: use `--max-indexing-memory` |
| `--no-analytics` | does nothing: sic never sends any |
| `--ssl-cert-path`, `--ssl-key-path` | turn on HTTPS, with TLS 1.3 only, see [below](#https) |
| `--ssl-resumption`, `--ssl-tickets`, `--ssl-ocsp-path` | do nothing: each connection agrees on its encryption anew |
| `--ssl-auth-path`, `--ssl-require-auth` | sic can't check who a client is by its certificate, and refuses to start with them |
| `--s3-…`, `--experimental-s3-…` | aren't there yet, and sic refuses to start with them |
| `ALL_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY` | do nothing yet: sic asks other servers directly, such as those of embedders and webhooks |

`--slice-from` and `--import-slices` are sic's own, see [above](#loading-with-several-servers). So is `--expected-documents`, the number of documents
that an index is going to have. sic learns from the first documents how to pack all, and usually again once it has many more, for which it writes
those it has a second time. If it knows how many come, it learns once, from at most 100,000, or 200,000 if 20 million or more come, as soon as it has four times as many, or 400,000.
That's worth it from about 400,000 documents on. A wrong number only costs time or room: with one that's far too large, up to 400,000 documents stay as the first small sample taught to pack them.
While small uploads keep coming, or with little memory, it can only learn from fewer. Then it may learn a few times, each time from at least four times as many as before.
Uploads don't wait while it learns, though those that follow take a little longer. What was there before is packed anew once they pause at the earliest, so on few processors
the load takes some 5 to 10% longer until nothing is left to do than if they had waited. If half the memory for indexing isn't enough to learn, they do wait: with four processors some
ten seconds for a million documents, more for more.

What does nothing is named at the start if it was given, except `--no-analytics`, and so is every variable that begins with
`MEILI_` and isn't known. [options.blood](options.blood) has them all,
[config.blood](config.blood) reads the file, and [greeting.blood](greeting.blood) has the text at the start.

`MEILI_EXPERIMENTAL_MAX_CROP_MARKER_LEN` sets the limit in bytes for `cropMarker`.
`MEILI_EXPERIMENTAL_MAX_HIGHLIGHT_TAG_LEN` sets it for `highlightPreTag` and `highlightPostTag` separately.
Both limits default to 100. They apply even when no field is cropped or highlighted.

On Linux, columns of numbers that changed, such as prices, stay in files without a name in `/dev/shm` for a while. They only go into
the index's folder in a long pause or once the log has grown. They take at most 256 MB together, and no more than a sixteenth of
`--max-indexing-memory`. Docker gives a container just 64 MB there, which is enough for two changing fields of about nine million
documents, and with `--shm-size 256m` it's always enough. If there's no room, the columns go into the index's folder right away:
nothing is lost, but the disk has more to write.

The log goes to the standard error output, a line for each request and each batch of tasks, in Meilisearch's words
([logs.blood](logs.blood)). Threads that answer only leave the head of the request and how it went in memory. The
first one wakes a thread, which gathers for 50 ms, makes the lines and writes them all at once, so that a server at rest
does nothing. `--log-level OFF` turns it off.

## What it needs, and after a crash

| | sic |
|---|---|
| systems | Linux and macOS |
| processors | Arm, or x86-64 with AVX2 |
| to install | [built from source](../CONTRIBUTING.md#build-and-run) |
| data of another version of sic | don't count on it: files may change with any nightly. Load your documents again |
| checksums | of each 16 KB of the files with documents and words, compared when they're joined, before a document in them is changed and before ids or a filter choose what to delete, change or export, not when they're searched. If what a task chooses by is damaged, the task fails and changes nothing. So a vector of yours that was damaged on the disk is returned as it is, without an error, until a join finds it and names the file in the log. A document that's damaged can't be updated anymore, but replaced or deleted. `fieldDistribution` still counts it then, until a change of settings makes the index anew. Not of the lists that find your own vectors |
| after a crash | starts again, open requests are lost. Meanwhile it compares the files of the indexes that were open with their checksums, and one that's damaged is refused from then on with an error that names the place, until you delete it or put the file back. That finds nothing in the lists that find your own vectors, which have no checksums |

## HTTPS

    ./sic --db-path data --http-addr 127.0.0.1:7700 --ssl-cert-path chain.pem --ssl-key-path key.pem

The first file has the server's X.509 v3 certificate and then those of its issuers, each followed by its own issuer, in PEM. Keys
can be Ed25519, P-256, P-384 or RSA with 2,048 to 4,096 bits. Both files are read once, at the start.

Blood's TLS, which sic uses, is early pre-alpha and unaudited. Use a proxy that speaks TLS, such as nginx or Caddy, for
anything that matters. Clients need TLS 1.3, which came in 2018, and X25519 or P-256 to agree on a key. As in
Meilisearch, there's no HTTP/2.

Four threads for each address take the connections, and hand the server the same bytes that would come without TLS
([secure.blood](secure.blood)). Plain HTTP doesn't pass there.

## The page at `/`

Unless it runs with `--env production`, the server shows a page there to try searches in: choose an index, type, and see
the documents with what matched. It's one text in [front.blood](front.blood) without anything to build, and asks for the
indexes and searches as any other client does. If the server has a master key, the page asks for a key and keeps it
until the tab is closed.

## The way of a request

1. `accept` takes a connection. Its socket goes into the kernel's queue ([queue.blood](queue.blood)).
2. One of the quick threads, 10 or one for each processor, reads what's there. If that's a whole request which needs no waiting, as most
   searches and short lists of documents are, it answers at once ([serve.blood](serve.blood)).
3. What waits for a disk or another server, has a long body or asks for a list of more than 20 documents goes to one of 10 patient threads.
4. `App.answer` finds the place and the door ([routes.blood](routes.blood)), asks whether the key opens
   it, and goes to the page ([pages.blood](pages.blood)).
5. The body is checked against its form ([forms.blood](forms.blood), [check.blood](check.blood)). The
   first mistake, in Meilisearch's order, is the answer.

A search that runs alone may split its work among all processors. The more searches run, the fewer threads each gets, and
with as many as there are processors only its own: helpers would then keep the others waiting.

No thread waits for a client. A connection whose request hasn't all arrived, or that doesn't take its
answer, is set aside until its socket is ready again. The head of a request has 5 seconds to arrive,
then the answer is 408. Bodies and idle connections have all the time they need.

A request that makes a task is answered only once the task is safe on disk, but its thread doesn't wait for that. It
sets the answer aside and takes the next request, while one thread at a time waits for the disk and sends all
answers whose tasks are safe by then. So any number of uploads share a sync. If the disk refuses, the answer says so.

Chats have a thread each, up to 64 at once, since they wait for a model.

While all quick threads are busy, requests wait in their sockets. `--experimental-search-queue-size` limits how
many searches may: once there are more connections than searches may run and wait, the thread that closes late
connections reads what arrives and lines it up ([line.blood](line.blood)). When the turn of a search comes, it's refused with a
503 if it has waited for 5 seconds and there are still more than may wait, or if it has waited for more than
`--experimental-drop-search-after` seconds. So many clients with quick searches all get their answers.
With fewer connections it only looks every half second, for the time that they wait. While a quick thread is free and no
head of a request is awaited it sleeps, so a server at rest isn't woken at all.

## Bodies

Documents are checked while they arrive and written to a file as one JSON object per line
([upload.blood](upload.blood)). Memory for an upload grows with its longest
document, not with its size. gzip, deflate and zstd are
unpacked along the way, in steps of 1 MB ([source.blood](source.blood)). A Brotli body can only be unpacked
whole, so a large one waits in a file, and at most as many as there are processors, and never more than 4,
are unpacked at once. Any other JSON body is kept in memory.

## Memory

What can grow in a server, and what stops it. Files of the indexes are mapped: the system counts their pages too, but takes
them back when it needs room, so they aren't in here. *At once* is the number of searches that run at the same time, which is one
for each processor and at least 10 (`QUICK`), however many clients ask, and up to 10 more on the patient threads.

| What | At most | For each | Set by |
| --- | --- | --- | --- |
| Indexing and joins | 1 GiB, or a quarter of the memory there is if that's less: the machine's or the least limit of its groups (cgroup v1 or v2). Each time the system ends sic because memory ran out, it's started again with half of that, but at least 16 MiB, and the next start after a week without such an end gets twice as much again; a running server keeps what it has. Joins beside batches and small ones always take 16 MiB and aren't made smaller. If its group has `memory.oom.group`, the system ends the keeper too, and the next start has all of it again. So does systemd unless the unit has `OOMPolicy=continue`. A budget and no hard limit: the peak can be higher, see below | server | `--max-indexing-memory`, `usual_memory` in [tasks.blood](../tasks/tasks.blood), `working_memory` in [write.blood](../index/write.blood), `join_limit` in [merge.blood](../index/merge.blood) |
| An upload of documents | its longest document and some MB, the rest is a file | upload | `PIECE`, `STEP` and `WINDOW` in [upload.blood](upload.blood) and [source.blood](source.blood) |
| A Brotli body | the unpacked body plus a mapped file for large inputs, at most 4 at a time | server | `UNPACKED` in [serve.blood](serve.blood) |
| Any other JSON body | 100 MB, **with no limit for all together** | connection | `--http-payload-size-limit` |
| Answers that a client doesn't take | 1 MiB and one answer | connection | `MUCH` in [serve.blood](serve.blood) |
| Rows with a word in some fields | 4 MiB | search at once | `MOST_KEPT` in [kept.blood](../index/kept.blood) |
| Rows with a beginning of a word | 8 MiB in a segment | search at once | `MOST_HELD` in [postings.blood](../index/postings.blood) |
| Lists of a large beginning, laid out once for all searches | 128 MiB, but at most 1/8 of `--max-indexing-memory`. Without room a search goes on by itself | server | `COMMONS` in [commons.blood](../index/commons.blood) |
| Remembered words | 380 KB for each open index, and 16 MiB for all large ones together, but at most 1/16 of `--max-indexing-memory`. Without room for more they have one lock for all searches | server | `RECENT_BYTES`, `MANY_CUTS` and `REMEMBERED` in [recent.blood](../index/recent.blood) |
| Which documents a filter finds, if there are no words | 8 MB | search at once | `KEEP` in [find.blood](../filter/find.blood) |
| Which documents a filter finds, for words | 64 MiB for all searches, and 8 MiB for each even if others hold that. Beyond it they're worked out again | server | `REMEMBERED` in [find.blood](../filter/find.blood) |
| Tables to count facets | 4 bytes for each value of the fields asked for, **with no limit** | thread that counts | `Part.counts` in [facets.blood](../filter/facets.blood) |
| A long question | 60 bytes for each list and 5.4 MB for blocks | search at once | `HELD` in [long.blood](../bm25/long.blood) |
| Buffers left for the next search | 32 of each of two kinds, about 3 MB each, and no more than searches ran at once in the index | index | `MOST_SPARE`, `MOST_LINKED` and `MOST_OPENED` in [spare.blood](../index/spare.blood) |
| Open indexes | 64 | server | `OPEN` in [shelf.blood](../tasks/shelf.blood) |
| Models of documents | 256 MiB, but at most 1/16 of `--max-indexing-memory`. Those of a single index always stay | server | `MODELS` in [shelf.blood](../tasks/shelf.blood) |
| Remembered counts of filters | 4 MiB | server | `MOST` in [counted.blood](../filter/counted.blood) |
| Remembered numbers of facet values, and how often each is in removed rows | 32 MiB | server | `MOST_KEPT` in [numbered.blood](../filter/numbered.blood) |
| Remembered vectors of questions | none, unless asked for | embedder, 64 of them | `--experimental-embedding-cache-entries`, [recent.blood](recent.blood) |
| Vectors that a built-in model made again for `retrieveVectors` | 1,024, about 1.7 MB, and none until somebody asks | server | `MOST_KEPT` in [kept.blood](../embedders/kept.blood) |
| Tasks | about 80 bytes each, and some 200 for each batch, for 1,000,000 tasks | server | `max_tasks` in [tasks.blood](../tasks/tasks.blood) |
| Log lines that nobody takes | 64 MiB for the error output, 64 MiB for `/logs/stream` | server | `MOST` in [logs.blood](logs.blood) |
| Webhook requests waiting to be sent | 16 MiB | webhook | `MOST_WAITING` in [calls.blood](../tasks/calls.blood) |

Each completed batch gets a separate request with the URL and headers in use when queued. The waiting limit counts the URL, headers as JSON and uncompressed task lines. The request already being sent is separate. If the next batch would put that webhook over the limit, sic skips the whole new batch for that webhook, even if the batch alone is too large. The error log gives the number of tasks skipped and the total missed notifications across all webhooks since startup.

These limits come from the code. Measured on Linux with 12 processors, nightly.14, 29 December 2026: 100 clients that search
without a pause, in one to three common words of chosen fields, one run of 14 s a row with a million papers and 22 s with 10.3 million.
*Own* is the most memory that only the server has. *Mapped* are pages of the files shortly after the run, each counted once.

| Each search also asks for | 1M papers, own | mapped | 10.3M papers, own | mapped |
| --- | --- | --- | --- | --- |
| nothing | 99 MB | 371 MB | 128 MB | 453 MB |
| facets of a few values: type, year, language | 126 MB | 374 MB | 238 MB | 540 MB |
| facets of type, journal and author | 173 MB | 361 MB | 566 MB | 587 MB |
| these, distinct journals and a threshold | 197 MB | 202 MB | 397 MB | 594 MB |
| facets of the DOI, which hardly two papers share | 198 MB | 269 MB | 846 MB | 566 MB |

The rows were measured one after the other in the same server, so a later one includes what an earlier one left. More processors
mean more searches at once, and more memory. What threads have freed can stay with the server, so it may hold more than it uses.
That's also why indexing goes over its budget: a load of 10.3 million papers with the usual 1 GiB took up to 1,328 MB (nightly.12,
16 threads, one run).

Where Linux gives huge pages to all memory (`always` in `/sys/kernel/mm/transparent_hugepage/enabled`), a thread can take 2 MB more:
its stack of 28 KB gets a whole one. With `madvise` only programs that ask get any, and sic doesn't. Set it before sic starts:
`echo madvise | sudo tee /sys/kernel/mm/transparent_hugepage/enabled`. That's for all programs of the machine, until it's started again
([Linux tells more](https://docs.kernel.org/admin-guide/mm/transhuge.html)). Or take 2 MB for each thread off `--max-indexing-memory`.

## Adding things

- A route: a `Page`, a line in `all_places`, and an arm in `Call.turn`. Searches and most GET requests start on a quick thread.
  A page that finds out it has to wait fails with
  `sic.tasks.elsewhere()`, and a patient thread begins the request anew.
- A member of a body: a line in its form, at the place where Meilisearch has it. The order shows in the
  messages.
- An error: `sic.tasks.Error.new(code, message)`. Status, type and link come from the code.

## Checks

[conformance/README.md](../conformance/README.md) tells how to run them. [`conformance/server/compare.py`](../conformance/server/compare.py) sends good and
bad requests to Meilisearch and to sic and compares the answers. [`conformance/server/held.py`](../conformance/server/held.py) holds many slow clients and
sees whether others are still answered. What differs on purpose is in
[not-tested.md](../conformance/not-tested.md).
