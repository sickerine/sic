# Paper pages under crawlers

A crawler asks for a paper that the site hasn't cached. We time the whole record by ID, a list of references by ID, the 20 most similar papers and a page that needs all three. The page waits for the record and then asks for the two lists in parallel. Its time ends with the last byte of the last reply. Every part of a page uses the same collection.

<!-- pages -->
No timed rounds yet.
<!-- end -->

## What counts

- One client finishes a page before starting another. All clients use persistent HTTP/1.1 on the same machine. A round draws papers without replacement, with a separate set for warming up. The same draw goes to every engine.
- The whole record includes every stored field of the input paper. Lists show only ID, title and year. We check every record against the input after the clock stops, allowing the same rounding of long decimals as [fetch.py](fetch.py). We compare references by ID because the engines can return them in different orders. A partial answer fails the run.
- For similarity the client supplies the indexed paper's vector. We ask for 21, leave out the paper itself and take the first 20. **Found** counts those at least as close by cosine as the true twentieth neighbour, allowing a millionth for ties. The comparison scans every vector and also leaves out the paper itself. Generating and encoding vectors are outside the timing.
- A **warm** round reads the store into the server's memory budget. A **cold** round evicts only that store before each group of simultaneous requests. The server stays up and the clients keep their connections open during a page. We count only time spent serving those groups, including their start and finish.
- Pages per second count completed pages. Failed requests are counted across all five rounds. A failed page contributes no completed page or latency. Typical and p95 are the median and 95th percentile of elapsed times. CPU is the server's processor time per page, including child processes. Memory includes cached files and is sampled at the end of each group. Bytes count uncompressed reply bodies, including the engine's metadata. Each figure is the median of five rounds except found, which counts all the neighbours returned across the five.

## Requests

Elasticsearch uses one shard without replicas. We refresh the index before asking, with periodic refresh off and no writes during the run. We use [the source by ID](https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-get-source) and [multi-get](https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-mget) with source filtering and `realtime=false`. The nearest-neighbour search asks for the same fields, without a total or the request cache. The higher-recall index uses unquantized HNSW with 32 links, 200 candidates at construction and 10,000 at search, with early termination off.

sic and Meilisearch use `GET /indexes/docs/documents/{id}`, `POST /indexes/docs/documents/fetch` with `ids`, `fields` and the full list length, and `POST /indexes/docs/search` with `semanticRatio` set to 1. If defaults already find 90%, we use the same measurements for both rows.

[Script](pages.py) · [Results](pages.json) · [Vector comparison](vectors.md)
