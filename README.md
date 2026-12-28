Questions with a filter for `/ask` that showed the two slow corners, for `bench/large.py WORK BASE,NEW --questions FILE` on 10 million of the papers. Put the `large.py` from here in the place of that in `bench/` first: it sends kinds that begin with `ask` to `/ask`, where main's sends everything to `/search`.

- `large-pages.json`, `limits.json`: `limit` 200 to 1000 and `offset` 980, with filters that leave 10%, 1% and 0.5%, beside other kinds that shouldn't get slower.
- `or-default.json`, `or-many-hits.json`: one and two words, with 1, 5, 20 and 60 venues as `OR`, citations and a field; the second with `maxTotalHits` 1,000,000.
