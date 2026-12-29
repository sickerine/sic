# Search by question

Start sic with `--experimental-ask` to enable `POST /indexes/{uid}/ask`. Without that option the route returns 404. The usual search key and tenant filters apply.

```json
{
  "q": "How do plants respond to drought?",
  "wordForms": true,
  "filter": "publication_year >= 2015",
  "limit": 10,
  "attributesToRetrieve": ["id", "title"],
  "attributesToHighlight": ["title"],
  "showRankingScore": true
}
```

By default a word hit must contain at least one question word in the searchable fields. The index's tokenizer and stop words apply. With **`wordForms`** (a boolean, default `true`), English questions leave out common function words and group inflections by the [English Snowball algorithm](https://snowballstem.org/algorithms/english/stemmer.html). A common word is never a form of another, so `its` doesn't find `it`, and `being` doesn't find `be`. A document containing both “plant” and “plants” counts once toward the family's document frequency. Both occurrences count toward its term frequency. Set `wordForms` to `false` to search the exact normalized words, including common words. Use `locales` to specify the language. Without a specified language English rules apply. Other languages use exact words.

Set `matchingStrategy` to `"all"` to require every remaining word. With `wordForms` enabled, any spelling of each family qualifies. This restricts the word results without changing their BM25 scores. Both `"last"` (the default) and `"frequency"` accept any question word. In a hybrid question this setting applies to the word list only.

A long question finds most of a collection by one of its words, so the number of hits says little. With `"matchingShare": 0.75` a hit has at least 75% of the question's different words, rounded down but at least one, as with Elasticsearch's `minimum_should_match`. Words that no record has count too. Only the records found are scored, so a larger share is quicker. The scores stay the same, and in a hybrid question it applies to the word list only.

Use `offset`, `limit`, `page`, `hitsPerPage`, `filter`, `sort`, `facets`, `attributesToRetrieve`, `attributesToHighlight`, `highlightPreTag`, `highlightPostTag`, `showMatchesPosition`, `attributesToCrop`, `cropLength`, `cropMarker` and `showRankingScore` as on `/search`. With `sort`, that alone decides the order, then the index's ranking rules. `facets` count everything the question finds, also beyond `maxTotalHits`. `sort` can't be used with a `semanticRatio` between 0 and 1. `distinct` and `attributesToSearchOn` only go with a Boolean search, and the index's `distinctAttribute` doesn't apply to questions. Unsupported fields return 400. A question with no searchable words has no hits. The response has the usual `hits` and `estimatedTotalHits`, capped at the index's `maxTotalHits`. A higher `_rankingScore` means a better match within this question. Raw BM25 scores can exceed one.

For a hybrid question include `"hybrid": {"embedder": "sample", "semanticRatio": 0.7}`. An embedder configured as `userProvided` also needs a `vector`. A ratio of zero returns the BM25 list and a ratio of one returns the vector list. As on `/search`, the index and tenant filters apply to both sources.

Intermediate ratios use reciprocal rank fusion. For ratio *r*, a word hit contributes *(1 − r) / (60 + rank)* and a vector hit contributes *r / (60 + rank)*. Ranks start at one. A hit in the first 100 of both lists earns both contributions. Otherwise only the larger one counts. This fixed cutoff keeps the order independent of page size. Ties go by internal document number. `_rankingScore` gives the fused score and `semanticHitCount` counts page hits where the vector contribution was larger. If embedding a mixed question fails, its word hits are still available.

## How it works

The scorer uses BM25 with k1 = 1.2 and b = 0.75. Each question recomputes document frequencies and average length across all live rows with searchable text. Filters restrict eligible hits. A word or family that a question repeats counts once for each time. The scorer adds term contributions in fixed-point integers and converts the sum to a score once. Changing the page size can change the order of those additions without changing the score. On lists longer than 128 rows, the index stores the highest impact in each block of 128, rounded up to a byte at a reference average length. When the current average exceeds that reference, the scorer raises the bound to allow for the smaller length penalty. Adding or removing documents leaves the bounds safe.

For unfiltered questions and questions requiring all words, when each family's lists fit in 65,536 rows, the scorer can count a family's distinct documents as it merges their frequencies. It keeps up to 262,144 row pairs (2 MiB) per question across all such segments for scoring. For other segments it counts the rows of the most common spelling and those that only the others have, then merges frequencies in windows of up to 65,536 records per word. A single spelling stays in the segment and needs no merged rows. How many records have it is known, but once some of the segment's records are removed, its whole list has to be read to leave those out. If counting takes more than 1,024 rows, the result is remembered until more records are removed. Boolean searches by relevance remember the counts of their words in the same way.

A question with more than 32 different words of which any will do is answered in another way, since the bounds of so many words together rule out few records. So is one with at least two words and a filter or several spellings of a word, if their lists have more than 65,536 rows together, because that's quicker. The scorer goes through a segment in stretches of 4,096 rows and adds up points, the rare words first. The points are the plain parts of the score, except that a word that comes ten times or more can count a little more than it should. Words that fewer than one row in 16 has are added for 65,536 rows at once, which saves going back to each list for every stretch. Once few rows can still make it, the scorer looks up the common words for those alone. Exact scores are worked out only for the rows left at the end, so the answer is the same. The spellings of a family are added one by one there, without merging their lists.

With a filter, the hits of a question of which any word will do are counted first. For that, each stretch of 65,536 rows asks the filter about the rows that have a word, one by one if they're fewer than 512. Where the blocks of a list tell that they're at least 512, it's asked about all rows before the lists are read. If it leaves few, these are looked up in the lists, which then needn't be read. Distances are only worked out for rows that have a word, so such a filter is always asked after the words. Once there are enough hits, questions of one word and those answered in stretches as above only ask about rows that can still get on the page. If they're more than 512 in a stretch, or for one word more than one in 128 of its rows, as for a page of 1,000 hits, all that the filter finds there is read, and in all that follow.

Such a question can use idle threads by the same rule as a large Boolean search, described below. Each thread has its own readers and best hits, but they tell each other which score a hit has to beat. The counts stop at the index's limit. A question with more than 8,192 lists in a segment stays on one thread, since every thread would need as much memory again.

A pasted text can open hundreds of thousands of lists. Each list keeps only its place, 60 bytes, and at most 8,192 blocks of 128 records are unpacked at a time. If a question has more lists than that in a segment, they take turns, and a block is unpacked again for every area that it reaches into. So such a question goes through areas of 262,144 rows instead of 65,536, and works out the exact scores of an area's best records together. For that it only looks into the lists that have a record in the same 64th of the area. A text of 100,000 different words with all their forms opens 220,531 lists in the larger segment of 10.3 million papers and takes 41 MB while it's answered. With 16 such questions at once the server's own memory stays below 440 MB.

A Boolean search keeps a set of rows for each list, which is too much for a pasted text. So with more than 4,096 lists, `matchingShare`, `facets`, `sort` and questions requiring all words count how many of the words each record of an area has, with the same readers. They stop at a word once no record of the area can have enough. A question of 100,000 words with a `matchingShare` of 0.5 then takes about 75 MB instead of 1 GB, and 4,000 words with a `matchingShare` of 0.01 take a third of the processor time.

For a question requiring all words, the scorer normally intersects the word lists first and checks the filter on surviving rows. If even the rarest word occurs in more than 65,536 records, it samples the filter. A smaller estimate lets the scorer start with the filter's rows and look each one up in the word lists. The estimate only chooses the order of the checks. It never contributes to the reported total.

New and merged segments carry the lengths and bounds in the segment itself. For segments through SEG8 the first question builds a missing or invalid `.seg.ask` file using each block's shortest length and greatest frequency. If writing fails, the scorer can still use memory. These files can be discarded when the server is stopped. They are excluded from snapshots and dumps. To find other spellings, the scorer walks a range of the segment dictionary and checks each candidate's stem. For each segment it remembers the 2,048 words last asked for, and up to as many from before.

Concurrent questions borrow separate read-only mappings to the same files. The operating system shares their pages. A question holds a lock only while looking up or updating cached entries. Dictionary scans, opening files and scoring run outside the lock. When an upload retires a segment, its outstanding readers can finish on their own snapshot.

## Boolean searches

`Cache.find` answers a `Clause`: words, word beginnings, phrases and words near each other, joined by and, or and not to any depth. The number of records it returns is exact. `matches` gives the same records as a filter, for asking about them in another order.

A segment is gone through in stretches of 65,536 rows, with a bit for each. What only takes the rows of words is settled first, the rarest part of a conjunction before the others. Phrases, `Near` and words in only some fields take the places of words, which are read for the rows that nothing else has decided, in one pass over each list. Stretches without the rarest part are skipped. If the lists weren't in memory, all pages that the places are on are asked for at once before the search begins.

A large search can use idle threads. The server estimates how many postings it will visit, allowing at most one block per candidate row in each list. Each thread takes a stretch at a time and keeps its own cursors, count and best hits. The counts add up because the stretches don't overlap. A hit outside a thread's best `k` already has `k` hits ahead of it, so only those short lists need merging. When another search arrives, the helpers finish their current stretches and the first thread takes the rest.

The score is the sum of the leaves' points, as for a question. A phrase weighs as much as its words together and counts as often as it's there. What's under a `Not` adds nothing. Bounds of blocks and stretches rule out records that can't come among the best, which never changes the order or the number. Without records to list, no `.seg.ask` file is read or made.

There's no limit on the spellings of a beginning. A question holds the lists of its words open, 8 KB for each step of the way through the clause, the rows of short lists, up to a million entries per word, beginning or group of spellings and segment, and for one of those with many long lists half a megabyte of counts per segment.

For a quoted phrase, each segment can rule out rows with the rarest pair of
adjacent words it has counted. For a two-word phrase the list also gives the
exact count for scoring. The weights still come from the individual words.
Segments without a list use positions, as do longer phrases after that check.
A phrase restricted to a field or with several spellings, a word beginning
or a gap uses positions throughout.

## Memory and the first question

For the older format, the storage benchmark alternated building the lengths and bounds in memory with mapping and verifying a prepared file. Each time it opened fresh statistics and ranked the same ten hits on an existing OpenAlex index. These are medians of six release runs per method, before concurrent scoring was added. They include ranking and exclude HTTP, indexing and the cost of writing the prepared file. The operating system could keep pages between runs.

| Records | Statistics | Bytes per record | Build and rank | Map and rank |
| ---: | ---: | ---: | ---: | ---: |
| 1,031,095 | 2,174,067 bytes | 2.109 | 194.3 ms | 0.77 ms |
| 10,300,310 | 21,015,884 bytes | 2.040 | 1,860.4 ms | 6.46 ms |

At **465 million records**, length codes alone take **465 MB**. At the larger sample's density, the directory, bounds and file headers would add about **484 MB**, for **949 MB** in total (905 MiB). This is a projection. Vocabulary, document lengths and the number of segments affect the size.

The prepared files take that space on disk. If all pages are resident, readers share about 949 MB of file data that the OS can reclaim. Building the same tables in memory would keep about 949 MB of private data per complete set, or about 15.2 GB for 16 separate sets. These figures exclude the main index, mapping metadata, allocator overhead, the family cache and temporary scoring buffers. With the option off there are no question statistics to build or load.

## Checks

Run `blood test --release -k question` for the independent scan over changing collections. Use `python3 conformance/ask.py /path/to/sic` for HTTP, tenant filtering and recovery checks.

For an isolated benchmark, run `bench/ask/build.sh "$tmp"` with a fresh scratch directory, then `"$tmp/measure" "$copy" "$tmp/files" "environmental and economic impacts"`. Use a private copy of an index directory containing a durable manifest. The benchmark alternates computing and mapping statistics six times, prints the first page and byte counts, then checks the prefix lookup against every spelling.

For the Elasticsearch comparison, `bench/bm25/build.sh "$tmp"` builds `"$tmp/lucene"` with that same scorer. Use a fresh folder. The benchmark supports requiring all terms, counting every match and repeating terms to reproduce the reference query. Its `prepare` command writes fresh statistics to a separate directory. The old benchmark files have a different layout and must be regenerated.
