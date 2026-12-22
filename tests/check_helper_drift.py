#!/usr/bin/env python3
"""Report drift between the pipeline helpers showcase pieces copy inline.

Showcase scripts stay self-contained (showcase/README.md), so the pipeline
helpers are duplicated per piece. Nothing tied the copies together, and a fix
found on one piece stayed local: the `is_valid` guard on convex-hull interior
geometry reached 14 copies while 39 kept the unguarded body.

This hashes each top-level function (docstrings and comments ignored) across
showcase/*/*.py and, for every helper named in CANONICAL, lists the variants
and which pieces carry each. A helper may have at most its declared number of
variants; anything beyond that is drift. A helper marked `literals` is hashed
with string constants and ALL_CAPS names blanked, so a per-piece image name or
material index does not count as a new body.

Any function that calls bmesh.ops.convex_hull must be listed here, so a copy
renamed out of CANONICAL is reported instead of drifting unseen (#361).

Every function name defined in WIDE (8) or more pieces must be accounted for
(#564): tracked in CANONICAL or RATCHET with a variant ceiling, or named in
PER_PIECE as code that differs per piece on purpose. A new widely copied
helper therefore cannot go untracked.

    python tests/check_helper_drift.py            report; exit 0 (warn-only)
    python tests/check_helper_drift.py --strict   exit 1 when a helper drifts
    python tests/check_helper_drift.py --show NAME  print each variant's source

Validate runs it with --strict. Per-piece tuning of a helper can be
legitimate, but it is a decision recorded here (raise the ceiling and say
why), not an accident. Lower a ceiling whenever variants are merged.
"""
from __future__ import annotations

import argparse
import ast
import collections
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# helper name -> variants allowed, and why more than one is justified.
CANONICAL = {
    "convex_hull_collider": (4, "one guarded body, plus: dissolve+triangulate for round "
                                "props (anvil, campfire, barrel, bucket), hull from bare "
                                "vertices (farm-tractor), per-group hulls (sea-stack-arch)"),
    "export_unity": (1, "one Unity glTF preset"),
    "hygiene_audit": (7, "per-piece audits report extra keys (euler, nv, edge90)"),
    "pack_uvs": (13, "island margins tuned per piece's texel density"),
    "assign_slots": (20, "material slot layout is per-piece by nature"),
    # #361: helpers that were copied under names the check never saw.
    "hull_collider": (16, "each piece's hull is bespoke: material-filtered points "
                          "(apothecary-shelf), compound per-ring hulls (toboggan), one hull per "
                          "named part group (shipping-crate); all "
                          "start from bare points, so the #386 edge fix does not apply"),
    "setup_bake_image": (3, "one body, plus the shelf/brazier family that drops the "
                            "BAKE_RES default and the no-UV early return, plus rope-bridge",
                         "literals"),
    "bake_normal": (4, "one body; deselect_all() instead of the inline loop (11 pieces), "
                       "a None guard (bowling-pins), one different bake() argument (grain-sacks)"),
    "face_area": (5, "equivalent fan-triangulation area, written five ways; some drop "
                     "the <3-vertex guard, which polygons never need"),
    "uv_stats": (7, "pairwise AABB overlap, plus a sorted sweep and a bucketed grid for "
                    "high-island pieces; the grid variant returns (..., 0.0, 0) on no UVs"),
    "zfight_pairs": (8, "the shell-aware plane test from grindstone, written six ways "
                        "(candidates from a KD-tree or a grid, per-piece shell grouping), "
                        "plus two copies of the old centre test in the pieces "
                        "ZFIGHT_PENDING lists (#553)"),
    "wire_normal": (10, "the baked normal goes under a bump node where the piece has one, "
                        "and each piece finds that node its own way", "literals"),
    # #564: measurement helpers every budget rests on, at their measured counts.
    "world_bbox": (4, "two read obj.bound_box (51 and 14 pieces, same result), two read "
                      "the mesh vertices instead (6 pieces, and bowling-pins with numpy), "
                      "because bound_box is a cached copy an in-place vertex edit does "
                      "not refresh"),
    "triangulate_ngons": (2, "one body (35 pieces), plus one that sorts the faces by "
                             "index first so the result is reproducible (7 pieces)"),
    "shells": (2, "connected components over edges, in two bodies (53 and 22 pieces)"),
    "evaluated_triangle_count": (2, "the same body under two sets of local names"),
    "triangle_count": (1, "one body"),
    "make_lod": (2, "one body; anvil and campfire link the LOD through "
                    "context.collection instead of scene.collection"),
    "eevee_engine_id": (1, "one body: the 5.0 engine-id branch"),
    "fail": (2, "print to stderr and return the code, as 'ERROR: msg' (60 pieces) or "
                "'FAIL[code]: msg' (20)"),
}

# Small utilities copied verbatim or nearly so. No reason recorded yet: each is
# held at its measured variant count, so a new body is a decision, not a slip.
RATCHET = {
    "_sock": 2, "_long_axis": 4, "_mark": 2, "shell_aabb": 1, "mat_of": 3, "hull2d": 4,
    "math_node": 4, "mapping": 3, "smoothstep": 2, "ramp": 2, "noise": 2, "mix_color": 2,
    "enabled_socket": 2, "shell_polys": 1, "remap": 1, "surface": 3, "shell_mass": 1,
    "attr": 1, "add_prism": 4, "cube_sphere": 3, "add_rbox": 2, "frame": 1, "hash01": 2,
    "perp_basis": 1, "deselect_all": 1, "add_oriented_box": 1, "add_bump": 3,
    "union_components": 1, "fillet_path": 1, "inside": 4, "voronoi": 3, "translucent": 1,
    "signed_depth": 1, "normal_xyz": 1,
}

# Names shared by WIDE or more pieces whose bodies differ per piece on purpose:
# entry points, the piece's own geometry and materials, and audits of its own
# shape. Several of the utilities at the end have many near-copies that nobody
# has compared yet; moving one into CANONICAL is how merging it starts.
PER_PIECE = {
    # entry points and the piece's contract
    "main", "check", "render_still", "classify", "add_stray_vert",
    # geometry builders
    "build_mesh", "build_collider_source", "add_box", "add_tube", "add_lathe", "add_loft",
    "add_bar", "add_cone", "add_ring", "add_sweep", "add_soil", "tube", "loft", "rrect",
    "lathe_axis", "soil_height",
    # materials and vertex paint
    "principled", "wood_material", "stone_material", "bark_material", "soil_material",
    "iron_material", "paint_planks", "paint_pieces", "_mix", "_math",
    # audits of the piece's own shape
    "support_audit", "joint_audit", "stance_audit", "cover_audit", "seat_audit",
    # utilities with many unreviewed near-copies
    "connected_components", "pca_axis", "ray_down",
}

WIDE = 8  # a name defined in this many pieces must be in one of the three sets above
TRACKED = {**CANONICAL,
           **{name: (count, "small utility held at its measured variant count")
              for name, count in RATCHET.items()}}

# Names a helper's every copy must use: the algorithm, not just its count.
# The old z-fight test matched face centres within 0.1 mm, which never fires
# on two bodies sharing a plane (showcase/README.md); every copy must test the
# plane distance (#553).
REQUIRED_NAMES = {"zfight_pairs": "COPLANAR_PLANE_EPS"}
# Pieces still on the old test because the plane test finds real coplanar
# cross-shell pairs in them, measured on Blender 5.2.1 LTS: each needs its
# geometry fixed (and its hero and sheets re-rendered) before it can move.
# Shrink only; a piece that leaves must report 0 pairs (#553).
ZFIGHT_PENDING = {
    "anvil": 952, "campfire": 50, "crate-stack": 265, "hand-pump": 46,
    "market-stall": 32, "park-bench": 12, "street-lantern": 74,
    "treasure-chest": 33, "watchtower": 25, "water-trough": 8, "wheelbarrow": 24,
    "wooden-barrel": 996, "wooden-bucket": 1777,
}


def missing_required_names() -> list[str]:
    """`piece:function` for every copy of a REQUIRED_NAMES helper that lacks the name."""
    out = []
    for script in sorted(ROOT.glob("showcase/*/*.py")):
        for node in ast.parse(script.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef) and node.name in REQUIRED_NAMES:
                want = REQUIRED_NAMES[node.name]
                has = any(isinstance(x, ast.Name) and x.id == want for x in ast.walk(node))
                if node.name == "zfight_pairs" and script.parent.name in ZFIGHT_PENDING:
                    if has:
                        out.append(f"{script.parent.name}:{node.name} (uses {want}; "
                                   "remove it from ZFIGHT_PENDING)")
                    continue
                if not has:
                    out.append(f"{script.parent.name}:{node.name} (no {want})")
    return out


# Functions allowed to call bmesh.ops.convex_hull. Every one must be in CANONICAL.
HULL_CALL = ("bmesh", "ops", "convex_hull")


class _BlankLiterals(ast.NodeTransformer):
    def visit_Constant(self, n):
        return ast.Constant("") if isinstance(n.value, str) else n

    def visit_Name(self, n):
        return ast.Name("K", n.ctx) if n.id.isupper() else n


def _normalised(fn: ast.FunctionDef, literals: bool = False) -> str:
    node = ast.parse(ast.unparse(fn)).body[0]
    body = node.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        node.body = body[1:] or [ast.Pass()]
    if literals:
        node = _BlankLiterals().visit(node)
    return ast.dump(node)


def _calls_hull(fn: ast.FunctionDef) -> bool:
    return any(isinstance(x, ast.Attribute) and x.attr == HULL_CALL[2]
               and ast.unparse(x.value) == ".".join(HULL_CALL[:2]) for x in ast.walk(fn))


def unlisted_hull_callers() -> list[str]:
    """`piece:function` for every bmesh.ops.convex_hull caller not in CANONICAL."""
    out = []
    for script in sorted(ROOT.glob("showcase/*/*.py")):
        for node in ast.parse(script.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef) and node.name not in CANONICAL \
                    and _calls_hull(node):
                out.append(f"{script.parent.name}:{node.name}")
    return out


def unaccounted_wide_helpers() -> list[tuple[str, int]]:
    """(name, pieces) for every function defined in WIDE or more pieces that is
    neither tracked nor listed as per-piece."""
    pieces: dict = collections.defaultdict(set)
    for script in sorted(ROOT.glob("showcase/*/*.py")):
        for node in ast.parse(script.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef):
                pieces[node.name].add(script.parent.name)
    return sorted((name, len(where)) for name, where in pieces.items()
                  if len(where) >= WIDE and name not in TRACKED and name not in PER_PIECE)


def variants() -> dict[str, dict[str, list[tuple[str, str]]]]:
    """name -> hash -> [(piece, source)]"""
    out: dict = collections.defaultdict(lambda: collections.defaultdict(list))
    for script in sorted(ROOT.glob("showcase/*/*.py")):
        tree = ast.parse(script.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in TRACKED:
                literals = "literals" in TRACKED[node.name][2:]
                h = hashlib.sha1(_normalised(node, literals).encode()).hexdigest()[:8]
                out[node.name][h].append((script.parent.name, ast.unparse(node)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--show", default=None)
    a = ap.parse_args(argv)
    found = variants()
    drift = False
    for name, (allowed, why, *_flags) in TRACKED.items():
        groups = sorted(found.get(name, {}).items(), key=lambda kv: -len(kv[1]))
        n = len(groups)
        over = n > allowed
        drift |= over
        tag = "DRIFT" if over else "ok"
        print(f"{tag:5} {name}: {n} variant(s), allowed {allowed} ({why})")
        if over or a.show == name:
            for h, pieces in groups:
                names = ", ".join(p for p, _ in pieces)
                print(f"        {h} x{len(pieces)}: {names}")
                if a.show == name:
                    print("\n".join("          " + l for l in pieces[0][1].splitlines()))
    for where in missing_required_names():
        drift = True
        print(f"DRIFT {where}")
    for caller in unlisted_hull_callers():
        drift = True
        print(f"DRIFT {caller} calls bmesh.ops.convex_hull but is not in CANONICAL")
    for name, count in unaccounted_wide_helpers():
        drift = True
        print(f"DRIFT {name} is defined in {count} pieces but is in none of CANONICAL, "
              f"RATCHET or PER_PIECE: track it with a variant ceiling, or list it as per-piece")
    if drift:
        msg = "helper drift: copies of a shared helper disagree (see above)"
        if a.strict:
            print(f"::error::{msg}", file=sys.stderr)
            return 1
        print(f"::warning::{msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
