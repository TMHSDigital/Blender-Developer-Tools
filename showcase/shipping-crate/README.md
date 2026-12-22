# Shipping crate

A showcase piece, not an example. A wine merchant's crate just opened: twelve bottles in straw,
the lid prised off beside it, one bottle out on the lid and the crowbar on the ground.

Every board, nail, bottle and stalk of straw is its own closed part, made by one function that
skins a list of rings, so bevels and UV strips come with it. The stencil and the label are drawn
from Blender's own font into mask images and laid on through a second UV map.

It asserts **budget conformance** of the generated result. It does not witness an API
contract.

**Composes** skills `mesh-editing-and-bmesh`, `bake-high-to-low`, `depsgraph-and-evaluated-data`,
`engine-export-presets`, and snippets `bake_normal_high_to_low.py`, `lod_chain.py`,
`convex_hull_collider.py`, `export_preset_unity.py` (helpers copied, not imported as a package).

## Real sizes

- A 750 ml Bordeaux bottle: 300 mm tall, 75 mm across. Makers list
  [289.5 by 74.5 mm](https://www.webstaurantstore.com/750-ml-glass-bordeaux-wine-bottle-case/500GBWL750C.html)
  up to [330 mm](https://wineracks.com/pages/wine-bottle-dimensions-sizes).
- The crate follows from the bottles: four by three at 88 mm centres, 16 mm ends, 12 mm sides,
  and 15 mm of room under the lid.

## Budgets

Every gate recomputes its number from the finished mesh, which carries each face's part
number and grain direction. One measured value means 5.2.1 and 4.5.14 agree.

| Axis | Declared | Measured (5.2.1 / 4.5.14) |
| --- | --- | --- |
| Triangles | 48000 to 53500 | 50764 |
| LOD1, LOD2 | 0.32 to 0.62, 0.1 to 0.35 of the base | 0.5, 0.22 |
| Outer size | (0.953, 0.581, 0.351) m, within 0.015 | 0.947, 0.5816, 0.3511 |
| Materials | 7, each used | 1860, 3504, 5040, 2520, 14700, 2088, 72 faces |
| UVs | inside 0..1, no overlap | overlap 0.000000 |
| Collider | at most 220 triangles | 200 |
| Mesh hygiene | nothing loose, open, doubled or coplanar | all zero |
| Ground | lowest point at 0, every foot within 1 mm | 5 feet |
| Joints | every listed pair of parts meets | 124 pairs |
| Balance | centre of mass at least 50 mm inside the feet | 0.129,0.128 m |
| Grain | along the length of every long wooden part | 31 parts |
| Edges | no square edge on wood | 0 |
| Bottle height | 0.289 to 0.311 m | 0.3000 |
| Bottle diameter | 0.0735 to 0.0765 m | 0.0750 |
| Room under the lid | 0.004 to 0.030 m | 0.0155 |

Bake pixels are stochastic, so that gate is `has_data` plus operator `FINISHED`. Decimate
counts may differ between Blender versions, so the LOD gate is a band.

## Falsifiers

Each breaks one budget. All were run on 5.2.1 and 4.5.14 and returned the same code on both.

| Flag | What it breaks | Exit |
| --- | --- | --- |
| `--skip-decimate` | LODs keep every triangle | 9 |
| `--stray-vert` | a loose vertex | 15 |
| `--lift-z` | the whole prop 5 cm off the ground | 16 |
| `--float-skid` | one skid 4 mm short | 16 |
| `--short-sides` | side boards that stop before the ends | 17 |
| `--crowd-bottles` | bottles set 72 mm apart | 18 |
| `--tall-bottles` | bottles too tall for the lid | 19 |
| `--shift-skids` | both skids under one half | 20 |
| `--cross-grain` | one board's grain runs across it | 21 |
| `--sharp-board` | one board without bevels | 22 |

## Run

```bash
blender --background --python shipping_crate.py --
blender --background --python shipping_crate.py -- --skip-decimate
blender --background --python shipping_crate.py -- --stray-vert
blender --background --python shipping_crate.py -- --lift-z
blender --background --python shipping_crate.py -- --float-skid
blender --background --python shipping_crate.py -- --short-sides
blender --background --python shipping_crate.py -- --crowd-bottles
blender --background --python shipping_crate.py -- --tall-bottles
blender --background --python shipping_crate.py -- --shift-skids
blender --background --python shipping_crate.py -- --cross-grain
blender --background --python shipping_crate.py -- --sharp-board
blender --background --python shipping_crate.py -- --output crate.png --engine cycles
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
