# Keyword ranking

For default keyword or placeholder search without sort or distinct, call
`sic.rank.plain(snapshot, query)`. Read each hit with `snapshot.document(hit.doc)`.
`sic.rank.Settings.of(snapshot)` resolves searchable attributes and the index text settings.
The wildcard gives all fields equal priority. A named parent gives all its descendants
the same priority.

Call `sic.rank.search(source, settings, query)` with a validated query. The source borrows
one snapshot. Field numbers in `Settings.fields` are in searchable priority order.
`Query.fields` restricts matching without renumbering fields. Sort rules use the validated
`field:asc`, `field:desc` or geo expression. The source compares that column in the requested
direction and returns normalized distinct keys for a document. Missing values have no keys.

The answer carries internal numbers and component ranks. For a rule with rank r and maximum m,
the contribution to the global rank so far is (previous rank − 1) × m + r. Divide only at the
end by the product of the maxima. The response combines attributeRank with wordPosition for
the unified attribute rule and exactness with exactWords for noExactMatch.

## When documents influence each other

A rule assigns each document the cheapest path it satisfies, breaking ties by graph traversal
order. The next rule sees the **union of the paths that won at least once in this bucket**.
It may use another document's path. A path that tied everywhere and never won disappears.

For example, search for `sun flower ` with words, attributeRank, typo, proximity and exactness.
A document with title “sunflower” and body “sun flower” scores 2/3 alone. Add one document with
only “sunflower” in its title. The joined spelling now wins for that document and both can use
it for attributeRank. The first document now scores 289/324. This happens in Meilisearch 1.60.1
even though its dictionary and the first document have not changed.

When a prefix of up to four bytes has at least 100 spellings, its
index entry uses the literal word as its key. Even after exactWords
keeps only that word, later rules can still use positions and fields
from the prefix entry. Less frequent prefixes lose their extensions.

There is also a bucket effect for a phrase followed by a frequent prefix.
Meilisearch checks whether the phrase occurs in the bucket before looking
up its last word next to the prefix. The lookup covers the whole bucket.
For example, “america in town” can let “american hills far away in india”
score the pair “in india” when searching for `americain in`.

`Source.union(words, window)` supplies the live document numbers of the union, in
ascending order. Use `snapshot.union(words).window(snapshot, window).docs` with a cursor
reused for consecutive windows. Frequency and split decisions are made before ranking.
The scorer chooses a necessary spelling list for each path and reads their union. Small
ties stay in memory. For larger ties it keeps one successful path per distinct condition
sequence and reads the postings again, using the earlier costs to recognize the tie.

Call `hit.details_json(settings) { rule, representative => ... }` to obtain the score detail object. The
callback returns the JSON fields after `order` for a sort rule, e.g. `"value":42`. A geo
rule also needs `distance`. Use the representative document for its value and distance.
`Source.distance` returns metres to millimetre precision, or None for a missing point. A rule's key is the supplied expression, so pass the canonical
spelling when validating the sort.

Build the splitter once with `settings.splitter()` and return a view from `Source.splitter`.
Document indexing and queries must use the same dictionary, stop words and separators.
For settings supplied as strings, use `Synonym.new(splitter, key, replacements)` to get
normalized word sequences. `Query.locales` accepts language codes checked by the caller.

For a snapshot, `Reader<C>` implements `Source`. Implement `Columns` on C for the sort
order, distance and distinct keys. The reader borrows the snapshot, splitter and C.
Use the same snapshot when interpreting the internal document numbers.

```blood
let reader: sic.rank.Reader<MyColumns> = sic.rank.Reader { snapshot, tokenizer, columns }
let answer = sic.rank.search(reader, settings, query)
```

If the snapshot isn't in memory, `ahead(source, settings, query)` tells what the search will read after the lists
of its words. It intersects those first: if the words as written settle the page, no edits or splits are
looked up, and requesting them would only delay the rest.

For a sequence of related queries over the same snapshot, `batch(source, settings, queries)`
carries the preceding query's derivations forward for unchanged words and joins. It expands
the final word again when it becomes a completed word. Attribute precision disables reuse
because the pairs examined while splitting words affect later proximity costs.
With attribute precision, Meilisearch caches each directed pair in the first
bucket that asks for it. A split lookup can populate that cache for the whole
index. For example, search for `red fox fox ` with wordPosition then proximity.
If the two titles are `red fox fox blue` and `other red fox`, both satisfy the
single words. The last strategy skips the later join and the second title
gets 4/7 for proximity. Adding `red deer` leaves a candidate to try the
join on, so the same second title gets 7/7.

Set `Settings.cutoff_ms` for a search cutoff. A federation supplies the same
`Query.started` time in monotonic nanoseconds for every search of one index.
Separate searches start their own clocks. On expiry before a rule the remaining
documents in that bucket keep internal number order, the details end in `skipped` and
`Answer.degraded` is true. The threshold still applies to that partial score.
If time runs out during a ranking pass, its partial order is discarded and the
page falls back to internal number order with a skipped score. In both the
bitmap and document searches, counting still covers the requested
total and all facet members. When trailing words are optional, every matching
path begins with a term at word zero, including joins. Their union already
determines membership after the cutoff.

Implement `Columns.allows(c, snapshot, w, mut bits)` with a prepared filter. Return false
to skip the window. Return true with no bits to allow every live document, or supply 1,024
u64 words with the low bit of the first word corresponding to `w.start`. A filter can use
`finder.find(snapshot, w, mut room, mut bits)` directly.

For facet counts use `sic.rank.matching(reader, settings, q) { w, docs => ... }` in place of
`search`. It returns the same answer and calls the supplied function once per window with
the matching global document numbers in order, before pagination and the maxTotalHits cap.
The matching set reflects threshold and distinct exclusions made by ranking. With those
options the scorer reads the candidates again after ranking to recover this set.

For highlighting and cropping, `terms(source, settings, q, lacking)` returns positive query
terms and overlapping two- and three-word joins. Positions include the last word.
A missing word inside a phrase marks a stop word. The formatter tries phrases
first and then gives complete words priority over prefixes. Dropping terms while
ranking does not remove them from the formatter's input.

Meilisearch marks words with typos only for terms whose typos the search looked for. With the
strategy `last` that ends at the first word that no document has together with all words before
it, so `lacking(source, settings, q, answer)` reads from the hits how many words the best
document lacks and how many the last one does. It costs nothing on the first page, and one more
search on a later page whose hits all lack words. A join isn't searched for typos either if the
page was full before the search got to it, or if no document was left there that it hadn't found
yet. `terms` finds out which documents these are, so its source needs the filter of the search;
only the few joins that have typos need that, and what each word is in is
read once a window for all of these questions. With the words of the page that is to be marked, which
the server gives if they're at most 64 KB, `terms` only looks up typos and cuts of terms that have one
there, and takes a document with all words before one as proof that the search got to it. Where the
page can't tell, all is looked up as without it. With a sort before words Meilisearch
starts over for each group of documents that sort the same, while `terms` takes all as one group,
so there a join's typo is sometimes still marked differently. Without such a sort it was in 4 of 40,000
made-up searches that repeat words.
Which of a term's words a beginning belongs to, and so how much of it is marked, depends on the
order in which Meilisearch came across them. The words with a beginning that 100 words share
aren't marked at all, unless that beginning is a word itself.
In `conformance/format/searches.py` one of 674,000 hits is still marked differently, on a later page
of a search that ranks by sort and proximity before words.

The index reader can keep one posting cursor per spelling class when words
and typos come first. With `all`, no word can be dropped, so the first rule
is typo and there is no words score. With `frequency`, each document counts
once per word, even when a spelling and a join both cover that word. The
counts come from the unions of the covering terms before filtering. In each 65,536-document window, a union per term and an
intersection per path give the word buckets. On paths with no competing joins
five bit planes add the edit counts for 64 documents at a time. Competing paths
stay together because the next rule needs all their winners. Only buckets
through the end of the page need positions, except for verifying splits.

When unedited matches of every word fill the page, a join or split
cannot improve it. To skip looking for edits altogether, the same pass
must also reach the cap on total hits after filtering. With trailing
drops the first word alone can reach that cap. With `all` it takes the
intersection. A count with no page needs only the second check.

Otherwise start at the word with the fewest documents and go through the
others. Edits, joins and splits of a word are looked up only when one of
the documents left lacks it as typed. When that doesn't fill the page,
drop the last word and do it again. Once every word is looked up, all
shorter paths that go through the same documents are found in one pass.
With more than 256 documents per window or 32,768 in all to go through,
look up the rest too and use the walk over all windows. All this is only
for searches that may drop words and whose first word as typed is in enough
documents to reach the cap on total hits. Otherwise its spellings have to
be counted anyway.

Where more than 1,000 are counted and the first word is enough to be found, rank
the page as if 1,000 were counted, and count all of them apart (`united.blood`).
The index knows how many documents have the first word as typed. Take those and
add only the documents that have it another way: put the lists of its other
spellings and joins into one set for 256 windows, then take out the documents that
have the word itself. Words that have to stand side by side are looked up only in
the documents of the rarer one, and if the first word itself is frequent, first
without those that have it. If between 100 and 2,000 have the first word, or if it
can be cut into two frequent halves (`o f`), ranking and counting look at the same
documents, so there both are still done in one go.

With `all` and a filter the same way finds the matches of all the words.
Ask the filter about the first list, without what the words looked up so
far rule out, and follow only what it leaves, up to a quarter of the
documents allowed above or 1,024 if that's more. The walk would ask it about
every document, so that first list may be as many times longer as there
are words. When every list is too long, start from what the filter finds.

For sparse matches, start with the cheapest word that every winning path
has to cover. Include each join that spans it and the rarer half of each
split. Use the resulting sorted document numbers as the bits of the
remaining intersections. With trailing drops only the first word has to
be covered until the total and the fallback page are safe. After that,
a page that kept three words, for example, rules out any path keeping
just one or two. Large unions keep the ordinary window bitmaps.

A filter can supply the document numbers when its estimated count is
smaller than the cheapest word. The estimate only chooses the order
of work. If a word supplies the numbers, ask the filter about matches
for the complete query, or the first term when trailing words may be
dropped. Sources with extra restrictions retain their window masks.

With all words required, a sparse intersection can also settle which
splits need counting. Include every viable cut in the initial unions.
If none of a word's cuts occurs in the surviving documents, drop them
all. If only one cut is possible, check adjacency as usual. Otherwise
even one occurrence calls for a count across the whole index. A join
can split back into its two original words and win that count, in
which case none of its other cuts may match.

For each split, the rarer half bounds the number of adjacent pairs.
Count the pair with the largest bound last, stopping as soon as it
beats the other splits. On a tie the earlier boundary wins. To test a
document for adjacency, first check whether it matches the preceding
words, allowing joins. Skip this check with `frequency` because any of
those words could be dropped.

For a broad union the reader scans the lists once and decodes positions
only where the selection bitmap has a bit set. When a tie overflows the
pool, try filling the page with the cheapest spelling of each remaining
word on a single path. The scorer keeps only the best hits from each
window while preserving the typo maximum from all paths that won on
words. A small page with hundreds of unedited matches on one unjoined
path can use this approach even if the tie fits in the pool. In that
case all its document numbers are known and already filtered, so seek
straight to their positions.

With fewer than 4,096 candidates in a window, store their document
numbers in order and keep a list of positions for each one. Counting
the set bits before a document gives its row in this table. Denser
windows use the document offset directly. Once the page ends in a tie
for perfect proximity, check adjacent offsets before looking up fields
even in a small window. Keep using prefix summaries when available to
avoid opening every extension list.

The scan ends once the last hit on a full page costs what any document
costs at least. A word that no document has as typed is part of that:
exactness can't be better than its worst value if it isn't the last
word, and exactWords always lacks it. Without this a page of documents
with the same typo would never end the scan.

When proximity or attribute comes before typo, an edited spelling can
improve a document that also has a literal match. Keep every spelling
in the words bucket until the typo rule. If each winner has the minimum
edit cost, the spelling class of every term is fixed. For more expensive
winners, the regular evaluator keeps the tie together for exactness.

With joins, splits or quotes several paths can win, and reading each
document for each rule took seconds. How many words a document lacks and
how many typos it has only depends on its own words, so `levels.blood`
finds both as sets, a window at a time: each document takes the first
path of those that lack the fewest words, and the edits of its cheapest
one. What's left is one group after the other in which all documents tie.
Most have a single path, and then a scan keeps the page. The others go
through one more rule at a time. Its costs split the group, and only
the paths that win for some document count for the rules after that.
For proximity the last six bits of the positions give the least a document
can cost, so those that can't get on the page aren't scored.

Where a field has few values, `once.blood` tells documents apart while the
best ones are looked for. The source has a table of the field's values, and
`offer` keeps only the best document of each, so the search ends at the
last value that the page needs. It answers if hits with every word and no
typos fill the page, as nothing that's left out changes their rank. How
many count is found apart from that: documents without a value count each,
and often the first ones with the words are as many as are counted.

Elsewhere the first look only takes hits whose rank is up to
themselves. If that's not enough, `apart.blood` goes through the same
groups from the best one down. Once a group is done, everything with a
value of one of its hits is taken out of the groups after it, so the
rules see only the paths of documents that are left. A sort takes the
first ones from its column. It ends where the page is full and all that
are equal to the last hit have shown their values, which the total needs.

When the cheapest spellings leave the page short after dropping words,
keep all paths that won the words rule. A frequency tie needs these
paths from the start because they can omit different words. Exclude
documents already ranked and read positions only for the tie in each
window. The regular bucket evaluator then resumes at typo with the
original word positions, without recounting frequencies.

For one prefix, enough literal matches at position zero in the highest
priority field can settle a page. An extension can promote a literal match
in another field. Only check extensions for such a document when a tie or
a whole-field match can still put it on the page. For a frequent short prefix,
intersect the stored sets for membership, best field and position zero. The
field and position may come from different occurrences.
After enough matches to saturate the count and fill the page with literal
starts, later windows only need the possible whole-field matches. Check
their actual fields, positions and lengths before accepting them.

For common words with the usual rules, the ranges of all their spellings
can rule out a perfect score. Two words that share no field cost three
for proximity. Otherwise try every distance that costs less and that
their position ranges allow. Add up the cheapest field and position for
each word separately. A whole field still needs the literal positions,
a common field and the right length. Each test can use a different row,
so the result can only be too optimistic. Among the first 8,192 document numbers
try the first 128 matches in order, or 1,024 when the first two words
are the same. If the last hit on a full page attains all these bounds,
later ties lose on document number. Otherwise continue as usual.

For a broad pair, try documents with both words in the best field
and the first word near position zero. A full page with perfect proximity
and field rank gives an upper bound on position cost. If that bound is
higher than the initial allowance, repeat with the larger bound. Without
that proof, consider every remaining match. If position is also perfect
and only exactness remains, a later document needs the last word literally
to win. It may still need an extension for proximity in another field.
If the last hit already has every literal word, a later hit needs better
exactness. Both literals must then occur at their query positions. For a
common word repeated, skip blocks without repetitions and check both
positions in one pass.

Once the last hit has a literal prefix and every other cost is zero,
only a whole field can beat it. For a common pair, use the stored starts
of the first word to narrow the shortest list before checking field
lengths. The best field, the start and the right length can come from
different fields.

For two words with a sort right after field rank, first read only the
documents with both words in the best field. A full page of neighbours
among them can't be beaten by the others. An eighth of the first 65,536
rows shows whether it's likely to fill; if not, read all matches as usual.

Common words often stand side by side in the first few rows already. So
a pair that has had no such try reads the first 64 rows for each hit
wanted, then four times as many, and so on, before whole windows. As soon
as the page is full of neighbours, the filters for a full page apply to
the rows that are left.

A phrase on its own does the same. Its first word alone decides field and
position, and every match counts up to the cap. After that, once the page
is full of first words that are in the best field and at the start of any,
only rows with such a first word are read.

When only a whole field can improve the last hit, read where the rarest
literal is and how long its fields are. It has to be at its place in the
query and in a field of the right length. If all rules before exactness
are to be at their best and the literal has to be in the best field for
that, it also has to be there. Different occurrences can do each.
If no literal is in more than an eighth of the documents, the first
offsets of the others are looked at before that, as long as a window has
64 rows left. The word that emptied the last window goes first. For more
common words, going through their lists can cost more than it saves.

Once the last hit has perfect proximity and field rank, a later hit
must match every term in the highest priority field if that field is
unique. For a term with one occurrence across all spellings, its offset
in the document then gives its position in the field. A repeated word
can have a better position elsewhere.

When trailing words can be dropped, read the final prefix's extensions
only for documents that match all the words. On a single path, the last
word cannot lower the costs of earlier words or pairs. Check proximity,
field rank and position in order against the last hit on the page. For
a prefix with many lists and no stored summary, gather the surviving
document numbers and positions from up to sixteen windows. Open the lists
once for those documents, then score them in document order.

If a column sorts before word position, restrict the column sort to the
matching documents. When field rank alone can win before sort, try the
highest priority field first and count matches in all fields. Read extra
rows in column order to resolve ties. If the last winner could still lose
to a later row on an earlier rule or a column tie, scan all matches.

`Settings.languages(query)` resolves the languages for query text and synonym
replacements. An explicit list, including an empty one, wins. Otherwise each
searched field contributes its first matching localization rule. Synonym keys
are normalized at configuration time, independently of query languages.
