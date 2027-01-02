# sic and Meilisearch in other languages

Articles from the English, German, Thai, Chinese, Japanese and Korean Wikipedia, loaded into both and searched. We count the processor's instructions, because they come out nearly the same each time, also on a shared machine. They aren't seconds. **Bold** is where sic is better or level.

- **The answers matched** on documents, order, scores, totals and marks with the defaults of nightly.32.
- **Loading** takes sic 7 to 27 times fewer instructions. Chinese, Japanese and Korean cost it 3 to 7 times as much as English, because it has to find the words first. In Korean and Japanese that was about 80% of the work in nightly.30.
- **Searching** takes sic fewer instructions on average for titles, typing, several words, misspelled titles and phrases.
- **Some very common words are where Meilisearch is cheaper,** in English too. In the middle of each language's searches nightly.32 needs 0.4 to 0.6 times as many instructions, but 102 of the 360 take it more, and the worst one of each language 3 to 26 times as many. That fell to 73 in nightly.33, rose to 79 in nightly.42 and fell to [67 in nightly.43](#very-common-words-in-nightly43).
- **Among the slowest searches** Meilisearch is also cheaper with four of six languages for common words, three for phrases, two for three words, and one each for typing and misspelled titles. Slow means that 95 of 100 need less.
- **German compounds are the known difference.** Once an index is told that its text is German, Meilisearch also finds the parts of *Brühtrog*, and sic doesn't. The word list for that has a [licence](../dictionaries/README.md) that sic can't take on. German without that setting is the same in both.

<!-- languages -->
sic 741739fb and Meilisearch 1.60.2, 2026-12-31, 80,000 articles in each language. The cheaper of 2 rounds in turns.

| to load 1 MB of text | Meilisearch | sic | sic takes | sic, English = 1 |
|---|---:|---:|---:|---:|
| English | 5,522 | **207** | **27× less** | 1.0 |
| German | 5,863 | **222** | **26× less** | 1.1 |
| Thai | 3,434 | **385** | **8.9× less** | 1.9 |
| Chinese | 7,577 | **700** | **11× less** | 3.4 |
| Japanese | 7,515 | **1,042** | **7.2× less** | 5.0 |
| Korean | 10,493 | **1,404** | **7.5× less** | 6.8 |

| to answer, sic takes | a title | while typing | three words | a common word |
|---|---:|---:|---:|---:|
| English | **4.2× less** | **1.5× less** | **1.8× less** | **1.3× less** |
| German | **5.9× less** | **2.2× less** | **2.8× less** | **1.4× less** |
| Thai | **2.1× less** | **1.5× less** | **2.3× less** | **1.2× less** |
| Chinese | **3.6× less** | **3.2× less** | **4.0× less** | **the same** |
| Japanese | **3.0× less** | **4.3× less** | **2.0× less** | 1.2× more |
| Korean | **5.3× less** | **11× less** | **5.0× less** | **1.7× less** |

Millions of instructions, and the mean of all searches of a kind. The common word that sic needs most for:

|  | word | Meilisearch | sic |
|---|---:|---:|---:|
| English | refer | 12 | 33 |
| German | wurde | 8 | 81 |
| Thai | ได้แ | 13 | 69 |
| Chinese | 參考 | 15 | 52 |
| Japanese | 年に | 8 | 198 |
| Korean | 있다 | 107 | 146 |

None of these 3,386 searches had another answer. With the language set to German it was 534 of 590, and loading 1 MB took sic 508.

<details>
<summary>All searches in millions of instructions, disk and memory</summary>

| a title | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 12.3 | **2.95** | 27.9 | **8.43** |
| German | 17.9 | **3.03** | 49.5 | **12.3** |
| Thai | 21.2 | **9.97** | 58.8 | **27.9** |
| Chinese | 12.0 | **3.39** | 38.1 | **12.2** |
| Japanese | 16.3 | **5.44** | 61.7 | **21.8** |
| Korean | 21.9 | **4.14** | 149 | **11.5** |
| Japanese, set | 16.6 | **5.11** | 61.6 | **18.5** |
| German, set | 18.4 | **3.03** | 47.6 | **12.3** |

| while typing | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 7.59 | **4.95** | 13.0 | 18.5 |
| German | 8.6 | **3.99** | 17.5 | **15.9** |
| Thai | 13.9 | **9.43** | 38.5 | **23.6** |
| Chinese | 11.0 | **3.39** | 24.6 | **9.9** |
| Japanese | 13.7 | **3.17** | 52.8 | **9.63** |
| Korean | 38.8 | **3.4** | 169 | **9.21** |
| Japanese, set | 13.4 | **3.07** | 52.8 | **10.2** |
| German, set | 8.76 | **4.1** | 16.9 | **15.9** |

| three words | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 15.3 | **8.47** | 24.5 | 42.5 |
| German | 17.3 | **6.19** | 34.7 | **24.9** |
| Thai | 27.6 | **11.8** | 81.5 | **25.3** |
| Chinese | 16.1 | **4.06** | 29.8 | **8.33** |
| Japanese | 21.5 | **10.9** | 52.3 | 62.1 |
| Korean | 41.9 | **8.42** | 113 | **19.3** |
| Japanese, set | 21.4 | **10.9** | 52.1 | 62.0 |
| German, set | 20.6 | **6.2** | 42.3 | **24.9** |

| a common word | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 7.94 | **5.91** | 13.9 | 22.7 |
| German | 11.2 | **7.83** | 57.4 | **27.0** |
| Thai | 13.6 | **11.7** | 40.4 | 46.0 |
| Chinese | 8.35 | **8.61** | 16.4 | 33.7 |
| Japanese | 12.9 | 16.1 | 53.8 | 177 |
| Korean | 19.6 | **11.5** | 67.7 | **44.3** |
| Japanese, set | 13.1 | 16.8 | 53.8 | 177 |
| German, set | 7.77 | **7.84** | 14.2 | 27.1 |

| a misspelled title | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 13.5 | **3.93** | 34.8 | **14.7** |
| German | 10.8 | **4.76** | 21.6 | 29.9 |
| Thai | 20.6 | **12.1** | 45.6 | **25.1** |
| Chinese | 10.6 | **3.29** | 25.5 | **6.73** |
| Japanese | 16.1 | **5.6** | 61.3 | **21.2** |
| Korean | 16.9 | **4.22** | 92.0 | **10.7** |
| Japanese, set | 16.1 | **5.31** | 61.2 | **20.2** |
| German, set | 11.1 | **4.76** | 35.1 | **29.9** |

| a phrase of three words | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 3.32 | **2.03** | 5.34 | 14.7 |
| German | 3.18 | **2.52** | 7.39 | 16.8 |
| Thai | 2.53 | **1.03** | 5.57 | **2.78** |
| Chinese | 3.02 | **1.09** | 5.75 | **4.13** |
| Japanese | 2.69 | **1.54** | 5.76 | 8.1 |
| Korean | 2.92 | **1.33** | 5.48 | **5.02** |
| Japanese, set | 2.69 | **1.55** | 5.76 | 8.16 |
| German, set | 3.32 | **2.52** | 7.97 | 16.8 |

| a title, with marks in the hits | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 33.3 | **5.82** | 56.0 | **17.1** |
| German | 43.5 | **6.21** | 90.8 | **16.8** |
| Thai | 52.6 | **26.8** | 107 | **59.4** |
| Chinese | 40.1 | **12.6** | 76.1 | **29.6** |
| Japanese | 62.7 | **25.7** | 117 | **54.3** |
| Korean | 75.5 | **19.6** | 220 | **40.9** |
| Japanese, set | 59.4 | **24.2** | 115 | **48.0** |
| German, set | 53.6 | **11.7** | 108 | **25.7** |

| megabytes | Meilisearch, on disk | sic, on disk | Meilisearch, most memory | sic, most memory |
|---|---:|---:|---:|---:|
| English, 74.6 MB of text | 891 | **51.5** | 1,915 | **651** |
| German, 85.0 MB of text | 1,133 | **58.6** | 2,114 | **758** |
| Thai, 111 MB of text | 866 | **45.5** | 1,989 | **515** |
| Chinese, 56.9 MB of text | 802 | **52.9** | 1,848 | **460** |
| Japanese, 87.7 MB of text | 949 | **68.4** | 2,099 | **608** |
| Korean, 65.1 MB of text | 1,066 | **48.2** | 2,133 | **458** |
| Japanese, set, 87.7 MB of text | 935 | **67.5** | 2,045 | **603** |
| German, set, 85.0 MB of text | 949 | **58.6** | 1,954 | **758** |

</details>
<!-- end -->

A megabyte of Chinese, Japanese, Korean or Thai has about 0.4 million letters, and one of English a million.

The first letter that's typed is dear in some languages: 5 million instructions in Korean and Japanese and 10 in Thai, against 0.6 in English. Meilisearch needs 55 in Korean, 16 in Japanese and 6 in Thai and English, so in Thai it's ahead there.

Counted in processor cycles, sic is ahead in the same kinds. For common words it needs 0.6 to 0.9 times as many as Meilisearch, and 1.3 in Japanese.

## Very common words in nightly.43

Of the same 360 searches, 67 cost sic more instructions than Meilisearch. They include 20 in Thai, 15 in Japanese, 12 in Chinese, 9 in German, 8 in English and 3 in Korean. The largest ratio is for *とし*. The cost of *した* fell from 9.6 times that of Meilisearch in nightly.42 to 1.5 times.

| Million instructions | Meilisearch 1.60.2 | sic nightly.43 |
|---|---:|---:|
| All 360 | 4,416 | **2,634** |
| *wurde*, German | 7.6 | 7.7 |
| *年に*, Japanese | 7.7 | 37.5 |
| *され*, Japanese | 8.1 | 28.9 |
| *とな*, Japanese | 10.0 | 42.2 |
| *した*, Japanese | 6.8 | 10.1 |
| *とし*, Japanese | 7.4 | 59.1 |

The [first pass](https://github.com/sickerine/sic/actions/runs/53328891240), counted as in nightly.33, gave the same 67 dearer searches and 2,650 million instructions against 4,418 million. The table and README take the median for each search over five more passes. Ratios use the counts before rounding.

With the new default order, 358 of 360 answers matched on documents, order, scores to six decimal places and totals. In *特徴* and *รแข่* the pages and scores differed, and for *特徴* sic counted 433 hits against 416. With [`--search-mode=meilisearch`](https://github.com/sickerine/sic/actions/runs/53328891240) all 360 matched.

We used a4be54585 for nightly.43, built with thin LTO and no training profile. We left the language setting unset. For each language we took the 20 warm-up titles and the 60 common searches from `languages.py`. We asked for the first 20 hits with just ID and title. We asked for scores separately, outside the count. The other tables on this page keep their original versions.

## Very common words in nightly.33

The same 360 common words, counted again with sic fbb031c42, which went into nightly.33, and Meilisearch 1.60.2. Millions of instructions.

| 360 common words | Meilisearch | nightly.32 | nightly.33 |
|---|---:|---:|---:|
| all together | 4,420 | 4,774 | **2,882** |
| dearer for sic than for Meilisearch | | 115 | 73 |
| *wurde*, German | 7.6 | 109.9 | 8.4 |
| *年に*, Japanese | 7.7 | 261.3 | 43.3 |
| *され*, Japanese | 8.1 | 242.5 | 31.6 |
| *とな*, Japanese | 10.1 | 230.4 | 48.4 |

All 360 answers were the same in that run. The three Japanese pairs shown here cost about 4 to 6 times as much as in Meilisearch. The nightly.32 column here used one pass, which gave 115 dearer searches. The full nightly.32 tables at the top take the cheaper of two passes and give 102.

## How it was measured

- **Texts:** 80,000 articles for each language from Wikimedia's [`wikipedia` set](https://huggingface.co/datasets/wikimedia/wikipedia) of November 2023, taken from all over it. Of each we took whole paragraphs from the beginning until there were 1,000 bytes. That makes 57 to 111 MB for a language. Titles and texts are searched.
- **Searches:** 60 of each kind, made by one rule for all languages, and 25 titles typed letter by letter, up to ten letters. A common word is one of the 60 that come up most when words are drawn from the texts. Where no spaces separate words, two letters count as one in Chinese and Japanese, and four in Thai, so some of them are only parts of words.
- **Set** in the full numbers means that `localizedAttributes` names the language. Otherwise both guess it.
- **Machine:** one of GitHub's with four Arm64 processors. Each server had one of them, and up to four languages ran at the same time, each on its own.
- **sic** is the download of nightly.32 for Arm64, made from 741739fb just before the release. Until it's published it calls itself by another number.

## Repeat it

On Linux, where programs may read the processor's counters, with `pyarrow` for Python and both servers at hand:

```sh
python3 bench/languages.py fetch texts                              # up to 1 GB to download
python3 bench/languages.py run ./sic-server ./meilisearch texts out.json
python3 bench/languages.py keep out.json 741739fb 1.60.2            # the versions, as the page should name them
python3 bench/readme.py write
```
