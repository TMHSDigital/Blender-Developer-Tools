# Well bucket

A showcase piece, not an example. An oak well bucket full of water, a leaf floating on it,
with a copper dipper hooked over the rim and a coil of rope beside it.

The staves taper towards the foot and vary in width. Two of them run on past the rim as ears,
and one iron rod hooks in through both to make the bail. The hoops are cones lapped and riveted
on, so they only fit at their own height. The rope is one three-strand outline twisted along a
spiral that winds in on the ground and back out on top of itself.

It asserts **budget conformance** of the generated result. It does not witness an API
contract.

**Composes** skills `mesh-editing-and-bmesh`, `bake-high-to-low`, `depsgraph-and-evaluated-data`,
`engine-export-presets`, and snippets `bake_normal_high_to_low.py`, `lod_chain.py`,
`convex_hull_collider.py`, `export_preset_unity.py` (helpers copied, not imported as a package).

## Real sizes

- A 19th century iron bound oak well bucket measures
  [13 by 13 by 11 inches](https://www.chairish.com/product/2429638/19th-century-rustic-iron-bound-wooden-well-water-bucket):
  this one is 332 mm across and 281 mm high.
- Two to four hoops and a boarded bottom are usual, as on this
  [museum bucket of oak staves](https://reading.ac.uk/adlib/Details/collect/174).
- Filled to the brim it holds 15 litres, measured from the mesh.

## Budgets

Every gate recomputes its number from the finished mesh, which carries each face's part
number and grain direction. One measured value means 5.2.1 and 4.5.14 agree.

| Axis | Declared | Measured (5.2.1 / 4.5.14) |
| --- | --- | --- |
| Triangles | 41500 to 44500 | 42800 |
| LOD1, LOD2 | 0.32 to 0.62, 0.1 to 0.35 of the base | 0.5, 0.22 |
| Outer size | (0.6552, 0.4177, 0.4991) m, within 0.006 | 0.6552, 0.4177, 0.4991 |
| Materials | 7, each used | 1780, 4684, 2664, 1828, 10584, 464, 86 faces |
| UVs | inside 0..1, no overlap | overlap 0.000000 |
| Collider | at most 500 triangles | 448 |
| Mesh hygiene | nothing loose, open, doubled or coplanar | all zero |
| Ground | lowest point at 0, every foot within 1 mm | 18 feet |
| Joints | every listed pair of parts meets | 101 pairs |
| Balance | centre of mass at least 120 mm inside the feet | 0.140 m |
| Grain | along the length of every long wooden part | 21 parts |
| Edges | no square edge on wood | 0 |
| Width at the rim | 0.320 to 0.340 m | 0.3317 |
| Height without the ears | 0.270 to 0.290 m | 0.2808 |
| Holds | 14 to 18 litres | 15.0278 |

Bake pixels are stochastic, so that gate is `has_data` plus operator `FINISHED`. Decimate
counts may differ between Blender versions, so the LOD gate is a band.

## Falsifiers

Each breaks one budget. All were run on 5.2.1 and 4.5.14 and returned the same code on both.

| Flag | What it breaks | Exit |
| --- | --- | --- |
| `--skip-decimate` | LODs keep every triangle | 9 |
| `--stray-vert` | a loose vertex | 15 |
| `--lift-z` | the whole prop 5 cm off the ground | 16 |
| `--short-stave` | one stave 3 mm short of the ground | 16 |
| `--loose-hoops` | hoops 3 mm too wide for the staves | 17 |
| `--push-ladle` | the dipper pushed 8 mm into the hoops | 18 |
| `--high-floor` | a bottom set 9 cm up, so it holds too little | 19 |
| `--pointed-foot` | staves drawn in to a narrow foot | 20 |
| `--cross-grain` | one board's grain runs across it | 21 |
| `--sharp-board` | one board without bevels | 22 |

## Run

```bash
blender --background --python wooden_bucket.py --
blender --background --python wooden_bucket.py -- --skip-decimate
blender --background --python wooden_bucket.py -- --stray-vert
blender --background --python wooden_bucket.py -- --lift-z
blender --background --python wooden_bucket.py -- --short-stave
blender --background --python wooden_bucket.py -- --loose-hoops
blender --background --python wooden_bucket.py -- --push-ladle
blender --background --python wooden_bucket.py -- --high-floor
blender --background --python wooden_bucket.py -- --pointed-foot
blender --background --python wooden_bucket.py -- --cross-grain
blender --background --python wooden_bucket.py -- --sharp-board
blender --background --python wooden_bucket.py -- --output bucket.png --engine cycles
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
