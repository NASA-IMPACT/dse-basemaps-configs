#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

missing=()
for tool in git-lfs uv npx jq curl unzip; do
  command -v "$tool" >/dev/null || missing+=("$tool")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "missing: ${missing[*]}" >&2
  exit 1
fi

git lfs install --local >/dev/null
echo "git lfs      done"

for script in scripts/*.py; do
  if grep -q '^# dependencies' "$script"; then uv sync --quiet --script "$script"; fi
done
echo "python deps  done"

validator=$(sed -n 's/^VALIDATOR = "\(.*\)"$/\1/p' scripts/build.py)
npx --yes --package "$validator" gl-style-validate --help >/dev/null
echo "validator    done: $validator"
