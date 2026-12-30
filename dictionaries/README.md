# dictionaries

The words of languages that don't put spaces between them, for `text` to cut Thai, Khmer, Chinese, Japanese and Korean as Meilisearch does. They're read in place: nothing is unpacked when the program starts or when such text shows up, and the system loads only the pages of the program that are looked at. A server that never sees such text spends no memory on them.

| Language | Words | Size | From | Licence |
|---|---|---|---|---|
| Thai | 62,052 | 0.4 MB | [PyThaiNLP](https://github.com/PyThaiNLP/pythainlp), `words_th.txt` | [CC0 1.0](licences/thai.txt) |
| Khmer | 81,001 | 0.5 MB | [ICU](https://github.com/unicode-org/icu), `khmerdict.txt` | [Unicode](licences/khmer.txt) |
| Chinese | 348,975 | 2.1 MB | [jieba](https://github.com/fxsjy/jieba) 0.42.1, `dict.txt` | [MIT](licences/chinese.txt) |
| Japanese | 563,640 | 11.0 MB | [UniDic](https://clrd.ninjal.ac.jp/unidic/) for MeCab 2.1.2, by the UniDic Consortium | [BSD](licences/japanese.txt), one of the three it offers |
| Korean | 650,407 | 4.8 MB | [mecab-ko-dic](https://bitbucket.org/eunjeon/mecab-ko-dic) 2.1.1-20180720, by Yongwoon Lee and Yungho Yu | [Apache 2.0](licences/korean.txt) |

All are changed: put into the form below, without what isn't needed to cut text (readings, parts of speech) and without words that can't come up, such as those with letters of other scripts. `conformance/text/dictionaries.py` writes the files from the originals, whose checksums it has. Never edit them by hand.

**German is left out.** charabia cuts German compounds (`Interkulturalität` into `inter`, `kulturalität`) in fields that are said to be German. Its list comes from igerman98, which is under the LGPL, so it can't be part of this program. German words stay whole here, and a search doesn't find the parts of a compound.

## Form

A language is a constant made of a few strings of characters below U+0080, since those are what the compiler takes at this size without looking into them. So a byte has seven bits; numbers take one to four bytes, lowest bits first.

- **`Tree`**: the words, as a tree of characters. Nodes are numbered level by level, so that the children of a node are next to each other and a node needs only its character and three bits: whether it has children, whether it's its parent's last child, and whether a word ends there. Counting bits gives the rest.
- **`Weighted`** (Chinese): a tree and how likely each word is.
- **`Costed`** (Japanese and Korean): a tree and what MeCab knows of each word, which is its cost and its class before and after others. Many words have the same of these, so each only has the number of a list of them: the 563,640 Japanese words share 113,586 lists.
- **`Costs`**: what it costs to have one class after another, a big table, 4613 by 4595 for Japanese. MeCab added these costs up from parts with fractions and then rounded them. So a cell is the sum of a number that groups of rows share and one that groups of columns share, both in sixteenths, rounded the same way. What is left over is nothing in eleven of twelve cells for Japanese and in 32 of 33 for Korean, and is kept next to each other for each 128 columns of a row. The shared numbers have 18 bits each and are arrays of their own, without a bit lost. `conformance/text/fit.py` finds the groups.
- **`Recent`**: the last nodes of a tree that were visited, for whoever walks it a lot.
