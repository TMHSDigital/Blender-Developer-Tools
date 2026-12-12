#!/usr/bin/env bash
# Commit and push the version bump, standing down when main moved first.
#
#   bash .github/scripts/commit-version-bump.sh NEW_VERSION
#
# Run from the repository root with origin/main fetched. Prints `stale=true`
# to stdout (for $GITHUB_OUTPUT) when another push already landed and the
# queued run for it will publish the range. Everything else goes to stderr.
#
# A push rejected while origin/main did NOT move fails loudly (exit 1): a
# ruleset, token, permission or network error must not look like success, or
# every release stalls behind a green run (#516).
set -euo pipefail

version="${1:?usage: commit-version-bump.sh NEW_VERSION}"

git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

# Another PR may have merged after this run checked out (#226). The queued run
# for the newer SHA scans the whole range since the last tag and releases
# everything, so stand down cleanly instead of failing with a non-fast-forward
# push.
git fetch -q origin main
if [ "$(git rev-parse origin/main)" != "$(git rev-parse HEAD)" ]; then
  echo "::notice::origin/main moved past ${GITHUB_SHA:-HEAD}; the newer release run will publish this range" >&2
  echo "stale=true"
  exit 0
fi

# Explicit paths only: the files this workflow owns, never `git add -A`.
git add -- VERSION CHANGELOG.md CLAUDE.md ROADMAP.md \
  .cursor-plugin/plugin.json .claude-plugin/plugin.json .claude-plugin/marketplace.json \
  .codex-plugin/plugin.json \
  live-session/.claude-plugin/plugin.json live-session/.cursor-plugin/plugin.json
if [ -n "$(git status --porcelain)" ]; then
  echo "::warning::files changed that the release commit does not own:" >&2
  git status --porcelain >&2
fi
if git diff --cached --quiet; then
  echo "No changes to commit" >&2
else
  git commit -s -m "chore: bump version to $version [skip ci]" >&2
  if ! git push origin main >&2; then
    # Stand down only when main really moved. Any other rejection must fail
    # loudly, or every release stalls behind a green run (#516).
    git fetch -q origin main || true
    if [ "$(git rev-parse origin/main)" != "$(git rev-parse HEAD~1)" ]; then
      echo "::notice::push rejected (main moved); the newer release run will publish this range" >&2
      echo "stale=true"
      exit 0
    fi
    echo "::error::git push of the version bump failed and origin/main has not moved; check the token, rulesets and branch protection" >&2
    exit 1
  fi
fi
