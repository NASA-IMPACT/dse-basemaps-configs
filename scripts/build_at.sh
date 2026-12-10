#!/usr/bin/env bash
# Build every style at another commit, with that commit's own scripts, and
# copy build/*.json into <out_dir>.
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: scripts/build_at.sh <commit> <out_dir>" >&2
  exit 1
fi
commit=$1
mkdir -p "$2"
out=$(cd "$2" && pwd)
ROOT=$(cd "$(dirname "$0")/.." && pwd)

tmp=$(mktemp -d)
cleanup() {
  git -C "$ROOT" worktree remove --force "$tmp" 2>/dev/null || true
  rm -rf "$tmp"
}
trap cleanup EXIT

# The build reads no LFS files, so skip downloading them.
GIT_LFS_SKIP_SMUDGE=1 git -C "$ROOT" worktree add --quiet --detach "$tmp" "$commit"
(cd "$tmp" && uv run scripts/build.py)
shopt -s nullglob
for f in "$tmp"/build/*.json; do
  cp "$f" "$out/"
done
mkdir -p "$out/styles"
for f in "$tmp"/styles/*.json; do
  [ -f "$f" ] && cp "$f" "$out/styles/"
done
