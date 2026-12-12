#!/usr/bin/env bash
# Write the release notes for a release being finished (resume path, #547).
#
#   bash .github/scripts/resume-release-notes.sh REF VERSION NOTES_FILE
#
# Checks out REF (a tag, or the bump commit), verifies its VERSION matches
# VERSION, and writes the notes for VERSION to NOTES_FILE with
# release_notes.py. The previous release is described from HEAD^, the bump
# commit's parent: the tag step also moves the floating v<major> and
# v<major>.<minor> tags onto HEAD, so a describe of HEAD (even excluding
# v<version>) finds one of them and the notes come out empty (26c2697d).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
python="${PYTHON:-python3}"
ref="${1:?usage: resume-release-notes.sh REF VERSION NOTES_FILE}"
version="${2:?usage: resume-release-notes.sh REF VERSION NOTES_FILE}"
notes="${3:?usage: resume-release-notes.sh REF VERSION NOTES_FILE}"

git checkout -q "$ref"
if [ "$(tr -d '[:space:]' < VERSION)" != "$version" ]; then
  echo "::error::$ref has VERSION $(cat VERSION), not $version; not publishing" >&2
  exit 1
fi
prev=$(git describe --tags --abbrev=0 HEAD^ 2>/dev/null || echo "")
"$python" "$here/release_notes.py" ${prev:+--since "$prev"} \
  --version "$version" --notes "$notes"
