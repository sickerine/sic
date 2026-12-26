# rhai

[Rhai](https://rhai.rs) is the language of the functions that edit documents in Meilisearch. This package reads a script once and runs it on one document at a time:

```blood
let script = Script.read("doc.title = doc.title.to_upper()", context)?
match script.edit(document)? { .Same => .., .Gone => .., .Other => .., .Changed { doc } => .. }
```

A script finds the document in the variable `doc`, and what came with the request in the constant `context`.

## What there is

The whole language but for modules: variables, functions, closures that share the variables around them, `if`, `switch`, loops, `try`, templates, ranges, `?.` and `??`, and nearly all functions for texts, lists, objects and numbers. Errors have the same words and places as the original's, because clients see them in tasks.

What's missing or different:

- `eval`, `import`, `export`, custom syntax, timestamps, blobs, random numbers and tags.
- `split_iter`, `chars` and `range` with a step give lists instead of iterators. It only shows if one is stored in a document.
- A closure in a document or an error is called `anon$`, without the hash that the original adds.
- A run may have 1,000,000 steps, 1,000 variables and lists of 10,000 items, like in Meilisearch. Nesting stops with "Stack overflow" at 500 expressions, blocks and calls within each other. Meilisearch allows 1,000 calls, but ends with a crash before it gets there.

## How it works

- `words.blood` splits a script into tokens, `script.blood` turns those into nodes that are in one list and refer to each other by number.
- `values.blood` has the values, `operators.blood` what operators do with them, `methods.blood` the functions of the language.
- `run.blood` walks the nodes. To work on `doc.a.b[0]` it takes the value out of its variable, goes down to the place, and puts it back after. So nothing is copied on the way, and a closure that uses the same variable meanwhile gets the "Data race" error of the original.

`conformance/tasks/scripts.py` runs several hundred scripts, or any number of random ones, in Meilisearch and here and compares the documents and errors.
