# Orchard ladder

A showcase piece, not an example. A three-legged fruit picker's ladder at harvest time, with a half bushel
basket of apples in front of it and a straw hat left on top.

The rails and the back leg lean by sliding level slices sideways, so their feet are cut flat to
the ground. Each rung is turned, driven through both rails and pegged from the front, and the
leg hangs between the rails on an iron bolt. The apples were dropped into the basket one at a
time, each settling in the lowest free place, so they rest on each other without overlapping.

It asserts **budget conformance** of the generated result. It does not witness an API
contract.

**Composes** skills `mesh-editing-and-bmesh`, `bake-high-to-low`, `depsgraph-and-evaluated-data`,
`engine-export-presets`, and snippets `bake_normal_high_to_low.py`, `lod_chain.py`,
`convex_hull_collider.py`, `export_preset_unity.py` (helpers copied, not imported as a package).

## Real sizes

- A 6 foot tripod orchard ladder is [2 ft 10 in wide at the base](https://baileysonline.com/stokes-heavy-duty-tripod-orchard-ladder-with-telescoping-leg.html),
  with [12 inches between steps](https://zoro.com/stokes-6-ft-aluminum-300-lb-tripod-stepladder-type-ia-1106/i/G1864320).
- A half bushel basket is [14.5 inches across and 9.5 inches high](https://homehardware.ca/en/wooden-12-bushel-basket-with-handles/p/5056011).

## Budgets

Every gate recomputes its number from the finished mesh, which carries each face's part
number and grain direction. One measured value means 5.2.1 and 4.5.14 agree.

| Axis | Declared | Measured (5.2.1 / 4.5.14) |
| --- | --- | --- |
| Triangles | 52500 to 55500 | 53912 |
| LOD1, LOD2 | 0.32 to 0.62, 0.1 to 0.35 of the base | 0.5, 0.22 |
| Outer size | (1.1049, 1.8155, 1.8899) m, within 0.01 | 1.1071, 1.8155, 1.8899 |
| Materials | 9, each used | 536, 3056, 1724, 3952, 15000, 140, 96, 4200, 240 faces |
| UVs | inside 0..1, no overlap | overlap 0.000000 |
| Collider | at most 1050 triangles | 988 |
| Mesh hygiene | nothing loose, open, doubled or coplanar | all zero |
| Ground | lowest point at 0, every foot within 1 mm | 33 feet |
| Joints | every listed pair of parts meets | 179 pairs |
| Balance | centre of mass at least 130 mm inside the feet | 0.309,0.136 m |
| Grain | along the length of every long wooden part | 49 parts |
| Edges | no square edge on wood | 0 |
| Length of the rails | 1.80 to 1.86 m | 1.8300 |
| Width at the foot | 0.85 to 0.88 m | 0.8626 |
| Rung to rung | 0.295 to 0.315 m | 0.3048 |
| Basket across | 0.355 to 0.380 m | 0.3644 |

Bake pixels are stochastic, so that gate is `has_data` plus operator `FINISHED`. Decimate
counts may differ between Blender versions, so the LOD gate is a band.

## Falsifiers

Each breaks one budget. All were run on 5.2.1 and 4.5.14 and returned the same code on both.

| Flag | What it breaks | Exit |
| --- | --- | --- |
| `--skip-decimate` | LODs keep every triangle | 9 |
| `--stray-vert` | a loose vertex | 15 |
| `--lift-z` | the whole prop 5 cm off the ground | 16 |
| `--short-rail` | one rail 6 mm short | 16 |
| `--short-rungs` | rungs that stop before the rails | 17 |
| `--swell-apples` | apples grown 6 percent where they lie | 18 |
| `--wide-rungs` | rungs 33 cm apart | 19 |
| `--tuck-leg` | the back leg set down almost under the rails | 20 |
| `--cross-grain` | one board's grain runs across it | 21 |
| `--sharp-board` | one board without bevels | 22 |

## Run

```bash
blender --background --python wooden_ladder.py --
blender --background --python wooden_ladder.py -- --skip-decimate
blender --background --python wooden_ladder.py -- --stray-vert
blender --background --python wooden_ladder.py -- --lift-z
blender --background --python wooden_ladder.py -- --short-rail
blender --background --python wooden_ladder.py -- --short-rungs
blender --background --python wooden_ladder.py -- --swell-apples
blender --background --python wooden_ladder.py -- --wide-rungs
blender --background --python wooden_ladder.py -- --tuck-leg
blender --background --python wooden_ladder.py -- --cross-grain
blender --background --python wooden_ladder.py -- --sharp-board
blender --background --python wooden_ladder.py -- --output ladder.png --engine cycles
```

## Exit codes

File-local.

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | Mesh did not build, or has no UVs |
| 4 | Triangle count |
| 5 | Materials |
| 6 | UVs outside 0..1 |
| 7 | UV overlap |
| 8 | Outer size |
| 9 | LOD ratio |
| 10 | Framing gate (render path only) |
| 11 | Collider triangles |
| 12 | Normal bake |
| 13 | Export file missing or empty |
| 14 | `--output` produced no file |
| 15 | Mesh hygiene |
| 16 | Off the ground |
| 17 | A joint does not meet |
| 18 | Parts run into each other |
| 19 | A real-world size is off |
| 20 | Not balanced on its feet |
| 21 | Wood grain runs across a part |
| 22 | An unbevelled wood edge |
| 23 | Gallery asset-quality gate (render path only) |
