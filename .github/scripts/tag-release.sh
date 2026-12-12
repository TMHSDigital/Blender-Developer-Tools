#!/usr/bin/env bash
# Tag a release and push the release and floating tags.
#
#   bash .github/scripts/tag-release.sh X.Y.Z [REMOTE]
#
# Creates vX.Y.Z and moves the floating v<major> and v<major>.<minor> tags to
# HEAD, then pushes all three (the floating ones forced). Prints
# `tag=created|exists` to stdout; an existing release tag is left alone.
set -euo pipefail

version="${1:?usage: tag-release.sh X.Y.Z [REMOTE]}"
remote="${2:-origin}"

if git rev-parse -q --verify "refs/tags/v$version" >/dev/null; then
  echo "Tag v$version already exists" >&2
  echo "tag=exists"
  exit 0
fi
IFS='.' read -r major minor _patch <<< "$version"

git tag "v$version"
git tag -f "v$major"
git tag -f "v$major.$minor"

git push "$remote" "v$version"
git push "$remote" "v$major" --force
git push "$remote" "v$major.$minor" --force
echo "tag=created"
