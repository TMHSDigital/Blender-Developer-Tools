#!/usr/bin/env bash
# Release gate: exit non-zero unless CI evidence for $SHA is green.
#
#   1. Validate (push event) finished and succeeded on exactly this SHA.
#   2. If the SHA was merged from a PR, every check on that PR passed or was
#      skipped (that includes the PR's Blender Smoke run).
#   3. If it was a direct push, Blender Smoke (push event) finished and
#      succeeded on this SHA -- unless no file the push changed matches the
#      workflow's `paths` filter, in which case no smoke run exists to wait for.
#   4. The release ships every commit since the last tag, not only this push
#      (#546). So when this push has no Blender Smoke (or Content Smoke) run of
#      its own, the newest such run on an earlier commit in RANGE_BASE..SHA
#      must have succeeded: a docs-only push must not release code whose smoke
#      run failed. A PR merge is checked the same way after its PR checks
#      (#592).
#
# Env: GH_TOKEN, SHA, GITHUB_REPOSITORY. Optional: BEFORE (the push's previous
# head, to diff the whole push), RANGE_BASE (the last release tag; unset skips
# rule 4), GATE_EVENT (default push), GATE_TIMEOUT seconds
# for Validate (default 1500), SMOKE_TIMEOUT seconds (default 3600: the smoke
# job's 45-minute timeout-minutes plus 15 minutes for queueing),
# CONTENT_TIMEOUT seconds (default 2700: Content Smoke's 30 minutes plus 15),
# GATE_POLL seconds (default 20). The three waits sum to 130 minutes at worst,
# under the gate job's 135-minute timeout in release.yml, so a timeout here
# prints its error instead of the job being cancelled (#575).
set -euo pipefail

repo="${GITHUB_REPOSITORY:?}"
sha="${SHA:?}"
event="${GATE_EVENT:-push}"

# The release bot's own version bump is pushed with [skip ci], so GitHub starts
# no push workflows for it and a gate on it would wait out GATE_TIMEOUT. That
# is the SHA a workflow_dispatch on main runs on after a release whose later
# steps failed (#547). Its parent is the commit CI tested; gate on that. Needs
# the git history the workflow checks out (fetch-depth: 0); without it the SHA
# is used as given.
bump_re='^chore: bump version to [0-9][0-9.]* \[skip ci\]$'
if subject=$(git log -1 --format=%s "$sha" 2>/dev/null) && [[ "$subject" =~ $bump_re ]]; then
  parent=$(git rev-parse "$sha^")
  echo "$sha is the release bot's version bump ([skip ci], so no CI runs on it); gating on its parent $parent"
  sha="$parent"
  BEFORE=""
fi

# gh_retry ARGS...: run gh, retrying a failed call (rate limit, 5xx, network)
# up to GH_ATTEMPTS times (default 4) before failing closed with a message.
# One transient error in a 90-minute poll used to end the gate silently (#617).
gh_retry() {
  local attempt=1 out
  while :; do
    if out=$(gh "$@"); then
      printf '%s\n' "$out"
      return 0
    fi
    if [ "$attempt" -ge "${GH_ATTEMPTS:-4}" ]; then
      echo "::error::gh $1 $2 failed $attempt times; not releasing" >&2
      return 1
    fi
    sleep $((attempt * ${GH_RETRY_DELAY:-5}))
    attempt=$((attempt + 1))
  done
}

# wait_green WORKFLOW_FILE LABEL TIMEOUT [COMMIT]: poll until the newest run of
# the workflow on COMMIT (default $sha) completes, then require success.
wait_green() {
  local wf="$1" label="$2" deadline=$((SECONDS + $3)) sha="${4:-$sha}" status conclusion out
  while :; do
    out=$(gh_retry run list --repo "$repo" --workflow "$wf" --commit "$sha" \
        --event "$event" --limit 1 --json status,conclusion \
        --jq '.[0] // {} | "\(.status // "none") \(.conclusion // "none")"') || exit 1
    read -r status conclusion <<< "$out"
    [ "$status" = "completed" ] && break
    if [ "$SECONDS" -ge "$deadline" ]; then
      echo "::error::$label did not finish for $sha (last status: $status)"
      exit 1
    fi
    echo "$label status for $sha: $status; waiting"
    sleep "${GATE_POLL:-20}"
  done
  if [ "$conclusion" != "success" ]; then
    echo "::error::$label concluded '$conclusion' for $sha; not releasing"
    exit 1
  fi
  echo "$label: success"
}

# smoke_applies: 0 when some changed file matches blender-smoke.yml's positive
# `paths` filter (examples, showcase, templates, the smoke harness, the sweep
# gate, the workflow and its resolver; Markdown excluded, #596;
# tests/test_release_gate.py checks the two lists agree). Unreadable file lists count
# as "applies" so the gate fails toward waiting, not toward skipping.

# git_changed_files: the push's file list from the checkout's history (fetch-depth: 0).
# --no-renames names both sides of a move, and -z keeps git from quoting a path,
# so neither can hide a match.
git_changed_files() {
  local base="$sha^"
  if [ -n "${BEFORE:-}" ] && [ "${BEFORE}" != "0000000000000000000000000000000000000000" ]; then
    base="$BEFORE"
  fi
  git diff --name-only --no-renames -z "$base" "$sha" 2>/dev/null | tr '\0' '\n'
}

# changed_files: the push's file list, fetched once and shared by both checks
# below (#575). The compare and commit APIs return at most 300 files, in path
# order, so a big docs/gallery regeneration can hide the code change that
# follows it alphabetically (#365). A list that long is read from git instead,
# which has no cap: waiting for a run that the push never started only timed
# the release out. Fails (callers then wait for the run) when the list cannot
# be read or is empty.
changed_files_state=""
changed_files_cache=""
changed_files() {
  if [ -z "$changed_files_state" ]; then
    changed_files_state=bad
    if [ -n "${BEFORE:-}" ] && [ "${BEFORE}" != "0000000000000000000000000000000000000000" ]; then
      changed_files_cache=$(gh api "repos/$repo/compare/$BEFORE...$sha" --jq '.files[].filename' 2>/dev/null) || return 1
    else
      changed_files_cache=$(gh api "repos/$repo/commits/$sha" --jq '.files[].filename' 2>/dev/null) || return 1
    fi
    [ -n "$changed_files_cache" ] || return 1
    if [ "$(printf '%s\n' "$changed_files_cache" | wc -l)" -ge 300 ]; then
      changed_files_cache=$(git_changed_files) || return 1
      [ -n "$changed_files_cache" ] || return 1
      echo "GitHub lists at most 300 files; read all $(printf '%s\n' "$changed_files_cache" | wc -l) from git"
    fi
    changed_files_state=ok
  fi
  [ "$changed_files_state" = ok ]
}

smoke_applies() {
  local files
  changed_files || return 0  # not $( ): the cache must outlive the call
  files=$changed_files_cache
  while IFS= read -r f; do
    case "$f" in
      *.md) ;;
      examples/*|showcase/*|templates/*|tests/smoke/*|tests/check_falsifier_targets.py|.github/workflows/blender-smoke.yml|.github/scripts/resolve-blender.sh) return 0 ;;
    esac
  done <<< "$files"
  return 1
}

# content_smoke_applies: 0 when some changed file matches content-smoke.yml's
# positive `paths` filter (skills, snippets, the content runner). Same
# fail-toward-waiting rules as smoke_applies.
content_smoke_applies() {
  local files
  changed_files || return 0  # not $( ): the cache must outlive the call
  files=$changed_files_cache
  while IFS= read -r f; do
    case "$f" in
      skills/*|snippets/*|tests/smoke/run_content.py|tests/smoke/snippet_checks.py|tests/smoke/protocol.py|.github/workflows/content-smoke.yml|.github/scripts/resolve-blender.sh) return 0 ;;
    esac
  done <<< "$files"
  return 1
}

# earlier_green WORKFLOW_FILE LABEL TIMEOUT: rule 4. Walk the commits of
# RANGE_BASE..$sha newest first, skipping $sha, and require the first one that
# has a push run of the workflow to be green. That run tested the tree every
# later push left alone as far as this workflow is concerned (each of them
# changed only paths the workflow ignores, or it would have a run itself). No
# run in the range means nothing in it was the workflow's to test. An
# unreadable range fails closed.
earlier_green() {
  local wf="$1" label="$2" timeout="$3" commits c status
  [ -n "${RANGE_BASE:-}" ] || return 0
  if ! commits=$(gh api "repos/$repo/compare/$RANGE_BASE...$sha" \
      --jq '[.commits[].sha] | reverse | .[]' 2>/dev/null); then
    echo "::error::could not list the commits in $RANGE_BASE..$sha; not releasing"
    exit 1
  fi
  while IFS= read -r c; do
    if [ -z "$c" ] || [ "$c" = "$sha" ]; then
      continue
    fi
    status=$(gh_retry run list --repo "$repo" --workflow "$wf" --commit "$c" \
      --event "$event" --limit 1 --json status --jq '.[0].status // "none"') || exit 1
    if [ "$status" != "none" ]; then
      wait_green "$wf" "$label (earlier push, unreleased)" "$timeout" "$c"
      return 0
    fi
  done <<< "$commits"
  echo "$label: no earlier run in ${RANGE_BASE}..$sha"
}

wait_green validate.yml Validate "${GATE_TIMEOUT:-1500}"

pr=$(gh api "repos/$repo/commits/$sha/pulls" --jq '.[0].number // empty')
if [ -z "$pr" ]; then
  if smoke_applies; then
    wait_green blender-smoke.yml "Blender Smoke" "${SMOKE_TIMEOUT:-3600}"
  else
    echo "Direct push changed only smoke-ignored paths; Validate alone gates this release"
    earlier_green blender-smoke.yml "Blender Smoke" "${SMOKE_TIMEOUT:-3600}"
  fi
  if content_smoke_applies; then
    wait_green content-smoke.yml "Content Smoke" "${CONTENT_TIMEOUT:-2700}"
  else
    earlier_green content-smoke.yml "Content Smoke" "${CONTENT_TIMEOUT:-2700}"
  fi
  exit 0
fi

# gh exits non-zero while checks are pending or failing even with --json, so
# judge the output, not the exit status. One call yields "<count>:<bad>", where
# <bad> lists every check that did not pass or skip. Anything else means gh
# could not read the checks (rate limit, 5xx, network): fail closed.
out=$(gh pr checks "$pr" --repo "$repo" --json name,bucket \
  --jq '"\(length):" + ([.[] | select(.bucket != "pass" and .bucket != "skipping") | "\(.name)=\(.bucket)"] | join(", "))' \
  2>/dev/null) || true
count=${out%%:*}
bad=${out#*:}
case "$out" in *:*) ;; *) count="" ;; esac
case "$count" in
  ''|*[!0-9]*|0)
    echo "::error::could not read checks for PR #$pr; not releasing"
    exit 1
    ;;
esac
if [ -n "$bad" ]; then
  echo "::error::PR #$pr has checks that did not pass: $bad; not releasing"
  exit 1
fi
echo "PR #$pr: $count checks passed or were skipped"

# Rule 4 holds for a PR merge too (#592): the PR's checks tested the PR, not
# the earlier unreleased commits in RANGE_BASE..$sha.
earlier_green blender-smoke.yml "Blender Smoke" "${SMOKE_TIMEOUT:-3600}"
earlier_green content-smoke.yml "Content Smoke" "${CONTENT_TIMEOUT:-2700}"
