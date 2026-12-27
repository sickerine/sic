# liquid

[Liquid](https://shopify.github.io/liquid/) is the language of the templates that turn documents into texts for embedders. This package reads a template once and fills it in for one document at a time:

```blood
let template = Template.parse("{{ doc.title | upcase }}")?
let text = template.fill([Known { name: "doc", value: document }])?
```

Whatever isn't in a template or a document as it should be is an error, with the words and places of the original's, because clients see them in tasks.

## What there is

All tags and blocks: `if`, `unless`, `case`, `for`, `tablerow`, `assign`, `capture`, `cycle`, `increment`, `decrement`, `ifchanged`, `break`, `continue`, `raw`, `comment`, `include` and `render`, though there are no other templates to include. It does what the Rust version of Liquid in Meilisearch does, which isn't always what Shopify's documentation says:

- `true == 'x'` holds, since `true` equals anything but nothing. Numbers never equal texts, and values of different kinds are neither smaller nor larger.
- A field that a document doesn't have is an error. Only a condition with nothing but the field in it, `{% if doc.a %}`, may ask for one.
- `{{ list }}` shows the elements without anything between them, and an object as its names and values.

Filters so far: `downcase`, `join`, `strip`, `truncate`, `truncatewords` and `upcase`. A template with another filter of the original is refused.

What's different:

- An object has its members in the order of the document. In Meilisearch the order changes from one run to the next.
- A loop over a range may turn 10,000,000 times. Meilisearch has no limit, but takes memory for all turns first and may die of it.
- Blocks may be 100 deep.

## How it works

- `grammar.blood` splits a template into pieces, and finds what could have stood where it can't be read. `template.blood` makes nodes from the pieces.
- `values.blood` has the rules for values: how they show, compare and turn into each other. They're values of `std.json`, borrowed from the document wherever they aren't changed.
- `run.blood` walks the nodes, `filters.blood` has the filters.
