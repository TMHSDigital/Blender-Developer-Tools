# Geometry Nodes zone iterate

A Repeat Zone toy train and a For Each Element ring stacker that witness
[`geometry-nodes-python`](../../skills/geometry-nodes-python/SKILL.md)
zone pairing — not tree structure.

`pair_with_output` is load-bearing. Unpaired Repeat Input has no Geometry
sockets; unpaired For Each evaluates empty (`Cannot evaluate node group` on
4.5). For Each's main `Geometry` output is the input mesh passthrough;
generated rings live on `Generation_0`.

Closed forms, with W and R the wagon's and the ring's own vertex counts (3,552 and
2,016), read through Object Info:

- Repeat: join one translated wagon per iteration. verts = `W × (1 + N)` with
  N=3 → 14,208. X-centers at `k × 1.2` for k = 0..3.
- For Each: one ring per POINT, Z-offset by `Index × 0.36` and scaled in XY by
  `1 − Index × 0.105`. verts = `R × P` with P=6 → 12,096. Z-centers at `i × 0.36`,
  and each ring's outer radius on that taper (measured to 6.3e-8).

**Count alone is not enough.** Joining N+1 wagons at the origin hits the vert
count with a single X-center (`--no-offset`). The center axis is the second witness.

Same on 4.5 LTS and 5.x (zones are 4.3+). No skip.

**What failure each check would catch:**

- exit 3 — Repeat pairing broken or iterations wrong (`--unpair-repeat` → 0/0;
  `--repeat-iterations 1` → half the wagons)
- exit 4 — Repeat count matches but wagons collapsed (`--no-offset`)
- exit 5 — For Each pairing broken, element count wrong, or main-socket
  passthrough (`--unpair-foreach` → 0/0; `--foreach-count 3` → half the rings;
  `--foreach-main` → 6/0)
- exit 6 — For Each count matches but Z-centers or ring radii do not

## Run

```bash
blender --background --python gn_zone_iterate.py --
blender --background --python gn_zone_iterate.py -- --output zones.png
```

The `--output` render path measures framing via `examples/gallery_framing.py`
(exit 10 on violation).

**Staging.** Everything presentational runs after `check()` has passed on the raw
evaluated zones. The lacquer steps its colour once per iteration, using Object-space
coordinates along the axis the zone iterates on, so the colours count the
iterations: four wagons along X, six rings along Z. The engine, the track, and the
stacker's base, peg and ball are render-only.

## Exit codes

Per-script sequential checks. `9` is a valid check code; there is no rule
against it. `10` is the shared framing helper.

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | Repeat evaluated vert/face count off closed form |
| 4 | Repeat X-centers off closed form |
| 5 | For Each evaluated vert/face count off closed form |
| 6 | For Each Z-centers or ring radii off closed form |
| 7 | Carrier mesh was rewritten (checked first) |
| 10 | Gallery framing violation |
| 12 | `--output` produced no file |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`. Its catalog falsifiers are `--unpair-repeat` (expects exit 3), `--no-offset` (expects exit 4), `--unpair-foreach` and `--foreach-main` (each expects exit 5).
