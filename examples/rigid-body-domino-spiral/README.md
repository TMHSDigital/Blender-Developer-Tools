# Rigid-body domino spiral

A spiral of 132 dominoes knocked over by a steel ball, simulated headless and measured
frame by frame. Skills: [`headless-batch-scripting`](../../skills/headless-batch-scripting/SKILL.md), [`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md).

**What it witnesses:** the rigid-body world runs under `--background`, one
`frame_set` at a time, and its result is read from the evaluated `matrix_world`,
never from `obj.location`. On 5.2.1 every domino stands until the ball arrives,
all 132 fall, and they fall in order from frame 29 to frame 473. The wave holds a
steady speed: the four quarters of the middle stretch take 86, 84, 86 and 91 frames.

**The traps it exposes:** none of these raises.

- The simulation only advances from one frame to the next. `--jump` calls
  `frame_set` once with the last frame, and nothing has moved.
- The point cache ends at frame 250 whatever the scene's range is. `--default-cache`
  leaves it: the wave freezes partway and 69 dominoes still stand.
- A `BOX` collision shape is centred on the object's origin, wherever the mesh is.
  `--offset-table` puts the table's origin on its surface, which lifts the collision
  box half its height and shoves every domino over at once.

`--wide` stands the dominoes further apart than they are tall, so the wave dies.

The simulation runs at ten times real size (one unit is 10 cm), where the solver
is stable. The still is the simulated state at one frame: the poses are the solver's,
and the rounded edges, pips and table are render-only.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python rigid_body_domino_spiral.py --

# Falsifiers:
blender --background --python rigid_body_domino_spiral.py -- --offset-table   # must exit 3
blender --background --python rigid_body_domino_spiral.py -- --jump   # must exit 4
blender --background --python rigid_body_domino_spiral.py -- --default-cache   # must exit 4
blender --background --python rigid_body_domino_spiral.py -- --wide   # must exit 4

# Also render a still:
blender --background --python rigid_body_domino_spiral.py -- --output rigid_body_domino_spiral.png --engine cycles
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | A domino leans before the ball arrives (`--offset-table`) |
| 4 | Dominoes still stand at the last frame (`--jump`, `--default-cache`, `--wide`) |
| 5 | The dominoes fell out of order |
| 6 | The wave did not settle to a steady speed |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
