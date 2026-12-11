#!/usr/bin/env bash
# Print the next release version.
#
#   bash .github/scripts/next-version.sh CURRENT BUMP [RELEASE_AS]
#
# CURRENT is the VERSION file (X.Y.Z), BUMP is bump-kind.sh's level (major,
# minor or patch). Before 1.0 a breaking marker (BUMP=major) cuts a minor
# release with a warning, the semver 0.x convention: 1.0.0 is a ROADMAP
# milestone, not something one `feat!:` should publish (#593). 1.0.0, or any
# explicit version, is cut only through RELEASE_AS, which release.yml reads
# from a `Release-As: X.Y.Z` footer in the release range. RELEASE_AS must be
# a plain X.Y.Z above CURRENT. Exit 1 on bad input.
set -euo pipefail
current="${1:?usage: next-version.sh CURRENT BUMP [RELEASE_AS]}"
bump="${2:?usage: next-version.sh CURRENT BUMP [RELEASE_AS]}"
release_as="${3:-}"

semver='^[0-9]+\.[0-9]+\.[0-9]+$'
if ! [[ "$current" =~ $semver ]]; then
  echo "::error::VERSION '$current' is not X.Y.Z" >&2
  exit 1
fi
IFS='.' read -r major minor patch <<< "$current"

if [ -n "$release_as" ]; then
  if ! [[ "$release_as" =~ $semver ]]; then
    echo "::error::Release-As '$release_as' is not X.Y.Z" >&2
    exit 1
  fi
  IFS='.' read -r ra rb rc <<< "$release_as"
  if (( ra < major || (ra == major && (rb < minor || (rb == minor && rc <= patch))) )); then
    echo "::error::Release-As $release_as is not above the current version $current" >&2
    exit 1
  fi
  echo "$release_as"
  exit 0
fi

if [ "$bump" = "major" ] && [ "$major" -eq 0 ]; then
  echo "::warning::breaking-change marker before 1.0: cutting a minor release; use a 'Release-As: 1.0.0' footer to cut 1.0.0" >&2
  bump="minor"
fi
case "$bump" in
  major) major=$((major + 1)); minor=0; patch=0 ;;
  minor) minor=$((minor + 1)); patch=0 ;;
  patch) patch=$((patch + 1)) ;;
  *) echo "::error::unknown bump '$bump'" >&2; exit 1 ;;
esac
echo "$major.$minor.$patch"
