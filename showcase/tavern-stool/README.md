# Tavern stools

A showcase piece, not an example. Two turned tavern stools, one standing with a pewter tankard,
three coins and a die on its seat, the other knocked over beside it.

Legs and stretchers are turned from a list of radii. The legs lean by shearing the turning, so
every ring stays level and the feet sit flat on the floor. Each leg runs up through the dished
seat and is spread by a dark wedge set across the seat's grain. The fallen stool is the same
parts, turned until its rim and two of its feet all touch the ground.

It asserts **budget conformance** of the generated result. It does not witness an API
contract.

**Composes** skills `mesh-editing-and-bmesh`, `bake-high-to-low`, `depsgraph-and-evaluated-data`,
`engine-export-presets`, and snippets `bake_normal_high_to_low.py`, `lod_chain.py`,
`convex_hull_collider.py`, `export_preset_unity.py` (helpers copied, not imported as a package).

## Real sizes

- An antique stool is [20 inches high with an 11 inch top](https://www.chairish.com/product/37711524/antique-primitive-chinese-elm-wood-stool-1920s):
  these are 505 mm and 292 mm.
- One inch tenons, legs splayed about 14 degrees and ends left an eighth of an inch proud
  follow [Highland Woodworking](https://info.highlandwoodworking.com/woodworking-projects/three-legged-stool-woodworking-project.html).

## Budgets

Every gate recomputes its number from the finished mesh, which carries each face's part
number and grain direction. One measured value means 5.2.1 and 4.5.14 agree.

| Axis | Declared | Measured (5.2.1 / 4.5.14) |
| --- | --- | --- |
| Triangles | 43000 to 46500 | 44688 |
| LOD1, LOD2 | 0.32 to 0.62, 0.1 to 0.35 of the base | 0.5, 0.22 |
| Outer size | (1.0262, 0.5158, 0.6331) m, within 0.006 | 1.0262, 0.5158, 0.6331 |
| Materials | 8, each used | 2736, 14784, 480, 2512, 400, 1584, 60, 950 faces |
| UVs | inside 0..1, no overlap | overlap 0.000000 |
| Collider | at most 1150 triangles | 1036 |
| Mesh hygiene | nothing loose, open, doubled or coplanar | all zero |
| Ground | lowest point at 0, every foot within 1 mm | 7 feet |
| Joints | every listed pair of parts meets | 59 pairs |
| Balance | centre of mass at least 130 mm inside the feet | 0.165 m |
| Grain | along the length of every long wooden part | 16 parts |
| Edges | no square edge on wood | 0 |
| Seat height | 0.495 to 0.515 m | 0.5050 |
| Seat width | 0.279 to 0.305 m | 0.2920 |
| Lean of the legs | 12 to 15 degrees | 13.5000 |
| Tenon above the seat | 0.0025 to 0.0040 m | 0.0032 |

Bake pixels are stochastic, so that gate is `has_data` plus operator `FINISHED`. Decimate
counts may differ between Blender versions, so the LOD gate is a band.

## Falsifiers

Each breaks one budget. All were run on 5.2.1 and 4.5.14 and returned the same code on both.

| Flag | What it breaks | Exit |
| --- | --- | --- |
| `--skip-decimate` | LODs keep every triangle | 9 |
| `--stray-vert` | a loose vertex | 15 |
| `--lift-z` | the whole prop 5 cm off the ground | 16 |
| `--short-leg` | one leg 3 mm short | 16 |
| `--short-stretchers` | stretchers that stop before the legs | 17 |
| `--shove-tankard` | the tankard shoved onto a proud tenon | 18 |
| `--flush-tenons` | tenons cut off level with the seat | 19 |
| `--tuck-legs` | two opposite legs set upright | 20 |
| `--cross-grain` | one board's grain runs across it | 21 |
| `--sharp-board` | one board without bevels | 22 |

## Run

```bash
blender --background --python tavern_stool.py --
blender --background --python tavern_stool.py -- --skip-decimate
blender --background --python tavern_stool.py -- --stray-vert
blender --background --python tavern_stool.py -- --lift-z
blender --background --python tavern_stool.py -- --short-leg
blender --background --python tavern_stool.py -- --short-stretchers
blender --background --python tavern_stool.py -- --shove-tankard
blender --background --python tavern_stool.py -- --flush-tenons
blender --background --python tavern_stool.py -- --tuck-legs
blender --background --python tavern_stool.py -- --cross-grain
blender --background --python tavern_stool.py -- --sharp-board
blender --background --python tavern_stool.py -- --output stool.png --engine cycles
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
