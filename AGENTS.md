# Working on sic

Read [DESIGN.md](DESIGN.md) first: it says what sic is for and what each package does.

## Rules

- **Older versions of sic don't count.** No code that reads, changes over or guards older files, and no tests between versions. If another form of the files is faster or smaller with the same results, change it, raise the format number, and refuse everything else with one clear error. Within one version nothing is ever lost.
- **Blood and its official libraries only** (`std` and the packages in `anomalyco/blood`). No C, no other runtimes, no code from other search engines. Tools in `conformance/` and `bench/` may use anything.
- **Read Meilisearch to learn what it does, then write our own.** Its MIT parts and charabia are there to settle questions of behaviour. Don't translate them file by file, and don't open anything named `enterprise_edition`, which has another licence.
- **Same results first, then speed.** When you claim something is faster, give both numbers, measured one after the other in turns, medians of at least five runs, on a release build.
- **The README shows where sic stands.** When a merge changes a number or a feature there, measure it again the same way and update it, also when it got worse. `bench/readme.py` measures and writes the comparison with Meilisearch. Its other tables come from the `.json` files in `bench/`. The README itself stays short, at about 150 lines: the best results, how to start, what sic can do and where it loses. Everything else, such as all numbers and how they were measured, goes to the pages in `bench/` and `conformance/`. One number in a cell, at most five columns, nothing that wraps on GitHub.
- **One owner per rule.** Before writing something, look for it in the other packages. Move or extend it rather than copying it.
- **No speculative parts.** No unused options, no layers for later, no code that nothing calls.
- **Leave it working.** `blood check` and `blood test --release` pass on every commit.
- This repository is public. No private data, no machine names or paths, no names of anyone's datasets other than public ones.

## Style

Look at `bm25/` for how code here reads. Short plain names, few words. A comment says what can't be seen from the code, in a sentence or two; file headers describe formats. Every `pub` item has a doc comment saying what it does for its caller. No abbreviations that aren't common English or common in search (`df`, `tf`). No leftovers such as commented code, TODO lists or notes about what changed.

Commits are small, with a plain sentence saying what's now different.

## Commands

```sh
export PATH=~/.blood/bin:$PATH
blood check                          # types and ownership
blood test --release                 # all tests
blood test --release --seeds 100 -k TEXT
sh version.sh -- blood build --release sic.server.main -o ./sic-server
blood guide list                     # language and library documentation
blood map 'std.bytes.*' --docs       # what a library has
```

## Tests

Test behaviour at the edge of a part, on random input, against the plainest implementation that can't be wrong. A test takes a `seed: u64` for that. Before trusting a new test, break the code on purpose and see it fail. Don't test wording, private details or what the types already guarantee.

## What Blood will surprise you with

- `priv` items are private to their file; without it they're visible to the package. `priv fn T.f` can only be called in its file.
- Closures can't be stored or returned. They go straight into the call.
- A local variable named like a function hides it, which breaks closures that call the function.
- `try f()` turns one kind of failure into a `Result`. With more kinds use `try { .. } catch { .. }`, and `_ => ?` passes the rest on.
- Arithmetic traps on overflow. Hash functions and tricks like `c - 1 < 3` need `@overflow(wrap)` on the function.
- `.to_u32()` and its like don't trap: they silently keep the low bits. Limit a product or a sum before narrowing it.
- Choosing between two values that own memory inside an argument, `f(if a { x } else { y })` or `f(x ?? y)`, copies the one chosen, buffer and all, without a `.clone()` to see. In a loop, call `f` in each branch or choose between slices.
- `copy` and `clone` are reserved as method names; `.clone()` is built in and needs no derive.
- `f32.max` is slow in hot loops; write the comparison. There's no prefetch.
- `linear` structs must be used up on every path: `defer X.close(move x)`. Failure paths can't close something that's moved later; split the function.
- `Shared<T>` refuses any type with a mapping (`std.ReadMap`) in it.
- `fork` can't capture a `linear` struct, but it can capture a field you borrowed into a local first.
- `std.sys.MemFs` runs all file code in tests, mappings included. `std.sys.Clock.Live` and `std.tasks.PoolTasks` go with it.
- Large structs are passed by reference; `mut` on the parameter and at the call is what lets a function change them.
