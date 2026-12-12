#!/usr/bin/env python3
"""Set the release version in every plugin manifest release.yml owns.

    python .github/scripts/sync_manifest_version.py 0.164.0 [REPO_ROOT]

The Cursor manifest keeps its formatting: only the version line changes. The
JSON manifests are rewritten through json, which reproduces their checked-in
formatting byte for byte except the version values: the top-level "version"
and every entry in "plugins" (marketplace.json lists two plugins).

REPO_ROOT defaults to the current directory. Exit 1 when a file is missing or
the Cursor version line cannot be found.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# The one list release.yml owns: the Cursor manifest is rewritten textually,
# the rest through json.
CURSOR = ".cursor-plugin/plugin.json"
JSON_MANIFESTS = (
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    ".codex-plugin/plugin.json",
    # live-session/ is the opt-in blender-live-session plugin (#483);
    # .codex-plugin/ carries the site, privacy and terms URLs (#511).
    "live-session/.claude-plugin/plugin.json",
    "live-session/.cursor-plugin/plugin.json",
)


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print("usage: sync_manifest_version.py VERSION [REPO_ROOT]", file=sys.stderr)
        return 2
    version = argv[1]
    root = Path(argv[2]) if len(argv) == 3 else Path(".")

    path = root / CURSOR
    if not path.is_file():
        print(f"::error::{path} is missing", file=sys.stderr)
        return 1
    text = path.read_text(encoding="utf-8")
    text, count = re.subn(
        r'^(  "version": ")[^"]+(",)$',
        rf"\g<1>{version}\g<2>",
        text,
        count=1,
        flags=re.M,
    )
    if count != 1:
        print(f"::error::no version line in {path}", file=sys.stderr)
        return 1
    path.write_text(text, encoding="utf-8", newline="\n")

    for rel in JSON_MANIFESTS:
        path = root / rel
        if not path.is_file():
            print(f"::error::{path} is missing", file=sys.stderr)
            return 1
        data = json.loads(path.read_text(encoding="utf-8"))
        if "version" in data:
            data["version"] = version
        for entry in data.get("plugins", []):
            entry["version"] = version
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, indent=2) + "\n")
    print(f"Manifest version set to {version} in {CURSOR} and {len(JSON_MANIFESTS)} JSON manifests")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
