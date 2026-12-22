# Depsgraph-Evaluated Export

A runnable example that proves **modifiers actually ship in exports** and demonstrates the
[`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md) lifetime
contract. It builds a rotary telephone whose housing (150 vertices) and handset (90) are
sparse quad control cages under level-2 `SUBSURF` modifiers; the dial, cradle, receiver
caps and coiled cord are ordinary modeled parts. It measures every mesh via
`evaluated_get().to_mesh()` (each paired with `to_mesh_clear()`), exports the scene
through `wm.obj_export`, and asserts:

- each evaluated cage has exactly the vertex count the Catmull-Clark closed form predicts
  from its own topology — per level `V' = V + E + F`, `E' = 2E + S`, `F' = S`
  (S = face corners): **2,370** for the housing (V=150, E=296, F=148, S=592) and **1,410**
  for the handset (V=90, E=176, F=88, S=352);
- the exported OBJ vertex count equals the summed **evaluated** counts of every mesh
  (21,869), not the summed base counts (18,329).

**What it witnesses:** the `evaluated_get` → `to_mesh` → `to_mesh_clear` contract, and that
`wm.obj_export` writes the depsgraph-evaluated geometry (so modifiers are baked into the
export) rather than the unmodified base mesh.

## The render

Left: the two datablocks as the `.blend` stores them, every cage edge an orange wire with
a bead on every vertex. Right: the same objects as the depsgraph evaluates them and the
OBJ contains them, with the rest of the telephone. If the export shipped the base meshes,
the right-hand piece would be as angular as the cages on the left.

The dial is seated by a ray cast against the *evaluated* housing. Cast against the cage,
it would float above the shell.

## Run

```bash
# Cheap correctness check (writes an OBJ to a temp path, asserts the counts) — the CI check:
blender --background --python depsgraph_export.py --

# Falsifier: apply_modifiers=False. Must exit non-zero (export ≠ evaluated).
blender --background --python depsgraph_export.py -- --unevaluated

# Also render a still of cage vs evaluated:
blender --background --python depsgraph_export.py -- --output depsgraph.png --engine cycles

# Write the exported OBJ to a specific path:
blender --background --python depsgraph_export.py -- --obj exported.obj
```

## Exit codes

Per-script sequential checks. `9` is a valid check code; there is no rule
against it. `10` and `11` are the shared framing and asset-quality helpers.

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | An evaluated cage did not apply its modifier (evaluated count not above the cage) |
| 4 | No OBJ written |
| 5 | Export vert count ≠ evaluated (`--unevaluated` lands here) |
| 6 | `--output` produced no file |
| 7 | An evaluated cage's count ≠ Catmull-Clark closed form |
| 10 | Gallery framing violation |
| 11 | Asset-quality floor violation (render path only) |

`--obj` is a path selector, not a falsifier.

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output` or `--obj`. Its catalog falsifier is `--unevaluated` (expects exit 5).

The `--output` render path additionally measures framing against the Layer 1 band via
`examples/gallery_framing.py` (exit 10) and the asset-quality floors on the shipped
telephone via `examples/gallery_asset_quality.py` (exit 11) before writing the still.
