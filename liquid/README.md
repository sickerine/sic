# liquid

[Liquid](https://shopify.github.io/liquid/) is the language of the templates that turn documents into texts for embedders. This package reads a template once and fills it in for one document at a time:

```blood
let template = Template.parse("{{ doc.title | upcase }}")?
let text = template.fill([Known { name: "doc", value: document }], now)?
```

Whatever isn't in a template or a document as it should be is an error, with the words and places of the original's, because clients see them in tasks.

## What there is

All tags and blocks: `if`, `unless`, `case`, `for`, `tablerow`, `assign`, `capture`, `cycle`, `increment`, `decrement`, `ifchanged`, `break`, `continue`, `raw`, `comment`, `include` and `render`, though there are no other templates to include. It does what the Rust version of Liquid in Meilisearch does, which isn't always what Shopify's documentation says:

- `true == 'x'` holds, since `true` equals anything but nothing. Numbers never equal texts, and values of different kinds are neither smaller nor larger.
- A field that a document doesn't have is an error. Only a condition with nothing but the field in it, `{% if doc.a %}`, may ask for one.
- `{{ list }}` shows the elements without anything between them, and an object as its names and values.

All filters are there too, `date` with its formats among them. They work the same way with odd values: numbers stay whole as long as both sides are, a text that's a number counts as one, sizes of texts are in bytes, and what can't be done is an error.

What's different:

- An object has its members in the order of the document. In Meilisearch the order changes from one run to the next.
- A loop over a range may turn 10,000,000 times, and a part of a date may be 100,000 characters wide. Meilisearch has no limit, but takes memory for all of it first and may die of it.
- Blocks may be 100 deep.
- A few templates end in a crash in Meilisearch, such as a date format with `%é` or a block in a comment that's never closed. They're errors here, or do what they seem to say.
- Numbers of 17 digits are read exactly. Meilisearch sometimes reads the one next to it.
- When more than 20 values are sorted that can't all be compared with each other, such as texts and numbers, their order is another.

## How it works

- `grammar.blood` splits a template into pieces, and finds what could have stood where it can't be read. `template.blood` makes nodes from the pieces.
- `values.blood` has the rules for values: how they show, compare and turn into each other. They're values of `std.json`, borrowed from the document wherever they aren't changed.
- `run.blood` walks the nodes, `filters.blood` has the filters, with their helpers for numbers, lists, dates and HTML in files of their own.

`conformance/tasks/templates.py` fills in any number of random templates in Meilisearch and here and compares the texts and errors.
