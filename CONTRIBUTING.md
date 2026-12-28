# Contributing

sic is an experiment and changes every day. What helps most is a search that gives another answer than Meilisearch 1.60.1, or one that's slower than it should be. There's [a form for each](https://github.com/sickerine/sic/issues/new/choose).

Please open an issue before you write a larger change, so that nobody does the same work twice.

## Build and run

[Install Blood](https://github.com/anomalyco/blood#get-started). Then, in this folder:

```sh
BLOOD_TOOLCHAIN_AUTO=1 blood pkg fetch    # once: the version of Blood that sic is built with, and libraries
blood build --release sic.server.main -o ./sic-server
./sic-server --db-path data --http-addr 127.0.0.1:7700
```

On x86-64 that build needs a processor with AVX2, as nearly all of the last ten years have. With `BLOOD_CPU=native` in front it's for the one you have; if that has AVX-512, the models for search by meaning run about three times as fast.

The options and the API are those of Meilisearch, so its [documentation](https://www.meilisearch.com/docs) and its SDKs apply.

## Test

```sh
blood check
blood test --release
```

Both have to pass on every commit. [conformance/README.md](conformance/README.md) says how to compare a build with Meilisearch, and `bench/bench.py` measures one. `bench/grow.py` loads many millions of documents into one and notes how it grows. `bench/count.py` counts the processor's instructions of two builds, which shows a slower kind of search even on a busy machine. On GitHub the workflow Checks does that for a branch's last commit against the one before, if it's run with `count`.

## Before you change something

- [DESIGN.md](DESIGN.md) says what sic is for and what each folder does.
- [AGENTS.md](AGENTS.md) has the rules, for people too: no code from other search engines, the same answers first and speed second, and numbers for every claim about speed.
- Other people's data needs a licence that goes with MIT, and an entry in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
