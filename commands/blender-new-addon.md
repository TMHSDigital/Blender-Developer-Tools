---
description: Start a Blender extension add-on from the plugin's template, renamed and ready to register
argument-hint: "<id> \"<Name>\" [PREFIX] [destination]"
---

Scaffold a new Blender extension add-on from `$ARGUMENTS`: an extension `id` (lowercase letters, digits and `_`), a display name, optionally a class prefix (2 to 6 uppercase letters; derive one from the name if it is missing) and a destination directory (default `./<id>`). Ask for the id and the name if they are missing. Load the `addon-scaffolding` skill.

Run the scaffolder this plugin ships. It copies the extension template, renames the manifest fields, class prefix, `bl_idname`s and Scene property, and refuses a destination that already holds files:

```text
python "${CLAUDE_PLUGIN_ROOT}/tools/new_addon.py" --id <id> --name "<Name>" --prefix <PREFIX> --dest <destination> [--maintainer "Name <email>"]
```

Use `python3` or `py` if `python` is not on PATH. Exit 2 means a bad argument; show its message and ask.

Then:

1. If a Blender binary is available, run the round-trip the scaffolder printed and report the exact Blender version and the exit code (0 means it registers and unregisters cleanly).
2. List what still needs a human decision in `blender_manifest.toml`: `license`, `tags`, `version`, `website` and `blender_version_min`.
