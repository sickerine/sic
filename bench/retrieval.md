# How good the answers are

Public sets of questions with documents that people judged, asked of each engine's own server over HTTP, 27 and 28 December 2026. The versions stand above the tables.

- **With the defaults sic's `/search` is as weak on questions as Meilisearch, because it ranks the same.** It wants the words to be there, all if it can, which suits a few words typed into a box and not a sentence. Asked by words, every question got the same documents in the same order from both.
- **With words alone sic's `/ask` and Elasticsearch are level.** The mean difference is smaller than what chance can do. sic is ahead in trec-covid and litsearch, Elasticsearch in cqadupstack-gaming.
- **By meaning sic, Meilisearch and Elasticsearch find about the same**, since they were given the same vectors. sic and Meilisearch keep them whole here. Elasticsearch looks at short codes first, which costs it about a point in fiqa and 0.2 over all sets.
- **Mixing adds little to meaning alone**: just under a point for sic and for Elasticsearch, and nothing for Meilisearch, whose best weight leaves nearly nothing to the words. Mixed, sic and Elasticsearch are level: the difference is smaller than what chance can do. sic is ahead in arguana, Elasticsearch in cqadupstack-gaming.
- **The model inside sic's server gives answers about a point worse** than the same model's vectors made outside: 3 points in cqadupstack-gaming, 1 to 2 in litsearch, fiqa and arguana, less in the others, and in scifact it's slightly better. It keeps short codes instead of whole vectors, which may be why; we haven't checked.
- **Quickwit is level with sic and Elasticsearch in words as they are spelled.** It has no word forms in this release and no vectors.
- **Typesense is weak on whole questions**, like Meilisearch, since it too wants most words to be there. By meaning it loses 11 points in litsearch and at most about one elsewhere, and mixing makes it a little worse on the whole.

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
