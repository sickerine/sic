<!-- What nobody can tell from the commits. nightly.yml puts it into the notes of each nightly: of the first two parts
only the points that weren't there for the one before, of the others all. A point is one line that begins with "- ". -->

## What's new

- The first release of any kind, for anyone who wants to try sic without building it.

## What got slower

## Known faults

- A file that was damaged on the disk isn't noticed by searches, only when it's joined with others, changed, or read through after a crash. That leaves out what was found right within the last hour. Until then documents can be missing or garbled in the answers without an error.
- Two answers aren't Meilisearch's yet: with `proximityPrecision` set to `byAttribute`, a search that repeats a word with and without a typo gets other scores, and an edit by function that changes no document leaves the index's `updatedAt` as it was.
- On a full disk a search can stop the server, and again after each start, until there's room. All nightlies so far have this.
- With `proximityPrecision` set to `byAttribute`, a search for a word that has synonyms can give a document too low a score. All nightlies so far have this.
- With a score threshold and a sort by distance as the first ranking rule, a search for one word that millions of documents have takes seconds. That's so since 0.1.0-nightly.4.
- TLS comes from a library that's unaudited and at an early stage. Put a proxy in front of anything that matters.
