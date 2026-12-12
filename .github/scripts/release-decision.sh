#!/usr/bin/env bash
# Print release.yml's release decision for the commits since the last tag.
#
#   bash .github/scripts/release-decision.sh
#
# Run from the repository root (it reads VERSION). stdout is machine-readable
# and goes straight to $GITHUB_OUTPUT:
#
#   bump=minor|major|patch   the level next-version.sh advances by
#   release=true|false      whether this push cuts a release
#   version=X.Y.Z           the version the release would carry
#
# Everything meant for a human goes to stderr.
#
# A release is cut when a commit since the last tag is release-worthy
# (bump-kind.sh is not none), when plugin content changed even without a
# feat/fix subject (a patch, #350), or on the initial release with no tag.
# Removal of a skill or rule name fails the release after 1.0 unless it is
# marked breaking, and warns before (#498). The version comes from
# next-version.sh, honouring a `Release-As: X.Y.Z` footer (#593).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
python="${PYTHON:-python3}"
current=$(tr -d '[:space:]' < VERSION)

last_tag=$(git describe --tags --abbrev=0 2>/dev/null || echo "")
range="${last_tag:+$last_tag..}HEAD"

echo "Commits since last release:" >&2
git log "$range" --format="%s" >&2

# Release ONLY when a commit since the last tag is release-worthy:
# feat/fix subjects, `!` breaking subjects, or a `BREAKING CHANGE:` body
# footer. docs/chore/ci/refactor/test/style/build/perf land WITHOUT cutting a
# release; a mixed push (docs + a real fix) still releases. bump-kind.sh owns
# the patterns (pages.yml shares it).
kind=$(git log "$range" --format='%B%x00' | bash "$here/bump-kind.sh")
# 0 = plugin content changed, 1 = it did not, anything else = the script could
# not read the shipped-path list. Inside an `elif` the error would read as
# "no change" and skip the release silently (#535).
plugin_changed=1
if [ -n "$last_tag" ]; then
  set +e
  bash "$here/plugin-content-changed.sh" "$last_tag"
  plugin_changed=$?
  set -e
  if [ "$plugin_changed" -gt 1 ]; then
    echo "::error::plugin-content-changed.sh failed (exit $plugin_changed); cannot decide whether to release" >&2
    exit 1
  fi
fi
bump="patch"
release="false"
if [ -z "$last_tag" ]; then
  # Initial release: no prior tag -> cut the first release at the current VERSION.
  release="true"
elif [ "$kind" != "none" ]; then
  bump="$kind"; release="true"
elif [ "$plugin_changed" -eq 0 ]; then
  # No feat/fix subject, but skills/rules/snippets/templates/claude changed:
  # ship a patch so a docs: correction still reaches plugin users instead of
  # waiting for the next feat/fix (#350).
  echo "Plugin content changed since $last_tag with no feat/fix subject; releasing a patch" >&2
  bump="patch"; release="true"
fi

# Skill and rule names are what agents and docs cite: dropping one is breaking
# after 1.0 (ROADMAP "Stable (1.0)", #498). Before 1.0 a breaking marker would
# cut 1.0.0 by accident, so it only warns.
if [ -n "$last_tag" ] && [ "$release" = "true" ]; then
  removed=$("$python" "$here/removed_names.py" "$last_tag")
  if [ -n "$removed" ] && [ "$bump" != "major" ]; then
    msg="skill/rule names removed since $last_tag without a breaking-change marker: $(echo "$removed" | paste -sd, -)"
    if [ "$(cut -d. -f1 VERSION)" -ge 1 ]; then
      echo "::error::$msg. Use feat!:/fix!: or a BREAKING CHANGE: footer" >&2
      exit 1
    fi
    echo "::warning::$msg (allowed before 1.0; from 1.0 this fails the release)" >&2
  fi
fi

if [ -z "$last_tag" ]; then
  # Initial release: VERSION already holds the first version; do not advance it.
  version="$current"
else
  # Before 1.0 a breaking marker cuts a minor; 1.0.0 needs an explicit
  # `Release-As: X.Y.Z` footer in the range (#593).
  # sed -n '1p', not head -n 1: under pipefail an early-closed pipe is a failure.
  release_as=$(git log "$last_tag..HEAD" --format='%B' \
    | sed -n 's/^Release-As: *\([^ ]*\) *$/\1/p' | sed -n '1p')
  version=$(bash "$here/next-version.sh" "$current" "$bump" "$release_as")
fi

echo "bump=$bump"
echo "release=$release"
echo "version=$version"
if [ "$release" = "true" ]; then
  echo "Release decision: RELEASE (bump=$bump, version=$version)" >&2
else
  echo "Release decision: SKIP - no feat:/fix:/feat!: commit since ${last_tag:-<none>}; docs/chore/ci do not cut a release" >&2
fi
