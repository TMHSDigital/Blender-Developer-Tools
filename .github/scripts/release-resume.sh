#!/usr/bin/env bash
# Decide whether a release run is finishing a release that was already bumped
# (#547), and print the decision as key=value lines for $GITHUB_OUTPUT:
#
#   skip=true|false    true: this version's bump already landed; do not bump again
#   version=X.Y.Z      the version to cut or finish
#   ref=REF            what to check out to finish it (empty when skip=false)
#
#   bash .github/scripts/release-resume.sh NEW_VERSION
#   NEW_VERSION=X.Y.Z bash .github/scripts/release-resume.sh
#
# Finishing applies when v<NEW_VERSION> is already tagged (a re-run after a
# later step failed), or when origin/main's head is the release bot's
# "chore: bump version to X [skip ci]" for an untagged X (a re-run before the
# tag, or a dispatch on that bump commit). Fetches origin main and tags first
# when an origin remote exists.
#
#   bash .github/scripts/release-resume.sh --prev REF
#
# prints the previous release tag for the release at REF, read from REF's
# parent: the tag step also moves the floating v<major> and v<major>.<minor>
# tags onto REF, so describing REF itself would find one of them (26c2697d).
set -euo pipefail

if [ "${1:-}" = "--prev" ]; then
  git describe --tags --abbrev=0 "${2:?usage: release-resume.sh --prev REF}^" 2>/dev/null || true
  exit 0
fi

new_version="${1:-${NEW_VERSION:-}}"
if [ -z "$new_version" ]; then
  echo "usage: release-resume.sh NEW_VERSION | --prev REF" >&2
  exit 1
fi
if git remote get-url origin >/dev/null 2>&1; then
  git fetch -q origin main --tags
fi
version="$new_version"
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
