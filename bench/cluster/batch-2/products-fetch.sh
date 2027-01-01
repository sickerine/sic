#!/bin/bash
# products-fetch.sh: the public product data for the jobs products-*.sh, once. 1.2 GB, a minute or two. The only step of them that needs the internet, with fetch.sh 35.
# Amazon's Shopping Queries set (github.com/amazon-science/esci-data, Apache-2.0), and pyarrow for the Python that the jobs will use: run it with the same one.
set -euo pipefail; m=${SHARE:?say where the lasting storage is}/batch-2/shop; mkdir -p "$m"; cd "$m"
from=https://media.githubusercontent.com/media/amazon-science/esci-data/main/shopping_queries_dataset/shopping_queries_dataset_
get() { [ -s "$1.parquet" ] || { curl -fsSL --retry 3 -o "$1.part" "$from$1.parquet" && echo "$2  $1.part" | sha256sum -c && mv "$1.part" "$1.parquet"; }; }
get examples 4a735b693b4a424a6fc67f5be6e4c811495c488bbf66d02a602d308b2744263a
get products 25124442d064d64b26f74082d6fa09438d679efc0c183cf28d19064a2b65a265
[ -d lib ] || { python3 -m pip install -q --target lib.new pyarrow && mv lib.new lib; }
PYTHONPATH=lib python3 -c 'import pyarrow.parquet' && echo "RIGHT: the products' data and pyarrow are there"
