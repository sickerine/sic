# sic

A search engine written from scratch in [Blood](https://github.com/anomalyco/blood). The aim is a drop-in replacement for Meilisearch: the same API, the same answers, a fraction of the time and the disk space.

It isn't usable yet. [DESIGN.md](DESIGN.md) says how it works and where it's going, and [AGENTS.md](AGENTS.md) how to work on it.

The word lists in [dictionaries](dictionaries/README.md) come from PyThaiNLP, ICU, jieba, UniDic and mecab-ko-dic, each under its own licence.

## Search by meaning without a service

An embedder can run inside sic. It's off unless an index's settings name it:

```json
{"embedders": {"mine": {"source": "builtIn", "documentTemplate": "{{doc.title}} {{doc.abstract}}", "documentTemplateMaxBytes": 2000}}}
```

Then search with `"hybrid": {"embedder": "mine", "semanticRatio": 0.5}` as in Meilisearch, which doesn't have this source. `"model": "multilingual"` takes the second of two models:

| `model` | runs | for | licence | file |
|---|---|---|---|---|
| `english`, if none is given | [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) | English | Apache 2.0 | 94 MB |
| `multilingual` | [bekko-embedding-v1-a8m](https://huggingface.co/hotchpotch/bekko-embedding-v1-a8m) | many languages | MIT | 446 MB |

The first index that names a model fetches it from the Hugging Face Hub into the folder `models` of the database. After that nothing leaves the computer. Until then, nothing is fetched, kept or shown.

What to expect, with titles and abstracts of papers in English:

| | without | `english` | `multilingual` |
|---|---|---|---|
| 1,000 abstracts on one core | 0.13 s | 100 s | 62 s |
| 1,000 abstracts on eight cores | 0.04 s | 19 s | 14 s |
| a question | 0.4 ms | 10 ms | 7 ms |
| a question, nothing in memory yet | 4.6 ms | 81 ms | 57 ms |
| more on disk per document | | 195 bytes | 195 bytes |
| nDCG@10, words alone | 17.3 | | |
| nDCG@10, `semanticRatio` 0.5 | | 41.8 | 40.5 |
| nDCG@10, by meaning alone | | 43.7 | 42.1 |

- Times are medians of five runs on an Apple M5 with other work going on, over 150 abstracts on one core and 500 on eight. The abstracts have about 310 tokens (pieces of words). The time grows with the length: on one core a text of 32, 128 and 512 tokens takes 8, 36 and 170 ms with `english`, and 6, 26 and 112 ms with `multilingual`.
- `documentTemplateMaxBytes` is 400 unless you set it, as in Meilisearch: about 100 tokens, so a third of the time, and most of an abstract isn't read. `english` reads at most 512 tokens and `multilingual` 8,192.
- Of the 195 bytes, 72 are read to find documents and 100 more for the best 200 of them. The rest is overhead.
- nDCG@10 goes from 0 to 100 and is the mean over four public sets of questions with judged papers. The words are ranked by Meilisearch's rules, which want most words of a question to be there. [embed/quality.md](embed/quality.md) has every set, other languages and larger collections.
- In other languages than English use `multilingual`: `english` finds next to nothing in many of them.
- The lists that let a search skip most vectors are laid out from the first documents an index gets. If those are few, every search reads all vectors, 72 MB for a million. What's found stays the same.
