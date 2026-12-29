<!-- What nobody can tell from the commits. nightly.yml puts it into the notes of each nightly: of the first two parts
only the points that weren't there for the one before, of the others all. A point is one line that begins with "- ". -->

## What's new

- The first release of any kind, for anyone who wants to try sic without building it.
- Mended in 0.1.0-nightly.9: on a full disk a search could stop the server, and again after each start. On file systems that write every change to a new place, as btrfs and ZFS do, that may still happen.
- Small uploads end up packed as tightly as large ones since 0.1.0-nightly.8. 60,000 papers sent 100 at a time take 336 bytes each, once the server has had time to pack them, instead of 7,945.
- Documents with many fields are searched up to five times faster since 0.1.0-nightly.9.
- Mended in 0.1.0-nightly.13: if the server was killed and started again, and the power went soon after, a document could be lost although its upload had been accepted (202). In a test that simulated this 64 times, 0.1.0-nightly.12 lost a document in 17 of them, and 0.1.0-nightly.13 in none. Earlier nightlies start the same way as 0.1.0-nightly.12.
- Mended in 0.1.0-nightly.15: `_geoRadius` could miss documents whose longitude is outside -180 to 180 or whose latitude is outside -90 to 90, and a sort by distance could leave them off the first page.
- Mended in 0.1.0-nightly.15: if the disk reported an error although it had written the end of a batch, and refused to have it erased as well, that end could stay in the log behind later records. If their lengths happened to match, the next start read it, and tasks could say `succeeded` while their documents were missing. Now the next write to the log clears it. We found this by reading and haven't seen it happen.
- Uploads of a few thousand short records can be searched sooner since 0.1.0-nightly.18: 5,000 film titles after 34 ms instead of 69, and 10,000 after 56 ms instead of 86. Of the older nightlies, 0.1.0-nightly.16 and later ones open what this one has written. We haven't tried earlier ones.
- Mended in 0.1.0-nightly.18: with a score threshold and a sort by distance as the first ranking rule, a search for a word that very many documents have was slow, and `searchCutoffMs` didn't stop it in time. Among 10.3 million documents, 6.2 million of them with the word, it takes 0.23 seconds instead of 11.2. That was so since 0.1.0-nightly.4.
- Mended in 0.1.0-nightly.18: a power cut could lose a confirmed document if its index had been closed and opened again before its last save was safe on the disk. That could happen with more than 64 indexes in use, for example. All earlier nightlies have this. We found this by reading and in a simulated power cut, and haven't seen it happen.
- Mended in 0.1.0-nightly.19: in rare cases a search with `distinct` and one searched field gave a hit another score than Meilisearch does, and so another order, another document of a value, or a hit too few. We only saw it in small indexes whose words are parts, joins or misspellings of each other, as `red`, `map` and `redmap` are.

## What got slower

- Such uploads go through the log first since 0.1.0-nightly.18, and so are written twice: sending the same 5,000 film titles again writes 0.43 MB instead of 0.21. The log can grow to about 19 MB while uploads keep coming, where it stayed under 2 MB. About five seconds after the last upload it's small again.

## Known faults

- A file that was damaged on the disk isn't noticed by searches, only when it's joined with others, changed, or read through after a crash. That leaves out what was found right within the last hour. Until then documents can be missing or garbled in the answers without an error.
- If the disk reports an error although it wrote the end of a batch, refuses to have it erased as well, and the server ends before it could write anything else to its log, tasks can say `succeeded` after the next start while their documents are missing. We found this by reading and haven't seen it happen.
- Two answers aren't Meilisearch's yet: with `proximityPrecision` set to `byAttribute`, a search that repeats a word with and without a typo gets other scores, and an edit by function that changes no document leaves the index's `updatedAt` as it was.
- With `proximityPrecision` set to `byAttribute`, a search for a word that has synonyms can give a document too low a score. All nightlies so far have this.
- Where places are less than two metres apart, hits sorted by distance can be in a slightly wrong order, or the last ones on a page can be others, if ranking rules come before the sort. All nightlies so far have this.
- In rare cases a hit gets another score than in Meilisearch, and so another place, when the last word of a search begins 100 words or more and one before it is also found split in two, as `based at` finds `base d`. We've seen it with `distinct` or `rankingScoreThreshold` where the ranking rules have `proximity` but not `typo`, and with the usual rules where more than a thousand documents tie. Earlier nightlies have it too.
- When a word of the search is written in two parts in many documents, as `base d` is for `based`, those documents can get too high a score, and with the ranking rules in another order than usual they can also come too early. We've seen it with 1,500 documents of the same text. With one of each, it happened up to 0.1.0-nightly.15 and doesn't since 0.1.0-nightly.19.
- In rare cases a search with `distinct`, `rankingScoreThreshold` and numbered pages (`page` or `hitsPerPage`) says there are more hits than there are, because it counts two documents with the same value. `totalHits`, `totalPages` and the facet counts can then be too high, and the last page empty. The hits themselves are right. We've seen it in 3 of about 90,000 random searches, in small indexes whose words are joins and misspellings of each other. All nightlies we looked at have this, from the first one on.
- TLS comes from a library that's unaudited and at an early stage. Put a proxy in front of anything that matters.
