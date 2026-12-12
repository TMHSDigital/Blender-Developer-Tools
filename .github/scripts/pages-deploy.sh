#!/usr/bin/env bash
# Decide whether a push to main deploys Pages itself, the way release.yml
# decides whether to release (#575, #634). Prints the files it evaluated and
# then deploy=true|false on the last line.
#
#   bash .github/scripts/pages-deploy.sh
#
# Over the last tag..HEAD range, the same range release.yml reads: a
# release-worthy commit subject (bump-kind.sh) or a change to plugin content
# (plugin-content-changed.sh, a patch release, #350) means release.yml will
# dispatch Pages after its version bump, so deploying here too would be the
# duplicate (#495). Anything else deploys. Exit 1 when plugin-content-changed.sh
# cannot read its path list.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

last_tag=$(git describe --tags --abbrev=0 2>/dev/null || echo "")
range="${last_tag:+$last_tag..}HEAD"
echo "Release range: ${last_tag:-<no tag>}..HEAD; files changed:"
git diff --name-only "${last_tag:-$(git rev-list --max-parents=0 HEAD | tail -1)}" HEAD | sed -n 1,50p
kind=$(git log "$range" --format='%B%x00' | bash "$here/bump-kind.sh")
deploy=true
if [ "$kind" != "none" ]; then
  deploy=false
  echo "Release-worthy commit in range ($kind): release.yml dispatches Pages after the bump."
elif [ -n "$last_tag" ]; then
  set +e
  bash "$here/plugin-content-changed.sh" "$last_tag"
  rc=$?
  set -e
  if [ "$rc" -eq 0 ]; then
    deploy=false
    echo "Plugin content changed since $last_tag: release.yml dispatches Pages after the patch release."
  elif [ "$rc" -gt 1 ]; then
    echo "::error::plugin-content-changed.sh failed (exit $rc)" >&2
    exit 1
  fi
fi
echo "deploy=$deploy"
