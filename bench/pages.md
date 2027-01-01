# Paper pages under crawlers

A crawler asks for a paper that the site hasn't cached. We time the whole record by ID, a list of references by ID, the 20 most similar papers and a page that needs all three. The page waits for the record and then asks for the two lists in parallel. Its time ends with the last byte of the last reply. Every part of a page uses the same collection.

<!-- pages -->
## 1,000,000 papers

sic nightly.31, Elasticsearch 9.5.5 and Meilisearch 1.60.2, 2026-12-31 06:21 to 2026-12-31 08:25 UTC. Five rounds in turns.

Each engine had 12 logical CPUs and 12 GiB including files. Clients used 4 other logical CPUs.

### The whole record

| Clients | Warm | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 12,352 | 3,632 | 6,163 |
| 16 | pages/s | 148,906 | 54,787 | 106,309 |
| 64 | pages/s | 147,120 | 131,820 | 490,816 |
| 256 | pages/s | 150,408 | 154,236 | 379,170 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 0.079 | 0.269 | 0.158 |
| 1 | p95 ms | 0.121 | 0.348 | 0.214 |
| 1 | CPU ms | 0.055 | 0.323 | 0.136 |
| 1 | MiB | 1,889 | 4,849 | 8,598 |
| 1 | bytes | 519 | 519 | 519 |
| 16 | typical ms | 0.081 | 0.270 | 0.138 |
| 16 | p95 ms | 0.275 | 0.445 | 0.267 |
| 16 | CPU ms | 0.055 | 0.177 | 0.084 |
| 16 | MiB | 1,891 | 4,852 | 8,600 |
| 16 | bytes | 519 | 519 | 519 |
| 64 | typical ms | 0.418 | 0.385 | 0.107 |
| 64 | p95 ms | 0.659 | 0.953 | 0.253 |
| 64 | CPU ms | 0.054 | 0.083 | 0.024 |
| 64 | MiB | 1,892 | 4,854 | 8,614 |
| 64 | bytes | 519 | 519 | 519 |
| 256 | typical ms | 1.69 | 1.37 | 0.568 |
| 256 | p95 ms | 2.09 | 3.21 | 1.37 |
| 256 | CPU ms | 0.053 | 0.069 | 0.029 |
| 256 | MiB | 1,894 | 4,859 | 8,630 |
| 256 | bytes | 519 | 519 | 519 |

</details>

| Clients | Cold | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 105 | 229 | 243 |
| 16 | pages/s | 2,064 | 4,014 | 2,713 |
| 64 | pages/s | 3,338 | 4,806 | 1,957 |
| 256 | pages/s | 3,844 | 4,268 | 3,308 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 9.05 | 4.25 | 3.98 |
| 1 | p95 ms | 13.1 | 5.01 | 4.54 |
| 1 | CPU ms | 1.67 | 2.17 | 0.921 |
| 1 | MiB | 27.2 | 2,548 | 36.2 |
| 1 | bytes | 458 | 458 | 458 |
| 16 | typical ms | 6.89 | 3.56 | 4.67 |
| 16 | p95 ms | 7.63 | 3.88 | 5.91 |
| 16 | CPU ms | 1.10 | 1.46 | 0.689 |
| 16 | MiB | 33.3 | 2,553 | 43.9 |
| 16 | bytes | 474 | 474 | 474 |
| 64 | typical ms | 7.77 | 5.92 | 7.49 |
| 64 | p95 ms | 9.05 | 6.65 | 11.3 |
| 64 | CPU ms | 0.415 | 0.899 | 0.444 |
| 64 | MiB | 39.8 | 2,557 | 61.7 |
| 64 | bytes | 471 | 471 | 471 |
| 256 | typical ms | 11.4 | 14.5 | 16.3 |
| 256 | p95 ms | 15.2 | 15.9 | 24.3 |
| 256 | CPU ms | 0.220 | 1.13 | 0.327 |
| 256 | MiB | 62.2 | 2,569 | 117 |
| 256 | bytes | 507 | 507 | 507 |

</details>

### 20 papers by ID

| Clients | Warm | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 3,248 | 1,196 | 2,778 |
| 16 | pages/s | 45,960 | 9,090 | 17,042 |
| 64 | pages/s | 46,756 | 10,484 | 15,978 |
| 256 | pages/s | 46,138 | 10,100 | 13,903 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 0.299 | 0.796 | 0.350 |
| 1 | p95 ms | 0.391 | 1.08 | 0.451 |
| 1 | CPU ms | 0.277 | 0.821 | 0.378 |
| 1 | MiB | 1,894 | 4,864 | 8,639 |
| 1 | bytes | 2,184 | 4,224 | 2,184 |
| 16 | typical ms | 0.337 | 1.54 | 0.931 |
| 16 | p95 ms | 0.485 | 3.23 | 1.16 |
| 16 | CPU ms | 0.230 | 1.13 | 0.361 |
| 16 | MiB | 1,895 | 4,864 | 8,641 |
| 16 | bytes | 2,184 | 4,224 | 2,184 |
| 64 | typical ms | 1.35 | 5.29 | 3.99 |
| 64 | p95 ms | 1.62 | 11.5 | 4.46 |
| 64 | CPU ms | 0.227 | 0.946 | 0.337 |
| 64 | MiB | 1,895 | 4,865 | 8,645 |
| 64 | bytes | 2,184 | 4,224 | 2,184 |
| 256 | typical ms | 5.53 | 24.6 | 18.2 |
| 256 | p95 ms | 6.12 | 31.6 | 20.2 |
| 256 | CPU ms | 0.229 | 0.956 | 0.312 |
| 256 | MiB | 1,897 | 4,867 | 8,651 |
| 256 | bytes | 2,184 | 4,224 | 2,184 |

</details>

| Clients | Cold | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 34.2 | 38.7 | 39.5 |
| 16 | pages/s | 787 | 832 | 660 |
| 64 | pages/s | 1,480 | 1,070 | 1,126 |
| 256 | pages/s | 2,807 | 1,267 | 1,908 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 28.9 | 25.7 | 25.3 |
| 1 | p95 ms | 30.6 | 27.5 | 27.3 |
| 1 | CPU ms | 5.56 | 5.75 | 4.89 |
| 1 | MiB | 36.8 | 2,565 | 54.2 |
| 1 | bytes | 2,167 | 4,207 | 2,167 |
| 16 | typical ms | 15.0 | 17.6 | 23.0 |
| 16 | p95 ms | 20.4 | 19.1 | 24.1 |
| 16 | CPU ms | 2.54 | 4.81 | 4.41 |
| 16 | MiB | 68.6 | 2,576 | 137 |
| 16 | bytes | 2,214 | 4,253 | 2,214 |
| 64 | typical ms | 27.8 | 45.2 | 37.3 |
| 64 | p95 ms | 36.0 | 54.7 | 47.0 |
| 64 | CPU ms | 1.46 | 4.19 | 3.95 |
| 64 | MiB | 118 | 2,599 | 274 |
| 64 | bytes | 2,191 | 4,230 | 2,191 |
| 256 | typical ms | 45.5 | 151 | 79.7 |
| 256 | p95 ms | 53.9 | 154 | 108 |
| 256 | CPU ms | 0.696 | 3.48 | 2.38 |
| 256 | MiB | 154 | 2,672 | 517 |
| 256 | bytes | 2,172 | 4,212 | 2,172 |

</details>

### Similar papers

| Clients | Warm, defaults | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 465 | 954 | 256 |
| 1 | found | 99.81% | 58.13% | 89.93% |
| 16 | pages/s | 5,088 | 9,369 | 2,868 |
| 16 | found | 99.82% | 58.12% | 89.96% |
| 64 | pages/s | 5,141 | 11,326 | 2,782 |
| 64 | found | 99.82% | 58.13% | 89.96% |
| 256 | pages/s | 5,130 | 11,024 | 2,696 |
| 256 | found | 99.82% | 58.13% | 89.96% |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 2.11 | 1.02 | 4.17 |
| 1 | p95 ms | 2.85 | 1.27 | 5.60 |
| 1 | CPU ms | 2.12 | 1.04 | 3.94 |
| 1 | MiB | 1,945 | 4,937 | 8,788 |
| 1 | bytes | 2,175 | 3,346 | 2,137 |
| 16 | typical ms | 3.12 | 1.59 | 5.29 |
| 16 | p95 ms | 4.12 | 2.56 | 9.39 |
| 16 | CPU ms | 2.35 | 1.12 | 3.86 |
| 16 | MiB | 1,945 | 4,937 | 8,794 |
| 16 | bytes | 2,176 | 3,346 | 2,156 |
| 64 | typical ms | 12.4 | 4.85 | 22.9 |
| 64 | p95 ms | 13.8 | 11.1 | 27.4 |
| 64 | CPU ms | 2.33 | 0.915 | 3.84 |
| 64 | MiB | 1,946 | 4,938 | 8,796 |
| 64 | bytes | 2,176 | 3,346 | 2,156 |
| 256 | typical ms | 49.9 | 22.3 | 95.1 |
| 256 | p95 ms | 52.8 | 31.1 | 102 |
| 256 | CPU ms | 2.33 | 0.922 | 3.85 |
| 256 | MiB | 1,949 | 4,940 | 8,806 |
| 256 | bytes | 2,176 | 3,347 | 2,156 |

</details>

| Clients | Warm, tuned to 95% found | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 465 | 710 | 133 |
| 1 | found | 99.81% | 94.95% | 95.35% |
| 16 | pages/s | 5,088 | 6,428 | 1,610 |
| 16 | found | 99.82% | 94.96% | 95.12% |
| 64 | pages/s | 5,141 | 7,071 | 1,584 |
| 64 | found | 99.82% | 94.96% | 95.13% |
| 256 | pages/s | 5,130 | 6,686 | 1,552 |
| 256 | found | 99.82% | 94.96% | 95.13% |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 2.11 | 1.40 | 7.99 |
| 1 | p95 ms | 2.85 | 1.72 | 10.6 |
| 1 | CPU ms | 2.12 | 1.59 | 7.56 |
| 1 | MiB | 1,945 | 4,607 | 8,621 |
| 1 | bytes | 2,175 | 3,445 | 4,911 |
| 16 | typical ms | 3.12 | 2.35 | 9.58 |
| 16 | p95 ms | 4.12 | 3.77 | 16.3 |
| 16 | CPU ms | 2.35 | 1.69 | 7.22 |
| 16 | MiB | 1,945 | 4,607 | 8,629 |
| 16 | bytes | 2,176 | 3,439 | 4,896 |
| 64 | typical ms | 12.4 | 7.95 | 40.1 |
| 64 | p95 ms | 13.8 | 16.5 | 49.2 |
| 64 | CPU ms | 2.33 | 1.55 | 7.28 |
| 64 | MiB | 1,946 | 4,608 | 8,659 |
| 64 | bytes | 2,176 | 3,439 | 4,896 |
| 256 | typical ms | 49.9 | 37.1 | 165 |
| 256 | p95 ms | 52.8 | 47.0 | 175 |
| 256 | CPU ms | 2.33 | 1.60 | 7.22 |
| 256 | MiB | 1,949 | 4,610 | 8,728 |
| 256 | bytes | 2,176 | 3,440 | 4,896 |

</details>

| Clients | Cold, defaults | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 21.0 | 4.78 | 0.91 |
| 1 | found | 99.94% | 56.92% | 89.98% |
| 16 | pages/s | 81.8 | 74.0 | 22.7 |
| 16 | found | 99.64% | 56.02% | 89.41% |
| 64 | pages/s | 117 | 201 | 93.1 |
| 64 | found | 99.80% | 60.50% | 91.48% |
| 256 | pages/s | 335 | 390 | 301 |
| 256 | found | 99.86% | 58.63% | 89.94% |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 47.4 | 222 | 1,240 |
| 1 | p95 ms | 53.2 | 302 | 1,600 |
| 1 | CPU ms | 20.4 | 30.8 | 196 |
| 1 | MiB | 121 | 2,607 | 812 |
| 1 | bytes | 2,208 | 3,362 | 2,170 |
| 16 | typical ms | 96.9 | 171 | 618 |
| 16 | p95 ms | 123 | 213 | 717 |
| 16 | CPU ms | 35.7 | 27.6 | 113 |
| 16 | MiB | 458 | 2,659 | 2,784 |
| 16 | bytes | 2,134 | 3,300 | 2,105 |
| 64 | typical ms | 196 | 300 | 655 |
| 64 | p95 ms | 500 | 314 | 678 |
| 64 | CPU ms | 28.1 | 16.4 | 74.8 |
| 64 | MiB | 1,365 | 2,724 | 3,702 |
| 64 | bytes | 2,196 | 3,368 | 2,181 |
| 256 | typical ms | 687 | 608 | 790 |
| 256 | p95 ms | 761 | 618 | 889 |
| 256 | CPU ms | 13.1 | 8.81 | 24.0 |
| 256 | MiB | 1,679 | 2,872 | 4,181 |
| 256 | bytes | 2,173 | 3,349 | 2,152 |

</details>

| Clients | Cold, tuned to 95% found | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 21.0 | 1.40 | 0.51 |
| 1 | found | 99.94% | 95.30% | 94.14% |
| 16 | pages/s | 81.8 | 15.7 | 19.1 |
| 16 | found | 99.64% | 95.14% | 94.95% |
| 64 | pages/s | 117 | 32.8 | 86.3 |
| 64 | found | 99.80% | 95.09% | 95.48% |
| 256 | pages/s | 335 | 73.4 | 277 |
| 256 | found | 99.86% | 95.16% | 94.64% |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 47.4 | 802 | 2,165 |
| 1 | p95 ms | 53.2 | 1,140 | 2,766 |
| 1 | CPU ms | 20.4 | 103 | 345 |
| 1 | MiB | 121 | 2,589 | 1,269 |
| 1 | bytes | 2,208 | 3,475 | 4,934 |
| 16 | typical ms | 96.9 | 736 | 759 |
| 16 | p95 ms | 123 | 1,017 | 862 |
| 16 | CPU ms | 35.7 | 114 | 148 |
| 16 | MiB | 458 | 2,824 | 3,362 |
| 16 | bytes | 2,134 | 3,418 | 4,825 |
| 64 | typical ms | 196 | 1,649 | 719 |
| 64 | p95 ms | 500 | 1,849 | 740 |
| 64 | CPU ms | 28.1 | 86.7 | 84.3 |
| 64 | MiB | 1,365 | 3,227 | 3,960 |
| 64 | bytes | 2,196 | 3,462 | 4,986 |
| 256 | typical ms | 687 | 3,468 | 864 |
| 256 | p95 ms | 761 | 3,492 | 970 |
| 256 | CPU ms | 13.1 | 44.8 | 28.0 |
| 256 | MiB | 1,679 | 3,884 | 4,349 |
| 256 | bytes | 2,173 | 3,434 | 4,880 |

</details>

### The whole page

| Clients | Warm, defaults | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 430 | 699 | 230 |
| 1 | found | 99.78% | 56.42% | 89.12% |
| 16 | pages/s | 4,419 | 4,457 | 2,274 |
| 16 | found | 99.79% | 56.40% | 89.37% |
| 64 | pages/s | 4,407 | 4,956 | 2,101 |
| 64 | found | 99.79% | 56.40% | 89.37% |
| 256 | pages/s | 4,342 | 4,996 | 2,073 |
| 256 | found | 99.79% | 56.40% | 89.37% |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 2.29 | 1.41 | 4.52 |
| 1 | p95 ms | 2.93 | 1.68 | 6.00 |
| 1 | CPU ms | 2.62 | 2.25 | 4.75 |
| 1 | MiB | 1,971 | 4,943 | 8,770 |
| 1 | bytes | 4,888 | 8,114 | 4,882 |
| 16 | typical ms | 3.57 | 3.33 | 6.91 |
| 16 | p95 ms | 4.83 | 6.21 | 10.8 |
| 16 | CPU ms | 2.70 | 2.39 | 4.45 |
| 16 | MiB | 1,971 | 4,944 | 8,785 |
| 16 | bytes | 4,883 | 8,099 | 4,853 |
| 64 | typical ms | 14.5 | 11.1 | 30.4 |
| 64 | p95 ms | 16.3 | 26.5 | 34.6 |
| 64 | CPU ms | 2.71 | 2.07 | 4.46 |
| 64 | MiB | 1,974 | 4,945 | 8,793 |
| 64 | bytes | 4,883 | 8,099 | 4,853 |
| 256 | typical ms | 58.8 | 50.1 | 123 |
| 256 | p95 ms | 62.9 | 69.1 | 131 |
| 256 | CPU ms | 2.73 | 2.01 | 4.43 |
| 256 | MiB | 1,979 | 4,948 | 8,808 |
| 256 | bytes | 4,883 | 8,100 | 4,853 |

</details>

| Clients | Warm, tuned to 95% found | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 430 | 578 | 127 |
| 1 | found | 99.78% | 94.62% | 94.88% |
| 16 | pages/s | 4,419 | 3,680 | 1,466 |
| 16 | found | 99.79% | 94.74% | 94.67% |
| 64 | pages/s | 4,407 | 3,884 | 1,382 |
| 64 | found | 99.79% | 94.74% | 94.68% |
| 256 | pages/s | 4,342 | 3,718 | 1,375 |
| 256 | found | 99.79% | 94.74% | 94.68% |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 2.29 | 1.73 | 8.28 |
| 1 | p95 ms | 2.93 | 2.07 | 10.9 |
| 1 | CPU ms | 2.62 | 2.55 | 8.29 |
| 1 | MiB | 1,971 | 4,644 | 8,689 |
| 1 | bytes | 4,888 | 8,192 | 7,641 |
| 16 | typical ms | 3.57 | 4.11 | 10.6 |
| 16 | p95 ms | 4.83 | 7.11 | 17.1 |
| 16 | CPU ms | 2.70 | 3.00 | 7.63 |
| 16 | MiB | 1,971 | 4,645 | 8,697 |
| 16 | bytes | 4,883 | 8,181 | 7,616 |
| 64 | typical ms | 14.5 | 14.1 | 46.1 |
| 64 | p95 ms | 16.3 | 32.6 | 53.9 |
| 64 | CPU ms | 2.71 | 2.75 | 7.77 |
| 64 | MiB | 1,974 | 4,646 | 8,713 |
| 64 | bytes | 4,883 | 8,181 | 7,616 |
| 256 | typical ms | 58.8 | 67.3 | 186 |
| 256 | p95 ms | 62.9 | 89.6 | 195 |
| 256 | CPU ms | 2.73 | 2.83 | 7.69 |
| 256 | MiB | 1,979 | 4,649 | 8,731 |
| 256 | bytes | 4,883 | 8,182 | 7,616 |

</details>

| Clients | Cold, defaults | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 19.5 | 4.76 | 0.91 |
| 1 | found | 99.80% | 56.38% | 87.61% |
| 16 | pages/s | 78.3 | 72.3 | 22.1 |
| 16 | found | 99.77% | 58.53% | 90.41% |
| 64 | pages/s | 115 | 194 | 91.3 |
| 64 | found | 99.84% | 57.04% | 90.65% |
| 256 | pages/s | 327 | 390 | 294 |
| 256 | found | 99.70% | 55.78% | 88.96% |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 50.7 | 220 | 1,214 |
| 1 | p95 ms | 56.4 | 303 | 1,587 |
| 1 | CPU ms | 25.3 | 36.7 | 200 |
| 1 | MiB | 167 | 2,612 | 841 |
| 1 | bytes | 4,796 | 8,037 | 4,786 |
| 16 | typical ms | 103 | 173 | 627 |
| 16 | p95 ms | 130 | 220 | 709 |
| 16 | CPU ms | 38.0 | 31.5 | 118 |
| 16 | MiB | 529 | 2,673 | 2,903 |
| 16 | bytes | 5,006 | 8,239 | 4,993 |
| 64 | typical ms | 209 | 301 | 672 |
| 64 | p95 ms | 514 | 314 | 701 |
| 64 | CPU ms | 30.0 | 19.7 | 75.5 |
| 64 | MiB | 1,471 | 2,762 | 3,851 |
| 64 | bytes | 4,890 | 8,045 | 4,805 |
| 256 | typical ms | 706 | 588 | 806 |
| 256 | p95 ms | 776 | 593 | 917 |
| 256 | CPU ms | 14.1 | 11.4 | 24.5 |
| 256 | MiB | 1,777 | 2,954 | 4,447 |
| 256 | bytes | 4,842 | 8,073 | 4,810 |

</details>

| Clients | Cold, tuned to 95% found | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | pages/s | 19.5 | 1.39 | 0.52 |
| 1 | found | 99.80% | 93.86% | 93.62% |
| 16 | pages/s | 78.3 | 14.6 | 18.4 |
| 16 | found | 99.77% | 94.75% | 94.09% |
| 64 | pages/s | 115 | 32.3 | 85.5 |
| 64 | found | 99.84% | 95.48% | 95.34% |
| 256 | pages/s | 327 | 73.0 | 265 |
| 256 | found | 99.70% | 94.88% | 94.35% |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Meilisearch |
|---|---:|---:|---:|---:|
| 1 | typical ms | 50.7 | 762 | 2,117 |
| 1 | p95 ms | 56.4 | 1,125 | 2,716 |
| 1 | CPU ms | 25.3 | 107 | 344 |
| 1 | MiB | 167 | 2,649 | 1,335 |
| 1 | bytes | 4,796 | 8,118 | 7,551 |
| 16 | typical ms | 103 | 754 | 766 |
| 16 | p95 ms | 130 | 1,053 | 881 |
| 16 | CPU ms | 38.0 | 112 | 154 |
| 16 | MiB | 529 | 2,885 | 3,440 |
| 16 | bytes | 5,006 | 8,312 | 7,858 |
| 64 | typical ms | 209 | 1,657 | 727 |
| 64 | p95 ms | 514 | 1,862 | 759 |
| 64 | CPU ms | 30.0 | 88.1 | 83.6 |
| 64 | MiB | 1,471 | 3,326 | 4,081 |
| 64 | bytes | 4,890 | 8,201 | 7,613 |
| 256 | typical ms | 706 | 3,454 | 905 |
| 256 | p95 ms | 776 | 3,463 | 1,033 |
| 256 | CPU ms | 14.1 | 47.0 | 28.4 |
| 256 | MiB | 1,777 | 4,014 | 4,542 |
| 256 | bytes | 4,842 | 8,140 | 7,531 |

</details>

## A paper by its ID again

sic nightly.36 and Meilisearch 1.60.2, 2027-01-01 05:34 to 2027-01-01 05:38 UTC. Three rounds in turns, whole records only. The same million papers, the same 2,000 pages as in rounds 1 to 3 above, the same client program, and the same CPUs and memory. nightly.36 loaded its own store; Meilisearch's is the one above. Elasticsearch wasn't asked.

| Clients | Warm | sic | Meilisearch |
|---|---:|---:|---:|
| 1 | pages/s | 18,061 | 6,618 |
| 16 | pages/s | 621,852 | 111,990 |
| 64 | pages/s | 850,482 | 518,293 |
| 256 | pages/s | 852,522 | 419,736 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Meilisearch |
|---|---:|---:|---:|
| 1 | typical ms | 0.053 | 0.143 |
| 1 | p95 ms | 0.081 | 0.199 |
| 1 | CPU ms | 0.030 | 0.124 |
| 1 | MiB | 1,869 | 8,570 |
| 1 | bytes | 519 | 519 |
| 16 | typical ms | 0.018 | 0.130 |
| 16 | p95 ms | 0.066 | 0.250 |
| 16 | CPU ms | 0.018 | 0.079 |
| 16 | MiB | 1,870 | 8,572 |
| 16 | bytes | 519 | 519 |
| 64 | typical ms | 0.070 | 0.101 |
| 64 | p95 ms | 0.110 | 0.239 |
| 64 | CPU ms | 0.014 | 0.022 |
| 64 | MiB | 1,870 | 8,588 |
| 64 | bytes | 519 | 519 |
| 256 | typical ms | 0.291 | 0.507 |
| 256 | p95 ms | 0.385 | 1.24 |
| 256 | CPU ms | 0.014 | 0.027 |
| 256 | MiB | 1,872 | 8,604 |
| 256 | bytes | 519 | 519 |

</details>

Then 1,000,000 papers drawn at random from all of them, 632,221 different ones, with the first reply to each of the first 2,000 compared as above.

| Clients | Warm, a million drawn | sic | Meilisearch |
|---|---:|---:|---:|
| 1 | pages/s | 17,252 | 6,697 |
| 16 | pages/s | 589,907 | 121,712 |
| 64 | pages/s | 847,566 | 568,480 |
| 256 | pages/s | 837,584 | 526,670 |

<details>
<summary>Time and memory</summary>

| Clients | Measure | sic | Meilisearch |
|---|---:|---:|---:|
| 1 | typical ms | 0.055 | 0.143 |
| 1 | p95 ms | 0.085 | 0.194 |
| 1 | CPU ms | 0.032 | 0.123 |
| 1 | MiB | 1,870 | 8,590 |
| 16 | typical ms | 0.019 | 0.122 |
| 16 | p95 ms | 0.070 | 0.236 |
| 16 | CPU ms | 0.019 | 0.076 |
| 16 | MiB | 1,871 | 8,591 |
| 64 | typical ms | 0.070 | 0.097 |
| 64 | p95 ms | 0.110 | 0.200 |
| 64 | CPU ms | 0.014 | 0.021 |
| 64 | MiB | 1,871 | 8,595 |
| 256 | typical ms | 0.296 | 0.429 |
| 256 | p95 ms | 0.392 | 0.846 |
| 256 | CPU ms | 0.014 | 0.022 |
| 256 | MiB | 1,872 | 8,609 |

</details>

## 2,060,949 papers

sic nightly.36 and Elasticsearch 9.5.5, 2027-01-01 09:19 to 2027-01-01 09:41 UTC. Five rounds in turns.

Meilisearch not run: it needs more disk than we had. Its million-paper store used 8.93 GB.

Each engine had 12 logical CPUs and 12 GiB including files. Clients used 4 other logical CPUs.

### Loading

| Whole records | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|
| all can be searched | 68 s | 68 s | 55 s |
| merging is done | 76 s | 103 s | 57 s |
| processor time | 159 s | 264 s | 235 s |
| most memory besides files | 0.5 GB | 2.7 GB | 2.8 GB |
| most on disk | 2.2 GB | 25.6 GB | 12.9 GB |
| on disk | 1.1 GB | 8.8 GB | 7.3 GB |
| on disk when asked, merged | 1.1 GB | 6.0 GB | 2.7 GB |
| the server waited for us, at most | 33 s | 0 s | 0 s |

### The whole record

| Clients | Warm | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|---:|
| 1 | pages/s | 11,908 | 3,748 | 2,842 |
| 16 | pages/s | 388,509 | 58,090 | 38,634 |
| 64 | pages/s | 453,411 | 138,958 | 75,509 |
| 256 | pages/s | 451,800 | 152,989 | 79,284 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|---:|
| 1 | typical ms | 0.077 | 0.259 | 0.342 |
| 1 | p95 ms | 0.132 | 0.333 | 0.434 |
| 1 | CPU ms | 0.056 | 0.311 | 0.407 |
| 1 | MiB | 1,076 | 8,229 | 5,160 |
| 1 | bytes | 9,029 | 9,029 | 9,029 |
| 16 | typical ms | 0.033 | 0.253 | 0.382 |
| 16 | p95 ms | 0.087 | 0.419 | 0.640 |
| 16 | CPU ms | 0.030 | 0.164 | 0.261 |
| 16 | MiB | 1,076 | 8,229 | 5,160 |
| 16 | bytes | 9,029 | 9,029 | 9,029 |
| 64 | typical ms | 0.130 | 0.368 | 0.558 |
| 64 | p95 ms | 0.204 | 0.868 | 2.44 |
| 64 | CPU ms | 0.026 | 0.079 | 0.153 |
| 64 | MiB | 1,077 | 8,246 | 5,179 |
| 64 | bytes | 9,029 | 9,029 | 9,029 |
| 256 | typical ms | 0.537 | 1.37 | 2.68 |
| 256 | p95 ms | 0.754 | 3.39 | 7.08 |
| 256 | CPU ms | 0.026 | 0.071 | 0.145 |
| 256 | MiB | 1,080 | 8,251 | 5,183 |
| 256 | bytes | 9,029 | 9,029 | 9,029 |

</details>

| Clients | Cold | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|---:|
| 1 | pages/s | 1,436 | 230 | 214 |
| 16 | pages/s | 9,781 | 3,602 | 3,348 |
| 64 | pages/s | 3,442 | 4,578 | 4,570 |
| 256 | pages/s | 4,686 | 3,721 | 3,444 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|---:|
| 1 | typical ms | 0.597 | 4.30 | 4.58 |
| 1 | p95 ms | 0.832 | 5.07 | 5.36 |
| 1 | CPU ms | 0.254 | 1.88 | 1.91 |
| 1 | MiB | 47.2 | 2,528 | 2,540 |
| 1 | bytes | 9,211 | 9,211 | 9,211 |
| 16 | typical ms | 1.22 | 3.84 | 4.29 |
| 16 | p95 ms | 1.57 | 4.35 | 4.72 |
| 16 | CPU ms | 0.451 | 1.95 | 1.91 |
| 16 | MiB | 47.3 | 2,544 | 2,559 |
| 16 | bytes | 9,409 | 9,409 | 9,409 |
| 64 | typical ms | 1.98 | 7.45 | 8.34 |
| 64 | p95 ms | 2.94 | 8.58 | 9.18 |
| 64 | CPU ms | 0.273 | 1.25 | 1.36 |
| 64 | MiB | 49.9 | 2,560 | 2,573 |
| 64 | bytes | 9,021 | 9,021 | 9,021 |
| 256 | typical ms | 5.09 | 17.9 | 22.9 |
| 256 | p95 ms | 8.33 | 21.0 | 25.0 |
| 256 | CPU ms | 0.219 | 1.26 | 1.53 |
| 256 | MiB | 60.4 | 2,576 | 2,622 |
| 256 | bytes | 8,909 | 8,909 | 8,909 |

</details>

### 20 papers by ID

| Clients | Warm | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|---:|
| 1 | pages/s | 7,994 | 956 | 395 |
| 16 | pages/s | 183,154 | 8,874 | 4,130 |
| 64 | pages/s | 184,058 | 9,852 | 4,396 |
| 256 | pages/s | 181,448 | 9,757 | 4,380 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|---:|
| 1 | typical ms | 0.118 | 0.967 | 2.39 |
| 1 | p95 ms | 0.169 | 1.39 | 3.21 |
| 1 | CPU ms | 0.097 | 1.03 | 2.52 |
| 1 | MiB | 1,077 | 8,253 | 5,191 |
| 1 | bytes | 2,524 | 4,676 | 4,676 |
| 16 | typical ms | 0.077 | 1.54 | 3.41 |
| 16 | p95 ms | 0.148 | 3.21 | 6.50 |
| 16 | CPU ms | 0.064 | 1.21 | 2.79 |
| 16 | MiB | 1,078 | 8,253 | 5,191 |
| 16 | bytes | 2,524 | 4,676 | 4,676 |
| 64 | typical ms | 0.311 | 5.66 | 13.3 |
| 64 | p95 ms | 0.544 | 11.8 | 23.2 |
| 64 | CPU ms | 0.063 | 1.11 | 2.68 |
| 64 | MiB | 1,078 | 8,253 | 5,191 |
| 64 | bytes | 2,524 | 4,676 | 4,676 |
| 256 | typical ms | 1.36 | 25.7 | 56.8 |
| 256 | p95 ms | 1.84 | 32.1 | 68.2 |
| 256 | CPU ms | 0.063 | 1.11 | 2.69 |
| 256 | MiB | 1,080 | 8,263 | 5,193 |
| 256 | bytes | 2,524 | 4,676 | 4,676 |

</details>

| Clients | Cold | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|---:|
| 1 | pages/s | 659 | 29.1 | 27.1 |
| 16 | pages/s | 2,979 | 771 | 578 |
| 64 | pages/s | 2,788 | 971 | 680 |
| 256 | pages/s | 3,541 | 1,099 | 817 |

<details>
<summary>Time, memory and reply size</summary>

| Clients | Measure | sic | Elasticsearch | Elasticsearch, best_compression |
|---|---:|---:|---:|---:|
| 1 | typical ms | 1.35 | 34.1 | 36.4 |
| 1 | p95 ms | 1.92 | 36.7 | 40.4 |
| 1 | CPU ms | 0.696 | 6.73 | 8.68 |
| 1 | MiB | 49.8 | 2,569 | 2,596 |
| 1 | bytes | 2,506 | 4,658 | 4,658 |
| 16 | typical ms | 4.31 | 19.6 | 26.1 |
| 16 | p95 ms | 5.02 | 20.9 | 27.5 |
| 16 | CPU ms | 1.48 | 5.20 | 8.41 |
| 16 | MiB | 59.0 | 2,591 | 2,641 |
| 16 | bytes | 2,508 | 4,662 | 4,662 |
| 64 | typical ms | 8.39 | 46.8 | 69.1 |
| 64 | p95 ms | 12.1 | 56.6 | 83.3 |
| 64 | CPU ms | 0.989 | 4.61 | 7.76 |
| 64 | MiB | 87.5 | 2,616 | 2,742 |
| 64 | bytes | 2,508 | 4,660 | 4,660 |
| 256 | typical ms | 19.9 | 179 | 262 |
| 256 | p95 ms | 31.8 | 182 | 266 |
| 256 | CPU ms | 0.806 | 4.11 | 7.22 |
| 256 | MiB | 178 | 2,704 | 3,100 |
| 256 | bytes | 2,514 | 4,666 | 4,666 |

</details>
<!-- end -->

## What counts

- A client finishes one page before it starts the next, over persistent HTTP/1.1 connections on the same machine. A page with both lists uses two. The [client](crawl.c) is compiled and has processors of its own, which it never lets sleep. No thread of it may be busy for more than 80% of the time, so that we measure the server.
- The same pages go to every engine, in an order that changes each round. Every reply must have status 200, or the run stops. After the clock has stopped we compare the first reply to each page with the input: the whole record, allowing the same rounding of long decimals as [fetch.py](fetch.py), and the fields of every list. The 20 papers are compared by ID because the engines may return them in different orders.
- The whole record includes every stored field of the input paper. The million-paper collection keeps ID, title, abstract and year. Lists show only ID, title and year. The list of references is 20 random papers of the collection, the same for every engine, because most references of a paper point to papers outside our part of OpenAlex.
- For similar papers the client supplies the paper's own vector. We ask for 21, leave out the paper itself and take the first 20. **Found** counts those at least as close by cosine as the true twentieth neighbour, allowing a millionth for ties. The comparison scans every vector and also leaves out the paper itself.
- **Warm** means that the store was read into the server's memory budget first, as much of it as fits. Before each kind of page every engine answers it for ten seconds that don't count, since Java compiles what runs often. Then we count what 1, 16, 64 and 256 clients get in two seconds each, after half a second that doesn't count. The clients go round and round through 2,000 different pages.
- **Cold** means that we evict the store's files, and only those, before each group of simultaneous requests. The server stays up and has answered the same kind of page for ten seconds, and the clients are connected before. Each client asks for one page that nobody has asked for yet. Requests in one group can share reads. Cold rates differ more between rounds than warm ones, most with 16 and 64 clients: sic's fastest round was up to 2.5 times its slowest, Elasticsearch's 1.7 and Meilisearch's 1.4 times.
- Typical and p95 are the median and 95th percentile of the time until a page's last byte. CPU is the server's processor time per page. Memory includes cached files. Bytes count uncompressed reply bodies, including the engine's metadata. Each figure is the median of five rounds, except found, which counts all of them.

## Requests

Elasticsearch has one shard without replicas, merged into one segment, 2 GiB of heap and its default codec for stored fields. With whole records we also measure an index with `best_compression`. That one is made for size: more of it fits in the same memory, but returning one record takes more unpacking. We refresh the index before asking, with periodic refresh off and no writes during the run. We use GET on the source by ID and POST on multi-get with source filtering and `realtime=false`. The nearest-neighbour search asks for the same fields, without a total or the request cache.

sic and Meilisearch use `GET /indexes/docs/documents/{id}`, `POST /indexes/docs/documents/fetch` with `ids`, `fields` and the full list length, and `POST /indexes/docs/search` with `semanticRatio` set to 1.

For the rows tuned to 95% found we tried settings on 400 other papers and kept the fastest that got there. On the papers of the race it can come out a little above or below, so the share stands in every row. Elasticsearch looked at 50 to 10,000 candidates in two indexes. In its default one it also compared 3 to 50 times as many papers as asked for by their whole vectors. The other keeps only whole vectors, with 32 links, 200 candidates at construction and no early termination. Meilisearch has no such setting, so it returns a longer list. We raised its `searchCutoffMs` to 600,000 for the cold rounds, because a cold search can take longer than its usual 1.5 seconds and would then stop early. No warm search came near that. sic has no setting to look at less and find less, so it has the same numbers in both rows and finds more than 95%.

[Script](pages.py) · [Results](pages.json) · [Vector comparison](vectors.md)
