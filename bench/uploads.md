# What is safe on the disk when an upload is answered

A server that answers an upload with "accepted" can mean two things: that it has the documents, or that they would still be there after the power fails. For the second they have to be written to the disk, which Linux only promises after `fsync`, `fdatasync` or one of their kind. Until then they can be in the computer's memory alone, for half a minute or so.

| | before it answers, safe on the disk are |
|---|---|
| sic 0.1.0-nightly.10 | the documents, the folder they're in, and the note of the task |
| Meilisearch 1.60.1 | the note of the task, but **not the documents** |

So if the power fails in the moments after an answer, Meilisearch can know of an upload whose documents are gone. They're safe once the upload has been taken into the index, which is written with `fdatasync`. We have seen the calls below, but we haven't cut the power to see it happen. If only the program dies, and not the computer, nothing is lost: what it has written stays with Linux. Meilisearch has no setting for this that we know of.

## How to see it

[engines/synced.sh](engines/synced.sh) starts a server under `strace`, sends it ten uploads of 100 documents, one after another, and prints the calls that make a file safe, those that make or rename the file of an upload, and the answers:

```sh
bench/engines/synced.sh ./meilisearch papers.ndjson
bench/engines/synced.sh ./sic papers.ndjson
```

It asks `strace` for `openat`, `rename`, `renameat`, `renameat2`, `link`, `linkat`, `fsync`, `fdatasync`, `msync`, `sync`, `syncfs`, `sync_file_range`, `io_uring_enter`, `write`, `writev`, `sendto` and `sendmsg`, of all threads. Those are all the ways we know of to make a file safe, except to open it with `O_SYNC` or `O_DSYNC`, which would show in `openat`.

### Meilisearch 1.60.1

The third of the ten uploads, 29 December 2026, with the numbers of the threads left out:

```
1798531108.264604 openat("data/update_files/.tmpSUgazm", O_RDWR|O_CREAT|O_EXCL|O_CLOEXEC, 0600) = 74<data/update_files/.tmpSUgazm>
1798531108.274345 renameat("data/update_files/.tmpSUgazm", "data/update_files/605468c3-d9da-40b4-b649-6df221f5d6e0") = 0
1798531108.275706 fdatasync(16<data/tasks/data.mdb>) = 0
1798531108.289820 sendto(71<socket>, "HTTP/1.1 202 Accepted\r\nc"..., 323, MSG_NOSIGNAL, NULL, 0) = 323
```

The documents go into a file in `update_files`, which gets its name when it's complete. The only file made safe before the answer is `tasks/data.mdb`, the list of tasks. In all ten uploads there isn't one `fsync` or `fdatasync` of a file in `update_files` or of that folder, before the answer or after it.

### sic 0.1.0-nightly.10

The first of its ten, the same day:

```
1798531112.769120 fsync(14<data/files/0>) = 0
1798531112.776817 fsync(14<data/files>) = 0
1798531112.793735 fdatasync(10<data/log> <unfinished ...>
1798531112.797487 <... fdatasync resumed>) = 0
1798531112.798078 sendto(13<socket>, "HTTP/1.1 202 Accepted\r\nc"..., 322, MSG_DONTWAIT|MSG_NOSIGNAL, NULL, 0) = 322
```

The file with the documents, its folder and the log with the task come first, then the answer. All ten went like that.

### Elasticsearch 9.5.5

Not watched. By itself it has `index.translog.durability: request`, with which it writes each upload to the disk before it answers, [as its manual says](https://www.elastic.co/docs/reference/elasticsearch/index-settings/translog). With `async`, which [some of our loads used](elasticsearch.md#settings-that-arent-elasticsearchs-own), it does so only every five seconds.
