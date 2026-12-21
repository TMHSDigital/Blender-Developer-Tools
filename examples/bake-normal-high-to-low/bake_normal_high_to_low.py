"""High-to-low tangent normal bake — a runnable example.

Witnesses transferring high-poly surface detail onto a collapse-decimated LOD
via Cycles cage bake. Pixel buffers are stochastic: this example does **not**
assert byte-identity across 4.5 / 5.1 / 5.2. The contract is statistical.

1. A bake from a carved ceiling rosette produces a map whose pixels deviate
   from flat tangent-space ``(0.5, 0.5, 1.0)`` above a stated fraction and MAD.
2. The same bake from an undisplaced source does not.
3. ``--flat-source`` skips the carving and still runs the *detail* gates, so the
   assertion fails. That is the falsifier.
4. The bake target is the material's active Image Texture node and, on 5.0 and
   later, it must also be selected. ``--unselect-target`` clears ``tex.select``
   after setup: 5.x returns ``{'CANCELLED'}`` ("No active and selected image
   texture node found") and the run exits 4. 4.5 LTS ignores selection, bakes,
   and exits 0, so the catalog falsifier carries ``min_version`` 5.0.

Operator RNA is ``type='NORMAL'``, not ``bake_type``. Identifiers match on
4.5.11, 5.1.2, and 5.2.1 — no shim.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python bake_normal_high_to_low.py --
    blender --background --python bake_normal_high_to_low.py -- --flat-source
    blender --background --python bake_normal_high_to_low.py -- --unselect-target
    blender --background --python bake_normal_high_to_low.py -- --output p.png
"""
import argparse
import math
import os
import sys

import bmesh
import bpy
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True
import gallery_framing

BAKE_RES = 1024
CAGE_EXTRUSION = 0.20
MARGIN = 16
THRESH = 0.04
DETAIL_FRAC_MIN = 0.40
DETAIL_MAD_MIN = 0.05
FLAT_FRAC_MAX = 0.05
FLAT_MAD_MAX = 0.03
MONO_FRAC_GAP = 0.30
GRID_SEGS = 40        # the plate the LOD is decimated from
CARVE_SEGS = 256      # the sculpt-density source: 131072 tris
PLATE_SIZE = 1.15     # half width
THICKNESS = 0.16
TARGET_TRIS = 900
FLAT_RGB = (0.5, 0.5, 1.0)


def eevee_engine_id():
    return "BLENDER_EEVEE" if bpy.app.version >= (5, 0, 0) else "BLENDER_EEVEE_NEXT"


def fail(msg, code):
    print(f"ERROR: {msg}", file=sys.stderr)
    return code


def duplicate_object(obj, name):
    dup = obj.copy()
    dup.data = obj.data.copy()
    dup.name = name
    bpy.context.scene.collection.objects.link(dup)
    return dup


def make_plate(name, segs=GRID_SEGS):
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(
            bm, x_segments=segs, y_segments=segs, size=PLATE_SIZE
        )
        uv = bm.loops.layers.uv.new("UVMap")
        span = 2.0 * PLATE_SIZE
        for face in bm.faces:
            face.smooth = True
            for loop in face.loops:
                loop[uv].uv = (
                    (loop.vert.co.x + PLATE_SIZE) / span,
                    (loop.vert.co.y + PLATE_SIZE) / span,
                )
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
    finally:
        bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def petals(r, theta, count, phase, r0, r1, width, height):
    """One whorl of carved leaves: rounded across, arched along, with a
    midrib and side veins cut in. Returns a height field, 0 outside."""
    pitch = 2.0 * math.pi / count
    dtheta = (theta - phase + pitch / 2) % pitch - pitch / 2
    t = np.clip((r - r0) / (r1 - r0), 0.0, 1.0)
    half = width * pitch / 2 * np.sin(math.pi * t ** 0.62) ** 0.75 + 1e-6
    u = np.clip(np.abs(dtheta) / half, 0.0, 1.0)
    body = np.sqrt(1.0 - u ** 2.4)
    arch = 0.45 + 0.55 * np.sin(math.pi * np.clip(t * 0.92 + 0.06, 0, 1)) ** 0.7
    midrib = 0.24 * np.exp(-((u * half * r) / 0.011) ** 2)
    veins = 0.07 * np.cos((t * 9.0 - u * 1.8) * 2.0 * math.pi) * np.clip(1 - u, 0, 1) * (u > 0.08)
    inside = (r > r0) & (r < r1) & (u < 1.0)
    return np.where(inside, height * (body * arch - (midrib + veins) * body), 0.0)


def dome(d2, radius, height):
    return height * np.sqrt(np.clip(1.0 - d2 / radius ** 2, 0.0, 1.0))


def carve_rosette(obj):
    """Displace the plate into a carved rosette: two whorls of eight leaves
    round a boss, a beaded ring, corner leaves and a moulded frame."""
    me = obj.data
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    x, y = (co[:, k].astype(np.float64) / PLATE_SIZE for k in (0, 1))   # -1..1
    r, theta = np.hypot(x, y), np.arctan2(y, x)

    h = petals(r, theta, 8, math.pi / 8, 0.20, 0.735, 0.96, 0.075)
    h = np.maximum(h, petals(r, theta, 8, 0.0, 0.10, 0.52, 0.92, 0.120))
    boss = dome(r ** 2, 0.150, 0.150)
    seeds = 0.012 * np.cos(theta * 12.0) * np.sin(np.clip(r / 0.15, 0, 1) * math.pi)
    h = np.maximum(h, np.where(r < 0.150, boss + seeds, 0.0))
    # bead-and-fillet ring
    n = 40
    a = (theta + math.pi / n) % (2 * math.pi / n) - math.pi / n
    h = np.maximum(h, dome((r * np.cos(a) - 0.80) ** 2 + (r * np.sin(a)) ** 2, 0.050, 0.055))
    for ring in (0.740, 0.862):
        h = np.maximum(h, dome((r - ring) ** 2, 0.017, 0.028))
    # a small fan of leaves in each corner, growing out of the corner
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = 0.875 - x * sx, 0.875 - y * sy
            rc, tc = np.hypot(cx, cy), np.arctan2(cy, cx)
            fan = petals(rc, tc, 16, math.pi / 4, 0.045, 0.235, 0.94, 0.050)
            fan = np.where((cx > -0.01) & (cy > -0.01) & (r > 0.885), fan, 0.0)
            h = np.maximum(h, np.maximum(fan, dome(rc ** 2, 0.050, 0.050)))
    # moulded frame: a cyma step up to a flat border
    edge = np.maximum(np.abs(x), np.abs(y))
    s = np.clip((edge - 0.895) / 0.045, 0.0, 1.0)
    h = np.maximum(h, 0.075 * s * s * (3 - 2 * s))
    h -= 0.030 * np.exp(-((edge - 0.975) / 0.008) ** 2)
    co[:, 2] += h
    me.vertices.foreach_set("co", co.ravel())
    me.update()


def evaluated_triangle_count(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    eval_mesh = eval_obj.to_mesh()
    try:
        eval_mesh.calc_loop_triangles()
        return len(eval_mesh.loop_triangles)
    finally:
        eval_obj.to_mesh_clear()


def decimate_apply(obj, target_tris):
    current = evaluated_triangle_count(obj)
    if current == 0 or current <= target_tris:
        return current, current
    ratio = min(1.0, target_tris / current)
    mod = obj.modifiers.new("DecimateBudget", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    with bpy.context.temp_override(
        object=obj, active_object=obj, selected_objects=[obj]
    ):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))
    obj.data.update()
    return current, evaluated_triangle_count(obj)


def setup_bake_target(obj, name, size=BAKE_RES):
    if not obj.data.uv_layers:
        return None, None, None
    img = bpy.data.images.new(name, size, size, alpha=True, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    mat = bpy.data.materials.new(name + "Mat")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = img
    nodes.active = tex
    tex.select = True
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)
    return img, mat, tex


def configure_cycles_cpu():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False


def isolate_select(high, low):
    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)
    high.select_set(True)
    low.select_set(True)
    bpy.context.view_layer.objects.active = low


def bake_normal(high, low):
    configure_cycles_cpu()
    isolate_select(high, low)
    return bpy.ops.object.bake(
        type="NORMAL",
        use_selected_to_active=True,
        cage_extrusion=CAGE_EXTRUSION,
        use_cage=False,
        normal_space="TANGENT",
        margin=MARGIN,
        margin_type="ADJACENT_FACES",
        use_clear=True,
        target="IMAGE_TEXTURES",
    )


def map_stats(image, thresh=THRESH):
    buf = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(buf)
    d = np.linalg.norm(buf.reshape(-1, 4)[:, :3] - np.array(FLAT_RGB), axis=1)
    return float((d > thresh).mean()), float(d.mean())


def paint_principled(mat, color, metallic, roughness):
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return bsdf


def plaster(mat):
    """Cast plaster, warm and nearly matte: shading alone draws the relief, so
    source and LOD compare like for like. A faint stain breaks the flat tone.
    Render only."""
    nt = mat.node_tree
    bsdf = paint_principled(mat, (0.60, 0.50, 0.385, 1.0), 0.0, 0.58)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.4
    noise.inputs["Detail"].default_value = 7.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.30, 0.68
    ramp.color_ramp.elements[0].color = (0.50, 0.395, 0.285, 1.0)
    ramp.color_ramp.elements[1].color = (0.66, 0.565, 0.445, 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return bsdf


def wire_normal_map(mat, tex):
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = plaster(mat)
    nrm = nodes.new("ShaderNodeNormalMap")
    nrm.space = "TANGENT"
    links.new(tex.outputs["Color"], nrm.inputs["Color"])
    links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])


def new_image(name, size=BAKE_RES):
    img = bpy.data.images.new(name, size, size, alpha=True, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    return img


def check(flat_source, unselect_target=False):
    base = make_plate("BakeBase")
    if not base.data.uv_layers:
        return fail("base mesh has no UV layer", 3), None, None, None, None

    low = duplicate_object(base, "BakeLow")
    before, after = decimate_apply(low, TARGET_TRIS)
    print(f"lod_tris before={before} after={after} target={TARGET_TRIS}")
    if not low.data.uv_layers:
        return fail("decimated LOD lost its UV layer", 3), None, None, None, None

    high_detail = make_plate("BakeHigh", CARVE_SEGS)
    if not flat_source:
        carve_rosette(high_detail)

    img_detail, mat, tex = setup_bake_target(low, "BakeNrmDetail")
    if img_detail is None:
        return fail("low mesh has no UV layer", 3), None, None, None, None
    if unselect_target:
        tex.select = False  # still nodes.active; 5.x needs it selected too

    result = bake_normal(high_detail, low)
    if result != {"FINISHED"}:
        return fail(f"detail bake returned {result} (target node active={mat.node_tree.nodes.active == tex} "
                    f"selected={tex.select})", 4), None, None, None, None
    if not img_detail.has_data:
        return fail("detail bake image has_data is False", 4), None, None, None, None

    detail_frac, detail_mad = map_stats(img_detail)
    src_label = "flat-source" if flat_source else "detail"
    print(
        f"bake_stats source={src_label} frac={detail_frac:.4f} mad={detail_mad:.5f} "
        f"thresh={THRESH} flat_rgb={FLAT_RGB}"
    )

    if detail_frac < DETAIL_FRAC_MIN:
        return (
            fail(
                f"detail frac {detail_frac:.4f} < {DETAIL_FRAC_MIN} "
                "(map is too close to flat tangent; --flat-source is the "
                "designed fail for this gate)",
                5,
            ),
            None,
            None,
            None,
            None,
        )
    if detail_mad < DETAIL_MAD_MIN:
        return (
            fail(
                f"detail MAD {detail_mad:.5f} < {DETAIL_MAD_MIN}",
                6,
            ),
            None,
            None,
            None,
            None,
        )

    if flat_source:
        return 0, high_detail, low, img_detail, mat

    img_flat = new_image("BakeNrmFlat")
    tex.image = img_flat
    mat.node_tree.nodes.active = tex
    result = bake_normal(base, low)
    if result != {"FINISHED"}:
        return fail(f"flat bake returned {result}", 4), None, None, None, None
    if not img_flat.has_data:
        return fail("flat bake image has_data is False", 4), None, None, None, None

    flat_frac, flat_mad = map_stats(img_flat)
    print(
        f"bake_stats source=flat frac={flat_frac:.4f} mad={flat_mad:.5f} "
        f"thresh={THRESH}"
    )

    if flat_frac > FLAT_FRAC_MAX or flat_mad > FLAT_MAD_MAX:
        return (
            fail(
                f"flat control not flat frac={flat_frac:.4f} "
                f"(max {FLAT_FRAC_MAX}) mad={flat_mad:.5f} (max {FLAT_MAD_MAX})",
                7,
            ),
            None,
            None,
            None,
            None,
        )
    if detail_frac - flat_frac < MONO_FRAC_GAP:
        return (
            fail(
                f"monotonic gap {detail_frac - flat_frac:.4f} < {MONO_FRAC_GAP} "
                f"(detail={detail_frac:.4f} flat={flat_frac:.4f})",
                8,
            ),
            None,
            None,
            None,
            None,
        )

    tex.image = img_detail
    mat.node_tree.nodes.active = tex
    return 0, high_detail, low, img_detail, mat


def make_map_card(image, name="BakeCard"):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.05)
        for vert in bm.verts:
            vert.co.x, vert.co.y, vert.co.z = vert.co.x, 0.0, vert.co.y
        uv = bm.loops.layers.uv.new("UVMap")
        for face in bm.faces:
            for loop in face.loops:
                loop[uv].uv = (
                    (loop.vert.co.x + 1.05) / 2.10,
                    (loop.vert.co.z + 1.05) / 2.10,
                )
        bm.to_mesh(me)
    finally:
        bm.free()
    mat = bpy.data.materials.new(name + "Mat")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 0.8
    out = nodes.new("ShaderNodeOutputMaterial")
    links.new(tex.outputs["Color"], emit.inputs["Color"])
    links.new(emit.outputs["Emission"], out.inputs["Surface"])
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def add_skirt(ob, mat_index):
    """Give a display plate its thickness: the border extruded straight back.
    Not a Solidify modifier, which offsets along vertex normals and pushes a
    deeply carved surface through itself. Render only."""
    bm = bmesh.new()
    try:
        bm.from_mesh(ob.data)
        border = [e for e in bm.edges if e.is_boundary]
        ext = bmesh.ops.extrude_edge_only(bm, edges=border)["geom"]
        for v in ext:
            if isinstance(v, bmesh.types.BMVert):
                v.co.z = -THICKNESS
        for f in ext:
            if isinstance(f, bmesh.types.BMFace):
                f.material_index = mat_index
                f.smooth = False
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(ob.data)
    finally:
        bm.free()


PLINTH_H = 0.10
PLINTH_SEAT = 0.035
PLINTH_PAD = 0.08


def seat_on_plinth(ob, name):
    """Stand a display panel in a low plinth by its own lowest point.

    Render-only staging. The panel is lifted so its lowest evaluated vertex
    sits PLINTH_SEAT inside a dark slab sized from the panel's footprint.
    Both panels used to balance on an edge, and the leaning plate's lower
    edge pierced the floor.
    """
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        pts = [ev.matrix_world @ v.co for v in me.vertices]
    finally:
        ev.to_mesh_clear()
    lowest = min(p.z for p in pts)
    ob.location.z += (PLINTH_H - PLINTH_SEAT) - lowest
    base = [p for p in pts if p.z < lowest + 0.15]
    x0 = min(p.x for p in base) - PLINTH_PAD
    x1 = max(p.x for p in base) + PLINTH_PAD
    y0 = min(p.y for p in base) - PLINTH_PAD
    y1 = max(p.y for p in base) + PLINTH_PAD
    slab = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x = (x0 + x1) / 2 + v.co.x * (x1 - x0)
            v.co.y = (y0 + y1) / 2 + v.co.y * (y1 - y0)
            v.co.z = PLINTH_H / 2 + v.co.z * PLINTH_H
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.012, segments=2,
                        affect="EDGES", clamp_overlap=True)
        bm.to_mesh(slab)
    finally:
        bm.free()
    pmat = bpy.data.materials.new(name + "Mat")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        pmat.use_nodes = True
    paint_principled(pmat, (0.045, 0.042, 0.04, 1.0), 0.0, 0.55)
    slab.materials.append(pmat)
    plinth = bpy.data.objects.new(name, slab)
    bpy.context.scene.collection.objects.link(plinth)
    return plinth


def make_label(text, loc, name):
    """A small text caption lying on the floor in front of a plinth."""
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = text
    cu.size = 0.22
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.extrude = 0.004
    lm = bpy.data.materials.new(name + "Mat")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        lm.use_nodes = True
    b = paint_principled(lm, (0.62, 0.60, 0.56, 1.0), 0.0, 0.5)
    b.inputs["Emission Color"].default_value = (0.9, 0.86, 0.78, 1.0)
    b.inputs["Emission Strength"].default_value = 0.35
    cu.materials.append(lm)
    ob = bpy.data.objects.new(name, cu)
    ob.location = loc
    ob.rotation_euler = (math.radians(62.0), 0.0, 0.0)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def render_still(high, low, mat, tex, path, engine):
    """Left to right: the baked tangent map, the high-poly source it was baked
    from, and the decimated LOD wearing it. The source and the LOD share one
    plaster, so the only difference between them is geometry versus map."""
    scene = bpy.context.scene
    for ob in list(scene.objects):
        if ob.type == "MESH" and ob not in (low, high):
            ob.hide_render = True
            ob.hide_viewport = True
    high_tris = evaluated_triangle_count(high)
    low_tris = evaluated_triangle_count(low)

    wire_normal_map(mat, tex)
    # The skirt is the plate's edge, not baked surface: give it plain
    # plaster. Wearing the map, it sampled the UV border and rendered ragged.
    rim = bpy.data.materials.new("PlasterRim")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        rim.use_nodes = True
    plaster(rim)
    low.data.materials.append(rim)
    src = bpy.data.materials.new("PlasterSource")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        src.use_nodes = True
    plaster(src)
    high.data.materials.clear()
    high.data.materials.append(src)
    for ob, x in ((high, 0.35), (low, 3.05)):
        add_skirt(ob, 1 if ob is low else 0)
        ob.rotation_euler.x = math.radians(72.0)
        ob.location = (x, 0.0, 1.05)
    card = make_map_card(tex.image)
    card.location = (-2.45, 0.0, 1.05)
    plinths = [seat_on_plinth(ob, name) for ob, name in
               ((card, "CardPlinth"), (high, "SourcePlinth"), (low, "PlatePlinth"))]
    labels = [make_label(t, (x, -1.05, 0.13), f"Label{i}") for i, (t, x) in enumerate((
        ("BAKED MAP", -2.45),
        (f"HIGH  {high_tris} tris", 0.35),
        (f"LOW  {low_tris} tris + map", 3.05)))]

    floor_me = bpy.data.meshes.new("Floor")
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=12.0)
        bm.to_mesh(floor_me)
    finally:
        bm.free()
    fmat = bpy.data.materials.new("Floor")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        fmat.use_nodes = True
    fb = fmat.node_tree.nodes["Principled BSDF"]
    fb.inputs["Base Color"].default_value = (0.03, 0.032, 0.037, 1.0)
    fb.inputs["Roughness"].default_value = 0.7
    floor_me.materials.append(fmat)
    floor = bpy.data.objects.new("Floor", floor_me)
    scene.collection.objects.link(floor)
    wall = bpy.data.objects.new("Wall", floor_me.copy())
    wall.location = (0.0, 9.0, 0.0)
    wall.rotation_euler = (math.radians(90), 0.0, 0.0)
    scene.collection.objects.link(wall)

    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (
        0.02,
        0.021,
        0.025,
        1.0,
    )
    scene.world = world

    def light(name, loc, energy, size, col, rot):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.size = size
        ld.color = col
        ob = bpy.data.objects.new(name, ld)
        ob.location = loc
        ob.rotation_euler = tuple(math.radians(a) for a in rot)
        scene.collection.objects.link(ob)

    # A raking key from low on the left, so the relief on the source and the
    # baked relief on the LOD both throw light and shade across the ribs.
    light("Key", (-6.5, -3.5, 2.6), 900.0, 3.0, (1.0, 0.94, 0.86), (72, 0, -62))
    light("Fill", (5.0, -4.0, 3.0), 90.0, 9.0, (0.75, 0.85, 1.0), (62, 0, 50))
    light("Rim", (0.5, 4.5, 5.0), 300.0, 4.0, (0.6, 0.78, 1.0), (-55, 0, 175))
    light("Wedge", (2.5, 3.5, 4.2), 520.0, 6.0, (1.0, 0.72, 0.45), (-72, 0, 195))

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (0.42, -12.1, 2.9)
    scene.collection.objects.link(cam)
    aim = bpy.data.objects.new("Aim", None)
    aim.location = (0.42, 0.0, 0.92)
    scene.collection.objects.link(aim)
    con = cam.constraints.new("TRACK_TO")
    con.target = aim
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    scene.camera = cam

    scene.render.engine = "CYCLES" if engine == "cycles" else eevee_engine_id()
    if engine == "cycles":
        scene.cycles.samples = 32
        scene.cycles.device = "CPU"
    else:
        scene.eevee.taa_render_samples = 64
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = path
    scene.view_settings.view_transform = "Standard"

    fcode = gallery_framing.check_framing(
        scene,
        cam,
        hero=[card, high, low],
        elements=[card, high, low] + plinths + labels,
        stage=[floor, wall],
    )
    if fcode:
        return fcode
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        return fail("render produced no file", 9)
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="optional: render a still PNG here")
    p.add_argument(
        "--engine",
        default="eevee",
        choices=("eevee", "cycles"),
        help="render engine for --output (cycles for GPU-less hosts)",
    )
    p.add_argument(
        "--flat-source",
        action="store_true",
        help="bake from undisplaced high; detail gates must fail",
    )
    p.add_argument(
        "--unselect-target",
        action="store_true",
        help="deselect the active bake-target node; 5.x bake must cancel (exit 4)",
    )
    args = p.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    code, high, low, img, mat = check(args.flat_source, args.unselect_target)
    if code:
        return code

    if args.output:
        tex = next(
            n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image == img
        )
        rcode = render_still(high, low, mat, tex, os.path.abspath(args.output),
                             args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")

    print("bake-normal-high-to-low OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback

        traceback.print_exc()
        print(f"FATAL: {e}", file=sys.stderr)
        sys.exit(1)
