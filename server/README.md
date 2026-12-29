# HTTP and the command line

The program people run. It reads the options, takes requests, checks them the way Meilisearch does, and
hands them to [`tasks`](../tasks/README.md) or, for searches, to `rank`, `filter`, `format` and `vector`.
Nothing depends on this package, so it has no interface other than HTTP.

    sh version.sh -- blood build --release sic.server.main -o sic
    ./sic --db-path data --http-addr 127.0.0.1:7700

## Starting

The options, their variables and the configuration file are Meilisearch's, and so are the rules for the master key, the
messages and the exit codes. `--help` lists what each option does. These are different:

| Option | In sic |
| --- | --- |
| `--upgrade-db` | does nothing: sic opens the data of its older versions as it is |
| `--experimental-reduce-indexing-memory-usage` | does nothing: use `--max-indexing-memory` |
| `--no-analytics` | does nothing: sic never sends any |
| `--ssl-cert-path`, `--ssl-key-path` | turn on HTTPS, with TLS 1.3 only, see [below](#https) |
| `--ssl-resumption`, `--ssl-tickets`, `--ssl-ocsp-path` | do nothing: each connection agrees on its encryption anew |
| `--ssl-auth-path`, `--ssl-require-auth` | sic can't check who a client is by its certificate, and refuses to start with them |
| `--s3-…`, `--experimental-s3-…` | aren't there yet, and sic refuses to start with them |

What does nothing is named at the start if it was given, except `--no-analytics`, and so is every variable that begins with
`MEILI_` and isn't known. [options.blood](options.blood) has them all,
[config.blood](config.blood) reads the file, and [greeting.blood](greeting.blood) has the text at the start.

The log goes to the standard error output, a line for each request and each batch of tasks, in Meilisearch's words
([logs.blood](logs.blood)). Threads that answer only leave the head of the request and how it went in memory. The
first one wakes a thread, which gathers for 50 ms, makes the lines and writes them all at once, so that a server at rest
does nothing. `--log-level OFF` turns it off.

## Memory

What's given back to the system, and when:

- What's free inside the heaps, and what searches keep for the next ones, once there was nothing to do for two seconds
  ([rest.blood](rest.blood)). glibc has up to eight heaps for each processor, and what's free at the end of each stays there.
- The buffers a thread has for requests and answers, if they're over 1 MB, once it had nothing to do for 1.5 seconds.

## HTTPS

    sic-server --ssl-cert-path chain.pem --ssl-key-path key.pem

The first file has the server's certificate and then those of its issuers, each followed by its own issuer, in PEM. Keys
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
   searches are, it answers at once ([serve.blood](serve.blood)).
3. What waits for a disk or another server, or has a long body, goes to one of 10 patient threads. So does the first question
   (`/ask`) to an index of an older version, for which the lengths of the records have to be made.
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

## Adding things

- A route: a `Page`, a line in `all_places`, and an arm in `App.answer`. Set `quick` only if it never waits
  for a disk, the network or a task. A page that finds out too late that it has to wait fails with
  `elsewhere()`, and a patient thread begins the request anew.
- A member of a body: a line in its form, at the place where Meilisearch has it. The order shows in the
  messages.
- An error: `sic.tasks.Error.new(code, message)`. Status, type and link come from the code.

## Checks

[conformance/README.md](../conformance/README.md) tells how to run them. `server/compare.py` sends good and
bad requests to Meilisearch and to sic and compares the answers. `server/held.py` holds many slow clients and
sees whether others are still answered. What differs on purpose is in
[not-tested.md](../conformance/not-tested.md).
