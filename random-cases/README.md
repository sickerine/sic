Eight rounds of random comparisons in which sic 3a604832d and Meilisearch 1.60.1 answered differently, made with
`conformance/batch.sh random` from the seeds 290001 and 8001. All data is made up. Not for `main`.

Each folder is one seed. The `.txt` says what differs, `N.json` has the steps of its Nth difference:

    conformance/compare.py PATH_TO_SIC --replay random-cases/nested-290024/1.json

Those of `long-lives` are for `conformance/lives.py`. `kept-*.json` are answers that Meilisearch changes after a start from a dump.
