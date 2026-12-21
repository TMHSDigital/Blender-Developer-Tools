# Curve tracery window

A two-light gothic window whose stone tracery is one filled 2D curve with six
holes. Skills: [`curves-and-text`](../../skills/curves-and-text/SKILL.md), [`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md), [`procedural-materials-and-shaders`](../../skills/procedural-materials-and-shaders/SKILL.md).

**What it witnesses:** with `dimensions = '2D'`, splines nested inside another
spline are filled as holes, and `extrude` turns the result into a closed solid.
The design has a closed form. In an equilateral arch of span W over two
half-width lights, the circle that touches both lights and the arch has radius
W/4, with its centre √5/4·W above the springing line. The evaluated mesh is
welded and measured:

- closed: every edge borders exactly two faces;
- six openings go through (V − E + F = 2 − 2 × 6);
- volume 0.252571 m³ against 0.252571 from Green's theorem over the arcs;
- the bars where the circles touch measure 0.0850 m, as designed.

**The traps it exposes:** `extrude` is a *half* depth, applied both ways, so
`--full-extrude` doubles the stone (ratio 2.0000). `--three-d` leaves the curve in
`'3D'`, where nothing is filled: 3,264 open edges and no error.

## Stage deviation

The window needs its own wall and a sun behind it, so the still replaces the
studio wall with ashlar and lights the scene through the glass. Render it with
Cycles: coloured Transparent BSDFs tint the sunlight there, and the glass paints
the floor. The glass, the cusped foils in the rose, the moulded edges, the wall
and the sill are render-only.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python curve_tracery_window.py --

# Falsifiers:
blender --background --python curve_tracery_window.py -- --three-d   # must exit 3
blender --background --python curve_tracery_window.py -- --drop-dagger   # must exit 4
blender --background --python curve_tracery_window.py -- --full-extrude   # must exit 5
blender --background --python curve_tracery_window.py -- --small-rose   # must exit 6

# Also render a still:
blender --background --python curve_tracery_window.py -- --output window.png --engine cycles
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | Not a closed solid (`--three-d`) |
| 4 | Wrong number of openings go through (`--drop-dagger`) |
| 5 | Volume off the closed form (`--full-extrude`) |
| 6 | A bar off its designed width (`--small-rose`) |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
