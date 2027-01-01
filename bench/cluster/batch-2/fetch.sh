#!/bin/bash
# fetch.sh NIGHTLY: the three programs, for all jobs of this batch. `fetch.sh 35`, once.
# The only step that needs the internet. It unpacks nothing. 1.2 GB, about a minute. Decides nothing by itself.
# SHARE is a folder on lasting shared storage. Run it wherever downloads are allowed.
set -euo pipefail; n=${1:?which nightly}; mkdir -p "$SHARE/batch-2/programs"; cd "$SHARE/batch-2/programs"
get() { [ -s "$1" ] || { curl -fsSL -o "$1.part" "$2" && mv "$1.part" "$1"; }; }
at=https://github.com/sickerine/sic/releases/download/v0.1.0-nightly.$n name=sic-0.1.0-nightly.$n-linux-x86_64.tar.gz
get $name $at/$name; get sums-$n $at/SHA256SUMS
get meilisearch https://github.com/meilisearch/meilisearch/releases/download/v1.60.2/meilisearch-linux-amd64
get elasticsearch-9.5.5-linux-x86_64.tar.gz https://artifacts.elastic.co/downloads/elasticsearch/elasticsearch-9.5.5-linux-x86_64.tar.gz
sha256sum -c --ignore-missing sums-$n
echo "81c44a22db2181fe85df5374ebf3869dc48fc2d04783fae3d170b25d1fab9f0d  meilisearch" | sha256sum -c
echo "36bf5d6897faeda3743841dfaece365330bb41880f907e4c45958964dd2803617d503cba66e99686124899cff944c983b01a2e08eaebd8f54c26db02bf709ced  elasticsearch-9.5.5-linux-x86_64.tar.gz" | sha512sum -c
echo "RIGHT: all three programs are there"
