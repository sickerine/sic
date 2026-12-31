# dictionaries

The words of languages that don't put spaces between them, for `text` to cut Thai, Khmer, Chinese, Japanese and Korean as Meilisearch does. They're read in place: nothing is unpacked when the program starts or when such text shows up, and the system loads only the pages of the program that are looked at. A server that never sees such text spends no memory on them.

| Language | Words | Size | From | Licence |
|---|---|---|---|---|
| Thai | 62,052 | 0.3 MB | [PyThaiNLP](https://github.com/PyThaiNLP/pythainlp), `words_th.txt` | [CC0 1.0](licences/thai.txt) |
| Khmer | 81,001 | 0.3 MB | [ICU](https://github.com/unicode-org/icu), `khmerdict.txt` | [Unicode](licences/khmer.txt) |
| Chinese | 348,975 | 1.5 MB | [jieba](https://github.com/fxsjy/jieba) 0.42.1, `dict.txt` | [MIT](licences/chinese.txt) |
| Japanese | 563,466 | 8.8 MB | [UniDic](https://clrd.ninjal.ac.jp/unidic/) for MeCab 2.1.2, by the UniDic Consortium | [BSD](licences/japanese.txt), one of the three it offers |
| Korean | 645,976 | 3.5 MB | [mecab-ko-dic](https://bitbucket.org/eunjeon/mecab-ko-dic) 2.1.1-20180720, by Yongwoon Lee and Yungho Yu | [Apache 2.0](licences/korean.txt) |

All are changed: put into the form below, without what isn't needed to cut text (readings, parts of speech) and without words that can't come up, such as those with letters of other scripts. `conformance/text/dictionaries.py` writes the files from the originals, whose checksums it has. Never edit them by hand.

**German is left out.** charabia cuts German compounds (`Interkulturalität` into `inter`, `kulturalität`) in fields that are said to be German. Its list comes from igerman98, which is under the LGPL, so it can't be part of this program. German words stay whole here, and a search doesn't find the parts of a compound.

## Form

Everything is arrays of bytes, or of 64-bit numbers for what the costs share, since those can be longer. Numbers have as many bits as they need, one right after the other.

- **`Words`**: the words, as a graph of characters. It's a tree whose equal parts are there once, since many words end the same way: the 645,976 Korean words take 703,125 nodes in 164,368 lists instead of about a million nodes. The nodes that can come after another are next to each other, so a node needs only its character and four bits: whether a word ends there, whether anything comes after it, whether it's the last of its list, and whether it's not the first to lead to the list after it. Only then it says which list that is. Counting bits gives the rest.
- **`Weighted`** (Chinese): the words and how likely each is. Of the nodes where words end, each has the number of its weight, common ones in fewer bits.
- **`Costed`** (Japanese and Korean): the words and what MeCab knows of each, which is its cost and its class before and after others. Words with the same of these share it. What follows from a word's last character isn't kept: Korean has classes that only differ by whether it ends in a consonant.
- **`Costs`**: what it costs to have one class after another, a big table. MeCab added these costs up from parts with fractions and then rounded them. So a cell is the sum of a number that groups of rows share and one that groups of columns share, both in sixteenths, rounded the same way. What is left over is nothing in eleven of twelve cells for Japanese and in 31 of 32 for Korean, and is kept next to each other for each 128 columns of a row. The shared numbers have 18 bits each. `conformance/text/fit.py` finds the groups.
- **`Recent`**: the last nodes of a graph that were visited, for whoever walks it a lot.

**What never matters is left out.** Something a word can be isn't kept if another way through its characters costs less whatever stands before and after it. `conformance/text/hopeless.py` proves that for each. The cuts stay the same, and there is less to try: Korean takes 7% fewer processor instructions for it.
