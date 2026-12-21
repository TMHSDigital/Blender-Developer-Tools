# Geometry Nodes phyllotaxis sunflower

One Geometry Nodes tree grows a whole sunflower head: 987 disc florets, 55 rays
and 34 bracts, 1,076 instances on a single spiral. Skills: [`geometry-nodes-python`](../../skills/geometry-nodes-python/SKILL.md), [`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md).

**What it witnesses:** a field-driven scatter against its closed form. Vogel's
model puts floret *n* at r = C·√(n + ½), θ = n·137.5077…°. The tree evaluates
that from the Index field, and the check reads every instance back from
`depsgraph.object_instances`, keyed by `persistent_id[0]` rather than by
iteration order. Instances never appear in `scene.objects`.

- All 1,076 instances exist, and each sits on the closed form (measured worst
  error 2.05e-4, tolerance 5e-4). The tolerance comes from float32: θ reaches
  2,580 rad, where neighbouring values are 2.4e-4 apart.
- The packing is even: the closest pair of disc florets is 1.546 C apart,
  floor 1.45 C.
- The visible spirals are Fibonacci: an outer floret's nearest neighbours are
  34, 55 and 89 places away in the index, as on the real plant.

**The traps it exposes:** Sine and Cosine in the Math node take radians.
`--degrees` feeds them degrees and still gives a plausible scatter, 1.88 off the
closed form. `--rational-turn` uses 135°, three eighths of a circle: every
position is "right", but the florets line up on eight spokes and the closest
pair falls to 0.136 C.

The still is the evaluated tree itself, picking from eight small authored
meshes: buds, seeds, open florets, five ray shapes and a bract. The stem,
leaves, receptacle and stand are render-only.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python gn_phyllotaxis_sunflower.py --

# Falsifiers:
blender --background --python gn_phyllotaxis_sunflower.py -- --drop-rays   # must exit 3
blender --background --python gn_phyllotaxis_sunflower.py -- --degrees   # must exit 4
blender --background --python gn_phyllotaxis_sunflower.py -- --rational-turn   # must exit 5

# Also render a still:
blender --background --python gn_phyllotaxis_sunflower.py -- --output sunflower.png
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | Instance count off DISC + RAYS + BRACTS (`--drop-rays`) |
| 4 | An instance off the closed-form spiral (`--degrees`) |
| 5 | Florets closer than the packing floor (`--rational-turn`) |
| 6 | A spiral family that is not a Fibonacci number |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
