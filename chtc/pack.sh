#!/bin/bash
# Build the two job inputs in chtc/: reasonreuse.tar.gz (the committed code at HEAD,
# so every result maps to a git revision) and bird_duckdb.tar.gz (bird/duckdb,
# bird/subset.json, bird/parity.json). Usage: chtc/pack.sh DATA_DIR   (e.g. ../data_st)
set -euo pipefail
DATA=$(cd "$1" && pwd); HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE/.."
[ -z "$(git status --porcelain --untracked-files=no)" ] || echo "WARNING: uncommitted changes are NOT in the tarball" >&2
git archive --prefix=reasonreuse/ -o "$HERE/reasonreuse.tar.gz" HEAD
TMP=$(mktemp -d); mkdir "$TMP/bird"
cp -r "$DATA/duckdb" "$DATA/subset.json" "$DATA/parity.json" "$TMP/bird/"
tar czf "$HERE/bird_duckdb.tar.gz" -C "$TMP" bird; rm -rf "$TMP"
ls -l "$HERE"/*.tar.gz
