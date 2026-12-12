#!/usr/bin/env bash
# Commit and push the release's version bump, or stand down when main moved
# (#226, #516, #634). Prints stale=true|false as its last line for
# $GITHUB_OUTPUT.
#
#   bash .github/scripts/commit-bump.sh VERSION
#
# - origin/main is no longer this checkout's HEAD: another push landed after
#   the run started, and the run for that newer commit releases the whole
#   range. Commit nothing; stale=true.
# - Stage only the files the release owns (VERSION, the docs release-doc-sync
#   rewrites, and the manifests sync_manifest_versions.py writes), never
#   `git add -A`. Warn about any other change left in the tree.
# - The push is rejected and origin/main moved meanwhile: stale=true, exit 0.
#   Rejected with main unmoved (ruleset, token, network): exit 1, loudly, or
#   every release would stall behind a green run.
set -euo pipefail
version="${1:?usage: commit-bump.sh VERSION}"
here="$(cd "$(dirname "$0")" && pwd)"

git fetch -q origin main
if [ "$(git rev-parse origin/main)" != "$(git rev-parse HEAD)" ]; then
  echo "::notice::origin/main moved past $(git rev-parse --short HEAD); the newer release run will publish this range"
  echo "stale=true"
  exit 0
fi

owned=(VERSION CHANGELOG.md CLAUDE.md ROADMAP.md)
while IFS= read -r p; do
  p="${p%$'\r'}"
  [ -n "$p" ] && owned+=("$p")
done < <("${PYTHON:-python3}" "$here/sync_manifest_versions.py" --list)
git add -- "${owned[@]}"

# Unstaged or untracked changes only: what was staged above is the bump.
other=$(git status --porcelain | grep -v '^[MADRC] ' || true)
if [ -n "$other" ]; then
  echo "::warning::files changed that the release commit does not own:"
  echo "$other"
fi

if git diff --cached --quiet; then
  echo "No changes to commit"
  echo "stale=false"
  exit 0
fi
git commit -q -s -m "chore: bump version to $version [skip ci]"
if ! git push -q origin HEAD:main; then
  git fetch -q origin main || true
  if [ "$(git rev-parse origin/main)" != "$(git rev-parse HEAD~1)" ]; then
    echo "::notice::push rejected (main moved); the newer release run will publish this range"
    echo "stale=true"
    exit 0
  fi
  echo "::error::git push of the version bump failed and origin/main has not moved; check the token, rulesets and branch protection"
  exit 1
fi
echo "stale=false"
