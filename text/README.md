# text

Splits text into words exactly as Meilisearch 1.60.2 does (charabia 0.10.0 with all its languages, used the way milli uses it).

## For indexing

```blood
let splitter = sic.text.Splitter.new(Settings { stop_words, separators, non_separators, dictionary })  // one per index, shared by all threads
let words = sic.text.Words.new()                                                                      // one per thread, reused

words.start(place)                                       // 0 for the field's first value in this document
while words.next(splitter, value, languages) {
    words.key                                            // Key { k0, k1, len }: compare it, hash it with key.spread()
    words.position                                       // u32, below 65536
    words.long()                                         // the word's bytes if key.len > 16; key.push_to(..) appends either kind
}
place = words.place()                                    // for the field's next value in this document
```

- **No allocation per word.** `long()` is valid until the next call of `next`.
- **Positions are the index's to store, ours to count.** Neighbours are 1 apart, a hard separator makes it 8. Stop words, and words longer than 250 bytes, count but don't come out. Keep one `place` per field and document: the values of a list, and values of the same flattened field in different objects of a list, follow each other in it.
- **Call it for strings, and for numbers and booleans** with their text (no languages: milli doesn't apply the locales to them). `null` and empty objects and lists have no words, but they move the place on by 8 like any other value.
- **Languages** come from the first rule of `localizedAttributes` whose patterns match the field's name. Work it out once per field, not per value. `Languages.none()` when there is no rule, else `Languages.of(codes)`, which is `.None` if a code isn't known. An empty list isn't the same as no list.
- **Keys** are the normalized words. Words from a query get the same keys with `Key.of(word)`.
- A change of any of the four settings, or of the languages of a field, means splitting again.

## For queries

`splitter.tokens(text, languages)` gives all tokens in order: what each is (`Word`, `Stop`, `Soft` or `Hard` separator), its normalized word and where it is in the text. `Tokens` gives the same one at a time into the same buffers, and says how many characters of the text a part of a normalized word stands for.

## For filters and facets

- `facet_key(value, mut out)` appends the form in which facet values are compared (`normalize_facet` in milli).
- `facet_search_key(value, languages, mut out)` appends the one that facet search looks in (`normalize_facet_string`). Cutting it to its longest length is up to the caller.
- `plain_form(word, mut out)` appends a stop word as Meilisearch keeps it. Synonyms aren't kept like that: split them as they are, like a query.

## For messages

Meilisearch's messages have numbers and text in them as Rust prints them: `plain(x)` is `{}`, `scientific(x)` is `{:e}`, `quoted(s)` is `{:?}` and `escaped(s)` is `escape_debug`. `push_float` and `push_float32` write floats as its JSON has them.

## Languages without spaces

Thai, Khmer, Chinese, Japanese and Korean are cut with the words in [`dictionaries`](../dictionaries/README.md), by the ways of charabia's own libraries: the longest word that fits for Thai and Khmer, the likeliest words for Chinese (jieba), and the cheapest way through a sentence for Japanese and Korean (MeCab, with lindera's changes). `Words` keeps what it looked up lately, up to 3 MB each for Japanese and for Korean, and nothing as long as none comes. After the first 32 short Korean pieces it also remembers how pieces of up to 16 bytes were cut, in up to 512 KiB per reader. While writing a block of at least 128 rows, a reader also remembers how whole Japanese pieces of up to 127 bytes were cut. This takes 576 KiB on the first such piece. Repeated phrases in titles and descriptions can then skip the dictionary.

## State

Everything is split as charabia does, except:

- German compounds stay whole in fields that are said to be German; `dictionaries` says why.
- When spaces don't separate words (`nonSeparatorTokens`), charabia leaves them out in Japanese and Korean and then has the places of all later words wrong by as much. The words here are the same and the places are right.

`conformance/text/compare.py` checks it against charabia itself, on random text, text made of a dictionary's words, and files. `cut_tests.blood` checks the search for the cheapest way against a plain one.
