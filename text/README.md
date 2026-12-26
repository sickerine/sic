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
- **Call it for strings, and for numbers and booleans** with their text (`json: false`, no languages: milli doesn't apply the locales to them). `null` and empty objects and lists don't count at all.
- **Languages** come from the first rule of `localizedAttributes` whose patterns match the field's name. Work it out once per field, not per value. `Languages {}` when there is no rule. Making one from locale codes is coming.
- **Keys** are the normalized words. Words from a query get the same keys with `Key.of(word)`.
- A change of any of the four settings, or of the languages of a field, means splitting again.

The signatures are settled. For now only ASCII text with default settings is split correctly.
