# F-curve cycles cradle

A Newton's cradle that swings for ever on four eased keys and one CYCLES F-modifier per
outer ball. Skills: [`slotted-actions-animation`](../../skills/slotted-actions-animation/SKILL.md), [`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md).

**What it witnesses:** Blender's `SINE` interpolation is exactly a quarter of a
cosine, which is what a small pendulum swing is. Key only the extreme and the two
contacts, set the easing by hand, and the F-curve between the keys *is*
A·cos(2πt/T). The evaluated balls follow that closed form to 5.4e-8 rad over the
first period, half-frames included, and again five periods later. The string is not a
free choice either: a 16-frame period at 24 fps needs L = g·(T/2π)² = 110.4 mm.
Neighbouring balls touch when they hang and never overlap, and the speed handed
over at contact is the speed that arrived (0.2330 rad per frame on both sides).

**The traps it exposes:** none of these raises.

- New keys come out `BEZIER`. `--bezier` leaves them.
- With `SINE` chosen, the default `AUTO` easing eases every segment *in*, so the
  rising ball leaves its neighbour at rest. `--auto-easing` leaves it.
- An F-curve holds its last value past its last key. `--no-cycles` stops the
  cradle after one period.

The frame, base and strings are render-only. The strings run from the rails to the
evaluated balls.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python fcurve_cycles_cradle.py --

# Falsifiers:
blender --background --python fcurve_cycles_cradle.py -- --bezier   # must exit 3
blender --background --python fcurve_cycles_cradle.py -- --auto-easing   # must exit 3
blender --background --python fcurve_cycles_cradle.py -- --no-cycles   # must exit 4
blender --background --python fcurve_cycles_cradle.py -- --tight   # must exit 5

# Also render a still:
blender --background --python fcurve_cycles_cradle.py -- --output fcurve_cycles_cradle.png --engine cycles
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | An outer ball is off the closed-form swing in the first period (`--bezier`, `--auto-easing`) |
| 4 | The swing does not repeat five periods later (`--no-cycles`) |
| 5 | Neighbouring balls overlap, or hang apart (`--tight`) |
| 6 | The speed after contact is not the speed before it |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
