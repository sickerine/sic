# sic and Meilisearch in other languages

Articles from the English, German, Thai, Chinese, Japanese and Korean Wikipedia, loaded into both and searched. We count the processor's instructions, because they come out nearly the same each time, also on a shared machine. They aren't seconds. **Bold** is where sic is better or level.

- **The answers are the same** with default settings: documents, order, scores, totals and marks.
- **Loading** takes sic 6 to 27 times fewer instructions. Chinese, Japanese and Korean cost it 4 to 8 times as much as English, because it has to find the words first. In Korean and Japanese that is about 80% of the work.
- **Searching** takes sic fewer instructions on average for titles, typing, several words, misspelled titles and phrases.
- **Very common words are where Meilisearch is cheaper,** in English too. In the middle of these searches both need about the same, but the dearest one of each language costs sic 5 to 35 times as much.
- **Among the slowest searches** Meilisearch is also cheaper with four of six languages for phrases, two each for typing and three words, and one for misspelled titles. Slow means that 95 of 100 need less.
- **German compounds are the known difference.** Once an index is told that its text is German, Meilisearch also finds the parts of *Brühtrog*, and sic doesn't. The word list for that has a [licence](../dictionaries/README.md) that sic can't take on. German without that setting is the same in both.

<!-- languages -->
sic 4f2bb6b3 and Meilisearch 1.60.2, 2026-12-30, 80,000 articles in each language. The cheaper of 2 rounds in turns.

| to load 1 MB of text | Meilisearch | sic | sic takes | sic, English = 1 |
|---|---:|---:|---:|---:|
| English | 5,519 | **208** | **27× less** | 1.0 |
| German | 5,858 | **225** | **26× less** | 1.1 |
| Thai | 3,434 | **458** | **7.5× less** | 2.2 |
| Chinese | 7,579 | **760** | **10× less** | 3.7 |
| Japanese | 7,514 | **1,161** | **6.5× less** | 5.6 |
| Korean | 10,492 | **1,615** | **6.5× less** | 7.8 |

| to answer, sic takes | a title | while typing | three words | a common word |
|---|---:|---:|---:|---:|
| English | **2.8× less** | **1.2× less** | **1.3× less** | 1.5× more |
| German | **3.7× less** | **1.7× less** | **1.9× less** | 1.5× more |
| Thai | **1.9× less** | **1.2× less** | **2.0× less** | 1.5× more |
| Chinese | **3.0× less** | **2.5× less** | **3.2× less** | 1.7× more |
| Japanese | **2.6× less** | **2.9× less** | **1.6× less** | 2.1× more |
| Korean | **3.9× less** | **7.5× less** | **3.6× less** | 1.2× more |

Millions of instructions, and the mean of all searches of a kind. The common word that sic needs most for:

|  | word | Meilisearch | sic |
|---|---:|---:|---:|
| English | with | 7 | 61 |
| German | und | 6 | 133 |
| Thai | เป็น | 16 | 243 |
| Chinese | 參考 | 15 | 76 |
| Japanese | 年に | 8 | 281 |
| Korean | 는 | 6 | 211 |

None of these 3,386 searches had another answer. With the language set to German it was 534 of 590, and loading 1 MB took sic 572.

<details>
<summary>All searches in millions of instructions, disk and memory</summary>

| a title | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 12.3 | **4.48** | 27.9 | **12.4** |
| German | 17.9 | **4.91** | 49.5 | **17.4** |
| Thai | 21.3 | **11.2** | 58.8 | **32.8** |
| Chinese | 12.0 | **4.05** | 38.1 | **14.7** |
| Japanese | 16.3 | **6.28** | 61.8 | **26.5** |
| Korean | 21.9 | **5.61** | 149 | **15.7** |
| Japanese, set | 16.6 | **5.83** | 61.6 | **22.0** |
| German, set | 18.4 | **4.91** | 47.6 | **17.4** |

| while typing | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 7.6 | **6.31** | 13.0 | 23.4 |
| German | 8.59 | **5.08** | 17.5 | 19.2 |
| Thai | 13.9 | **11.6** | 38.5 | **31.7** |
| Chinese | 11.0 | **4.32** | 24.6 | **12.9** |
| Japanese | 13.7 | **4.71** | 52.9 | **13.0** |
| Korean | 38.8 | **5.2** | 169 | **12.0** |
| Japanese, set | 13.4 | **4.59** | 52.7 | **13.7** |
| German, set | 8.76 | **5.23** | 16.9 | 19.2 |

| three words | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 15.3 | **11.6** | 24.5 | 54.1 |
| German | 17.3 | **9.11** | 34.7 | **33.1** |
| Thai | 27.6 | **14.0** | 81.5 | **30.5** |
| Chinese | 16.1 | **5.03** | 29.8 | **10.1** |
| Japanese | 21.5 | **13.0** | 52.2 | 95.1 |
| Korean | 41.9 | **11.7** | 113 | **25.9** |
| Japanese, set | 21.4 | **13.1** | 52.1 | 95.0 |
| German, set | 20.6 | **9.12** | 42.3 | **33.1** |

| a common word | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 7.94 | 11.8 | 13.9 | 48.5 |
| German | 11.2 | 16.8 | 57.4 | 86.5 |
| Thai | 13.6 | 21.1 | 40.3 | 89.1 |
| Chinese | 8.35 | 13.8 | 16.4 | 48.6 |
| Japanese | 12.9 | 26.6 | 53.8 | 246 |
| Korean | 19.6 | 23.1 | 67.7 | 78.6 |
| Japanese, set | 13.0 | 28.7 | 53.8 | 246 |
| German, set | 7.77 | 16.8 | 14.3 | 86.5 |

| a misspelled title | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 13.5 | **6.03** | 34.8 | **22.2** |
| German | 10.8 | **7.74** | 21.6 | 44.2 |
| Thai | 20.6 | **13.4** | 45.6 | **26.5** |
| Chinese | 10.6 | **3.94** | 25.5 | **8.13** |
| Japanese | 16.1 | **5.03** | 61.3 | **12.6** |
| Korean | 16.9 | **6.18** | 92.0 | **15.5** |
| Japanese, set | 16.1 | **4.67** | 61.2 | **12.6** |
| German, set | 11.1 | **7.74** | 35.1 | 44.2 |

| a phrase of three words | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 3.32 | **2.31** | 5.32 | 16.6 |
| German | 3.18 | **3.04** | 7.43 | 21.6 |
| Thai | 2.53 | **1.12** | 5.56 | **3.45** |
| Chinese | 3.02 | **1.25** | 5.75 | **5.48** |
| Japanese | 2.69 | **1.66** | 5.77 | 8.75 |
| Korean | 2.91 | **1.46** | 5.5 | 6.11 |
| Japanese, set | 2.69 | **1.66** | 5.78 | 8.81 |
| German, set | 3.33 | **3.04** | 7.97 | 21.6 |

| a title, with marks in the hits | Meilisearch, mean | sic, mean | Meilisearch, slow | sic, slow |
|---|---:|---:|---:|---:|
| English | 33.2 | **7.77** | 56.0 | **20.5** |
| German | 43.4 | **8.39** | 90.8 | **21.6** |
| Thai | 52.6 | **31.4** | 107 | **70.5** |
| Chinese | 40.1 | **14.2** | 76.1 | **34.3** |
| Japanese | 62.7 | **29.6** | 117 | **62.8** |
| Korean | 75.5 | **23.6** | 220 | **51.9** |
| Japanese, set | 59.3 | **28.0** | 115 | **55.2** |
| German, set | 53.6 | **15.0** | 108 | **32.4** |

| megabytes | Meilisearch, on disk | sic, on disk | Meilisearch, most memory | sic, most memory |
|---|---:|---:|---:|---:|
| English, 74.6 MB of text | 891 | **50.0** | 1,917 | **651** |
| German, 85.0 MB of text | 1,133 | **57.0** | 2,132 | **758** |
| Thai, 111 MB of text | 866 | **44.4** | 1,996 | **515** |
| Chinese, 56.9 MB of text | 802 | **52.3** | 1,847 | **479** |
| Japanese, 87.7 MB of text | 949 | **66.7** | 2,110 | **622** |
| Korean, 65.1 MB of text | 1,066 | **47.5** | 2,141 | **470** |
| Japanese, set, 87.7 MB of text | 935 | **66.7** | 2,048 | **620** |
| German, set, 85.0 MB of text | 949 | **57.0** | 1,954 | **758** |

</details>
<!-- end -->

A megabyte of Chinese, Japanese, Korean or Thai has about 0.4 million letters, and one of English a million.

The first letter that's typed is dear in some languages: 12 million instructions in Korean and Japanese and 14 in Thai, against 0.8 in English. Meilisearch needs 55 in Korean, 16 in Japanese and 6 in Thai and English, so in Thai it's ahead there.

Counted in processor cycles, sic is ahead in the same kinds, and common words are closer: it needs 1.0 to 1.9 times as many as Meilisearch.

## How it was measured

- **Texts:** 80,000 articles for each language from Wikimedia's [`wikipedia` set](https://huggingface.co/datasets/wikimedia/wikipedia) of November 2023, taken from all over it. Of each we took whole paragraphs from the beginning until there were 1,000 bytes. That makes 57 to 111 MB for a language. Titles and texts are searched.
- **Searches:** 60 of each kind, made by one rule for all languages, and 25 titles typed letter by letter, up to ten letters. A common word is one of the 60 that come up most when words are drawn from the texts. Where no spaces separate words, two letters count as one in Chinese and Japanese, and four in Thai, so some of them are only parts of words.
- **Set** in the full numbers means that `localizedAttributes` names the language. Otherwise both guess it.
- **Machine:** one of GitHub's with four Arm64 processors. Each server had one of them, and up to four languages ran at the same time, each on its own.
- **sic** is the code of nightly.30 before its release, in the ordinary build and not the slightly faster one that people download.

## Repeat it

On Linux, where programs may read the processor's counters, with `pyarrow` for Python and both servers at hand:

```sh
python3 bench/languages.py fetch texts                              # up to 1 GB to download
python3 bench/languages.py run ./sic-server ./meilisearch texts out.json
python3 bench/languages.py keep out.json 4f2bb6b3 1.60.2            # the versions, as the page should name them
python3 bench/readme.py write
```
