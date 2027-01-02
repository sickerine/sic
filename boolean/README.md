# Boolean search

`boolean` is a member of a search, in place of `q`. Send this example to `POST /indexes/{uid}/search` on an index where `title` is searchable and `publication_year` is filterable.

```json
{
  "boolean": "(\"heart failure\" OR cardiomyopath*) AND (exercise NEAR/3 train*) NOT title:protocol",
  "filter": "publication_year >= 2015",
  "limit": 10
}
```

You can also give `boolean` as a parameter of `GET /indexes/{uid}/search`, in a query in `POST /multi-search` or in [`POST /indexes/{uid}/ask`](../bm25/README.md) if you started sic with `--experimental-ask`. It works with `filter`, `sort`, `distinct`, `facets`, `attributesToRetrieve`, `attributesToSearchOn`, highlighting and pages, and on `/ask` with [`boostBy`](../bm25/README.md) too. Leave out `q`, `hybrid`, `vector`, `media`, `personalize`, `rankingScoreThreshold` and `matchingShare`. Meilisearch has nothing like it.

- **The number of records is exact.** `estimatedTotalHits` and `totalHits` aren't cut at `maxTotalHits`. That still limits which hits can be listed, so `totalPages` counts only the pages that can be reached. `"limit": 0` only counts.
- **Nothing is left out.** A wildcard in a word finds every spelling that fits. A `*` on its own is ignored. There is no typo tolerance or time limit. If a nested NEAR has too many ways to match words in a document, the search returns `search_too_complex` (HTTP 400) without partial results.
- **The best records come first**, by [BM25](../bm25/README.md) over everything in the search that isn't in a `NOT`. `_rankingScore` is that score, which can be above 1. In a `federation`, each query can set `federationOptions.weight` to multiply its score. Within one index, ties go to the lower [internal document number](../DESIGN.md#documents-and-numbers), which can be reused after a deletion. With `sort`, that alone decides, then the index's ranking rules.
- **Words are found as they are written**, whatever their capitals and accents. With `"wordForms": true` they find their [other English forms](../bm25/README.md) too, so `trial` also finds `trials`. Words in quotes and words with wildcards get no other forms.

## The language

| | |
|---|---|
| `heart AND lung`, `heart lung` | Records with both. Next to each other means `AND`. |
| `heart OR lung`, `heart \| lung` | Records with either. |
| `heart NOT lung`, `heart AND NOT lung` | Records with `heart` and without `lung`. |
| `NOT lung` | All records without `lung`. |
| `(heart OR lung) AND care` | Brackets go first, then `NEAR` and its variants, then `NOT`, `AND` and `OR`. So `a OR b c` is `a OR (b AND c)`. |
| `lung(cancer OR tumour)` | The same as with a space before the bracket. Brackets in a word, as in `tumo(u)r` or `child(ren)`, are an error that says what to write. |
| `"heart failure"` | These words next to each other. |
| `cardio*` | Words that begin with `cardio`. A `*` needs three letters before it. |
| `wom?n`, `behavio*r`, `colo$r` | `?` is one letter, `*` any letters or none, `$` one letter or none. Append `{1}` to mark a wildcard where it could be punctuation or money, as in `title:catheter?{1}` and `title:re${1}`. |
| `"heart fail*"` | Wildcards work in phrases too. |
| `heart NEAR/3 lung` | At most three words between the two, in any order. `W/3` is the same, `PRE/3` wants them in this order, and `ADJ3` allows two words between, as in Ovid. `NEAR` alone is `NEAR/15`. |
| `"heart lung"~3` | The same as `heart NEAR/3 lung`, as it's written in OpenAlex and Elasticsearch. It takes two words. |
| `(heart OR "left ventricle") NEAR/3 fail*` | Each side is a word, a phrase or a group with `OR`. |
| `(trauma* NEAR/5 cardiac) NEAR/2 arrest*` | A side can have a `NEAR` of its own. The third word may stand before, after or between the two others. |
| `title:heart`, `title:(heart OR lung)` | Only in this attribute, or those below it, as in `authors:`. An attribute named explicitly in `searchableAttributes` finds nothing until a record has it. An unknown name is an error. |
| `title,abstract:(heart OR lung)` | In either of them. |

Words in different attributes are never a phrase or near each other. For `NEAR`, a full stop, a semicolon, a comma before a space or the next value of an attribute counts as seven words, so `NEAR/7` and above can reach over them. Stop words of the index are left out of a search, but keep their place in a phrase. A sign that isn't part of a word parts two of them: `heart/lung` is `heart AND lung`. In quotes, with a `*` or beside `NEAR` such words belong together, so `"covid-19"` and `e-cigarette*` are phrases. An apostrophe, a dot or an underscore doesn't part a word: `alzheimer's` is found as such.

A search with a mistake is refused with status 400 and the code `invalid_search_boolean`. The message says at which character: ``Index `papers`: Invalid `boolean`: The bracket at character 7 is never closed.`` Brackets can be nested 100 deep. An empty text finds every record.

## Searches from other databases

`boolean` also takes a search as it stands in Ovid, PubMed, Scopus, Web of Science, Embase, the Cochrane Library, EBSCO or the ACM Digital Library, with its codes and numbered lines:

```
1. exp Heart Failure/
2. (heart adj3 fail$).ti,ab.
3. 1 or 2
4. limit 3 to english language
```

When both `title` and `abstract` are searchable, the reply includes this field.

```json
{
  "booleanRead": {
    "from": "Ovid",
    "boolean": "\"Heart Failure\" OR title,abstract:(heart NEAR/2 fail*)",
    "notes": [
      "Left out, because it isn't about words. `filter` is for that: `limit 3 to english language`.",
      "Headings are searched as words of the text, without the narrower headings below them: `Heart Failure`."
    ]
  }
}
```

`boolean` in there finds the same records when it's sent instead. In a `/multi-search` with `federation`, `booleansRead` has one of these for each such search, by its number.

- **A search counts as another database's only by signs that our own language can't have**, such as `[tiab]`, `[All: heart]`, `.ti,ab.`, `TITLE-ABS-KEY(`, `TS=`, `/exp` or lines that name each other. Two are needed if one could be chance. `heart and lung` stays what it is above. If a search fits two databases and would find something else in the other, a note says so.
- **What can't be read is an error** that names the place, as above. That goes for lines without anything that joins them, a line that isn't there, and a bracket that's never closed.
- **Everything left out or widened has a note.** Limits by year, language or kind of publication are left out, because `filter` is for them. In a `NOT` they take along what stands with them, which would leave out more alone. Headings are searched as a phrase in all attributes, and those about humans and animals are left out. A limit to an attribute that the index doesn't have is left out too. `title`, `abstract` and `keywords` are the names it looks for.
- **Words without quotes find less than in some databases.** Web of Science, Scopus and the search tab of the Cochrane Library also find their plurals and other forms. Here `"wordForms": true` does that, and a note says so where it matters.

| | Goes first without brackets | Words side by side | `adj3`, `N3`, `NEAR/3` |
|---|---|---|---|
| Ovid | `AND` | a phrase | two words between |
| PubMed | from left to right | `AND`, a phrase before a code | |
| Scopus | `OR`, then `AND`, then `AND NOT` | `AND` | three words between |
| Web of Science | `AND` | `AND` | three words between |
| Embase | from left to right | `AND` | two words between |
| Cochrane Library | `AND` | `AND` | three words between |
| EBSCO | `AND` | a phrase | three words between |
| ACM Digital Library | `AND` | `OR` | |

[Embase](https://www.elsevier.support/embase/answer/can-i-use-boolean-operators-wildcards-and-proximity-operators-in-embase) counts adjacent words as one apart. In a search read as Embase, `NEAR/1` becomes `NEAR/0` and `NEXT/1` becomes `PRE/0`. Use a number from 1 to 65536. The note gives the conversion and warns that a comma or full stop before a space still counts as seven words. Both `sul*ur:ti:ab` and `sul*ur:ti,ab` search the title and abstract. In `catheter?:ti` the final letter is required. In `group$:ti` it is optional. Without the signs of another database, `NEAR/1` still allows one word between.

The ACM Digital Library shows a search as `[[Abstract: heart] OR [All: lung]] AND [Publication Title: care]`. It doesn't say what goes first there, and guides disagree about words side by side, so a note says so where it matters.

Of 1,208 searches that reviews published, 1,052 are read and 144 refused, mostly because a bracket, a quote, an operator or a line is missing in print. 12 have none of the signs. We compared 100 of those read, drawn at random after the reader was written, with the rules of their databases. 90 were read as they were meant, and eight of the faults are fixed since.

| | Read | Looked at | As meant |
|---|---:|---:|---:|
| Ovid | 304 | 32 | 29 |
| PubMed | 248 | 21 | 18 |
| Embase | 160 | 16 | 16 |
| Web of Science | 125 | 13 | 12 |
| Scopus | 94 | 8 | 8 |
| EBSCO | 79 | 8 | 6 |
| Cochrane Library | 40 | 2 | 1 |

They're from open-access articles in PubMed Central, from [CLEF TAR](https://github.com/CLEF-TAR/tar), and from the collections of [Scells et al.](https://github.com/ielab/SIGIR2017-SysRev-Collection) and [Wang et al.](https://github.com/ielab/sysrev-seed-collection). The other two only have numbered lines.

Of the 31 searches of the ACM Digital Library in [SR4CS](https://doi.org/10.5281/zenodo.17163932) that name their fields, 25 are read. Four have a bracket too many, and two have square brackets without a field.

## Why it reads searches this way

Databases disagree about details. Where they do, this follows [OpenAlex](https://openalex.org), by its [guide to searching](https://help.openalex.org) and by what its API answered on 27 December 2026.

| Question | As in OpenAlex | Others |
|---|---|---|
| Are `and`, `or` and `not` operators? | Only in capitals. `heart and lung` searches for the word "and" too. | Many take them in any case. |
| What goes first without brackets? | `NOT`, then `AND`, then `OR`. | PubMed goes from left to right, Scopus does `OR` first. |
| What does a space mean? | `AND` | A phrase in Ovid. |
| Is `covid-19` a phrase? | No, two words with `AND`, unless it's in quotes. | |
| Is `-lung` the same as `NOT lung`? | No, it's the word `lung`. | It is in Google Scholar. |
| Do words find their other forms? | OpenAlex has a search with and one without. Here `wordForms` asks for the one with. | Not in PubMed, which adds some plurals and spellings of its own. |
| Do words in quotes? | No, as in its query language. In its filters `"heart attack"` finds `heart attacks` too. | Not in PubMed, nor in Ovid. |

It's different from OpenAlex in these ways:

- **What can't be read is an error.** OpenAlex closes a bracket that was left open and ignores an operator at the end. In a search of a hundred terms, that finds the wrong records without a word.
- **`NEAR/3` works inside a search.** OpenAlex writes `"heart lung"~3`, which only takes words. That works here too, but for two words only: databases count the words between three or more in different ways, so that's refused with a hint. So are a `~` anywhere else, `[heart OR lung]` and `{heart attack}`, rather than searched for as words.
- **`NEAR` counts a comma, a semicolon or the end of a sentence as seven words.** So `aspirin NEAR/3 ibuprofen` misses "aspirin, paracetamol, ibuprofen", which it should find. It will once the files say where these signs are.
- **A phrase ends at a comma, a semicolon or the end of a sentence.** `"lung cancer"` doesn't find "lung, cancer", and `"lung, cancer"` finds only that. In OpenAlex either finds both.
- **A `?` at the end of a word** is only a wildcard if the word is the whole search or the sign is written `?{1}`. Otherwise it's taken for the end of a question.

**A `NEAR` within a `NEAR`** leaves two questions that the databases don't answer:

| | What it says about nesting | A word between the two others | The same word for both sides |
|---|---|---|---|
| [Web of Science](http://web.archive.org/web/20250420120035/https://images.webofknowledge.com/images/help/WOS/hs_search_operators.html) | allowed, as in `Germany NEAR/10 (monetary NEAR/0 union)` | not said | not said |
| [Ovid](https://ospguides.ovid.com/OSPguides/medline.htm) | brackets go first, and it advises joining only two at a time "to avoid missing out on results" | not said | not said |
| [Scopus](https://www.elsevier.support/scopus/answer/how-can-i-best-use-the-advanced-search) | nothing | not said | not said |
| [OpenAlex](https://help.openalex.org/access/oql-spec.md) | only words and phrases can be near each other | | not said |

Here a word between the two others counts, because its distance to them is none, and a missing record is worse than one too many. So `(trauma* NEAR/5 cardiac) NEAR/2 arrest*` finds "traumatic arrest of cardiac origin". With `PRE` the left side still has to end before the right one begins. No word counts for both sides: `"functional assessment" NEAR/2 assessment` needs the word "assessment" twice. Elasticsearch takes the same word for both, so there it finds every record with the phrase.

## How it's checked

`read.blood` makes a tree of terms from the text, after `signs.blood` and `paste.blood` have put a search from another database into our language, `words.blood` a [`Clause`](../bm25/clause.blood) for the words of an index, and `bm25` finds it. `plain.blood` answers the same clause by going through the stored text of every record, one word after another. The tests make up nested searches of up to a few hundred terms over records that are added, changed and deleted, and both have to find the same records with the same scores in the same order. `conformance/boolean.py` checks it over HTTP together with everything else a search can have.

The [comparison with Elasticsearch](../bench/boolean.md) uses searches that reviewers published. Of 2,613 searches on 10.3 million records both count 2,591 alike. Elasticsearch refuses 17, and five differ because of [how it takes NEAR and gaps in phrases](../bench/boolean.md).
