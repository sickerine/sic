# Third-party notices

sic is under the GNU Affero General Public License, version 3 only (see [LICENSE](LICENSE)). Code published before was under the [MIT licence](NOTICE-MIT.md). The parts below come from others or are made from their work, and keep their own licences. Each entry says which files, whose work and which licence.

## Blood: MIT

Every build of sic has parts of [Blood](https://github.com/anomalyco/blood) in it: its runtime, its standard library and its packages for HTTP, TLS, Brotli, TOML and caches.

- Copyright (c) 2026 Anomaly
- The licence is [below](#mit-license). Blood's own [notices](https://github.com/anomalyco/blood/blob/HEAD/THIRD-PARTY-NOTICES.md) name whose work is in those parts. In the programs to download, they're in the folder `blood`.

## Word lists

All are changed: put into another form, and without what isn't needed to cut text. [dictionaries/README.md](dictionaries/README.md) says how.

| Files in `dictionaries/` | Made from | Copyright | Licence |
|---|---|---|---|
| `thai.blood` | [PyThaiNLP](https://github.com/PyThaiNLP/pythainlp), `words_th.txt` | given up by the PyThaiNLP project | [CC0 1.0](dictionaries/licences/thai.txt) |
| `khmer.blood` | [ICU](https://github.com/unicode-org/icu), `khmerdict.txt` | Unicode, Inc. and others; International Business Machines Corporation and others | [Unicode License V3](dictionaries/licences/khmer.txt) |
| `chinese.blood` | [jieba](https://github.com/fxsjy/jieba) 0.42.1, `dict.txt` | 2013 Sun Junyi | [MIT](dictionaries/licences/chinese.txt) |
| `japanese.blood`, `japanese_words.blood`, `japanese_costs.blood`, `japanese_shared.blood` | [UniDic](https://clrd.ninjal.ac.jp/unidic/) for MeCab 2.1.2 | 2011-2013 The UniDic Consortium | [BSD](dictionaries/licences/japanese.txt), chosen from the three it offers |
| `korean.blood`, `korean_words.blood`, `korean_costs.blood`, `korean_shared.blood` | [mecab-ko-dic](https://bitbucket.org/eunjeon/mecab-ko-dic) 2.1.1-20180720 | Yongwoon Lee and Yungho Yu | [Apache 2.0](dictionaries/licences/korean.txt) |

## Unicode data: Unicode License V3

`text/tables.blood` and `embed/tables.blood` are worked out from the Unicode Character Database.

- Copyright © 1991-2026 Unicode, Inc.
- The licence is in [dictionaries/licences/khmer.txt](dictionaries/licences/khmer.txt).

## charabia: MIT

The separators in `text/tables.blood` are those of [charabia](https://github.com/meilisearch/charabia).

- Copyright (c) 2020-2025 Meili SAS
- The licence is [below](#mit-license).

## kVariants: MIT

The variants of Chinese characters in `text/tables.blood` come from [kVariants](https://github.com/hfhchan/irg/blob/master/kVariants.md), by way of charabia.

- Copyright (c) 2018 Henry Chan
- The licence is [below](#mit-license).

## whatlang: MIT

`text/trigrams.blood` is made from the language profiles of [whatlang](https://github.com/greyblake/whatlang-rs) 0.18.0.

- Copyright (c) 2017 Sergey Potapov
- Copyright (c) 2014 Titus Wormer
- Copyright (c) 2008 Kent S Johnson
- Copyright (c) 2006 Jacob R Rideout
- Copyright (c) 2004 Maciej Ceglowski
- The licence is [below](#mit-license).

## Meilisearch: MIT

Taken from the MIT parts of [Meilisearch](https://github.com/meilisearch/meilisearch) 1.60.1:

- `conformance/official/` has changes to its tests, with the lines around them, and stands in for parts of its interface.
- Error messages, descriptions and default texts that a client can see are the same word for word, such as the prompts for chats in `server/admin.blood`. Some of the messages come from libraries that Meilisearch uses, among them [Rhai](https://github.com/rhaiscript/rhai) and [liquid-rust](https://github.com/cobalt-org/liquid-rust), both under MIT or Apache 2.0.
- Copyright (c) 2019-2025 Meili SAS
- The licence is [below](#mit-license).

## Snowball: BSD 3-Clause

`bm25/english.blood` is written in Blood after the [English stemmer](https://snowballstem.org/algorithms/english/stemmer.html) of Snowball, with its lists of endings and exceptions.

```
Copyright (c) 2001, Dr Martin Porter
Copyright (c) 2004,2005, Richard Boulton
Copyright (c) 2013, Yoshiki Shibukawa
Copyright (c) 2006-2025, Olly Betts
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:

  1. Redistributions of source code must retain the above copyright notice,
     this list of conditions and the following disclaimer.
  2. Redistributions in binary form must reproduce the above copyright notice,
     this list of conditions and the following disclaimer in the documentation
     and/or other materials provided with the distribution.
  3. Neither the name of the Snowball project nor the names of its contributors
     may be used to endorse or promote products derived from this software
     without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## MIT License

For Blood, charabia, kVariants, whatlang and Meilisearch, each with its copyright above:

```
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
