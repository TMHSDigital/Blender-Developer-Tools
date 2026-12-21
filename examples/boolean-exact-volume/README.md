# Boolean Exact Volume

A runnable example that cuts a half-lap dovetail joint with the **Boolean
modifier on the EXACT solver**, in all three operations (UNION, DIFFERENCE, INTERSECT),
then proves that each result has the **closed-form volume** and is a **closed
2-manifold**. The hard part is deliberate: the two rails' top faces lie in one
plane, the coplanar case where floating-point booleans go wrong. The results are read
through the depsgraph lifetime contract from
[`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md)
(`evaluated_get` → `to_mesh` → `to_mesh_clear`), and the operands are built with bmesh
and freed in `try`/`finally` as
[`mesh-editing-and-bmesh`](../../skills/mesh-editing-and-bmesh/SKILL.md) requires.

**What it witnesses:** A is a rail, 1.6 × 3.4 × 1.2. B is a cross rail in the upper
half of A's height whose end is a flared tail let 1.38 into A. Both are prisms, so
every volume is a polygon area (shoelace) times a height: V(A ∪ B) = 7.776,
V(A − B) = 5.50128 and V(A ∩ B) = 1.02672 cubic metres. Each operand pair sits in an object
matrix that is translated and turned 34° about Z, so the modifier has to carry B into A's
space. For every result the check:

- sums the signed volume over the evaluated mesh's own triangles (divergence theorem,
  world space) and requires the closed form to 1e-6 relative (float32 coordinates
  through a rotation). A positive volume
  also means the normals point outward;
- requires a closed 2-manifold: every edge borders exactly two faces, with no loose verts
  or edges;
- requires that the result's volume differs from V(A) by at least 0.5 m³, so the
  modifier really acted and the witness cannot pass vacuously.

**The trap it exposes:** the floating-point solver is faster and is right in general
position, but it mishandles coplanar faces. `--float-solver` runs the same three
operations on it and gets a union of 6.528 m³ against the closed form 7.776: it loses the whole cross rail, so check 3
fails with the measured error. That solver was `'FAST'` through 4.5 LTS and is `'FLOAT'`
from 5.0, so a script that hard-codes either name breaks on the other series
(`fast_solver_id()` branches on `bpy.app.version`). `'EXACT'` is the same identifier on
4.5, 5.1 and 5.2.

The still shows the three operations side by side on a dark slab, each named by a
brass plaque: the joint assembled, the socket left when the tail is cut away, and
the tail on its own inside the rail's wire outline. The faces that came from the
rail are walnut and those from the cross rail are maple. That is the modifier's
`material_mode = 'TRANSFER'`; the default, `'INDEX'`, would put the maple faces on
A's walnut slot. Thin brass rods trace the operand that each operation used up.

Everything shown is render-only and is built after the check has run.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python boolean_exact_volume.py --

# Falsifier: the floating-point solver (FLOAT / FAST) on the coplanar case. Must exit 3.
blender --background --python boolean_exact_volume.py -- --float-solver

# Also render a still (EEVEE on a GPU host; use --engine cycles on GPU-less hosts):
blender --background --python boolean_exact_volume.py -- --output boolean.png --engine cycles
```

## Version notes

`BooleanModifier.solver` lists `'FAST'`, `'EXACT'`, `'MANIFOLD'` on 4.5 LTS and
`'FLOAT'`, `'EXACT'`, `'MANIFOLD'` on 5.1 and 5.2 LTS: the floating-point solver was
renamed in 5.0. Measured identically on 4.5.14 and 5.2.1: EXACT matches all three
closed forms, all closed 2-manifolds; `--float-solver` union 6.528001.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | A result's volume is off its closed form (`--float-solver` lands here) |
| 4 | A result is not a closed 2-manifold (an edge without exactly two faces, or loose geometry) |
| 5 | A result's volume is within 0.5 m³ of operand A's (the witness would pass vacuously) |
| 6 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`. Its catalog falsifier is `--float-solver` (expects exit 3).
