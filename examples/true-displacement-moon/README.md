# True displacement moon

The same procedural crater field on two spheres: once as bump, once as real
displacement. Skill: [`procedural-materials-and-shaders`](../../skills/procedural-materials-and-shaders/SKILL.md).

**What it witnesses:** `Material.displacement_method`. Wiring a node tree into the
Material Output's Displacement socket gives a bump map until the material says
otherwise. `'BUMP'` is the default, no warning is raised, and the outline under
the shading stays a perfect circle. The check renders emission-only silhouettes
in Cycles (256 px, orthographic) and measures the outline radius in 120 sectors:

- `'BUMP'` moves the outline by 0.00000 R;
- `'DISPLACEMENT'` breaks it: the deviation from a circle has a standard
  deviation above 0.006 R;
- a constant height of 0.10 grows the radius by 0.0999, so Height, Midlevel and
  Scale mean what they say.

**The second trap:** the Displacement node's Midlevel defaults to 0.5, so a height
field that starts at 0 pushes the surface *in*. `--midlevel` leaves it there and
the 0.10 sphere shrinks by 0.40.

In the still both moons share every node and every light. The right one breaks
its outline; the left one cannot. The spheres carry 327,680 triangles each,
because displacement can only move vertices that exist.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python true_displacement_moon.py --

# Falsifiers:
blender --background --python true_displacement_moon.py -- --default-method   # must exit 4
blender --background --python true_displacement_moon.py -- --midlevel   # must exit 5

# Also render a still:
blender --background --python true_displacement_moon.py -- --output moon.png
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | `'BUMP'` moved the outline |
| 4 | `'DISPLACEMENT'` left the outline a circle (`--default-method`) |
| 5 | A constant height grew the radius by the wrong amount (`--midlevel`) |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
