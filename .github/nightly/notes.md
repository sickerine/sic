<!-- What nobody can tell from the commits. nightly.yml puts it into the notes of each nightly: of the first two parts
only the points that weren't there for the one before, of the others all. A point is one line that begins with "- ". -->

## What's new

- The first release of any kind, for anyone who wants to try sic without building it.
- Mended in 0.1.0-nightly.9: on a full disk a search could stop the server, and again after each start. On file systems that write every change to a new place, as btrfs and ZFS do, that may still happen.
- Small uploads end up packed as tightly as large ones since 0.1.0-nightly.8. 60,000 papers sent 100 at a time take 336 bytes each, once the server has had time to pack them, instead of 7,945.
- Documents with many fields are searched up to five times faster since 0.1.0-nightly.9.

## What got slower

## Known faults

- A file that was damaged on the disk isn't noticed by searches, only when it's joined with others, changed, or read through after a crash. That leaves out what was found right within the last hour. Until then documents can be missing or garbled in the answers without an error.
- Two answers aren't Meilisearch's yet: with `proximityPrecision` set to `byAttribute`, a search that repeats a word with and without a typo gets other scores, and an edit by function that changes no document leaves the index's `updatedAt` as it was.
- With `proximityPrecision` set to `byAttribute`, a search for a word that has synonyms can give a document too low a score. All nightlies so far have this.
- With a score threshold and a sort by distance as the first ranking rule, a search for one word that millions of documents have takes seconds. That's so since 0.1.0-nightly.4.
- TLS comes from a library that's unaudited and at an early stage. Put a proxy in front of anything that matters.
