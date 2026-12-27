#!/bin/sh
# Give the race CLI the same reader and scorer as /ask.
set -eu
exec "$(dirname "$0")/../ask/build.sh" "${1:?pass a scratch directory}" lucene
