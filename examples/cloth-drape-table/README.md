# Cloth drape on a table

A square linen cloth dropped on a round bistro table by a headless Cloth
simulation, then measured. Skills: [`headless-batch-scripting`](../../skills/headless-batch-scripting/SKILL.md), [`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md).

**What it witnesses:** the solver advances from the last frame it computed, so a
script has to visit every frame in order with `scene.frame_set`. The evaluated
mesh is then checked in world space: the cloth rests on the top (0.008 m above
it), its corners hang 0.458 m, the mean edge strain is 0.0028, and nothing moves
more than 0.8 mm in the last frame.

**The traps it exposes:**

- `--jump` sets only the last frame. Nothing is raised, and the cloth does not
  stay where it was either: it takes one step as long as the whole simulation,
  sees no collision, and ends 4.8 m *below* the table. A check that only asks
  "did it fall?" passes.
- `--short-cache` ends `point_cache.frame_end` at frame 10. Later frames replay
  the last cached state, so the cloth hangs frozen in mid-fall and a "has it
  settled?" check passes. Only the drop length catches it.
- `--no-collision` leaves the Collision modifier off the table; `--rubber` drops
  the tension stiffness and the drape comes from stretching (strain 0.11);
  `--short` stops at frame 14 with the hem still moving 75 mm a frame.

The check runs a 48 × 48 grid. `--output` runs 72 × 72, which passes the same
checks, then adds a Subdivision Surface and a hem thickness after the Cloth
modifier. The bowl, jug, lemons and pedestal are render-only.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python cloth_drape_table.py --

# Falsifiers:
blender --background --python cloth_drape_table.py -- --jump   # must exit 3
blender --background --python cloth_drape_table.py -- --no-collision   # must exit 3
blender --background --python cloth_drape_table.py -- --short-cache   # must exit 4
blender --background --python cloth_drape_table.py -- --rubber   # must exit 5
blender --background --python cloth_drape_table.py -- --short   # must exit 6

# Also render a still:
blender --background --python cloth_drape_table.py -- --output cloth.png
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | The table does not hold the cloth (`--jump`, `--no-collision`) |
| 4 | The corners do not hang far enough (`--short-cache`) |
| 5 | Mean edge strain above the limit (`--rubber`) |
| 6 | Still moving in the last frame (`--short`) |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
