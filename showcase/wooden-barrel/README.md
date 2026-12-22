# Wine barrel

A showcase piece, not an example. A Bordeaux wine cask on its cradle, with a bung on top,
a brass tap in the front head and an earthenware jug waiting under the spout.

Each stave is one bent board that follows the curve of the cask from end to end, and no two
neighbours are the same width. The hoops are strips lapped and riveted over the staves, the heads
are boards sprung into them, and the brand is drawn from Blender's own font into a mask image.

It asserts **budget conformance** of the generated result. It does not witness an API
contract.

**Composes** skills `mesh-editing-and-bmesh`, `bake-high-to-low`, `depsgraph-and-evaluated-data`,
`engine-export-presets`, and snippets `bake_normal_high_to_low.py`, `lod_chain.py`,
`convex_hull_collider.py`, `export_preset_unity.py` (helpers copied, not imported as a package).

## Real sizes

- A 225 litre barrique is [93 to 95 cm long](https://www.decanter.com/learn/wine-barrels-464044/),
  56 to 57 cm across the head and 67 to 70 cm at the bilge, with six or eight hoops
  ([Canton Cooperage](https://cantoncooperage.com/grand-cru)).
- The staves are 27 mm thick. The space between the heads is measured from the mesh in litres,
  so length, curve and stave thickness have to be right together.

## Budgets

Every gate recomputes its number from the finished mesh, which carries each face's part
number and grain direction. One measured value means 5.2.1 and 4.5.14 agree.

| Axis | Declared | Measured (5.2.1 / 4.5.14) |
| --- | --- | --- |
| Triangles | 33000 to 36000 | 34388 |
| LOD1, LOD2 | 0.32 to 0.62, 0.1 to 0.35 of the base | 0.5, 0.22 |
| Outer size | (0.6734, 1.1044, 0.7707) m, within 0.006 | 0.6734, 1.1044, 0.7707 |
| Materials | 6, each used | 7560, 6912, 1584, 1696, 200, 456 faces |
| UVs | inside 0..1, no overlap | overlap 0.000000 |
| Collider | at most 380 triangles | 344 |
| Mesh hygiene | nothing loose, open, doubled or coplanar | all zero |
| Ground | lowest point at 0, every foot within 1 mm | 3 feet |
| Joints | every listed pair of parts meets | 285 pairs |
| Balance | centre of mass at least 30 mm inside the feet | 0.287,0.038 m |
| Grain | along the length of every long wooden part | 46 parts |
| Edges | no square edge on wood | 0 |
| Length | 0.930 to 0.955 m | 0.9518 |
| Across the bilge | 0.670 to 0.700 m | 0.6742 |
| Across the head | 0.560 to 0.575 m | 0.5660 |
| Holds | 215 to 235 litres | 229.6371 |

Bake pixels are stochastic, so that gate is `has_data` plus operator `FINISHED`. Decimate
counts may differ between Blender versions, so the LOD gate is a band.

## Falsifiers

Each breaks one budget. All were run on 5.2.1 and 4.5.14 and returned the same code on both.

| Flag | What it breaks | Exit |
| --- | --- | --- |
| `--skip-decimate` | LODs keep every triangle | 9 |
| `--stray-vert` | a loose vertex | 15 |
| `--lift-z` | the whole prop 5 cm off the ground | 16 |
| `--float-beam` | one cradle beam 4 mm short | 16 |
| `--loose-hoops` | hoops 3 mm too wide for the staves | 17 |
| `--long-spout` | a spout that dips into the wine | 18 |
| `--thin-staves` | staves 14 mm thick, so the cask holds too much | 19 |
| `--bunch-beams` | both cradle beams behind the middle | 20 |
| `--cross-grain` | one board's grain runs across it | 21 |
| `--sharp-board` | one board without bevels | 22 |

## Run

```bash
blender --background --python wooden_barrel.py --
blender --background --python wooden_barrel.py -- --skip-decimate
blender --background --python wooden_barrel.py -- --stray-vert
blender --background --python wooden_barrel.py -- --lift-z
blender --background --python wooden_barrel.py -- --float-beam
blender --background --python wooden_barrel.py -- --loose-hoops
blender --background --python wooden_barrel.py -- --long-spout
blender --background --python wooden_barrel.py -- --thin-staves
blender --background --python wooden_barrel.py -- --bunch-beams
blender --background --python wooden_barrel.py -- --cross-grain
blender --background --python wooden_barrel.py -- --sharp-board
blender --background --python wooden_barrel.py -- --output barrel.png --engine cycles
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
