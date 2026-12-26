# text

Splits text into words exactly as Meilisearch 1.60.1 does (charabia 0.10.0 with all its languages, used the way milli uses it).

## For indexing

```blood
let splitter = sic.text.Splitter.new(Settings { stop_words, separators, non_separators, dictionary })  // one per index, shared by all threads
let words = sic.text.Words.new()                                                                      // one per thread, reused

words.start(place)                                       // 0 for the field's first value in this document
while words.next(splitter, src, mut at, end, true, languages) {
    words.key                                            // Key { k0, k1, len }: compare it, hash it with key.spread()
    words.position                                       // u32, below 65536
    words.long()                                         // the word's bytes if key.len > 16; key.push_to(..) appends either kind
}
place = words.place()                                    // for the field's next value in this document
```

- **No allocation per word.** `long()` is valid until the next call of `next`.
- **JSON.** With `json: true`, `at` starts after the opening quote. `next` undoes the escapes and stops at the closing quote; after it has returned false, `at` is at that quote. There's no need to look for the end of the string first: pass the end of the source as `end`. (If a field reaches position 65,535 it stops early. `at` still ends at the closing quote.)
- **Positions are the index's to store, ours to count.** Neighbours are 1 apart, a hard separator makes it 8. Stop words, and words longer than 250 bytes, count but don't come out. Keep one `place` per field and document: the values of a list, and values of the same flattened field in different objects of a list, follow each other in it.
- **Call it for strings, and for numbers and booleans** with their text (`json: false`, no languages: milli doesn't apply the locales to them). `null` and empty objects and lists have no words, but they move the place on by 8 like any other value.
- **Languages** come from the first rule of `localizedAttributes` whose patterns match the field's name. Work it out once per field, not per value. `Languages.none()` when there is no rule, else `Languages.of(codes)`, which is `.None` if a code isn't known. An empty list isn't the same as no list.
- **Keys** are the normalized words. Words from a query get the same keys with `Key.of(word)`.
- A change of any of the four settings, or of the languages of a field, means splitting again.

## For queries

`splitter.tokens(text, languages)` gives all tokens in order: what each is (`Word`, `Stop`, `Soft` or `Hard` separator), its normalized word and where it is in the text. `Tokens` gives the same one at a time into the same buffers, and says how many characters of the text a part of a normalized word stands for.

## For filters and facets

- `facet_key(value, mut out)` appends the form in which facet values are compared (`normalize_facet` in milli).
- `facet_search_key(value, languages, mut out)` appends the one that facet search looks in (`normalize_facet_string`). Cutting it to its longest length is up to the caller.
- `plain_form(word, mut out)` appends a word of the settings (stop words, synonyms) as Meilisearch keeps it.

## State

Everything is split as charabia does except where it needs a dictionary: Thai, Khmer, Chinese, Japanese, Korean, and German when a field is said to be German. `conformance/text/compare.py` checks it.
