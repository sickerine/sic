# How good the answers are

Public sets of questions with documents that people judged, asked of each engine's own server over HTTP. sic eb6c1df, Meilisearch 1.60.1 and Elasticsearch 9.5.5, 27 December 2026.

- **With the defaults sic's `/search` is as weak on questions as Meilisearch, because it ranks the same.** It wants the words to be there, all if it can, which suits a few words typed into a box and not a sentence. Every question got the same documents in the same order from both.
- **With words alone Elasticsearch is a little ahead of sic's `/ask`.** All of that comes from arguana, where sic loses by far: its questions are whole arguments, and Elasticsearch counts a word as often as the question has it, sic only once. In the other sets the two are within a point.
- **By meaning all three find about the same**, since they were given the same vectors. sic and Meilisearch keep them whole here, Elasticsearch looks at short codes first.
- **Mixing helps in some sets and does harm in others.** With Meilisearch's way of mixing, the best weight leaves nearly nothing to the words.

<!-- every -->
| set | documents | questions |
|---|---:|---:|
| scifact | 5,183 | 300 |
| nfcorpus | 3,633 | 323 |
| arguana | 8,674 | 1,401 |

| mean over the sets | engine | nDCG@10 | against sic | Recall@100 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| words, the engine's own rules | sic | 26.2 |  | 38.6 | 30.5 |
| words, the engine's own rules | Meilisearch | 26.2 | +0.0 ±0.0 | 38.6 | 30.5 |
| words as spelled, BM25 | sic | 45.8 |  | 67.9 | 48.9 |
| words as spelled, BM25 | Elasticsearch | 47.5 | +1.7 ±0.5 | 68.9 | 50.6 |
| words, set up for questions | sic | 47.4 |  | 69.1 | 50.4 |
| words, set up for questions | Meilisearch | 31.1 | -16.3 ±1.7 | 39.4 | 35.0 |
| words, set up for questions | Elasticsearch | 49.6 | +2.2 ±0.6 | 71.2 | 52.0 |
| meaning | sic | 55.6 |  | 75.1 | 58.2 |
| meaning | Meilisearch | 55.6 | +0.0 ±0.0 | 75.1 | 58.2 |
| meaning | Elasticsearch | 55.4 | -0.2 ±0.2 | 73.9 | 58.2 |
| words and meaning | sic | 55.1 |  | 75.1 | 57.9 |
| words and meaning | Meilisearch | 55.7 | +0.6 ±0.5 | 75.1 | 58.3 |
| words and meaning | Elasticsearch | 54.0 | -1.0 ±0.6 | 73.9 | 56.7 |
| the same with `/search` | sic | 55.7 |  | 75.1 | 58.3 |

| nDCG@10 | engine | scifact | nfcorpus | arguana |
|---|---:|---:|---:|---:|
| words, the engine's own rules | sic | 37.7 | 25.7 | 15.1 |
| words, the engine's own rules | Meilisearch | 37.7 | 25.7 | 15.1 |
| words as spelled, BM25 | sic | 66.1 | 30.7 | 40.7 |
| words as spelled, BM25 | Elasticsearch | 66.1 | 30.7 | 45.8 |
| words, set up for questions | sic | 69.0 | 32.5 | 40.7 |
| words, set up for questions | Meilisearch | 46.7 | 26.9 | 19.6 |
| words, set up for questions | Elasticsearch | 68.3 | 32.2 | 48.3 |
| meaning | sic | 70.6 | 36.6 | 59.8 |
| meaning | Meilisearch | 70.6 | 36.6 | 59.8 |
| meaning | Elasticsearch | 70.0 | 36.6 | 59.7 |
| words and meaning | sic | 72.1 | 37.5 | 55.5 |
| words and meaning | Meilisearch | 70.6 | 36.6 | 59.8 |
| words and meaning | Elasticsearch | 71.6 | 37.4 | 52.9 |
| the same with `/search` | sic | 70.6 | 36.6 | 59.8 |

| weight of meaning | engine | scifact | nfcorpus | arguana |
|---|---:|---:|---:|---:|
| words and meaning | sic | 0.9 | 0.9 | 0.7 |
| words and meaning | Meilisearch | 0.6 | 0.6 | 0.6 |
| words and meaning | Elasticsearch | 1000 | 1000 | 200 |
| the same with `/search` | sic | 0.6 | 0.6 | 0.6 |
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

- `/ask` is experimental and off by default.
- Title and text are searched together in Elasticsearch, and are two fields in sic and Meilisearch.
- Elasticsearch can join two rankings too, but its basic licence refuses that: "current license is non-compliant for [Reciprocal Rank Fusion (RRF)]".
- The weight of the meaning is the one that's best for all the other sets, so no set had a say in its own. The same rule for all, among nine weights: 0.1 to 0.9, and boosts from 3 to 1,000 for Elasticsearch, whose scores by words have no upper end.
- The vectors were made once for all engines, with [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir), from title and text up to 512 tokens, which is as much as sic's built-in model reads. Its 768 numbers were turned into 384, which loses at most 0.05% of a vector's length.
- Elasticsearch keeps such vectors its default way: `bbq_hnsw`, one bit for each number, 16 links, and the best three times as many looked at again in full.
- A document that is itself the question is left out of the answers, as is usual for arguana.
- Times aren't given yet: other work was going on.

## The sets

From the [BEIR](https://github.com/beir-cellar/beir) collection, but for litsearch, which is [LitSearch](https://huggingface.co/datasets/mteb/LitSearchRetrieval). None of them is in this repository. [`conformance/embed/sets.py`](../conformance/embed/sets.py) fetches them from the Hugging Face Hub, where scidocs and arguana are under CC BY-SA 4.0, litsearch under MIT and cqadupstack-gaming under Apache 2.0; no licence is given there for scifact, nfcorpus, trec-covid and fiqa.

[`retrieval.py`](retrieval.py) measures and `readme.py write` makes the tables.
