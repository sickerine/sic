# format

Marks and crops what a search found, for `_formatted` and `_matchesPosition`, as Meilisearch 1.60.2 does.

```blood
let finder = Finder.new(terms)                                   // what the query looks for, from `rank`
let f = Formatter.new(move finder, wish, names, displayed, retrieved)   // one per search
f.document(splitter, names, doc, { name => languages of the field }, mut out)
```

- **`terms`** are the query's terms with everything that counts as finding them: single words, rows of words, and for the last word its beginnings. A term says which words of the query it covers. That's `Term` in `finder.blood`.
- **`wish`** holds `attributesToHighlight`, `attributesToCrop` (with their `:length`), `cropLength`, the tags, the marker and `showMatchesPosition`, as they were asked for.
- **`names`** are those of all fields the index has, nested ones too (`author.name`), in the order of their numbers. **`displayed`** are those of them that may be shown, and **`retrieved`** those of these that the search gets, or `.None` if they are all. A name that may not be shown asks for nothing.
- **`doc`** is the JSON of the document, cut to its displayed fields.
- **`document`** appends `"_formatted":{..}`, `"_matchesPosition":{..}`, both or nothing, with a comma between them, and says whether it was anything.
- The languages are the query's if it has some, else those of the field, as for indexing.

For long Latin texts, the first letters of the query words and their alternatives tell which stretches need splitting. The first crop and a crop on either side of every possible match keep the original punctuation and byte offsets. When the stretches take up much of the text, or a word depends on its surroundings, the usual reader takes over.

For Japanese fields with an explicit language, searches whose words begin with ideographs can skip whole stretches of ordinary Kana and ideographs. Each retained stretch starts and ends at a separator or the end of the field. The dictionary sees each complete piece, including the characters before a possible match that can change where a word starts.

A text is read as far as the crop needs: if all matches are for the same words of the query, up to the first that stands alone, for none after it can be better.

Things that look odd are Meilisearch's: numbers become strings in `_formatted`, of several values of a field only the last with matches has places, and if every match is a phrase longer than the window the whole text can be shown.

One of its faults isn't copied: the `length` of a match on Japanese with a long vowel after ッ, as in ラッーメン, is that of the whole word here, and three bytes less there.

`conformance/format/compare.py` compares it with a real Meilisearch on random documents, settings and searches without typos. `conformance/format/searches.py` compares what the whole server marks, with typos, filters, sorting and later pages, and in languages without spaces.
