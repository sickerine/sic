#!/bin/bash
# Fetches and builds the engines into WORK/app and a Python for the scripts into WORK/env. Ubuntu 24.04 on x86-64, as root.
# `setup.sh load` stops after what load.py needs: Meilisearch, Elasticsearch and that Python.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); work=${WORK:-$HOME/.cache/sic/work/engines}; app=$work/app
mkdir -p "$app"/{quickwit,typesense,es,qdrant,crane,vespa/root,meilisearch}; cd "$app"
github=https://github.com
unpack() { curl -fsSL "$2" | tar -xz --no-same-owner -C "$1" "${@:3}"; }
unpack es https://artifacts.elastic.co/downloads/elasticsearch/elasticsearch-9.5.5-linux-x86_64.tar.gz
curl -fsSL -o meilisearch/meilisearch $github/meilisearch/meilisearch/releases/download/v1.60.2/meilisearch-linux-amd64
chmod +x meilisearch/meilisearch
id engines >/dev/null 2>&1 || useradd --system engines # Elasticsearch refuses to run as root.
uv venv -q -p 3.13 "$work/env"
uv pip install -q -p "$work/env" orjson numpy qdrant-client
[ "${1:-}" = load ] && exit

unpack quickwit $github/quickwit-oss/quickwit/releases/download/v0.9.3/quickwit-v0.9.3-x86_64-unknown-linux-gnu.tar.gz
unpack typesense https://dl.typesense.org/releases/30.2/typesense-server-30.2-linux-amd64.tar.gz
unpack crane $github/google/go-containerregistry/releases/download/v0.22.1/go-containerregistry_Linux_x86_64.tar.gz crane
# Vespa only comes as an image. Its files are enough.
crane/crane export --platform linux/amd64 vespaengine/vespa:8.804.15 - | tar -x -C vespa/root
# Qdrant's other build for x86-64 wants a newer C library than this Ubuntu has.
curl -fsSL -o qdrant.deb $github/qdrant/qdrant/releases/download/v1.21.0/qdrant_1.21.0-1_amd64.deb
dpkg-deb --fsys-tarfile qdrant.deb | tar -xO ./usr/bin/qdrant > qdrant/qdrant; chmod +x qdrant/qdrant; rm qdrant.deb

export DEBIAN_FRONTEND=noninteractive
curl -fsSL -o manticore.deb https://repo.manticoresearch.com/manticore-repo.noarch.deb; dpkg -i manticore.deb; rm manticore.deb
apt-get update -qq
apt-get install -y -qq manticore-server-core manticore-columnar-lib cmake ninja-build autoconf automake libtool pkg-config libboost-all-dev git gcc

CARGO_TARGET_DIR=$app/tantivy cargo build --release --manifest-path "$here/tantivy/Cargo.toml"
git clone -q --recursive $github/pisa-engine/pisa pisa-src
git -C pisa-src checkout -q --recurse-submodules 97282c484029f01e148a08c490b2c961a999b82c
cmake -S pisa-src -B pisa-src/build -G Ninja -DCMAKE_BUILD_TYPE=Release
ninja -C pisa-src/build compress_inverted_index create_wand_data queries
