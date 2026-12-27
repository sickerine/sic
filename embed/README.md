# Text to vectors

Use `Dep { name: "sic.embed" }`. Both kinds of model give vectors of length 1, so the cosine of two
is their inner product. A model is read once and shared by all threads; each thread has its own
`Work` or `Sum`. Calls fail with `sic.embed.Error`, whose `why` says what's wrong with which file.

```blood
let model = sic.embed.Encoder.open(config, tokenizer, weights, pooling, dense)?
let work = sic.embed.Work.new()
let vector: Vec<f32> = Vec.filled<f32>(model.dimensions, 0.0)
model.embed("Represent this sentence for searching relevant passages: $question", mut work, mut vector)
```

- `Encoder.open(config, tokenizer, weights, pooling, dense)` reads a transformer of the BERT kind from
  the bytes of its files as Sentence Transformers lays them out: `config.json`, `tokenizer.json`,
  `model.safetensors`, `1_Pooling/config.json` and `2_Dense/model.safetensors`. The last two may be
  empty. The numbers are copied, so a mapping of the weights can be closed afterwards. Other kinds
  of transformer and other ways of pooling than the mean and the first piece are refused.
- `Encoder.embed(text, mut work, mut out)` runs one text on the calling thread. What a model wants in
  front of questions, as above, is the caller's to add. Text beyond `longest` pieces is cut off.
- `Static.open(tokenizer, weights, dimensions)` reads a model that is only a table of vectors, in the
  form of Sentence Transformers or model2vec, keeping the first `dimensions` numbers of each.
- `Static.embed(text, mut sum, mut out) -> bool` is false for a text without a known piece.
- `Tokenizer.open(json)` and `Pieces.read(tokenizer, text)` give the numbers of the word pieces alone.

## Checks

The programs in [conformance/embed](../conformance/embed) compare with the originals. They need
Python with `sentence-transformers`, and models downloaded beforehand.

```sh
blood build --release sic.embed.main -o "$work/embed"
python3 conformance/embed/pieces.py "$work/embed" "$model/tokenizer.json"
python3 conformance/embed/encoder.py "$work/embed" "$model"
```
