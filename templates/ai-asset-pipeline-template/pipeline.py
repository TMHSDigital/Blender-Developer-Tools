# AI asset pipeline template.
#
# Run with:
#   blender --background --python-exit-code 1 --python pipeline.py -- \
#       --input /path/to/source.glb \
#       --outdir /path/to/out \
#       --preset unity \
#       --lod-budgets 1024,256,64 \
#       --collider convex \
#       --draco \
#       --name crate \
#       --report /path/to/out/crate.json
#
# Everything after the `--` token is forwarded to this script as sys.argv.
# Anything before `--` is consumed by Blender itself.
#
# GLB in, engine-ready LOD set plus optional collider out. Provider-agnostic.
# Templates are standalone (not a package). Helpers below are duplicated from:
#   snippets/decimate_to_budget.py  (evaluated_triangle_count, decimate_to_budget)
#   snippets/lod_chain.py           (make_lod_chain; itself duplicates the above)
#   snippets/convex_hull_collider.py
#   snippets/export_preset_unity.py / export_preset_godot.py / export_preset_unreal.py
# Cleanup order follows skills/ai-mesh-cleanup/SKILL.md. Every mesh in the
# input is kept: parts are made single-user, unparented, applied and joined
# into one object before the LOD chain, so nothing is dropped.
# Exit codes follow templates/headless-batch-script-template/script.py:
#   0 success, 3 and up for distinct failure modes; 2 is argparse usage only.
# --report PATH writes the run as JSON (measurements, files written, exit
# code, and the error on a failure) so a job can gate on data, not on stdout.
#
# References:
#   docs.blender.org/manual/en/latest/advanced/command_line/arguments.html
#   docs.blender.org/api/current/bpy.ops.export_scene.html#bpy.ops.export_scene.gltf
#   docs.blender.org/api/current/bpy.ops.export_scene.html#bpy.ops.export_scene.fbx

import argparse
import collections
import json
import os
import sys
import traceback

import bmesh
import bpy
from mathutils import Matrix


def parse_args(argv):
    """Parse args after the `--` separator that Blender passes through."""
    if "--" in argv:
        script_args = argv[argv.index("--") + 1:]
    else:
        script_args = []

    parser = argparse.ArgumentParser(
        description="Import a GLB, clean it, emit LODs and a collider, export.",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to the source .glb file.",
    )
    parser.add_argument(
        "--outdir",
        required=True,
        help="Directory to write LOD and collider files into.",
    )
    parser.add_argument(
        "--preset",
        required=True,
        choices=["unity", "godot", "unreal"],
        help="Engine export preset.",
    )
    parser.add_argument(
        "--lod-budgets",
        default="1024,256,64",
        help="Comma-separated decreasing triangle budgets (default: 1024,256,64).",
    )
    parser.add_argument(
        "--collider",
        choices=["convex", "box", "none"],
        default="convex",
        help="Collider to emit (default: convex).",
    )
    parser.add_argument(
        "--draco",
        action="store_true",
        help="Enable glTF Draco mesh compression on export.",
    )
    parser.add_argument(
        "--name",
        default=None,
        metavar="STEM",
        help="Prefix output files: STEM_lod0.glb, STEM_collider.glb, so several "
             "assets can share one --outdir (default: lod0.glb, collider.glb).",
    )
    parser.add_argument(
        "--report",
        default=None,
        metavar="PATH",
        help="Write a JSON report of the run to PATH, on success and on failure.",
    )
    return parser.parse_args(script_args)


def parse_budgets(text):
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if not parts:
        return None
    try:
        budgets = [int(p) for p in parts]
    except ValueError:
        return None
    if any(b <= 0 for b in budgets):
        return None
    if any(budgets[i] <= budgets[i + 1] for i in range(len(budgets) - 1)):
        return None
    return budgets


# Sanity range for the asset's largest world extent, in meters. A generated
# prop written in centimeters as meters lands ~100x too large; one written in
# meters as centimeters lands ~100x too small. read_factory_settings always
# leaves the scene metric at scale 1.0, so the scene settings cannot reveal
# this; only the imported geometry can.
MIN_EXTENT_M = 0.01
MAX_EXTENT_M = 100.0


def isolate_mesh_data(objs):
    # glTF instancing imports as several objects sharing one Mesh. transform_apply
    # refuses multi-user data ("Cannot apply to a multi user"), and rewriting
    # shared vertices (origin_to_base) moves every other instance. Give each
    # object its own copy; the last user keeps the original.
    for obj in objs:
        if obj.data.users > 1:
            obj.data = obj.data.copy()


def clear_parent_keep_transform(objs):
    # A glTF hierarchy imports its meshes under a root empty that may be
    # rotated or scaled. Applying the child's own rotation leaves the root's in
    # matrix_world, so local Z is still not world Z. Unparent, keeping the
    # world placement, before applying.
    for obj in objs:
        if obj.parent is not None:
            world = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = world
    bpy.context.view_layer.update()


def rot_scale_is_identity(obj, tol=1e-6):
    # Rotation and scale both, read from matrix_world: matrix_basis is identity
    # on a child of a rotated root, which would skip the apply. origin_to_base()
    # shifts along local Z, which is world Z only once this holds.
    m = obj.matrix_world.to_3x3()
    return all(
        abs(m[i][j] - (1.0 if i == j else 0.0)) < tol
        for i in range(3)
        for j in range(3)
    )


def apply_transforms(objs):
    # One operator call for the whole list. transform_apply acts on
    # selected_editable_objects, so that is the key to override.
    if not objs:
        return
    with bpy.context.temp_override(
        object=objs[0], active_object=objs[0], selected_editable_objects=list(objs)
    ):
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)


def join_meshes(objs):
    # Every part ships: one object.join folds the parts into objs[0], baking
    # each part's world placement relative to it and keeping material slots.
    if len(objs) == 1:
        return objs[0]
    active = objs[0]
    with bpy.context.temp_override(
        object=active,
        active_object=active,
        selected_objects=list(objs),
        selected_editable_objects=list(objs),
    ):
        bpy.ops.object.join()
    return active


def largest_extent_m(obj, scene):
    # Precondition: rotation and scale applied, so local extents are world ones.
    mesh = obj.data
    n = len(mesh.vertices)
    if n == 0:
        return 0.0
    flat = [0.0] * (n * 3)
    mesh.vertices.foreach_get("co", flat)
    extent = max(max(flat[a::3]) - min(flat[a::3]) for a in range(3))
    return extent * scene.unit_settings.scale_length


def origin_to_base(obj):
    # Precondition: rotation and scale applied (local Z == world Z) and the
    # mesh single-user (isolate_mesh_data), or other instances move.
    mesh = obj.data
    n = len(mesh.vertices)
    if n == 0:
        return
    flat = [0.0] * (n * 3)
    mesh.vertices.foreach_get("co", flat)
    min_z = min(flat[2::3])
    # Mesh.transform with shape_keys=True moves every key block too: with
    # shape keys the evaluated mesh comes from the keys, not mesh.vertices,
    # so shifting only the vertices would leave the geometry where it was.
    mesh.transform(Matrix.Translation((0.0, 0.0, -min_z)), shape_keys=True)
    mesh.update()
    obj.location.z += min_z


def recalc_normals(obj):
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        obj.data.update()
    finally:
        bm.free()


def evaluated_triangle_count(obj):
    # Duplicated from snippets/decimate_to_budget.py
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    eval_mesh = eval_obj.to_mesh()
    try:
        eval_mesh.calc_loop_triangles()
        return len(eval_mesh.loop_triangles)
    finally:
        eval_obj.to_mesh_clear()


def decimate_to_budget(obj, target_tris):
    # Duplicated from snippets/decimate_to_budget.py
    current = evaluated_triangle_count(obj)
    if current == 0 or current <= target_tris:
        return None
    ratio = min(1.0, target_tris / current)
    mod = obj.modifiers.new("DecimateBudget", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    return mod


def make_lod_chain(obj, budgets):
    # Duplicated from snippets/lod_chain.py
    lods = []
    for i, budget in enumerate(budgets):
        mesh = obj.data.copy()
        lod = bpy.data.objects.new(f"{obj.name}_LOD{i}", mesh)
        lod.matrix_world = obj.matrix_world.copy()
        bpy.context.scene.collection.objects.link(lod)
        decimate_to_budget(lod, budget)
        lods.append(lod)
    return lods


def convex_hull_collider(obj, name=None):
    # Duplicated from snippets/convex_hull_collider.py
    mesh = bpy.data.meshes.new(name or f"{obj.name}_Collider")
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        # Hull the points, not the surface: convex_hull keeps any source
        # edge or face whose verts lie on the hull, leaving duplicate,
        # non-manifold faces. edges.remove() drops faces but keeps verts.
        for edge in bm.edges[:]:
            bm.edges.remove(edge)
        bmesh.ops.convex_hull(bm, input=bm.verts[:])
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()
    collider = bpy.data.objects.new(name or f"{obj.name}_Collider", mesh)
    bpy.context.scene.collection.objects.link(collider)
    collider.matrix_world = obj.matrix_world.copy()
    return collider


def is_closed_hull(mesh):
    """True when every edge borders exactly two faces (a closed surface)."""
    if not mesh.polygons:
        return False
    counts = collections.Counter(k for p in mesh.polygons for k in p.edge_keys)
    return all(counts[e.key] == 2 for e in mesh.edges)


def box_collider(obj, name=None):
    mesh_in = obj.data
    n = len(mesh_in.vertices)
    if n == 0:
        return None
    flat = [0.0] * (n * 3)
    mesh_in.vertices.foreach_get("co", flat)
    xs, ys, zs = flat[0::3], flat[1::3], flat[2::3]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    size = (max_x - min_x, max_y - min_y, max_z - min_z)
    center = (
        0.5 * (min_x + max_x),
        0.5 * (min_y + max_y),
        0.5 * (min_z + max_z),
    )
    mesh = bpy.data.meshes.new(name or f"{obj.name}_BoxCollider")
    bm = bmesh.new()
    try:
        geom = bmesh.ops.create_cube(bm, size=1.0)
        for vert in geom["verts"]:
            vert.co.x = vert.co.x * size[0] + center[0]
            vert.co.y = vert.co.y * size[1] + center[1]
            vert.co.z = vert.co.z * size[2] + center[2]
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()
    collider = bpy.data.objects.new(name or f"{obj.name}_BoxCollider", mesh)
    bpy.context.scene.collection.objects.link(collider)
    collider.matrix_world = obj.matrix_world.copy()
    return collider


def select_only(obj):
    for other in bpy.data.objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def export_preset(filepath, preset, draco):
    # glTF is +Y up and meters by spec, and Unity, Godot and Unreal all import
    # it that way (Unreal converts to centimeters itself), so every preset is
    # the same export. `preset` stays as the hook for engine-specific import
    # hints, such as Godot's "-convcolonly" collider name suffix.
    # The snippets' apply_selected_mesh_transforms() prelude is not repeated
    # here: main() already isolated, unparented and applied every part, and
    # the LODs and collider copy that identity matrix_world.
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_draco_mesh_compression_enable=draco,
        export_animations=False,
    )


def glb_magic_ok(path):
    try:
        with open(path, "rb") as handle:
            return handle.read(4) == b"glTF"
    except OSError:
        return False


def fail(report, code, message):
    """Print the error, record it in the report, and hand back the exit code."""
    print(f"ERROR: {message}", file=sys.stderr)
    report["error"] = message
    return code


def out_name(args, base):
    return f"{args.name}_{base}" if args.name else base


def run(args, report):
    budgets = parse_budgets(args.lod_budgets)
    if budgets is None:
        return fail(
            report,
            4,
            "--lod-budgets must be comma-separated positive ints, strictly decreasing",
        )

    if not os.path.isfile(args.input):
        # 13, not 2: that is argparse's usage exit
        return fail(report, 13, f"input file missing: {args.input}")

    if not glb_magic_ok(args.input):
        return fail(report, 3, f"input is not a readable GLB: {args.input}")

    if not os.path.isdir(args.outdir):
        return fail(report, 6, f"outdir is not a directory: {args.outdir}")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.import_scene.gltf(filepath=args.input.replace("\\", "/"))
    except RuntimeError as exc:
        return fail(report, 3, f"glTF import failed: {exc}")

    meshes = [obj for obj in bpy.data.objects if obj.type == "MESH"]
    if not meshes:
        return fail(report, 5, "no mesh objects in the input GLB")

    print(f"Found {len(meshes)} mesh object(s): {[o.name for o in meshes]}")

    # Shared mesh data and parent hierarchies are how glTF instancing and node
    # trees import; both must be resolved before any transform is applied.
    isolate_mesh_data(meshes)
    clear_parent_keep_transform(meshes)
    try:
        apply_transforms([o for o in meshes if not rot_scale_is_identity(o)])
        hero = join_meshes(meshes)
    except RuntimeError as exc:
        return fail(report, 12, f"transform apply or join failed: {exc}")
    print(f"Joined {len(meshes)} part(s) into {hero.name}")

    scene = bpy.context.scene
    extent = largest_extent_m(hero, scene)
    print(f"largest_extent_m={extent:.4f}")
    report["largest_extent_m"] = round(extent, 6)
    if not MIN_EXTENT_M <= extent <= MAX_EXTENT_M:
        return fail(
            report,
            8,
            f"largest extent {extent:.4f} m is outside "
            f"[{MIN_EXTENT_M}, {MAX_EXTENT_M}] m; check the source units",
        )

    origin_to_base(hero)
    recalc_normals(hero)
    src_tris = evaluated_triangle_count(hero)
    print(f"evaluated_tris={src_tris} object={hero.name}")
    report["source_tris"] = src_tris

    lods = make_lod_chain(hero, budgets)
    for lod, budget in zip(lods, budgets):
        tris = evaluated_triangle_count(lod)
        print(f"{lod.name} budget={budget} evaluated_tris={tris}")
        report["lods"].append({"file": None, "budget": budget, "tris": tris})
        if tris > budget:
            return fail(report, 9, f"{lod.name} has {tris} triangles, over its budget of {budget}")

    collider = None
    if args.collider == "convex":
        collider = convex_hull_collider(hero)
        print(f"collider={collider.name} verts={len(collider.data.vertices)}")
        report["collider"] = {"kind": "convex", "file": None, "verts": len(collider.data.vertices)}
        if not is_closed_hull(collider.data):
            return fail(report, 7, f"convex collider {collider.name} is not a closed hull")
    elif args.collider == "box":
        collider = box_collider(hero)
        print(f"collider={collider.name} verts={len(collider.data.vertices)}")
        report["collider"] = {"kind": "box", "file": None, "verts": len(collider.data.vertices)}

    written = []
    try:
        for i, lod in enumerate(lods):
            select_only(lod)
            path = os.path.join(args.outdir, out_name(args, f"lod{i}.glb")).replace("\\", "/")
            export_preset(path, args.preset, args.draco)
            written.append(path)
            report["lods"][i]["file"] = path
            print(f"Wrote {path}")
        if collider is not None:
            select_only(collider)
            path = os.path.join(args.outdir, out_name(args, "collider.glb")).replace("\\", "/")
            export_preset(path, args.preset, args.draco)
            written.append(path)
            report["collider"]["file"] = path
            print(f"Wrote {path}")
    except RuntimeError as exc:
        return fail(report, 6, f"glTF export failed: {exc}")

    for path in written:
        if not (os.path.isfile(path) and os.path.getsize(path) > 0):
            return fail(report, 6, f"export produced no file: {path}")

    return 0


def main():
    args = parse_args(sys.argv)
    # Filled in as the run gets further; on a failure it holds what was
    # measured up to the failing check, plus "error".
    report = {
        "input": args.input,
        "preset": args.preset,
        "blender": bpy.app.version_string,
        "largest_extent_m": None,
        "source_tris": None,
        "lods": [],
        "collider": None,
        "error": None,
    }
    try:
        code = run(args, report)
    except Exception as exc:  # noqa: BLE001 - reported, then a distinct exit code
        # Anything run() does not turn into a named code: still write the
        # report, and exit 14 rather than Blender's default 0 (#594).
        traceback.print_exc()
        report["error"] = f"unexpected {type(exc).__name__}: {exc}"
        code = 14
    report["exit_code"] = code
    if args.report:
        try:
            with open(args.report, "w", encoding="utf-8") as handle:
                json.dump(report, handle, indent=2)
                handle.write("\n")
        except OSError as exc:
            print(f"ERROR: could not write --report {args.report}: {exc}", file=sys.stderr)
            return code or 6
    return code


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
