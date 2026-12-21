# Asset library publish

Publish objects as an asset library with catalogs, headless, then read the library
back. `publish()` is written to be copied into a pipeline script. Skill:
[`headless-batch-scripting`](../../skills/headless-batch-scripting/SKILL.md).

**What it witnesses:** what makes a folder of .blend files show up properly in the
Asset Browser. Each object is marked with `asset_mark()`, given a description,
author, tags and a `catalog_id`, and written with `bpy.data.libraries.write`,
which saves only those objects and what they use. `blender_assets.cats.txt` goes
at the library's root. Read back in an empty session:

- `libraries.load(..., assets_only=True)` lists exactly the three props. The empty
  the lantern hangs from is in the file but is not listed;
- each `catalog_id` is a UUID the catalog file defines, on the right path;
- the catalog file has its `VERSION 1` line and every parent path;
- description, author and tags survive.

**The traps it exposes:** an asset links to its catalog by UUID, never by name, and
an unknown UUID is not an error: the asset just lands in Unassigned
(`--stray-uuid`). `catalog_id()` derives the UUID from the path, so publishing again
does not orphan assets. An object that was never marked is saved without
complaint and never appears (`--skip-mark`).

**Check-only.** The witness is file metadata; a render of the props would look the
same whether or not a browser could find them.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python asset_library_publish.py --

# Falsifiers:
blender --background --python asset_library_publish.py -- --skip-mark   # must exit 3
blender --background --python asset_library_publish.py -- --stray-uuid   # must exit 4
blender --background --python asset_library_publish.py -- --no-version   # must exit 5
blender --background --python asset_library_publish.py -- --mark-late   # must exit 6
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | The library does not list exactly the published objects (`--skip-mark`) |
| 4 | An asset's `catalog_id` is not on its path in the catalog file (`--stray-uuid`) |
| 5 | The catalog file is malformed (`--no-version`) |
| 6 | Asset metadata did not survive (`--mark-late`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
