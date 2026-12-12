#!/usr/bin/env bash
# Print whether the Pages workflow should deploy on this run.
#
#   EVENT=push bash .github/scripts/pages-gate.sh
#
# stdout is machine-readable (`deploy=true|false`, straight to $GITHUB_OUTPUT);
# the files evaluated and the reason go to stderr.
#
# A push that will cut a release gets its deploy from release.yml, which
# dispatches pages.yml after committing the version bump. Deploying on the push
# too only built a page that the dispatch then cancelled (8 of 9 push runs
# measured, #215). The decision mirrors release.yml over the same range (the
# last tag to HEAD), sharing bump-kind.sh and plugin-content-changed.sh so the
# two cannot drift (#495, #575). A workflow_dispatch always deploys.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
event="${EVENT:-push}"

deploy=true
if [ "$event" = "push" ]; then
  last_tag=$(git describe --tags --abbrev=0 2>/dev/null || echo "")
  range="${last_tag:+$last_tag..}HEAD"
  base="${last_tag:-$(git rev-list --max-parents=0 HEAD | tail -1)}"
  echo "Release range: ${last_tag:-<no tag>}..HEAD; files changed:" >&2
  git diff --name-only "$base" HEAD | head -50 >&2 || true
  kind=$(git log "$range" --format='%B%x00' | bash "$here/bump-kind.sh")
  if [ "$kind" != "none" ]; then
    deploy=false
    echo "Release-worthy commit in range ($kind): release.yml dispatches Pages after the bump." >&2
  elif [ -n "$last_tag" ]; then
    set +e
    bash "$here/plugin-content-changed.sh" "$last_tag"
    rc=$?
    set -e
    if [ "$rc" -eq 0 ]; then
      deploy=false
      echo "Plugin content changed since $last_tag: release.yml dispatches Pages after the patch release." >&2
    elif [ "$rc" -gt 1 ]; then
      echo "::error::plugin-content-changed.sh failed (exit $rc)" >&2
      exit 1
    fi
  fi
fi
echo "deploy=$deploy"
