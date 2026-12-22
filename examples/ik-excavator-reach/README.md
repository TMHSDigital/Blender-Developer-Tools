# IK excavator reach

A mini excavator whose boom and stick are a two-bone IK chain. Skills:
[`constraints-and-parenting`](../../skills/constraints-and-parenting/SKILL.md), [`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md).

**What it witnesses:** two-bone IK has an exact answer. For a target at distance d
from the boom pivot, the law of cosines fixes the elbow, so the solver is checked
against geometry. Over three targets the stick's tip lands within 2.5e-7 m and
the elbow within 1e-6 m. A target out of reach by 1.2621 m is missed by exactly
1.2621 m, with the arm straight. All of it is read from the *evaluated* armature;
the rest bones never move.

**The traps it exposes:**

- `chain_count` defaults to 0, which means "up to the root". `--whole-chain`
  leaves it there: the slewing house bone joins the chain and the elbow ends
  1.4 m away from where it belongs.
- A pole target is not enough by itself. `pole_angle` is measured from the first
  bone's own X axis, so it depends on bone roll, and it runs *clockwise* about
  the bone. `--no-pole-angle` swings the arm out of its working plane.
  Computing it with the usual counter-clockwise sign puts the elbow on the
  opposite side. `pole_angle()` in the script does it from the rest bone.

The machine is render-only and is posed from the evaluated bones. The three red
pin caps are the solved points: boom foot, elbow and, at the bucket, the tip. It
is an original design at the scale of a 1.7-tonne machine: 1 m wide, a 1.72 m
boom and a 1.02 m stick. The bucket carries four 72 mm teeth on welded adapters, with
side cutters, in worn ground-contact steel.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python ik_excavator_reach.py --

# Falsifiers:
blender --background --python ik_excavator_reach.py -- --no-ik   # must exit 3
blender --background --python ik_excavator_reach.py -- --whole-chain   # must exit 4
blender --background --python ik_excavator_reach.py -- --no-pole-angle   # must exit 4

# Also render a still:
blender --background --python ik_excavator_reach.py -- --output excavator.png --engine cycles
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | The stick's tip misses its target (`--no-ik`) |
| 4 | The elbow is off the law of cosines (`--whole-chain`, `--no-pole-angle`) |
| 5 | An unreachable target is not missed by the closed-form distance |
| 6 | Solving moved the rest bones |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
