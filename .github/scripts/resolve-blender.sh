#!/usr/bin/env bash
# Print the newest linux-x64 build of one Blender series, for example
#   resolve-blender.sh 5.2   ->   blender-5.2.1-linux-x64.tar.xz
#
# The download listing answers 403 now and then (#548). One unretried fetch per
# matrix job turned weekly smoke runs red and blocked releases, so the listing
# is fetched here, with retries on every error, and the smoke workflows call
# this once per series per run.
#
# Env: RESOLVE_ATTEMPTS (default 5), RESOLVE_DELAY seconds, multiplied by the
# attempt number (default 10), BLENDER_RELEASE_ROOT (default
# https://download.blender.org/release).
set -euo pipefail

series="${1:?usage: resolve-blender.sh SERIES (for example 5.2)}"
attempts="${RESOLVE_ATTEMPTS:-5}"
delay="${RESOLVE_DELAY:-10}"
base="${BLENDER_RELEASE_ROOT:-https://download.blender.org/release}/Blender${series}/"

listing=""
attempt=1
while :; do
  if listing=$(curl -fsSL -A "blender-developer-tools-ci" "$base"); then
    break
  fi
  listing=""
  echo "Listing $base failed (attempt $attempt of $attempts)" >&2
  if [ "$attempt" -ge "$attempts" ]; then
    break
  fi
  sleep $((attempt * delay))
  attempt=$((attempt + 1))
done

pattern="blender-${series//./\\.}\.[0-9]+-linux-x64\.tar\.xz"
file=$(printf '%s\n' "$listing" | grep -oE "$pattern" | sort -V | uniq | tail -1 || true)
if [ -z "$file" ]; then
  echo "::error::Could not resolve a linux-x64 build for Blender ${series} at $base" >&2
  exit 1
fi
echo "$file"
