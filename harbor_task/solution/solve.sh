#!/bin/bash
# Reference solution: install the staged pipeline into /app and run it once on the visible dev dataset.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="${APP_DIR:-/app}"
rm -rf "$APP_DIR/pipeline"
cp -R "$HERE/files/pipeline" "$APP_DIR/pipeline"
cd "$APP_DIR"
if [ -d "$APP_DIR/data/dev" ]; then
  rm -rf "$APP_DIR/out_dev"
  python3 -m pipeline.cli run --input "$APP_DIR/data/dev" --out "$APP_DIR/out_dev"
fi
echo "solve.sh done: pipeline installed into $APP_DIR/pipeline"
