# Paper pages under crawlers

A crawler asks for a paper that the site hasn't cached. We time the whole record by ID, a list of references by ID, the 20 most similar papers and a page that needs all three. The page waits for the record and then asks for the two lists in parallel. Its time ends with the last byte of the last reply. Every part of a page uses the same collection.

<!-- pages -->
No timed rounds yet.
<!-- end -->

## What counts

- A client finishes one page before starting another. A broken connection stops the run. All clients use persistent HTTP/1.1 on the same machine. A round draws papers without replacement, with a separate set for warming up. The same draw goes to every engine. The reference test draws only papers with a reference in this collection. The page test draws from all papers.
- The whole record includes every stored field of the input paper. The million-paper collection keeps ID, title, abstract and year. We join the references from the original records by ID before the run. Lists show only ID, title and year. We check every record against the input after the clock stops, allowing the same rounding of long decimals as [fetch.py](fetch.py). We compare references by ID because the engines can return them in different orders. A partial answer fails the run.
- For similarity the client supplies the indexed paper's vector. We ask for 21, leave out the paper itself and take the first 20. **Found** counts those at least as close by cosine as the true twentieth neighbour, allowing a millionth for ties. The comparison scans every vector and also leaves out the paper itself. Generating and encoding vectors are outside the timing.
- A **warm** round reads the store into the server's memory budget. A **cold** round evicts only that store before each group of simultaneous requests. The server stays up. The clients connect before eviction. The requests in one group can share reads. We count only time spent serving those groups, including their start and finish.
- Pages per second count completed pages. Failed requests are counted across all five rounds. A failed page contributes no completed page or latency. Typical and p95 are the median and 95th percentile of elapsed times. CPU is the server's processor time per page, including child processes. Memory includes cached files and is sampled at the end of each group. Bytes count uncompressed reply bodies, including the engine's metadata. Each figure is the median of five rounds except found, which counts all the neighbours returned across the five.

## Requests

Elasticsearch uses one shard without replicas. We refresh the index before asking, with periodic refresh off and no writes during the run. We use GET on the source by ID and POST on multi-get with source filtering and `realtime=false`. The nearest-neighbour search asks for the same fields, without a total or the request cache. The higher-recall index uses unquantized HNSW with 32 links, 200 candidates at construction and 10,000 at search, with early termination off.

sic and Meilisearch use `GET /indexes/docs/documents/{id}`, `POST /indexes/docs/documents/fetch` with `ids`, `fields` and the full list length, and `POST /indexes/docs/search` with `semanticRatio` set to 1. If defaults already find 90%, we use the same measurements for both rows.

[Script](pages.py) · [Results](pages.json) · [Vector comparison](vectors.md)
