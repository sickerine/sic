# Contributing

sic is an experiment and changes every day. What helps most is a search that gives another answer than Meilisearch 1.60.2, or one that's slower than it should be. There's [a form for each](https://github.com/sickerine/sic/issues/new/choose).

Please open an issue before you write a larger change, so that nobody does the same work twice.

## Build and run

[Install Blood](https://github.com/anomalyco/blood#get-started). Then, in this folder:

```sh
BLOOD_TOOLCHAIN_AUTO=1 blood pkg fetch    # once: the version of Blood that sic is built with, and libraries
sh version.sh -- blood build --release sic.server.main -o ./sic-server
./sic-server --db-path data --http-addr 127.0.0.1:7700
```

On Arm, building sic needs Clang 18 or later, or Apple Clang 17 or later.

On x86-64 that build needs a processor with AVX2, as nearly all of the last ten years have. With `BLOOD_CPU=native` in front it's for the one you have; if that has AVX-512, the models for search by meaning run about three times as fast.

The options and the API are those of Meilisearch, so its [documentation](https://www.meilisearch.com/docs) and its SDKs apply.

## Test

```sh
blood check
blood test --release
```

Both have to pass on every commit. [conformance/README.md](conformance/README.md) says how to compare a build with Meilisearch, and `bench/bench.py` measures one. `bench/grow.py` loads many millions of documents into one and notes how it grows. `bench/census.py` counts what all works of OpenAlex have and how many bytes an even share of them takes. `bench/count.py` counts the processor's instructions of two builds, which shows a slower kind of search even on a busy machine. If something got slower that nobody touched, `bench/inlined.py` lists the functions that the compiler no longer builds into their callers. On GitHub the workflow Checks does that for a branch's last commit against the one before, if it's run with `count`. `bench/splits.py` cuts the same papers into segments in 21 ways and fails if a search gives other answers or costs more in one of them than the number of segments explains. A new limit that goes by a segment's rows belongs in its list. On GitHub that's the workflow [Splits](.github/workflows/splits.yml), before each release.

## Versions

Every batch that lands on main gets the next number, a tag such as `v0.1.0-nightly.12`. [The tags](https://github.com/sickerine/sic/tags) say what changed in each, and so does `sh version.sh list`. A number is never used twice.

A program tells which it is with `--version`, in the first line of its log, and as `sicVersion` in `GET /version`: `0.1.0-nightly.12`, or `0.1.0-nightly.12+abc1234` for a commit after that one. That's what a measurement has to name. A build knows it only if it's made through `version.sh`, as above. Others call themselves `unnamed`. `version.sh` also has the version that the numbers lead to.

Every three hours [nightly.yml](.github/workflows/nightly.yml) publishes the newest number whose checks passed. It tries each file with `conformance/shipped.py` before. Run by hand with `dry`, or on a branch, it does all of that and publishes nothing.

Its programs are built with `--lto thin` and a profile, which says how often each piece of code ran while a program that counts loaded and searched the made-up documents of `bench/train.py`. Machines of the same kind make the same program from the same commit and profile, so what people download can be checked. In the commit of its tag, with the clang and the C library that [checks.yml](.github/workflows/checks.yml) takes:

```sh
gzip -d sic-0.1.0-nightly.32-linux-arm64.profile.gz
SIC_PROFILE=$PWD/sic-0.1.0-nightly.32-linux-arm64.profile sh version.sh -- blood build --release --lto thin sic.server.main -o ./sic-server
```

`sh version.sh train FILE` makes a new one for the commit you're on. `--version` tells the first digits of the profile's SHA-256; a build without one says nothing of a profile.

- What the tags don't say goes into [notes.md](.github/nightly/notes.md): what's new, what got slower, known faults.
- The last 14 downloads stay, and those with `kept` in their title.

## What makes Blood code slow

Each of these was found by counting instructions, and gave the same replies after the change as before it.

- **Writing single elements into a `mut Vec`.** Its length and its place are read again for each. Pass a slice, `mut [u64]`: phrases took 7% fewer instructions.
- **Working out for each list what only depends on the segment.** Many lists have one row, and then that costs more than reading them. Done once per segment, it saved 9% for common words sorted by a field.
- **Asking the same thing of every bit.** With the checks for window and removed rows on each bit phrases took 7% more, with one mask for 64 rows 9% less.
- **Taking packed numbers out one by one.** `std.simd` takes out 4 or 16 at once: 10% less for a search without words that filters, sorts and counts values.
- **Binary search among a few numbers.** Stepping through them is cheaper. That alone decided whether sorted searches of 10 million papers got 3% dearer or 8% cheaper, and the small sets of `bench/count.py` didn't show it.
- **A call for the short, usual case.** `@inline` is only a hint, and a long function doesn't follow it. Give the usual case a small function of its own, which calls another one for the rest: up to 1%.
- **Working something out in full where the first hit would do.** One such loop made searches with marks 8% dearer.

## Before you change something

- [DESIGN.md](DESIGN.md) says what sic is for and what each folder does.
- [AGENTS.md](AGENTS.md) has the rules, for people too: no code from other search engines, the same answers first and speed second, and numbers for every claim about speed.
- Other people's data needs a licence that goes with the [AGPL, version 3](LICENSE), and an entry in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
