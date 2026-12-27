# Text to vectors

Use `Dep { name: "sic.embed" }`. A transformer is first prepared: `prepare` makes one file from those
that the model has on the Hugging Face Hub, and that file is then used from a mapping. Opening it
takes under a millisecond, so nobody has to keep it open or share it, and its pages are the system's
to drop when memory is short. Each thread has its own `Work` or `Sum`. Calls fail with
`sic.embed.Error`, whose `why` says what's wrong with which file.

```blood
sic.embed.prepare(sic.embed.Files { config, tokenizer, weights, pooling, dense }, path)?
let file = std.sys.Fs.mmap_ro_os(std.path.OsPath.from_str(path))?
let model = sic.embed.Encoder.open(file.view_of())?
let work = sic.embed.Work.new()
let vector: Vec<f32> = Vec.filled<f32>(model.dimensions, 0.0)
model.embed("Represent this sentence for searching relevant passages: $question", mut work, mut vector)
```

- `prepare(files, path)` takes the bytes of `config.json`, `tokenizer.json`, `model.safetensors` or
  `pytorch_model.bin`, and, if there are any, `1_Pooling/config.json` and `2_Dense/model.safetensors`.
  If that last layer makes vectors longer than the model's own, they come in as many numbers as the
  model has, turned so that all angles and lengths stay.
  It runs BERT, XLM-RoBERTa and ModernBERT, each with any of these tokenizers: WordPiece, with capitals
  and accents or without both, that of XLM-RoBERTa, that of ModernBERT and that of Gemma. Other
  transformers and tokenizers are refused, and so are models that use another function than GELU.
- `Encoder.embed(text, mut work, mut out)` runs one text on the calling thread. What a model wants in
  front of questions, as above, is the caller's to add. Text beyond the tokenizer's limit or
  `longest` pieces is cut off. The vector is as long as the model makes it.
- `Encoder.pooling` says how the pieces' vectors become one, and can be set to another way.
- `Static.open(tokenizer, weights, dimensions)` reads a model that is only a table of vectors, in the
  form of Sentence Transformers or model2vec, keeping the first `dimensions` numbers of each. Its
  vectors have length 1.
- `Static.embed(text, mut sum, mut out) -> bool` is false for a text without a known piece.
- `Tokenizer.pack(json)` lays out a tokenizer, and `Tokenizer.open(bytes)` uses it from there.
  `Pieces.read(tokenizer, text)` gives the numbers of the word pieces alone.

[quality.md](quality.md) compares models and sizes of vectors on scientific papers.

## Checks

The programs in [conformance/embed](../conformance/embed) compare with the originals. They need
Python with `transformers`, and models downloaded beforehand.

```sh
blood build --release sic.embed.main -o "$work/embed"
python3 conformance/embed/pieces.py "$work/embed" "$model/tokenizer.json"
python3 conformance/embed/encoder.py "$work/embed" "$model"
python3 conformance/embed/servers.py "$work/sic-server" "$work/meilisearch" 150 sentence-transformers/all-MiniLM-L6-v2
```

The last one stores the same documents in this server and in Meilisearch, which both fetch the model.
