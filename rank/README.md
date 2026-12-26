# Keyword ranking

Call `sic.rank.search(source, settings, query)` with a validated query. The source borrows
one snapshot. Field numbers in `Settings.fields` are in searchable priority order.
`Query.fields` restricts matching without renumbering fields. Sort rules use the validated
`field:asc`, `field:desc` or geo expression. The source compares that column in the requested
direction and returns normalized distinct keys for a document. Missing values have no keys.

The answer carries internal numbers and component ranks. For a rule with rank r and maximum m,
the contribution to the global rank so far is (previous rank − 1) × m + r. Divide only at the
end by the product of the maxima. The response combines attributeRank with wordPosition for
the unified attribute rule and exactness with exactWords for noExactMatch.

## When documents influence each other

A rule assigns each document the cheapest path it satisfies, breaking ties by graph traversal
order. The next rule sees the **union of the paths that won at least once in this bucket**.
It may use another document's path. A path that tied everywhere and never won disappears.

For example, search for `sun flower ` with words, attributeRank, typo, proximity and exactness.
A document with title “sunflower” and body “sun flower” scores 2/3 alone. Add one document with
only “sunflower” in its title. The joined spelling now wins for that document and both can use
it for attributeRank. The first document now scores 289/324. This happens in Meilisearch 1.60.1
even though its dictionary and the first document have not changed.
