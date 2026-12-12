"""Claude Code PostToolUse hook: lint a Blender Python file right after an edit.

hooks/hooks.json runs this after every Write or Edit. It reads the hook's
JSON from stdin, and when the edited file is Python that imports bpy,
bmesh or mathutils, runs bpy_lint over it. Findings go back to the model as
additionalContext (non-blocking: the edit stands, the model sees what to
fix). Anything else (another file type, no findings, unreadable input) exits
0 silently, so the hook stays quiet outside Blender code.

Turn it off with the environment variable BDT_LINT_HOOK=0.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tokenize

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BLENDER_IMPORT = re.compile(r"^\s*(?:import|from)\s+(?:bpy|bmesh|mathutils)\b", re.M)
MAX_SHOWN = 20


def feedback(payload):
    """The additionalContext text for one hook payload, or None to stay quiet."""
    if os.environ.get("BDT_LINT_HOOK", "").strip().lower() in ("0", "off", "false", "no"):
        return None
    path = ((payload or {}).get("tool_input") or {}).get("file_path") or ""
    if not path.endswith(".py") or not os.path.isfile(path):
        return None
    try:
        with tokenize.open(path) as fh:
            src = fh.read()
    except (OSError, UnicodeDecodeError, SyntaxError, LookupError, ValueError):
        return None
    if not BLENDER_IMPORT.search(src):
        return None
    # after the cheap checks: most edits stop above
    from bpy_lint import lint_source, manifest_min_version
    # the add-on's blender_version_min, as the CLI reads it, so the hook and
    # `bpy_lint.py` report the same findings for one file (#637)
    findings = [f for f in lint_source(path.replace("\\", "/"), src,
                                       min_version=manifest_min_version(path))
                if f.rule != "syntax"]
    if not findings:
        return None
    lines = [f.text() for f in findings[:MAX_SHOWN]]
    if len(findings) > MAX_SHOWN:
        lines.append(f"... and {len(findings) - MAX_SHOWN} more")
    return (f"bpy_lint found {len(findings)} Blender API issue(s) in the file just edited:\n"
            + "\n".join(lines)
            + "\nEach names the skill that owns the fix. If one is intended, put "
              "`# bpy-lint: ignore[rule-name]` on that line with the reason.")


def main(stdin=None, stdout=None):
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    try:
        payload = json.load(stdin)
    except (ValueError, OSError):
        return 0
    text = feedback(payload)
    if text:
        json.dump({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                          "additionalContext": text}}, stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
