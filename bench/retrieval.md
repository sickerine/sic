# How good the answers are

Public sets of questions with documents that people judged, asked of each engine's own server over HTTP, 27 and 28 December 2026. The versions stand above the tables.

- **Until nightly.37, sic's `/search` was as weak on questions as Meilisearch with the defaults, because it ranked the same.** It wanted the words to be there, all if it could, which suits a few words typed into a box and not a sentence. Asked by words, every question got the same documents in the same order from both. Since nightly.37 the default search ranks questions by relevance; see [The default search](#the-default-search).
- **With words alone sic's `/ask` and Elasticsearch are level.** The mean difference is smaller than what chance can do. sic is ahead in trec-covid and litsearch, Elasticsearch in cqadupstack-gaming.
- **By meaning sic, Meilisearch and Elasticsearch find about the same**, since they were given the same vectors. sic and Meilisearch keep them whole here. Elasticsearch looks at short codes first, which costs it about a point in fiqa and 0.2 over all sets.
- **Mixing adds little to meaning alone**: just under a point for sic and for Elasticsearch, and nothing for Meilisearch, whose best weight leaves nearly nothing to the words. Mixed, sic and Elasticsearch are level: the difference is smaller than what chance can do. sic is ahead in arguana, Elasticsearch in cqadupstack-gaming.
- **The model inside sic's server gives answers about a point worse** than the same model's vectors made outside: 3 points in cqadupstack-gaming, 1 to 2 in litsearch, fiqa and arguana, less in the others, and in scifact it's slightly better. It keeps short codes instead of whole vectors, which may be why; we haven't checked.
- **Quickwit is level with sic and Elasticsearch in words as they are spelled.** It has no word forms in this release and no vectors.
- **Typesense is weak on whole questions**, like Meilisearch, since it too wants most words to be there. By meaning it loses 11 points in litsearch and at most about one elsewhere, and mixing makes it a little worse on the whole.

## The default search

Since nightly.37 sic's plain `/search` puts the documents with all the words first, in Meilisearch's order, and fills the first twenty places with the most relevant others; from five words on it ranks by relevance throughout ([how](../server/README.md#word-searches)). The same twelve public sets, asked with no options at all, on 1 January 2027. nDCG@10, **bold** the best of a row.

sic 9b974824 (measured as 161fb9ba, the same change on the commit before), Elasticsearch 9.5.5.

| nDCG@10 | questions | Meilisearch's order | Elasticsearch's default | sic's default |
|---|---:|---:|---:|---:|
| scifact | 300 | 37.7 | 66.1 | **68.9** |
| nfcorpus | 323 | 25.7 | 30.7 | **32.6** |
| scidocs | 1,000 | 4.7 | 14.9 | **15.6** |
| litsearch | 597 | 1.1 | 39.9 | **43.8** |
| trec-covid | 50 | 18.8 | 59.4 | **65.5** |
| fiqa | 648 | 6.3 | 23.9 | **26.0** |
| arguana | 1,401 | 15.1 | 45.8 | **47.4** |
| cqadupstack-gaming | 1,595 | 30.3 | 47.1 | **48.9** |
| US shopping queries | 5,000 | 51.6 | 50.2 | **55.3** |
| WANDS | 480 | 50.9 | 67.4 | **68.8** |
| BRIGHT economics | 103 | 4.3 | **12.0** | 11.4 |
| MultiHop-RAG | 2,255 | 7.0 | 70.9 | **73.3** |
| mean of 12 sets | | 21.1 | 44.0 | **46.4** |

Two more sets were kept aside while the rule was made and asked only once, of a slightly earlier form of it (401507282), against Meilisearch's order: Touché-2020, 49 questions, 23.7 to 34.5, and ANTIQUE, 200 questions, 3.9 to 39.6. Elasticsearch wasn't asked those.

- *Meilisearch's order* is sic's `/search` before nightly.37, which gave every question of the first eight sets the same documents in the same order as Meilisearch 1.60.1 ([above](#three-engines)). `"matchingStrategy": "last"` or `--search-mode=meilisearch` still gives it.
- *Elasticsearch's default* is a `match` query with its `standard` analyzer, as under *words as spelled* above.
- *sic's default* is `/search` with the text and nothing else.
- The first eight sets are those [below](#the-sets). The US shopping queries are the first 5,000 of the US part of Amazon's [Shopping Queries Dataset](https://github.com/amazon-science/esci-data) (Apache 2.0) with their judged products. [WANDS](https://github.com/wayfair/WANDS) is Wayfair's (MIT), [BRIGHT](https://huggingface.co/datasets/xlangai/BRIGHT)'s economics part is under CC BY 4.0 and [MultiHop-RAG](https://huggingface.co/datasets/yixuantt/MultiHopRAG) under ODC-BY. Touché-2020 is from BEIR and [ANTIQUE](https://ciir.cs.umass.edu/downloads/Antique/) from the University of Massachusetts.
- The twelve sets were looked at while the rule was made, so they can't show alone that it's better. Touché and ANTIQUE weren't.
- In 10.3 million papers, two to four words with fewer than twenty full matches cost more than before, because the others are found and ranked too: with a narrow filter 10.6% more instructions, with distinct values 5.6% and with words alone 4.0%, and a few single searches several times as many. Over all 560 searches this build needs 1.6% fewer than nightly.36, each on a store it loaded itself.

## Three engines

Public sets of questions with documents that people judged, asked of the real servers. nDCG@10 goes from 0 to 100 and is 100 if the best documents come first. **Bold** is where no other is more than a point better. 27 and 28 December 2026.

<!-- retrieval -->
sic 3d6367af, Meilisearch 1.60.1 and Elasticsearch 9.5.5.

| nDCG@10, mean of 8 sets | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| words, with the defaults | 17.5 | 17.5 | 41.0 |
| words, set up for questions | **43.2** | 22.3 | 42.6 |
| by meaning | **52.4** | 52.3 | 52.1 |
| words and meaning | **53.2** | 52.3 | 52.9 |

<details>
<summary>Every set</summary>

| words, with the defaults | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| scifact | 37.7 | 37.7 | 66.1 |
| nfcorpus | 25.7 | 25.7 | 30.7 |
| scidocs | 4.7 | 4.7 | 14.9 |
| litsearch | 1.1 | 1.1 | 39.9 |
| trec-covid | 18.8 | 18.8 | 59.4 |
| fiqa | 6.3 | 6.3 | 23.9 |
| arguana | 15.1 | 15.1 | 45.8 |
| cqadupstack-gaming | 30.3 | 30.3 | 47.1 |

| words, set up for questions | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| scifact | **68.8** | 46.7 | 68.3 |
| nfcorpus | **32.4** | 26.9 | 32.2 |
| scidocs | **15.5** | 8.6 | 15.5 |
| litsearch | **42.4** | 3.7 | 41.1 |
| trec-covid | **65.5** | 23.6 | 61.4 |
| fiqa | **25.2** | 11.6 | 25.4 |
| arguana | **47.8** | 19.6 | 48.3 |
| cqadupstack-gaming | 47.7 | 37.6 | 49.1 |

| by meaning | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| scifact | **70.6** | 70.6 | 70.4 |
| nfcorpus | **36.6** | 36.6 | 36.6 |
| scidocs | **19.8** | 19.8 | 19.8 |
| litsearch | **50.3** | 50.2 | 50.0 |
| trec-covid | **82.0** | 82.0 | 82.1 |
| fiqa | **39.2** | 38.8 | 38.0 |
| arguana | **59.8** | 59.8 | 59.8 |
| cqadupstack-gaming | **60.7** | 60.6 | 60.3 |

| words and meaning | sic | Meilisearch | Elasticsearch |
|---|---:|---:|---:|
| scifact | **72.1** | 70.6 | 72.7 |
| nfcorpus | **37.5** | 36.6 | 37.8 |
| scidocs | **19.8** | 19.8 | 19.9 |
| litsearch | **52.1** | 50.2 | 52.3 |
| trec-covid | **83.9** | 82.0 | 83.8 |
| fiqa | **39.3** | 38.8 | 39.1 |
| arguana | **60.1** | 59.8 | 56.1 |
| cqadupstack-gaming | **60.4** | 60.6 | 61.3 |

</details>
<!-- end -->

- `/search` ranks like Meilisearch: every question got the same documents in the same order. That's made for a few words. For whole questions Elasticsearch's defaults are far better.
- `/ask` is made for questions. It's experimental and off by default, and stands behind sic's numbers for *set up for questions* and for *words and meaning*.
- With words set up for questions sic loses one set, cqadupstack-gaming, questions of a forum for players, by 1.4 points.
- With its [own model](../embedders/README.md#what-the-built-in-models-cost) instead of vectors made outside, sic gets 51.3 by meaning and 52.2 mixed, about a point less.
- All three got the same vectors, turned by chance so that Elasticsearch's one-bit codes can do their best. That changes no distance. Elasticsearch's own way of joining two rankings needs a paid licence, so its scores are added.

## Every engine

<!-- every -->
sic 3d6367af, Meilisearch 1.60.1, Elasticsearch 9.5.5, Typesense 30.2 and Quickwit 0.9.3.

| set | documents | questions |
|---|---:|---:|
| scifact | 5,183 | 300 |
| nfcorpus | 3,633 | 323 |
| scidocs | 25,657 | 1,000 |
| litsearch | 64,183 | 597 |
| trec-covid | 171,332 | 50 |
| fiqa | 57,638 | 648 |
| arguana | 8,674 | 1,401 |
| cqadupstack-gaming | 45,301 | 1,595 |

| mean over the sets | engine | nDCG@10 | against sic | Recall@100 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| words, the engine's own rules | sic | 17.5 |  | 22.7 | 22.6 |
| words, the engine's own rules | Meilisearch | 17.5 | +0.0 ±0.0 | 22.7 | 22.6 |
| words as spelled, BM25 | sic | 41.0 |  | 56.2 | 46.5 |
| words as spelled, BM25 | Elasticsearch | 41.0 | -0.1 ±0.1 | 56.0 | 46.5 |
| words as spelled, BM25 | Quickwit | 40.9 | -0.1 ±0.1 | 56.1 | 46.3 |
| words, set up for questions | sic | 43.2 |  | 59.1 | 48.8 |
| words, set up for questions | Meilisearch | 22.3 | -20.9 ±1.4 | 30.3 | 27.6 |
| words, set up for questions | Elasticsearch | 42.6 | -0.5 ±0.6 | 58.7 | 48.5 |
| words, set up for questions | Typesense | 19.2 | -24.0 ±1.3 | 24.4 | 24.6 |
| meaning | sic | 52.4 |  | 66.0 | 56.9 |
| meaning | Meilisearch | 52.3 | -0.1 ±0.1 | 65.8 | 56.8 |
| meaning | Elasticsearch | 52.1 | -0.2 ±0.2 | 64.8 | 56.8 |
| meaning | Typesense | 50.5 | -1.8 ±0.3 | 63.3 | 55.1 |
| words and meaning | sic | 53.2 |  | 66.0 | 57.9 |
| words and meaning | Meilisearch | 52.3 | -0.9 ±0.3 | 65.8 | 56.8 |
| words and meaning | Elasticsearch | 52.9 | -0.3 ±0.4 | 64.8 | 57.4 |
| words and meaning | Typesense | 50.0 | -3.2 ±0.5 | 59.9 | 55.0 |
| the same with `/search` | sic | 52.4 |  | 66.0 | 56.9 |
| meaning, built-in model | sic | 51.3 |  | 64.0 | 56.0 |
| words and meaning, built-in model | sic | 52.2 |  | 64.0 | 57.0 |

| nDCG@10 | engine | scifact | nfcorpus | scidocs | litsearch | trec-covid | fiqa | arguana | cqadupstack-gaming |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| words, the engine's own rules | sic | 37.7 | 25.7 | 4.7 | 1.1 | 18.8 | 6.3 | 15.1 | 30.3 |
| words, the engine's own rules | Meilisearch | 37.7 | 25.7 | 4.7 | 1.1 | 18.8 | 6.3 | 15.1 | 30.3 |
| words as spelled, BM25 | sic | 66.2 | 30.6 | 14.9 | 40.3 | 59.0 | 23.7 | 45.9 | 47.6 |
| words as spelled, BM25 | Elasticsearch | 66.1 | 30.7 | 14.9 | 39.9 | 59.4 | 23.9 | 45.8 | 47.1 |
| words as spelled, BM25 | Quickwit | 66.2 | 30.7 | 14.9 | 40.1 | 58.8 | 23.8 | 45.5 | 47.5 |
| words, set up for questions | sic | 68.8 | 32.4 | 15.5 | 42.4 | 65.5 | 25.2 | 47.8 | 47.7 |
| words, set up for questions | Meilisearch | 46.7 | 26.9 | 8.6 | 3.7 | 23.6 | 11.6 | 19.6 | 37.6 |
| words, set up for questions | Elasticsearch | 68.3 | 32.2 | 15.5 | 41.1 | 61.4 | 25.4 | 48.3 | 49.1 |
| words, set up for questions | Typesense | 48.7 | 24.6 | 6.2 | 1.9 | 20.6 | 6.7 | 14.7 | 30.5 |
| meaning | sic | 70.6 | 36.6 | 19.8 | 50.3 | 82.0 | 39.2 | 59.8 | 60.7 |
| meaning | Meilisearch | 70.6 | 36.6 | 19.8 | 50.2 | 82.0 | 38.8 | 59.8 | 60.6 |
| meaning | Elasticsearch | 70.4 | 36.6 | 19.8 | 50.0 | 82.1 | 38.0 | 59.8 | 60.3 |
| meaning | Typesense | 70.4 | 36.5 | 19.8 | 39.0 | 81.3 | 37.9 | 59.6 | 59.7 |
| words and meaning | sic | 72.1 | 37.5 | 19.8 | 52.1 | 83.9 | 39.3 | 60.1 | 60.4 |
| words and meaning | Meilisearch | 70.6 | 36.6 | 19.8 | 50.2 | 82.0 | 38.8 | 59.8 | 60.6 |
| words and meaning | Elasticsearch | 72.7 | 37.8 | 19.9 | 52.3 | 83.8 | 39.1 | 56.1 | 61.3 |
| words and meaning | Typesense | 70.7 | 36.8 | 19.5 | 39.0 | 79.2 | 37.5 | 57.8 | 59.1 |
| the same with `/search` | sic | 70.6 | 36.6 | 19.8 | 50.3 | 82.0 | 39.2 | 59.8 | 60.7 |
| meaning, built-in model | sic | 70.9 | 36.3 | 19.3 | 48.7 | 81.3 | 37.8 | 58.7 | 57.7 |
| words and meaning, built-in model | sic | 72.8 | 37.2 | 19.5 | 50.3 | 83.3 | 38.1 | 59.1 | 57.1 |

| weight of meaning | engine | scifact | nfcorpus | scidocs | litsearch | trec-covid | fiqa | arguana | cqadupstack-gaming |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| words and meaning | sic | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 |
| words and meaning | Meilisearch | 0.6 | 0.6 | 0.6 | 0.6 | 0.6 | 0.6 | 0.6 | 0.6 |
| words and meaning | Elasticsearch | 500 | 500 | 500 | 1000 | 500 | 500 | 500 | 500 |
| words and meaning | Typesense | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 |
| the same with `/search` | sic | 0.6 | 0.6 | 0.6 | 0.6 | 0.6 | 0.6 | 0.6 | 0.6 |
| words and meaning, built-in model | sic | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 | 0.9 |
<!-- end -->

nDCG@10 goes from 0 to 100 and is 100 if the best documents come first. Recall@100 is how many of the right documents are among the first hundred, and MRR@10 is 100 if the first document is a right one, 50 if the second is, and so on. A mean counts every set the same. *Against sic* is the difference in nDCG@10 to sic in the same row of ways, ± what it has to exceed to mean something (95%, the same questions compared in pairs).

## Words that follow each other

The numbers above are from before `/ask` looked at the order of the words. Since then a document counts for a little more if words follow each other in it [as in the question](../bm25/README.md). Both builds were asked over HTTP on 31 December 2026, with words alone, set up for questions.

| nDCG@10 | questions | without | with | difference |
|---|---:|---:|---:|---:|
| scifact | 300 | 68.8 | 69.0 | +0.2 ±0.7 |
| nfcorpus | 323 | 32.4 | 32.7 | +0.3 ±0.3 |
| scidocs | 1,000 | 15.5 | 15.7 | +0.2 ±0.2 |
| litsearch | 597 | 42.4 | 43.9 | +1.5 ±0.8 |
| trec-covid | 50 | 65.5 | 65.5 | 0.0 ±1.9 |
| fiqa | 648 | 25.2 | 26.1 | +1.0 ±0.5 |
| arguana | 1,401 | 47.8 | 47.9 | +0.1 ±0.4 |
| cqadupstack-gaming | 1,595 | 47.7 | 48.7 | +1.0 ±0.4 |
| mean of 8 sets | | 43.2 | 43.7 | +0.5 ±0.3 |

## How each was asked

| | sic | Meilisearch | Elasticsearch |
|---|---|---|---|
| the engine's own rules | `/search` | `/search` | – |
| as spelled, BM25 | `/ask`, `wordForms: false` | – | `match`, `standard` analyzer |
| set up for questions | `/ask` | `matchingStrategy: frequency` | `match`, `english` analyzer |
| meaning | `/search`, `semanticRatio: 1` | the same | `knn` |
| words and meaning | `/ask` with `hybrid`, which joins two rankings | `hybrid` and `frequency`, which mixes scores | `match` and `knn`, scores added, with a `boost` |

Quickwit got `match` on title and text as one field, with its `default` tokenizer, and stands under *as spelled*. Typesense got `stem` for both fields, with typos and unfinished words switched off, and `drop_tokens_threshold: 100`, so that it leaves out words until there are enough documents; by meaning a `vector_query`, mixed with an `alpha`. With typos some questions took longer than its limit of 30 s.

- `/ask` is experimental and off by default.
- Title and text are searched together in Elasticsearch, and are two fields in sic and Meilisearch.
- Elasticsearch can join two rankings too, but its basic licence refuses that: "current license is non-compliant for [Reciprocal Rank Fusion (RRF)]".
- The weight of the meaning is the one that's best for all the other sets, so no set had a say in its own. The same rule for all, among nine weights: 0.1 to 0.9, and boosts from 3 to 1,000 for Elasticsearch, whose scores by words have no upper end.
- The vectors were made once for all engines, with [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir), from title and text up to 512 tokens, which is as much as sic's built-in model reads. Its 768 numbers were reduced to 384, which loses at most 0.05% of a vector's length, and those were turned by chance, the same way for all.
- That turn changes no distance. Without it the first numbers of a vector hold most of its length, which one-bit codes like Elasticsearch's can't show. With such vectors it got 51.7 by meaning and 52.2 mixed. sic's numbers stayed the same to a tenth, and of Meilisearch's only two sets moved, by 0.1 and 0.2. Typesense, which keeps whole vectors, was only asked with those.
- Elasticsearch keeps such vectors its default way: `bbq_hnsw`, one bit for each number, 16 links, and the best three times as many looked at again in full.
- A document that is itself the question is left out of the answers, as is usual for arguana.
- Times aren't given yet: other work was going on.

## The sets

From the [BEIR](https://github.com/beir-cellar/beir) collection, but for litsearch, which is [LitSearch](https://huggingface.co/datasets/mteb/LitSearchRetrieval). None of them is in this repository. [`conformance/embed/sets.py`](../conformance/embed/sets.py) fetches them from the Hugging Face Hub, where scidocs and arguana are under CC BY-SA 4.0, litsearch under MIT and cqadupstack-gaming under Apache 2.0; no licence is given there for scifact, nfcorpus, trec-covid and fiqa.

[`retrieval.py`](retrieval.py) measures and `readme.py write` makes the tables.
