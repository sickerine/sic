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

By default a word hit must contain at least one question word in the searchable fields. The index's tokenizer and stop words apply. With **`wordForms`** (a boolean, default `true`), English questions leave out common function words and group inflections by the [English Snowball algorithm](https://snowballstem.org/algorithms/english/stemmer.html). A document containing both “plant” and “plants” counts once toward the family's document frequency. Both occurrences count toward its term frequency. Set `wordForms` to `false` to search the exact normalized words, including common words. Use `locales` to specify the language. Without a specified language English rules apply. Other languages use exact words.

Set `matchingStrategy` to `"all"` to require every remaining word. With `wordForms` enabled, any spelling of each family qualifies. This restricts the word results without changing their BM25 scores. Both `"last"` (the default) and `"frequency"` accept any question word. In a hybrid question this setting applies to the word list only.

Use `offset`, `limit`, `filter`, `attributesToRetrieve`, `attributesToHighlight`, `highlightPreTag`, `highlightPostTag`, `showMatchesPosition`, `attributesToCrop`, `cropLength`, `cropMarker` and `showRankingScore` as on `/search`. Unsupported fields return 400. A question with no searchable words has no hits. The response has the usual `hits` and `estimatedTotalHits`, capped at the index's `maxTotalHits`. A higher `_rankingScore` means a better match within this question. Raw BM25 scores can exceed one.

For a hybrid question include `"hybrid": {"embedder": "sample", "semanticRatio": 0.7}`. An embedder configured as `userProvided` also needs a `vector`. A ratio of zero returns the BM25 list and a ratio of one returns the vector list. As on `/search`, the index and tenant filters apply to both sources.

Intermediate ratios use reciprocal rank fusion. For ratio *r*, a word hit contributes *(1 − r) / (60 + rank)* and a vector hit contributes *r / (60 + rank)*. Ranks start at one. A hit in the first 100 of both lists earns both contributions. Otherwise only the larger one counts. This fixed cutoff keeps the order independent of page size. Ties go by internal document number. `_rankingScore` gives the fused score and `semanticHitCount` counts page hits where the vector contribution was larger. If embedding a mixed question fails, its word hits are still available.

## How it works

The scorer uses BM25 with k1 = 1.2 and b = 0.75. Each question recomputes document frequencies and average length across all live rows with searchable text. Filters restrict eligible hits. The scorer adds term contributions in fixed-point integers and converts the sum to a score once. Changing the page size can change the order of those additions without changing the score. Each block of 128 postings stores its shortest length code and its greatest term frequency. These give a safe upper bound under the current average, even after documents are added or removed.

When each family's lists fit in 65,536 rows and the segment has no filter or removals, the scorer can count a family's distinct documents as it merges their frequencies. It keeps up to 262,144 row pairs (2 MiB) per question across all such segments for scoring. For other segments it counts the union of spellings with a bitmap, then merges frequencies in windows of up to 65,536 records per word. A single spelling stays in the segment and needs no merged rows.

The worker prepares an optional `.seg.ask` file for each new or merged segment when the option is enabled. A first question builds any missing files and replaces invalid ones. If writing fails, the scorer can still use memory. These files can be discarded when the server is stopped. They are excluded from snapshots and dumps. To find other spellings, the scorer walks a range of the segment dictionary and checks each candidate's stem. It remembers at most 256 recent families per segment.

Concurrent questions borrow separate read-only mappings to the same files. The operating system shares their pages. A question holds a lock only while looking up or updating cached entries. Dictionary scans, opening files and scoring run outside the lock. When an upload retires a segment, its outstanding readers can finish on their own snapshot.

## Checks

Run `blood test --release -k question` for the independent scan over changing collections. Use `python3 conformance/ask.py /path/to/sic` for HTTP, tenant filtering and recovery checks.

For an isolated benchmark, run `bench/ask/build.sh "$tmp"` with a fresh scratch directory, then `"$tmp/measure" "$copy" "$tmp/files" "environmental and economic impacts"`. Use a private copy of an index directory containing a durable manifest. The benchmark alternates computing and mapping statistics six times, prints the first page and byte counts, then checks the prefix lookup against every spelling.

For the Elasticsearch comparison, `bench/bm25/build.sh "$tmp"` builds `"$tmp/lucene"` with that same scorer. Use a fresh folder. The benchmark supports requiring all terms, counting every match and repeating terms to reproduce the reference query. Its `prepare` command writes fresh statistics to a separate directory. The old benchmark files have a different layout and must be regenerated.
