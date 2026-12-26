#!/usr/bin/env bash
# Builds the static handbook website from the repository's Markdown chapters.
#
# The chapters live at the repo root (01-distributed-systems/, GLOSSARY.md,
# README.md, ...) so that they render nicely when browsed on GitHub directly.
# ProperDocs requires its `docs_dir` to be a real subdirectory distinct from the
# build output, so this script stages a copy of the content into .site-src/
# (gitignored) and points ProperDocs at that staging directory instead of moving
# any source files.
#
# Usage:
#   scripts/build_site.sh          # build the site into ./site
#   scripts/build_site.sh --serve  # stage content and run `properdocs serve`

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

STAGE_DIR=".site-src"
CONTENT_PATHS=(
  README.md
  GLOSSARY.md
  01-distributed-systems
  02-messaging
  03-databases
  04-networking
  05-system-design
  06-cloud
  07-kubernetes
  08-observability
  09-security
  10-case-studies
  11-staff-interview
  12-figure-index
)

echo "==> Staging content into ${STAGE_DIR}/"
rm -rf "$STAGE_DIR"
mkdir -p "$STAGE_DIR"

for path in "${CONTENT_PATHS[@]}"; do
  if [ -e "$path" ]; then
    # Preserve any parent directory (e.g. interview-prep/super) so staged
    # paths match the repo layout the nav/edit links expect, not just the
    # basename.
    dest_parent="$STAGE_DIR/$(dirname "$path")"
    mkdir -p "$dest_parent"
    cp -R "$path" "$dest_parent/"
  else
    echo "    (skipping missing path: $path)"
  fi
done

if [ -d assets ]; then
  cp -R assets "$STAGE_DIR/"
fi

if [ "${1:-}" = "--serve" ]; then
  echo "==> Serving with properdocs (live reload)"
  exec properdocs serve
fi

echo "==> Building static site with properdocs"
properdocs build --strict

echo "==> Done. Output in ./site"
