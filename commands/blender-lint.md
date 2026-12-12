---
description: Lint Blender Python with bpy_lint and explain each finding through the skill that owns its fix
argument-hint: "[file or directory, default: .]"
---

Lint the Blender Python at `$ARGUMENTS` (the current directory if that is empty) with the linter this plugin ships:

```text
python "${CLAUDE_PLUGIN_ROOT}/tools/bpy_lint.py" <path> --json
```

Use `python3` or `py` if `python` is not on PATH. Exit 0 means no findings, 1 means findings, 2 is a usage error.

Then:

1. Report the number of findings per rule. If there are none, say so and stop. A clean run covers only the rules in the `blender-rules` skill; it says nothing about the 5.x breaks with no detector (the `porting-to-blender-5` skill lists them).
2. For each finding, load the skill named in its `skill` field and explain the fix in one or two lines, quoting the file and line.
3. Offer to apply the fixes. Do not edit until the user agrees. Findings marked `(--fix)` are exact renames: show them with `--diff` and apply them with `--fix` (same command); fix the rest by hand. Where a fix needs a version branch, branch on the `bpy.app.version` tuple, never on `version_string`.
4. A finding that is intended stays, with `# bpy-lint: ignore[rule-name]` and the reason on that line.
