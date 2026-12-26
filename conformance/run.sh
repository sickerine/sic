#!/bin/sh
# Runs Meilisearch's own tests against a program: run.sh PATH_TO_BINARY [FILTER] [options]
exec python3 "$(dirname "$0")/run.py" "$@"
