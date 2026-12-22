# Driver clock movement

A tower-clock movement with no keyframes: every wheel is driven by the wheel it meshes
with. Skills: [`drivers-and-app-handlers`](../../skills/drivers-and-app-handlers/SKILL.md), [`mesh-editing-and-bmesh`](../../skills/mesh-editing-and-bmesh/SKILL.md), [`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md).

**What it witnesses:** a chain of drivers as a gear train. The pendulum and the
escape wheel read the frame number; each other arbor reads its neighbour's rotation
through `-a * teeth / teeth`. A half-second pendulum (248.5 mm) and a 30-tooth escape
wheel give one turn in 30 seconds. Pairs of 8:80 and 8:96 slow that to one turn an
hour, and 12:36 with 10:40 to one in twelve. Read from the evaluated objects:

- The hands show the right time at nine instants over twelve hours, within 4e-6 rad.
- In all five meshing pairs no tooth passes through another, at sixteen steps
  across a tooth pitch (`BVHTree.overlap` on the evaluated meshes). The wheel teeth
  are epicycloids and the pinion leaves are radial, the real clockmaker's pair, so
  they can run together at a constant ratio.
- The escapement is dead-beat: over a whole pendulum period, sampled eight times a
  frame, no escape tooth enters a pallet.

**The traps it exposes:**

- Meshing wheels turn opposite ways. `--same-sense` drops the minus sign from both
  pairs of the motion work. The two mistakes cancel, so the hands still tell the
  right time and only the teeth give it away.
- Two wheels that start with a tooth at twelve o'clock collide. `--no-phase` skips
  turning each one to fit its neighbour.
- `--wrong-ratio` miscounts one wheel by a tooth, and `--smooth-escape` turns the
  escape wheel evenly instead of in steps.

The driver expressions use only names Blender can evaluate without running Python,
so they work with script auto-execution off. The frame, dial, hands, spokes, barrel
and pendulum are render-only and parented to the driven wheels.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python driver_clock_movement.py --

# Falsifiers:
blender --background --python driver_clock_movement.py -- --wrong-ratio   # must exit 3
blender --background --python driver_clock_movement.py -- --same-sense   # must exit 4
blender --background --python driver_clock_movement.py -- --no-phase   # must exit 4
blender --background --python driver_clock_movement.py -- --smooth-escape   # must exit 5

# Also render a still:
blender --background --python driver_clock_movement.py -- --output driver_clock_movement.png --engine cycles
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | A hand is off the time (`--wrong-ratio`) |
| 4 | Two meshing wheels run through each other (`--same-sense`, `--no-phase`) |
| 5 | An escape-wheel tooth is inside a pallet (`--smooth-escape`) |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
