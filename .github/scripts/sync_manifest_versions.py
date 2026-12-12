#!/usr/bin/env python3
"""Set every plugin manifest's version to the release version (#634).

    python3 .github/scripts/sync_manifest_versions.py VERSION [--root DIR]
    python3 .github/scripts/sync_manifest_versions.py --list

--list prints the manifest paths, one per line (commit-bump.sh stages them).

release.yml runs this before the version-bump commit. The Cursor manifest
keeps its hand formatting, so only its top-level "version" line is rewritten.
The Claude Code, Codex and live-session manifests are rewritten as JSON,
2-space indented with a trailing newline: their top-level "version" and every
`plugins[].version`. Exit 1 when a manifest is missing or the Cursor manifest
has no top-level version line; 2 on bad usage.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CURSOR = ".cursor-plugin/plugin.json"
# live-session/ is the opt-in blender-live-session plugin (#483); .codex-plugin/
# carries the site, privacy and terms URLs that plugin directories ask for (#511).
JSON_MANIFESTS = (
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    ".codex-plugin/plugin.json",
    "live-session/.claude-plugin/plugin.json",
    "live-session/.cursor-plugin/plugin.json",
)
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")


def sync(root: Path, version: str) -> list[str]:
    errors = []
    cursor = root / CURSOR
    if not cursor.is_file():
        return [f"{CURSOR} missing"]
    text = cursor.read_text(encoding="utf-8")
    new, n = re.subn(r'^(  "version": ")[^"]+(",?)$', rf"\g<1>{version}\g<2>", text,
                     count=1, flags=re.M)
    if not n:
        errors.append(f"{CURSOR}: no top-level version line")
    else:
        cursor.write_text(new, encoding="utf-8", newline="\n")
    for rel in JSON_MANIFESTS:
        path = root / rel
        if not path.is_file():
            errors.append(f"{rel} missing")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if "version" in data:
            data["version"] = version
        for entry in data.get("plugins", []):
            entry["version"] = version
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("version", nargs="?")
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--list", action="store_true", help="print the manifest paths and exit")
    a = ap.parse_args(argv)
    if a.list:
        print("\n".join((CURSOR, *JSON_MANIFESTS)))
        return 0
    if a.version is None:
        ap.error("give VERSION or --list")
    if not VERSION.fullmatch(a.version):
        ap.error(f"version must be X.Y.Z, got {a.version!r}")
    errors = sync(a.root, a.version)
    for e in errors:
        print(f"::error::{e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
