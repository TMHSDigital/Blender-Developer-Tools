#!/usr/bin/env python3
"""File, update or close the daily-build tracking issue for each smoke result.

    python3 .github/scripts/next_build_report.py RESULTS_DIR

blender-next.yml's smoke jobs run downloaded daily builds and upload one
`next-<version>-<risk>/` directory each: `meta.json` (VERSION, RISK, SERIES,
OUTCOME) and `status.jsonl` (the catalog rows). This runs in the reporter job,
which holds `issues: write`, so it treats both files as untrusted data: JSON
only, every metadata value checked against a strict pattern, a result that
fails the check is skipped with a warning, and `gh` gets arguments, never a
shell line.

Env: GH_TOKEN, GH_REPO, RUN_URL. GH_CMD, a JSON list, replaces ["gh"] (tests).
Exit codes: 0 done (malformed results are skipped, not fatal), 2 usage.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "VERSION": re.compile(r"[0-9]+\.[0-9]+\.[0-9]+"),
    "RISK": re.compile(r"[a-z]+"),
    "SERIES": re.compile(r"[0-9]+\.[0-9]+"),
    "OUTCOME": re.compile(r"success|failure|cancelled|skipped|"),
}


def read_meta(path: Path) -> dict | None:
    """The four fields, or None when the file is missing, not JSON, or any
    value does not match its pattern."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    meta = {}
    for key, pattern in PATTERNS.items():
        value = data.get(key, "")
        if not isinstance(value, str) or not pattern.fullmatch(value):
            return None
        meta[key] = value
    return meta


def failing_rows(path: Path) -> list[str]:
    rows = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("status") == "FAIL":
            kind = "falsifier" if r.get("falsifier") else "happy path"
            name = str(r.get("name", "?")).replace("`", "'")[:120]
            detail = str(r.get("detail", "")).replace("`", "'")[:200]
            rows.append(f"- `{name}` ({kind}): {detail}")
    return rows


def gh(*args: str) -> str:
    cmd = json.loads(os.environ["GH_CMD"]) if os.environ.get("GH_CMD") else ["gh"]
    return subprocess.run([*cmd, *args], check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


def report(meta: dict, rows: list[str], run_url: str) -> None:
    if not rows and meta["OUTCOME"] != "success":
        rows = ["- the catalog run itself failed before recording a FAIL row; see the run log"]
    title = f"Blender {meta['SERIES']} compatibility (daily builds)"
    num = gh("issue", "list", "--state", "open", "--search", f'"{title}" in:title',
             "--json", "number", "--jq", ".[0].number // empty")
    build = f"{meta['VERSION']}-{meta['RISK']}"
    if rows:
        body = (f"Daily build **{build}**, run: {run_url}\n\nFailing catalog rows:\n"
                + "\n".join(rows)
                + "\n\nNon-gating; opened by blender-next.yml (#457). Fix the example or the "
                  "skill when the change is intended upstream, or report it to Blender when "
                  "it is a regression.")
        if num:
            gh("issue", "comment", num, "--body", body)
        else:
            gh("issue", "create", "--title", title, "--body", body,
               "--label", "ci,testing,priority: medium")
    elif num:
        gh("issue", "comment", num, "--body",
           f"Daily build **{build}** is green again ({run_url}); closing.")
        gh("issue", "close", num)
    print(f"{build}: outcome {meta['OUTCOME'] or 'unknown'}, {len(rows)} failing row(s)")


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    run_url = os.environ.get("RUN_URL", "")
    for d in sorted(Path(argv[0]).glob("next-*")):
        meta = read_meta(d / "meta.json")
        if meta is None:
            print(f"::warning::{d.name}: meta.json missing or malformed; skipped")
            continue
        report(meta, failing_rows(d / "status.jsonl"), run_url)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
