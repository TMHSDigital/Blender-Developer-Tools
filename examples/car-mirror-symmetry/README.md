# Car Mirror Symmetry

A runnable example that builds a small 1960s-style city car as **one half**, a
loft of 51 stations that are each a 13-point half-ring from the bottom centerline
out to the roof centerline, and completes it with a **Mirror modifier**, evaluated
through the depsgraph, following
[`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md).
Wheels, lamps, indicators, bumpers, grille, door mirrors and door handles are
separate objects mirrored the idiomatic way: the object origin sits **on**
the symmetry plane and the mesh data is offset. Mirror works about the
object's own origin, so you offset the data, never the object. The grille and the
bumpers are authored *across* the plane: half profiles whose end points lie
exactly on `x = 0`, welded into one part by the merge.

**What it witnesses:** the original datablock keeps only the authored half
while the depsgraph carries the mirrored whole, and both directions are
closed forms:

- **Original holds the half.** Body datablock is exactly 663 verts / 1264
  edges / 602 faces (51 × 13, loft closed forms), with exactly 102
  centerline verts (probe: modifier applied into data → exit 3, datablock
  reads `(1224, 2426, 1204)`).
- **Evaluated is the welded whole.** Exactly `2n − c = 1224` verts (probe:
  `use_mirror_merge = False` → exit 5, **1326** verts, the doubled seam;
  probe: one centerline vert pulled off the plane → exit 4, **101 ≠ 102**;
  `--no-mirror`: mirror axis off → exit 5, **663**, the half-car). The
  evaluated shell is watertight (every edge borders 2 faces) with Euler
  characteristic **2**: the two halves weld into a topological sphere. Its faces are
  wound consistently (probe: the nose cap flipped → exit 19, 48 edges).
- **Exact ±X partners.** Every evaluated vertex has a partner at negated X:
  measured deviation **0.000e+00** (mirror copies exactly; tol 2e-5 guards
  float32), evaluated bbox symmetric (`min.x == −max.x`).
- **Mirrored parts.** Offset parts double exactly: wheels 760/721 →
  1520/1442, headlamp 224/194 → 448/388, partner deviation 0.0, every origin
  `x == 0` (probe: headlamp origin at `x = 0.01` → exit 12; probe: front
  wheel's mirror axis off → exit 14, `(760, 721)`). Each split grille bar
  authors 68 verts with 8 on the plane and must evaluate to `2n − 8 = 128`
  with exactly 8 on-plane verts (probe: grille merge off → exit 14, **136**
  verts / 16 on the plane, two grilles; probe: one grille end point moved
  to `x = 0.004`, beyond the merge threshold → exit 13, 7 ≠ 8 on the plane).

**Why the checks target the modifier, not the base:** mutating a non-plane
base vertex cannot break the ±X pairing — the evaluated set is always
`half ∪ mirror(half)`, symmetric by construction. Realistic failures live in
the modifier (merge off, axis off, modifier applied into data, origin off
the plane), which is what the probes break.

**Version witness:** check output is byte-identical on Blender 4.5.14 LTS
and 5.2.1 LTS. Mirror, `evaluated_get` / `to_mesh` / `to_mesh_clear`
(no argument — passing the mesh raises TypeError on both), `BVHTree`, and
`TRACK_TO` constraint behavior are stable across both; only the EEVEE
engine id is version-gated.

The render is the proof: hide the mirror and the still is literally half a
car — one headlamp, one door mirror, half a grille, a hood cut open at the
centerline. The camera stands on the key light's side, high enough to look
down the hood centerline so both halves read at once. The weld itself is
not a pixel witness — the hood and roof are nearly flat across the plane,
so an unwelded seam renders within 12/255 of the welded one; the `2n − c`
count is what catches it.

Render notes: the 13-point loft reads faceted at gallery size, so the
`--output` path, after `check()` has asserted every closed-form count on
the Mirror-only stack, adds a Subdivision Surface modifier (level 2)
**after** `MirrorHalf`. Order matters: subdividing the half first would pull
the centerline off the plane; subdividing the welded whole keeps it exact.
Panel breaks stay crisp through a `crease_edge` attribute: every material
border (glass, pillars, arch cladding, the chrome window-sill strip)
creases fully and the fascia cap outlines half-crease, so the nose keeps
its shape. The separate parts keep a 40° dihedral split, and their boundary
edges on the plane take the angle to their own mirror image,
`acos(1 − 2nₓ²)`, so centerlines shade smooth.

The proportions are those of a small car of the period: 3.3 m long, 1.5 m wide and
1.4 m tall on 0.58 m wheels, 2.13 m apart. Panel classes are by construction
position: underbody, rocker and arch cladding are trim; the bands under the roof
are side glass broken by the B-pillar; windshield and hatch glass are the roof bands
where the cabin factor ramps. Everything seated on the skin (lamps, grille,
bumpers, mirrors, handles) finds it with a `BVHTree` ray cast, and the bumpers are
swept along that path. The door and bonnet shut lines are drawn in the paint
shader from object coordinates, so they add nothing to the counted mesh.

The glass is see-through: a thin Fresnel layer over a cabin with a headlining, fluted
seats, a dashboard and a steering wheel. The rubber window seals follow the evaluated
shell's own glass borders. Cabin, seals, wipers and the blank number plate are
render-only and are not counted.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python car_mirror_symmetry.py --

# Falsifier: Mirror X off. Must exit non-zero (evaluated verts stay at n).
blender --background --python car_mirror_symmetry.py -- --no-mirror

# Also render a still:
blender --background --python car_mirror_symmetry.py -- --output car.png --engine cycles
```

## Exit codes

Per-script sequential checks. `9` is a valid check code; there is no rule
against it.

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | Body datablock is not the authored half |
| 4 | Authored centerline vert count ≠ `2 × stations` (102) |
| 5 | Evaluated verts ≠ `2n − c` (`--no-mirror` lands here) |
| 6 | Evaluated on-plane verts ≠ centerline; also `--output` produced no file |
| 7 | Evaluated Euler characteristic ≠ 2 |
| 8 | Non-manifold edges in the evaluated shell |
| 9 | Evaluated verts lack a mirrored partner |
| 10 | Gallery framing violation (`--output` path only; `gallery_framing`) |
| 11 | Asset-quality floor violation (`--output` path only; `gallery_asset_quality`) |
| 12 | Mirrored-part origin off the plane |
| 13 | Mirrored-part datablock is not the authored half (verts, faces, on-plane verts) |
| 14 | Mirrored-part evaluated counts ≠ `2n − weld` / `2f`, or on-plane verts ≠ weld |
| 15 | Mirrored-part partner check failed |
| 16 | Mirrored-part evaluated mesh stayed on one side |
| 17 | Mirror partner deviation above tolerance |
| 18 | Evaluated bbox not symmetric about X |
| 19 | Neighbouring shell faces are wound opposite ways |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`. Its catalog falsifier is `--no-mirror` (expects exit 5).
