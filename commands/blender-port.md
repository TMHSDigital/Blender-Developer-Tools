---
description: Port a Blender add-on or script to 5.x (5.2 LTS) while keeping 4.5 LTS working
argument-hint: "<add-on directory or script>"
---

Port `$ARGUMENTS` to Blender 5.x, keeping 4.5 LTS working. Load the `porting-to-blender-5` skill and follow its triage recipe step by step. Its break table maps each error to the skill, rule or example that owns the fix; load that skill before changing code.

1. Find a Blender 5.2 binary (ask for its path if none is on PATH) and run the code headless on it. For an add-on, run the register round-trip this plugin ships, which reports what is not symmetric (exit 3 or 4):

   ```text
   blender --background --factory-startup --python-exit-code 1 --python "${CLAUDE_PLUGIN_ROOT}/tools/check_register.py" -- <add-on directory>
   ```

   For a script: `blender --background --factory-startup --python-exit-code 1 --python <script> --`.
2. Fix the first traceback, then run again. Repeat until it exits 0.
3. If 4.5 LTS is still supported, run the same command on 4.5. Branch on the `bpy.app.version` tuple where the two versions need different code. This runs a script on both lines and reports the exact version each binary reports, with its exit code:

   ```text
   python "${CLAUDE_PLUGIN_ROOT}/tools/blender_matrix.py" <script> [--blender PATH ...] [-- script args]
   ```
4. Lint, then run the skill's grep recipes for the silent breaks the linter cannot see:

   ```text
   python "${CLAUDE_PLUGIN_ROOT}/tools/bpy_lint.py" <add-on directory or script> --json
   ```

5. Report each break found, the fix, the versions each run passed on (with the exact version each binary reports), and anything not verified.
