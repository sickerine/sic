# Tasks, indexes, settings and keys

Everything between the routes in `server` and a single index in `index`. Use
`Dep { name: "sic.tasks" }`. [tasks.blood](tasks.blood) defines the types passed between packages, and
the signatures below are the contract for callers.

Whatever a route answers with is given as finished JSON text, in Meilisearch's order of fields. Every
failure is a `sic.tasks.Error`, with Meilisearch's code and message. `e.status()` is the HTTP status,
`e.json()` the body.

## Lifetime

```blood
let e = sic.tasks.Engine.open(sic.tasks.Options { dir: "data", master_key: .Some(key) })?
defer sic.tasks.Engine.close(move e)
```

- `Engine.open(o: Options) -> Engine`: opens or creates the directory, after importing `o.dump` or
  `o.snapshot` if given. Needs `Fs`, `Clock`, `Random`, `Tasks`.
- `Engine.open_with(o, next)` also takes successive checked parts of a slice before it publishes the database.
  When starting with `o.snapshot` and `o.slice`, return `.Ok(.Some(SlicePart { path, first, lines }))` per part, then `.Ok(.None)`.
  Use one object per line, with a final newline. An error aborts the whole import. The source files remain with the caller.
- `e.share() -> Engine` for another thread, `Engine.close(move e)` once per handle.
- `e.work(room: (u64) -> bool)` does the tasks and returns after `e.stop()`. Call it once, on a thread of its own with its
  own handle. It needs `Net` and `std.Log` as well. `room` tells whether the disk has room for so many bytes, for which there's
  `e.has_room(bytes)`. If there's none for a merge, a smaller one is made, and if there's none for any, it's tried again every minute.
  So is one that ran out of room because somebody else took it meanwhile. The log says so once, and again when another size is needed.
  After a no `has_room` remembers how much there was until the next batch, for a minute at most: on ext4 a no takes all the room for a moment.
  So the file of an upload is written with `write_patiently`, which tries once more, or an upload would fail that comes just then.
- `e.save_aside()` writes snapshots and dumps on its own thread. It needs `Fs`, `Clock`, `Tasks` and `std.os.Libc`.
  It first waits for the task log to record and sync the attempt. If that fails, the task stays enqueued,
  its error explains the delay and the worker can take uploads while it waits at least a second to retry.
  The batch worker takes a copy of the log and links the files in `scratch/saving` before it starts the next batch.
  Until the archive is finished, a merge or deletion may leave the old files taking space there. If an upload runs out
  of space and removing those files or the unfinished archive would cover the failed write, the backup fails and
  the upload tries again. On a disk without links, the batch worker copies the files before letting uploads through.
- `e.stop()` gives up the current batches, which are done again after the next start.

No call waits for a task, and the workers and `Engine.open` need `Tasks`. Reads take a lock only long
enough to find the index or the task. `authorize` looks a key up in memory.

## Requests that become tasks

- `e.enqueue(w: Work, metadata: Option<str>, documents: [u8] = []) -> str`: the body of the 202 answer. `documents` has
  what's in the file of `w` if that's little. When it returns, the
  task is on disk. Requests arriving at the same time share one sync.
- `e.propose(w, metadata, documents) -> (Pledge, str)` and `e.confirm(p: Pledge)` are its two halves. Between them the task is
  written down but may be lost, so the answer has to wait for `confirm`, which can come from another thread. It fails if the
  disk refused this task, whatever became of others. A task that nobody confirms is done nevertheless if it isn't lost.
- `e.new_file() -> str`: a path for a body of documents. Write one JSON object per line, then pass the
  path and the count in `Work.Add`; the file belongs to the engine from there on. Remove it if the
  request turns out bad. Leftovers go at the next start.
- `e.cancel(query: Query, text: str, a: Access) -> str` and `e.forget(query: Query, text: str, a: Access) -> str`
  for `POST /tasks/cancel` and `DELETE /tasks`, with the query string as it was sent, from its `?` on.
  Whether there's a filter at all is for the caller to see: `uids=*` is one.

`Work` holds what's left after validation of the request. What Meilisearch only finds out in the task
(a missing index, a bad primary key, embedders it can't use), the task finds out here too.

## Tasks and batches

- `e.tasks(query: Query, a: Access) -> str`, `e.task(uid: u32, a: Access) -> str`
- `e.batches(query: Query, a: Access) -> str`, `e.batch(uid: u32, a: Access) -> str`
- `e.task_documents(uid: u32, a: Access) -> std.bytes.Bytes`: the documents of a task, for
  `GET /tasks/{uid}/documents`
- `e.metrics() -> Metrics`: tasks per status, kind and index, for `/metrics`
- `e.changes(after: u64, wait: u64) -> Changes { at: u64, uids: Vec<u32> }`: the tasks whose status changed
  after a point, waiting up to `wait` milliseconds for the first. Start from `at` of the last answer, or
  from `e.changes(0xffff_ffff_ffff_ffff, 0).at`.
- `e.compact() -> str` for `POST /tasks/compact`. There's no need to restart after it, so the answer
  doesn't ask for that.

## Indexes

- `e.indexes(offset: u64, limit: u64, a: Access) -> str`, `e.index(uid: str) -> str`
- `e.stats(a: Access, human: bool, parts: bool) -> str`, `e.index_stats(uid: str, human: bool, parts: bool) -> str`, where `human`
  stands for `sizeFormat=human` and `parts` for `showInternalDatabaseSizes=true`. For one index `parts` also gives
  `segmentsToMerge`, the bytes that are merged next, without those of small indexes that only wait for a long pause to be put into one
  segment. `isIndexing` doesn't tell about merging, as in Meilisearch.
- `e.settings(uid: str) -> std.json.Value`: all of them, with defaults and hidden secrets, in the order
  of `GET /indexes/{uid}/settings`, without those of features that are off. A sub-route answers with one
  member.
- `e.read(uid: str, known: Option<u64> = .None, settings: bool = true) -> Reader`: for searching and for reading documents.
  `Reader { snapshot: sic.index.Snapshot, settings: std.json.Value }`, with secrets this time, as they
  were when that snapshot was committed, or `null` if their version is `known` or they aren't wanted. End it with `Reader.close(move r)`.

## Keys

- `e.authorize(token: Option<str>, action: str, index: Option<str>) -> Access` fails with the error
  to answer. Actions go by their API names, such as `documents.add`. `index` is the one in the path, if
  there is one.
- `a.allows(index: str) -> bool` and `a.filter(index: str) -> Option<std.json.Value>`, the filter a
  tenant token adds to searches. `a.creates` tells whether documents may create an index.
- `e.keys(offset: u64, limit: u64) -> str`, `e.key(name: str) -> str` by uid or by key
- `e.add_key(new: NewKey) -> str`, `e.rename_key(name: str, names: KeyNames) -> str`, `e.drop_key(name: str)`

## The rest

- `e.features() -> Features`, `e.set_features(f: Features)`, and `f.json() -> std.json.Value` for the answer
- `e.webhooks() -> str`, `e.webhook(uid: str) -> str`, `e.add_webhook(body: std.json.Value) -> str`,
  `e.change_webhook(uid: str, body: std.json.Value) -> str`, `e.drop_webhook(uid: str)`. The body is the
  request's, after its types were checked.
- `e.rules() -> Vec<std.json.Value>`: the dynamic search rules, most recently changed first. Changes are
  tasks.
- `e.chat(workspace: str) -> Option<std.json.Value>`, `e.chats() -> Vec<str>`,
  `e.set_chat(workspace: str, settings: Option<std.json.Value>)`

## Files

| In the directory | |
|---|---|
| `VERSION` | how the files are written, as `sic` and a number. A start refuses a higher one than it knows, and changes nothing |
| `log` | the tasks, batches and everything that isn't in an index, and how often a batch was begun in vain, see [log.blood](log.blood) and [ledger.blood](ledger.blood), and small commits of the indexes, see [commits.blood](commits.blood). It's written anew once more than half of it and 16 MB are over, or 256 KB after five seconds in which nothing came. |
| `log.rows` | an optional copy of the catalog, task and batch rows, and places in the log, see [restart.blood](restart.blood). It may be removed while the server is stopped. Then the next start reads the log from the beginning |
| `indexes/N` | an index each, see `sic.index`. Without the log it may lack its last commits |
| `files/N` | the documents of a task that isn't done, packed above 1 MiB if received compressed or if JSON lines arrived while another upload waited |
| `models` | what `huggingFace` embedders run |
| `attempt` | how far the log was safe about a second ago, and which files may be damaged, and whether the server was stopped in a pause, see [attempt.blood](attempt.blood). After any other end, indexes that have commits in the log get the files of those written again when they're opened, up to 4 MB each. It may be lost when the machine stops, and a hash tells if it's garbled |
| `log.new` | the next log while it's written. Then the two files swap their names, and this one is the log before, up to 64 MB. While tasks keep coming the next log goes into it again, so that its blocks don't have to be written with zeros first. It's removed when the disk is full, at a start, and after five seconds in which nothing came. Then `log` gives back the room that it doesn't need either |
| `scratch`, `attempt.new` | temporary files for imports, edits and backups. The empty scratch directory can stay |
| `importing` | there while a start makes all this from a dump or a snapshot, so that the next one begins anew if that was cut short, or refuses to start if it isn't told to import |

Only the log is synced for a small task: once when it's enqueued, with its documents if they are at most 1 MiB, and once
when its batch ends, with what the index committed if that's at most 1 MiB. New values for a few fields of documents, under
128 bytes each on average, are packed from 1 KB on if that saves an eighth, whole documents aren't. A join goes there only
up to 256 KiB, as the log would grow with the same records again and again. At most 64 MiB of documents, packed ones as they
are, wait in the log for their batch, and those that come then are files, so that the log stays small however much is sent.
After a start, whatever the disk lacks is written again from the log. Larger documents and commits are files that are synced
themselves before the log names them.

The log always keeps some room for the ends of batches, which a commit may not use up. If a full disk leaves no more than
that, the files of the commit are synced where they are and the log only gets the manifest. If that's still too much, which it can be with
hundreds of kilobytes of settings, nothing of the batch stays and its tasks fail with `no_space_left_on_device`. So
the deletion of an index behind it, which makes room, gets its turn.

What was never synced may be gone or in pieces after a crash, and a start cuts it off the log. After a sync a small record
says up to where the log is safe, or one of the next does if others are waiting for the disk. If a start finds something
before such a point that can't be read, or an index that the log doesn't know, or no log beside indexes and files, it fails,
says which file and byte, and changes nothing. So the log also has the number of an index before its folder is made. An
index is only ever removed because a log with all of this says that it was deleted, or that its first batch never ended.
`attempt` tells each start up to where the log was safe about a second before the end, so a log that was cut short before that,
or is an old copy, is refused too. What was cut behind that, or without `attempt`, can't be told from what never
was. An index that lost its manifest or folder fails by itself: every request and task for it, until it's deleted.

For many small indexes, the thread that notes the length also reads newly synced batches and appends their rows
to `log.rows`. Once the log has reached 4 MiB, it does so after another 16 MiB or 256 tasks, whichever comes
first, and in the first pause. No task waits for it and the server can stop in the middle. The last two places to start replay
are in `attempt`, each with the mark of the log, the hash of the last frame and the hash of the rows so far.
A start checks the log first, then the rows. If the newest piece was torn, it tries the one before. Otherwise,
without matching rows, it reads the whole log. A rewrite clears these places before it replaces the log.
After a swap, a deletion, a change of counts alone or a correction to a batch, no more pieces are saved until
the next rewrite. A start replays that part of the log as usual.

Records shared by indexes are checked at startup. Each index checks its own records before opening, and a request
for task or batch details checks the frame it reads. A damaged frame gives the same file and byte as at a start
without the copy. A piece with more than 512 KiB to check for one index stays in the log alone.

When a sync fails, the system may drop what it was to write and call the next sync a success. So nothing is synced twice:
what wasn't safe yet is written again first, the log from memory, and the small commits of an index from the log. If that
fails too, new tasks and changes are refused until it succeeds, and searches go on. If a start finds a batch that the disk
won't confirm, reading tasks, batches or metrics returns `io_error` until the log is safe. The worker tries again even
when the queue is empty. A request that was refused because its own sync failed may be done nevertheless.

`Options.broke_down` tells a start that the last run ended by itself. A task that was there twice when that happened fails.
The indexes that were open then are read through and compared with their checksums, see [doubts.blood](doubts.blood). A file
that was found right isn't read again for an hour, so damage that comes after that is noticed by the next merge, after an hour or
after a restart of the machine. Searches compare nothing. If the server breaks down again before that reading is over, whoever
wants the index waits for it, and so do the tasks behind one for that index, also those of other indexes. What's open is noted
through a mapping, so on file systems that write every change to a new place, as btrfs and ZFS do, a full disk may end the server.

## Learning between tasks

An index learns how to pack its documents once no task has come for two seconds. If tasks keep coming, it tries in a shorter
pause as soon as it has waited for four seconds in vain, in all pauses since together. A task that comes then waits until
learning is given up, about ten milliseconds, and the next try needs a pause twice as long as all that was given up. So changes
that come steadily aren't held up again and again. An index that takes longer to learn than the pauses between them does so when
they stop, and its segments are merged meanwhile.

A load may bring no pauses at all. An index that has nine times as many documents as when it last learned then learns between two
large tasks, which can take ten seconds. It only does so after one that made it grow, by at least half as many documents as the task wrote.
Up to 100,000 documents are then written anew with what it has learned, all in one segment. If uploads wait, up to two more
batches of them can go first, using the new model. They must be for that index and fit within the 100,000 even if all their
documents are new. Other tasks and the end of the queue bring the join forward. The usual limit on small segments still applies.
Changes to documents that are there, such as prices, don't wait for it, unless the index has been due for an hour without a pause that
was long enough. Then it learns once between two tasks, whatever they are. Searches go on meanwhile, and new tasks are taken and wait.
After such a stop no index learns between tasks for ten times as long as it took. If learning fails, the next try is an hour
later. The hour begins anew when the server starts. If the server went down by itself while an index learned, it was perhaps short
of memory. Then that index doesn't learn again until somebody starts the server, or it might go down every hour. After three such
ends in a row a start doesn't help either, until the file `joining` in the index's folder is removed.

## Webhooks and exports

`e.call_webhooks()` sends what finished batches have to tell and returns after `e.stop()`. Call it on `CALLERS` threads of its
own, each of which sends one request at a time. One that doesn't answer keeps no other webhook waiting. An export is a task like others, see [exports.blood](exports.blood).

## Checks

They need a Meilisearch 1.60.2. Every one takes `--seed` and prints what differs.

- `conformance/tasks/both.py MEILISEARCH SIC`: random tasks, with everything that comes of them. `--vectors`, `--dumps` and `--kill` add those.
- `conformance/tasks/keys.py MEILISEARCH SIC`: what keys and tenant tokens may do.
- `conformance/tasks/doors.py MEILISEARCH SIC`: who is let in where, for every route and a key for every action. Those that sic lets in and Meilisearch doesn't come first.
- `conformance/tasks/crash.py SIC`: kills during long tasks, exports, dumps, snapshots and starts from them.
- `conformance/tasks/full.py SIC FILE --disk FOLDER`: a small disk that runs full at every stage of the work, and what goes on when there's room again.
- `conformance/tasks/crash_large.py SIC FILE...`: kills while a large index loads, learns, joins and changes.
- `conformance/tasks/stopped.py SIC WORK`: streams small changes with settings, dumps and snapshots, ends the server by kills, power cuts and bad disks, and compares it with a plain copy of what it accepted. `--ways` picks the ends. Power cuts and full disks need root.
- `conformance/tasks/moving.py MEILISEARCH SIC FILE...`: moves a large Meilisearch over with a dump and compares everything.
- `conformance/tasks/everything.py MEILISEARCH SIC`: moves a Meilisearch that uses every feature over and back again, and compares everything. `--searches` says how many.
- `conformance/tasks/halfway.py MEILISEARCH SIC DUMP`: starts from a dump that's cut off or changed, on a disk that's too small (`--disk FOLDER`), and from the same dump twice.
- `conformance/tasks/scripts.py MEILISEARCH SIC`: functions that edit documents.

`bench/tasks.py SERVER...` measures tasks a second, how long one document takes, and starts.

`bench/moving.py MEILISEARCH SIC DATA DUMP` measures how long a dump takes to load, beside sending the same documents.
