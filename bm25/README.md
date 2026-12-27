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

A hit must contain at least one question word in the searchable fields. The index's tokenizer and stop words apply. With **`wordForms`** (a boolean, default `true`), English questions leave out common function words and group inflections by the [English Snowball algorithm](https://snowballstem.org/algorithms/english/stemmer.html). A document containing both “plant” and “plants” counts once toward the family's document frequency. Both occurrences count toward its term frequency. Set `wordForms` to `false` to search the exact normalized words, including common words. Use `locales` to specify the language. Without a specified language English rules apply. Other languages use exact words.

Use `offset`, `limit`, `filter`, `attributesToRetrieve`, `attributesToHighlight`, `highlightPreTag`, `highlightPostTag`, `showMatchesPosition`, `attributesToCrop`, `cropLength`, `cropMarker` and `showRankingScore` as on `/search`. Unsupported fields return 400. A question with no searchable words has no hits. The response has the usual `hits` and `estimatedTotalHits`, capped at the index's `maxTotalHits`. A higher `_rankingScore` means a better match within this question. Raw BM25 scores can exceed one.

For a hybrid question include `"hybrid": {"embedder": "sample", "semanticRatio": 0.7}`. An embedder configured as `userProvided` also needs a `vector`. The server uses the same vector search, filters and merge rule as `/search`. When both sources are active it divides lexical scores by the best BM25 score before weighting the two sources, so the top lexical score is one on every page. A ratio of zero uses only BM25 and a ratio of one uses only vectors.

## How it works

The scorer uses BM25 with k1 = 1.2 and b = 0.75. Each question recomputes document frequencies and average length across all live rows with searchable text. Filters restrict eligible hits. Each block of 128 postings stores its shortest length code and its greatest term frequency. These give a safe upper bound under the current average, even after documents are added or removed.

The worker prepares an optional `.seg.ask` file for each new or merged segment when the option is enabled. A first question builds any missing files and replaces invalid ones. If writing fails, the scorer can still use memory. These files can be discarded when the server is stopped. They are excluded from snapshots and dumps. To find other spellings, the scorer walks a range of the segment dictionary and checks each candidate's stem. It remembers at most 256 recent families per segment.

## Checks

Run `blood test --release -k question` for the independent scan over changing collections. Use `python3 conformance/ask.py /path/to/sic` for HTTP, tenant filtering and recovery checks.

For an isolated benchmark, run `bench/ask/build.sh "$tmp"` with a fresh scratch directory, then `"$tmp/measure" "$copy" "$tmp/files" "environmental and economic impacts"`. Use a private copy of an index directory containing a durable manifest. The benchmark alternates computing and mapping statistics six times, prints the first page and byte counts, then checks the prefix lookup against every spelling.

For the Elasticsearch comparison, `bench/bm25/build.sh "$tmp"` builds `"$tmp/lucene"` with that same scorer. Use a fresh folder. The benchmark supports requiring all terms, counting every match and repeating terms to reproduce the reference query. Its `prepare` command writes fresh statistics to a separate directory. The old benchmark files have a different layout and must be regenerated.
