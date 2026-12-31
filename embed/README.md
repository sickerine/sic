# Text to vectors

Use `Dep { name: "sic.embed" }`. A transformer is first prepared: `prepare` makes one file from those
that the model has on the Hugging Face Hub, and that file is then used from a mapping. Opening it
takes under a millisecond, so nobody has to keep it open or share it, and its pages are the system's
to drop when memory is short. Each thread has its own `Work`. Calls fail with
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
  With `rounded: true` it keeps the numbers in 8 bits. The file is then a quarter as large and texts take
  a fraction of the time, for vectors that differ by about 0.003 of a cosine.
  It runs BERT, XLM-RoBERTa and ModernBERT, each with any of these tokenizers: WordPiece, with capitals
  and accents or without both, that of XLM-RoBERTa, that of ModernBERT and that of Gemma. Other
  transformers and tokenizers are refused, and so are models that use another function than GELU.
- `Encoder.embed(text, mut work, mut out)` runs one text on the calling thread. What a model wants in
  front of questions, as above, is the caller's to add. Text beyond the tokenizer's limit
  (or `Files.most` instead) and beyond `longest` pieces is cut off. The vector is as long as the
  model makes it.
- `Encoder.pooling` says how the pieces' vectors become one, and can be set to another way.
- `Tokenizer.pack(json)` lays out a tokenizer, and `Tokenizer.open(bytes)` uses it from there.
  `Pieces.read(tokenizer, text)` gives the numbers of the word pieces alone.

## Numbers of 8 bits

A model that's rounded when it's prepared multiplies bytes. Each row on its way through the model is
rounded to 255 steps between its own least and largest number, and the sums are exact, so a text gets the
same vector, bit by bit, on every processor. The last matrix and what's added or normalised stays in
single precision. [rounded.blood](rounded.blood) has three ways to multiply, all with the same result.

| | products at once in one core's register | needs |
|---|---|---|
| Arm | 16 | nothing: every Mac with Apple's processors has it |
| AVX-512 with VNNI | 64 | `BLOOD_CPU=native` or the processor's name when building |
| AVX2 | 16, in twice the steps | nothing: the default on x86-64 |

[version.sh](../version.sh) fixes the choice for each release build. On Linux x86-64 the server uses
AVX2. Only on machines with the full x86-64-v4 instruction set, VNNI and operating system support can
it start the embedded AVX-512 encoder. Linux Arm and Apple silicon use Arm dot products. When the
build target is unknown, opening a model compares the best of five small products for each method.

[quality.md](quality.md) compares models and sizes of vectors on scientific papers.

## Checks

The programs in [conformance/embed](../conformance/embed) compare with the originals. They need
Python with `transformers`, and models downloaded beforehand.

```sh
blood build --release sic.programs.embed.main -o "$work/embed"
python3 conformance/embed/pieces.py "$work/embed" "$model/tokenizer.json"
python3 conformance/embed/encoder.py "$work/embed" "$model"
python3 conformance/embed/servers.py "$work/sic-server" "$work/meilisearch" 150 sentence-transformers/all-MiniLM-L6-v2
```

The last one stores the same documents in this server and in Meilisearch, which both fetch the model.
