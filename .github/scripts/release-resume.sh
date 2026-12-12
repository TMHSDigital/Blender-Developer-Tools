#!/usr/bin/env bash
# Print whether this run finishes an already-bumped release (#547).
#
#   NEW_VERSION=0.164.0 bash .github/scripts/release-resume.sh
#
# Run from the repository root after `git fetch origin main --tags`. stdout is
# machine-readable and goes straight to $GITHUB_OUTPUT:
#
#   skip=true|false   true: do not bump again, publish what is missing
#   version=X.Y.Z     the version being finished (from the tag or the bump)
#   ref=<git ref>     the tag, or the bump commit on origin/main
#
# A re-run after a later step failed finds the tag already cut, or main's head
# is the bot's bump for a version that has no tag yet. A dispatch on that bump
# commit lands here too. An ordinary push after a released bump has the tag
# for the old version, not the new one, so it cuts a new release.
set -euo pipefail

version="${NEW_VERSION:?usage: NEW_VERSION=X.Y.Z release-resume.sh}"

skip=false
ref=""
bump_re='^chore: bump version to ([0-9][0-9.]*) \[skip ci\]$'
main_subject=$(git log -1 --format=%s origin/main)
if git rev-parse -q --verify "refs/tags/v$version" >/dev/null; then
  skip=true
  ref="v$version"
elif [[ "$main_subject" =~ $bump_re ]] \
    && ! git rev-parse -q --verify "refs/tags/v${BASH_REMATCH[1]}" >/dev/null; then
  skip=true
  version="${BASH_REMATCH[1]}"
  ref=$(git rev-parse origin/main)
fi
echo "skip=$skip"
echo "version=$version"
echo "ref=$ref"
if [ "$skip" = "true" ]; then
  echo "v$version was already bumped ($ref); finishing its release" >&2
fi
