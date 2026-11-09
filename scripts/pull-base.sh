#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
if [ -z "${MAPBOX_TOKEN:-}" ] && [ -f "$ROOT/.env" ]; then . "$ROOT/.env"; fi
: "${MAPBOX_TOKEN:?set MAPBOX_TOKEN in the environment or in .env}"
USERNAME=teamimpact

if [ $# -eq 0 ]; then
  echo "usage: ./scripts/pull-base.sh <base> [base …]" >&2
  exit 1
fi

for name in "$@"; do
  id=$(jq -er --arg n "$name" '.[$n]' "$ROOT/bases.json") || { echo "no base $name in bases.json" >&2; exit 1; }
  tmp=$(mktemp)
  trap 'rm -f "$tmp"' EXIT
  curl -sSf "https://api.mapbox.com/styles/v1/$USERNAME/$id?fresh=true&access_token=$MAPBOX_TOKEN" > "$tmp"
  jq -S --indent 2 'del(.created, .modified, .id, .owner, .draft, .visibility, .protected)' "$tmp" \
    > "$tmp.out"
  mv "$tmp.out" "$ROOT/bases/$name.json"
  echo "pulled base $name ← $id"
done
