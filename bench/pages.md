# Paper pages under crawlers

A crawler asks for a paper that the site hasn't cached. We time the whole record by ID, a list of references by ID, the 20 most similar papers and a page that needs all three. The page waits for the record and then asks for the two lists in parallel. Its time ends with the last byte of the last reply. Every part of a page uses the same collection.

<!-- pages -->
No timed rounds yet.
<!-- end -->

## What counts

- A client finishes one page before it starts the next, over persistent HTTP/1.1 connections on the same machine. A page with both lists uses two. The [client](crawl.c) is compiled and has processors of its own, which it never lets sleep. No thread of it may be busy for more than 80% of the time, so that we measure the server.
- The same pages go to every engine, in an order that changes each round. Every reply must have status 200, or the run stops. After the clock has stopped we compare the first reply to each page with the input: the whole record, allowing the same rounding of long decimals as [fetch.py](fetch.py), and the fields of every list. The 20 papers are compared by ID because the engines may return them in different orders.
- The whole record includes every stored field of the input paper. The million-paper collection keeps ID, title, abstract and year. Lists show only ID, title and year. The list of references is 20 random papers of the collection, the same for every engine, because most references of a paper point to papers outside our part of OpenAlex.
- For similar papers the client supplies the paper's own vector. We ask for 21, leave out the paper itself and take the first 20. **Found** counts those at least as close by cosine as the true twentieth neighbour, allowing a millionth for ties. The comparison scans every vector and also leaves out the paper itself.
- **Warm** means that the store was read into the server's memory budget first, as much of it as fits. Before each kind of page every engine answers it for ten seconds that don't count, since Java compiles what runs often. Then we count what 1, 16, 64 and 256 clients get in two seconds each, after half a second that doesn't count. The clients go round and round through 2,000 different pages.
- **Cold** means that we evict the store's files, and only those, before each group of simultaneous requests. The server stays up and has answered the same kind of page for ten seconds, and the clients are connected before. Each client asks for one page that nobody has asked for yet. Requests in one group can share reads.
- Typical and p95 are the median and 95th percentile of the time until a page's last byte. CPU is the server's processor time per page. Memory includes cached files. Bytes count uncompressed reply bodies, including the engine's metadata. Each figure is the median of five rounds, except found, which counts all of them.

## Requests

Elasticsearch has one shard without replicas, merged into one segment, 2 GiB of heap and its default codec for stored fields. With whole records we also measure an index with `best_compression`. That one is made for size: more of it fits in the same memory, but returning one record takes more unpacking. We refresh the index before asking, with periodic refresh off and no writes during the run. We use GET on the source by ID and POST on multi-get with source filtering and `realtime=false`. The nearest-neighbour search asks for the same fields, without a total or the request cache.

sic and Meilisearch use `GET /indexes/docs/documents/{id}`, `POST /indexes/docs/documents/fetch` with `ids`, `fields` and the full list length, and `POST /indexes/docs/search` with `semanticRatio` set to 1.

For the rows tuned to 95% found we tried settings on 400 other papers and kept the fastest that got there. On the papers of the race it can come out a little above or below, so the share stands in every row. Elasticsearch looked at 50 to 10,000 candidates in two indexes. In its default one it also compared 3 to 50 times as many papers as asked for by their whole vectors. The other keeps only whole vectors, with 32 links, 200 candidates at construction and no early termination. Meilisearch has no such setting, so it returns a longer list. We raised its `searchCutoffMs` to 600,000 for the cold rounds, because a cold search can take longer than its usual 1.5 seconds and would then stop early. No warm search came near that. sic has no setting to look at less and find less, so it has the same numbers in both rows and finds more than 95%.

[Script](pages.py) · [Results](pages.json) · [Vector comparison](vectors.md)
