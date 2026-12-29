<!-- What nobody can tell from the commits. nightly.yml puts it into the notes of each nightly: of the first two parts
only the points that weren't there for the one before, of the others all. A point is one line that begins with "- ". -->

## What's new

- The first release of any kind, for anyone who wants to try sic without building it.

## What got slower

## Known faults

- A file that was damaged on the disk isn't noticed by searches, only when it's joined with others, changed, or opened after a crash. Until then documents can be missing or garbled in the answers without an error.
- Two answers aren't Meilisearch's yet: with `proximityPrecision` set to `byAttribute`, a search that repeats a word with and without a typo gets other scores, and an edit by function that changes no document leaves the index's `updatedAt` as it was.
- TLS comes from a library that's unaudited and at an early stage. Put a proxy in front of anything that matters.
