"""Game-ready timber signpost — a showcase piece, not an example.

Asserts budget conformance of a procedural fingerboard signpost (post,
three painted boards lettered with destinations, iron shoe and straps) after composing shipped
pipeline pieces: bmesh construction, UVs, three materials, high-to-low
normal bake, LOD chain, convex collider, Unity glTF export.

Boards are axis-aligned. Finger tips are wedges whose base is the
board's own section, not glued cubes. The cap is a 4-gon pyramid from
the post half plus overhang, added after bevel. The post stays on the
origin. Hygiene family 15–19: ``--stray-vert``, ``--short-shoe``,
``--gap-board``, ``--float-strap``, ``--yaw-boards``.

Construction is closed-form; the only RNG is the seeded per-piece wood
tone. DECIMATE COLLAPSE triangle counts
are not byte-identical across Blender versions — the LOD gate is a
ratio band, not an exact count.

    blender --background --python signpost.py --
    blender --background --python signpost.py -- --skip-decimate
    blender --background --python signpost.py -- --output signpost.png
"""
import argparse
import math
import os
import random
import sys
import tempfile
import traceback

import bmesh
import bpy
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

_REPO = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir)
)
sys.path.insert(0, os.path.join(_REPO, "examples"))
sys.dont_write_bytecode = True
import gallery_framing  # noqa: E402
import gallery_asset_quality  # noqa: E402

POST_W = 0.118
POST_H = 1.48
CAP_H = 0.075
CAP_OVERHANG = 0.012
SHOE_H = 0.042
IRON_T = 0.014
COLLAR_BITE = 0.004
TENON = 0.005
BOARD_T = 0.028
BOARD_H_A = 0.112
BOARD_H_B = 0.100
BOARD_A = (1.24, 0.62, 1.0)
BOARD_B = (1.00, 0.54, -1.0)
# Third finger, lower and shorter, pointing back the way of the first: a
# crossroads post reads as a junction, not a pair of arrows.
BOARD_H_C = 0.092
BOARD_C = (0.78, 0.46, 1.0)

# Painted destinations, one per board (A, B, C). Pen strokes drawn into a
# lettering image sampled in object space on the boards' front (-Y) faces.
# Surface only: no geometry, no budget moves.
BOARD_TEXT = ("MILLBROOK 2", "OAKHAM 5", "FORD 1")
LETTER_PX = 0.0010            # metres per lettering pixel
LETTER_REGION = (-0.66, 0.66, 0.68, 1.34)   # object-space x0, x1, z0, z1
TIP_LEN = 0.070
TIP_BITE = 0.004
BAND_Z = 0.22
LIFT_SHOE = 0.08
GAP_BOARD = 0.12
FLOAT_STRAP = 0.06
YAW_FAIL = 0.12

BBOX_TOL = 0.015
OUTER_SIZE = (1.260, 0.142, 1.551)
BASE_TRIS_MIN = 320
BASE_TRIS_MAX = 480
LOD1_RATIO_MIN = 0.32
LOD1_RATIO_MAX = 0.62
LOD2_RATIO_MIN = 0.10
LOD2_RATIO_MAX = 0.35
LOD1_TARGET = 0.50
LOD2_TARGET = 0.22
MATERIAL_COUNT = 3
UV_EPS = 1e-4
UV_OVERLAP_MAX = 1e-5
COLLIDER_TRIS_MAX = 180
BAKE_RES = 256
CAGE_EXTRUSION = 0.08
METAL_FACES_MIN = 24
WOOD_FACES_MIN = 12
BOARD_FACES_MIN = 12

WOOD_IDX = 0
BOARD_IDX = 1
METAL_IDX = 2

# Per-piece wood tone jitter and grain frequency, as in shipping-crate.
PLANK_TONE_JITTER = 0.28
TONE_SEED = 29
WOOD_GRAIN_SCALE = 30.0

DOUBLES_EPS = 1e-5
AREA_EPS = 1e-10
ZMIN_EPS = 1e-4
COPLANAR_NORMAL_EPS = 1e-4
COPLANAR_PLANE_EPS = 1e-4
COPLANAR_CENTRE_MAX = 0.05
SHOE_COUNT = 1
SHOE_ZMIN_MAX = 0.002
BOARD_GAP_MAX = 0.008
STRAP_GAP_MAX = 0.008
BOARD_DY_MAX = 0.055


def eevee_engine_id():
    return "BLENDER_EEVEE" if bpy.app.version >= (5, 0, 0) else "BLENDER_EEVEE_NEXT"


def fail(msg, code):
    print(f"ERROR: {msg}", file=sys.stderr)
    return code


def triangle_count(mesh):
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)


def evaluated_triangle_count(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    eval_mesh = eval_obj.to_mesh()
    try:
        eval_mesh.calc_loop_triangles()
        return len(eval_mesh.loop_triangles)
    finally:
        eval_obj.to_mesh_clear()


def add_box(bm, loc, scale, mat_idx, euler=(0.0, 0.0, 0.0)):
    geo = bmesh.ops.create_cube(bm, size=1.0)
    verts = geo["verts"]
    rot = Euler(euler).to_matrix()
    origin = Vector(loc)
    for v in verts:
        p = Vector((v.co.x * scale[0], v.co.y * scale[1], v.co.z * scale[2]))
        v.co = rot @ p + origin
    faces = {f for v in verts for f in v.link_faces}
    for f in faces:
        f.material_index = mat_idx
    return verts


def add_cone(bm, loc, radius1, radius2, depth, segments, mat_idx, euler=(0.0, 0.0, 0.0)):
    geo = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=segments > 4,
        segments=segments,
        radius1=radius1,
        radius2=radius2,
        depth=depth,
    )
    verts = geo["verts"]
    rot = Euler(euler).to_matrix()
    origin = Vector(loc)
    for v in verts:
        v.co = rot @ v.co + origin
    faces = {f for v in verts for f in v.link_faces}
    for f in faces:
        f.material_index = mat_idx
    return verts


def add_collar(bm, z, half, t, h, mat_idx, closed=True, omit_x_sign=None, extra_y=0.0):
    loc_y = half - COLLAR_BITE + t * 0.5 + extra_y
    add_box(bm, (0.0, loc_y, z), (2.0 * half + t * 0.55, t, h), mat_idx)
    add_box(bm, (0.0, -loc_y, z), (2.0 * half + t * 0.55, t, h), mat_idx)
    loc_x = half - COLLAR_BITE + t * 0.5 + extra_y
    for sx in (-1.0, 1.0):
        if omit_x_sign is not None and sx == omit_x_sign:
            continue
        if not closed:
            continue
        add_box(
            bm,
            (sx * loc_x, 0.0, z),
            (t, 2.0 * half + t * 0.15, h),
            mat_idx,
        )


def add_wedge_tip(bm, origin, sign, yaw, height, thickness, mat_idx):
    rot = Euler((0.0, 0.0, yaw)).to_matrix()
    hy = thickness * 0.5
    hz = height * 0.5
    sx = 1.0 if sign > 0.0 else -1.0
    local = (
        (0.0, -hy, -hz),
        (0.0, hy, -hz),
        (0.0, hy, hz),
        (0.0, -hy, hz),
        (sx * TIP_LEN, -hy, 0.0),
        (sx * TIP_LEN, hy, 0.0),
    )
    verts = [bm.verts.new(rot @ Vector(p) + Vector(origin)) for p in local]
    faces = (
        (verts[0], verts[1], verts[2], verts[3]),
        (verts[0], verts[4], verts[5], verts[1]),
        (verts[3], verts[2], verts[5], verts[4]),
        (verts[0], verts[3], verts[4]),
        (verts[1], verts[5], verts[2]),
    )
    for fverts in faces:
        face = bm.faces.new(fverts)
        face.material_index = mat_idx
    return verts


def pack_uvs(bm, margin=0.08):
    uv = bm.loops.layers.uv.new("UVMap")
    faces = list(bm.faces)
    n = len(faces)
    cols = max(1, math.ceil(math.sqrt(n)))
    rows = max(1, math.ceil(n / cols))
    cell_w = 1.0 / cols
    cell_h = 1.0 / rows
    pad_u = margin * cell_w * 0.5
    pad_v = margin * cell_h * 0.5
    usable_w = cell_w - 2.0 * pad_u
    usable_h = cell_h - 2.0 * pad_v
    for i, face in enumerate(faces):
        col = i % cols
        row = i // cols
        nrm = face.normal
        ax = abs(nrm.x)
        ay = abs(nrm.y)
        az = abs(nrm.z)
        coords = []
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                coords.append((co.x, co.y))
            elif ax >= ay:
                coords.append((co.y, co.z))
            else:
                coords.append((co.x, co.z))
        xs = [c[0] for c in coords]
        ys = [c[1] for c in coords]
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        dx = max(maxx - minx, 1e-8)
        dy = max(maxy - miny, 1e-8)
        origin_u = col * cell_w + pad_u
        origin_v = row * cell_h + pad_v
        for loop, (x, y) in zip(face.loops, coords):
            loop[uv].uv = (
                origin_u + (x - minx) / dx * usable_w,
                origin_v + (y - miny) / dy * usable_h,
            )


def board_specs():
    """(z, length, sign, height, thickness) per finger board, A B C."""
    return (
        (BOARD_A[0], BOARD_A[1], BOARD_A[2], BOARD_H_A, BOARD_T),
        (BOARD_B[0], BOARD_B[1], BOARD_B[2], BOARD_H_B, BOARD_T * 0.92),
        (BOARD_C[0], BOARD_C[1], BOARD_C[2], BOARD_H_C, BOARD_T * 0.90),
    )


# Sign-painter's capitals as pen strokes: polylines in a cell 1.0 high, with
# the pen width laid on afterwards. Only the characters BOARD_TEXT uses.
def _arc(cx, cy, rx, ry, a0, a1, n=14):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * k / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * k / n))) for k in range(n + 1)]


# char: (advance width, strokes)
GLYPHS = {
    "A": (0.68, [[(0.0, 0.0), (0.34, 1.0), (0.68, 0.0)], [(0.12, 0.34), (0.56, 0.34)]]),
    "B": (0.56, [[(0.0, 0.0), (0.0, 1.0)],
                 [(0.0, 1.0), (0.28, 1.0)] + _arc(0.28, 0.765, 0.22, 0.235, 90, -90) + [(0.0, 0.53)],
                 [(0.0, 0.53), (0.30, 0.53)] + _arc(0.30, 0.265, 0.26, 0.265, 90, -90) + [(0.0, 0.0)]]),
    "D": (0.66, [[(0.0, 0.0), (0.0, 1.0), (0.22, 1.0)] + _arc(0.22, 0.5, 0.44, 0.5, 90, -90) + [(0.0, 0.0)]]),
    "F": (0.50, [[(0.0, 0.0), (0.0, 1.0), (0.50, 1.0)], [(0.0, 0.53), (0.40, 0.53)]]),
    "H": (0.62, [[(0.0, 0.0), (0.0, 1.0)], [(0.62, 0.0), (0.62, 1.0)], [(0.0, 0.52), (0.62, 0.52)]]),
    "I": (0.0, [[(0.0, 0.0), (0.0, 1.0)]]),
    "K": (0.60, [[(0.0, 0.0), (0.0, 1.0)], [(0.56, 1.0), (0.0, 0.40)], [(0.17, 0.58), (0.60, 0.0)]]),
    "L": (0.48, [[(0.0, 1.0), (0.0, 0.0), (0.48, 0.0)]]),
    "M": (0.76, [[(0.0, 0.0), (0.05, 1.0), (0.38, 0.22), (0.71, 1.0), (0.76, 0.0)]]),
    "O": (0.78, [_arc(0.39, 0.5, 0.39, 0.5, 0, 360, 32)]),
    "R": (0.58, [[(0.0, 0.0), (0.0, 1.0)],
                 [(0.0, 1.0), (0.28, 1.0)] + _arc(0.28, 0.745, 0.25, 0.255, 90, -90) + [(0.0, 0.49)],
                 [(0.25, 0.49), (0.58, 0.0)]]),
    "1": (0.20, [[(0.0, 0.80), (0.20, 1.0), (0.20, 0.0)]]),
    "2": (0.52, [_arc(0.26, 0.73, 0.25, 0.27, 165, -35) + [(0.0, 0.0), (0.52, 0.0)]]),
    "5": (0.52, [[(0.47, 1.0), (0.08, 1.0), (0.04, 0.56)] + _arc(0.24, 0.32, 0.28, 0.32, 118, -150)]),
    " ": (0.22, []),
}
LETTER_H = 0.048              # capital height, metres
LETTER_PEN = 0.0088           # stroke width, metres
LETTER_GAP = 0.40             # space between letters, in capital heights


def lettering_image():
    """Paint BOARD_TEXT into a greyscale image covering LETTER_REGION.

    Each board's text is centred on the part of the board clear of its post
    collar. A pixel holds its distance to the nearest pen stroke, so the
    shader's threshold cuts a smooth edge at any render size.
    """
    x0, x1, z0, z1 = LETTER_REGION
    w = int(round((x1 - x0) / LETTER_PX))
    h = int(round((z1 - z0) / LETTER_PX))
    buf = [0.0] * (w * h)
    half = POST_W / 2.0
    reach = LETTER_PEN
    for (z, length, sign, _bh, _bt), text in zip(board_specs(), BOARD_TEXT):
        # start clear of the collar plus a margin, so the post does not hide
        # the first letters of the far board in a three-quarter view
        inner = sign * (half + IRON_T + (0.045 if sign > 0 else 0.085))
        outer = sign * (half - TENON + length - TIP_LEN)
        width = LETTER_H * (sum(GLYPHS[c][0] for c in text) + LETTER_GAP * (len(text) - 1))
        pen_x = (inner + outer) / 2.0 - width / 2.0
        for ch in text:
            adv, strokes = GLYPHS[ch]
            for line in strokes:
                pts = [(pen_x + px * LETTER_H, z + (pz - 0.5) * LETTER_H) for px, pz in line]
                for (ax, az), (bx, bz) in zip(pts, pts[1:]):
                    dx, dz = bx - ax, bz - az
                    ll = dx * dx + dz * dz
                    if ll < 1e-14:
                        continue
                    i0 = max(0, int((min(ax, bx) - reach - x0) / LETTER_PX))
                    i1 = min(w - 1, int((max(ax, bx) + reach - x0) / LETTER_PX) + 1)
                    k0 = max(0, int((min(az, bz) - reach - z0) / LETTER_PX))
                    k1 = min(h - 1, int((max(az, bz) + reach - z0) / LETTER_PX) + 1)
                    for k in range(k0, k1 + 1):
                        qz = z0 + (k + 0.5) * LETTER_PX
                        for i in range(i0, i1 + 1):
                            qx = x0 + (i + 0.5) * LETTER_PX
                            t = max(0.0, min(1.0, ((qx - ax) * dx + (qz - az) * dz) / ll))
                            d = math.hypot(qx - ax - t * dx, qz - az - t * dz)
                            v = 1.0 - d / LETTER_PEN
                            if v > buf[k * w + i]:
                                buf[k * w + i] = v
            pen_x += LETTER_H * (adv + LETTER_GAP)
    img = bpy.data.images.new("SignpostLettering", w, h, alpha=False, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set([c for v in buf for c in (v, v, v, 1.0)])
    return img


def build_signpost_mesh(
    name,
    bevel_offset,
    bevel_segments,
    short_shoe=False,
    gap_board=False,
    float_strap=False,
    yaw_boards=False,
):
    bm = bmesh.new()
    try:
        wood = []
        half = POST_W / 2.0
        wood.extend(
            add_box(
                bm,
                (0.0, 0.0, POST_H / 2.0),
                (POST_W, POST_W, POST_H),
                WOOD_IDX,
            )
        )

        if bevel_offset > 0.0:
            edges = list({e for v in wood for e in v.link_edges})
            # set order follows memory addresses; sort so the bevel, and the
            # face order it produces, are the same on every run
            bm.edges.index_update()
            edges.sort(key=lambda e: e.index)
            ret = bmesh.ops.bevel(
                bm,
                geom=edges,
                offset=bevel_offset,
                segments=bevel_segments,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
            for f in ret.get("faces") or []:
                f.material_index = WOOD_IDX

        cap_half = half + CAP_OVERHANG
        add_cone(
            bm,
            (0.0, 0.0, POST_H + CAP_H / 2.0 - 0.004),
            cap_half * math.sqrt(2.0),
            0.018,
            CAP_H,
            4,
            WOOD_IDX,
            euler=(0.0, 0.0, math.pi / 4.0),
        )

        yaw = YAW_FAIL if yaw_boards else 0.0
        extra = GAP_BOARD if gap_board else 0.0
        strap_extra = FLOAT_STRAP if float_strap else 0.0
        specs = board_specs()
        for z, length, sign, bh, bt in specs:
            inner = sign * (half - TENON + extra)
            rect_len = length - TIP_LEN
            center_x = inner + sign * rect_len / 2.0
            add_box(
                bm,
                (center_x, 0.0, z),
                (rect_len, bt, bh),
                BOARD_IDX,
                euler=(0.0, 0.0, sign * yaw),
            )
            outer = inner + sign * rect_len - sign * TIP_BITE
            add_wedge_tip(
                bm,
                (outer, 0.0, z),
                sign,
                sign * yaw,
                bh,
                bt,
                BOARD_IDX,
            )
            add_collar(
                bm,
                z,
                half,
                IRON_T,
                bh + 0.020,
                METAL_IDX,
                closed=True,
                omit_x_sign=sign,
                extra_y=strap_extra,
            )

        shoe_z = SHOE_H / 2.0 + (LIFT_SHOE if short_shoe else 0.0)
        add_collar(bm, shoe_z, half, IRON_T, SHOE_H, METAL_IDX, closed=True)
        add_collar(bm, BAND_Z, half, IRON_T, 0.028, METAL_IDX, closed=True)
        add_collar(bm, 0.46, half, IRON_T, 0.028, METAL_IDX, closed=True)

        zs = [v.co.z for v in bm.verts]
        zmin = min(zs)
        for v in bm.verts:
            v.co.z -= zmin
            if v.co.z < 0.0:
                v.co.z = 0.0

        pack_uvs(bm)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        for face in bm.faces:
            face.smooth = False
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        me.update()
        me.polygons.foreach_set("use_smooth", [False] * len(me.polygons))
    finally:
        bm.free()
    out = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(out)
    return out


def principled(name, color, metallic, roughness, noise_scale=0.0, wear=None):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if noise_scale > 0.0 and wear is not None:
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = noise_scale
        tex.inputs["Detail"].default_value = 6.0
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs["A"].default_value = color
        mix.inputs["B"].default_value = wear
        fac = mix.inputs.get("Factor") or mix.inputs.get("Fac")
        nt.links.new(tex.outputs["Fac"], fac)
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    return mat


def _long_axis(pts):
    """Principal axis of a point set, by power iteration on its covariance."""
    c = sum(pts, Vector()) / len(pts)
    cov = [[0.0] * 3 for _ in range(3)]
    for p in pts:
        d = p - c
        for i in range(3):
            for j in range(3):
                cov[i][j] += d[i] * d[j]
    v = Vector((1.0, 0.3, 0.1))
    for _ in range(30):
        w = Vector([sum(cov[i][j] * v[j] for j in range(3)) for i in range(3)])
        if w.length < 1e-12:
            break
        v = w.normalized()
    return v


def paint_planks(me):
    """Per-shell ``PlankTone`` and ``GrainDir`` face attributes for the wood shader.

    The post and each finger board is its own shell, so each gets one
    tone and grain running along its own long axis.
    """
    tone = [0.5] * len(me.polygons)
    grain = [(0.0, 0.0, 1.0)] * len(me.polygons)
    owner = {}
    rng = random.Random(TONE_SEED)
    for g in shells(me):
        pts = [me.vertices[i].co.copy() for i in g]
        d = _long_axis(pts) if len(pts) > 2 else Vector((0.0, 0.0, 1.0))
        t = 0.5 + rng.uniform(-PLANK_TONE_JITTER, PLANK_TONE_JITTER)
        for i in g:
            owner[i] = (t, tuple(d))
    for poly in me.polygons:
        t, d = owner[poly.vertices[0]]
        tone[poly.index] = t
        grain[poly.index] = d
    a = me.attributes.new("PlankTone", "FLOAT", "FACE")
    a.data.foreach_set("value", tone)
    b = me.attributes.new("GrainDir", "FLOAT_VECTOR", "FACE")
    b.data.foreach_set("vector", [c for v in grain for c in v])


def _sock(sockets, identifier):
    """A Mix-node socket by identifier; its A/B/Result names repeat per type."""
    return next(sk for sk in sockets if sk.identifier == identifier)


def wood_material(name):
    """Grain along the post (``GrainDir``), tone per piece (``PlankTone``)."""
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    gdir = nt.nodes.new("ShaderNodeAttribute")
    gdir.attribute_name = "GrainDir"
    tone = nt.nodes.new("ShaderNodeAttribute")
    tone.attribute_name = "PlankTone"
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(coord.outputs["Object"], dot.inputs[0])
    nt.links.new(gdir.outputs["Vector"], dot.inputs[1])
    squash = nt.nodes.new("ShaderNodeMath")
    squash.operation = "MULTIPLY"
    squash.inputs[1].default_value = 0.94
    nt.links.new(dot.outputs["Value"], squash.inputs[0])
    along = nt.nodes.new("ShaderNodeVectorMath")
    along.operation = "SCALE"
    nt.links.new(gdir.outputs["Vector"], along.inputs[0])
    nt.links.new(squash.outputs["Value"], along.inputs["Scale"])
    grain_co = nt.nodes.new("ShaderNodeVectorMath")
    grain_co.operation = "SUBTRACT"
    nt.links.new(coord.outputs["Object"], grain_co.inputs[0])
    nt.links.new(along.outputs["Vector"], grain_co.inputs[1])
    shift = nt.nodes.new("ShaderNodeVectorMath")
    shift.operation = "ADD"
    nt.links.new(grain_co.outputs["Vector"], shift.inputs[0])
    nt.links.new(tone.outputs["Fac"], shift.inputs[1])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = WOOD_GRAIN_SCALE
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(shift.outputs["Vector"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (0.12, 0.052, 0.018, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.38, 0.18, 0.065, 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    gain = nt.nodes.new("ShaderNodeMath")
    gain.operation = "MULTIPLY_ADD"
    gain.inputs[1].default_value = 1.1
    gain.inputs[2].default_value = 0.45
    nt.links.new(tone.outputs["Fac"], gain.inputs[0])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    _sock(mix.inputs, "Factor_Float").default_value = 1.0
    nt.links.new(ramp.outputs["Color"], _sock(mix.inputs, "A_Color"))
    nt.links.new(gain.outputs["Value"], _sock(mix.inputs, "B_Color"))
    nt.links.new(_sock(mix.outputs, "Result_Color"), bsdf.inputs["Base Color"])
    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.72
    rough.inputs["To Max"].default_value = 0.52
    nt.links.new(noise.outputs["Fac"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])
    return mat


def board_material(name):
    """Painted finger boards, weathered: cream paint worn through to wood.

    A noise mask on object coordinates picks where the paint has gone and
    the wood grain shows; ``PlankTone`` shifts each board's paint so the
    two boards are not one board twice.
    """
    mat = wood_material(name)
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    grain = bsdf.inputs["Base Color"].links[0].from_socket
    coord = nt.nodes.new("ShaderNodeTexCoord")
    wear = nt.nodes.new("ShaderNodeTexNoise")
    wear.inputs["Scale"].default_value = 18.0
    wear.inputs["Detail"].default_value = 8.0
    wear.inputs["Roughness"].default_value = 0.65
    nt.links.new(coord.outputs["Object"], wear.inputs["Vector"])
    mask = nt.nodes.new("ShaderNodeValToRGB")
    mask.color_ramp.elements[0].position = 0.58
    mask.color_ramp.elements[1].position = 0.66
    nt.links.new(wear.outputs["Fac"], mask.inputs["Fac"])
    tone = nt.nodes.new("ShaderNodeAttribute")
    tone.attribute_name = "PlankTone"
    paint = nt.nodes.new("ShaderNodeMix")
    paint.data_type = "RGBA"
    _sock(paint.inputs, "A_Color").default_value = (0.50, 0.45, 0.34, 1.0)
    _sock(paint.inputs, "B_Color").default_value = (0.60, 0.55, 0.42, 1.0)
    nt.links.new(tone.outputs["Fac"], _sock(paint.inputs, "Factor_Float"))

    # Lettering: object-space XZ -> LETTER_REGION -> image, cubic-filtered and
    # thresholded into rounded strokes, only on the front (-Y) faces.
    x0, x1, z0, z1 = LETTER_REGION
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord.outputs["Object"], sep.inputs["Vector"])
    uu = nt.nodes.new("ShaderNodeMapRange")
    uu.inputs["From Min"].default_value = x0
    uu.inputs["From Max"].default_value = x1
    nt.links.new(sep.outputs["X"], uu.inputs["Value"])
    vv = nt.nodes.new("ShaderNodeMapRange")
    vv.inputs["From Min"].default_value = z0
    vv.inputs["From Max"].default_value = z1
    nt.links.new(sep.outputs["Z"], vv.inputs["Value"])
    uvw = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(uu.outputs["Result"], uvw.inputs["X"])
    nt.links.new(vv.outputs["Result"], uvw.inputs["Y"])
    letters = nt.nodes.new("ShaderNodeTexImage")
    letters.image = lettering_image()
    letters.interpolation = "Cubic"
    letters.extension = "CLIP"
    # never the bake target: the normal bake writes into the active, selected
    # image node of each material, and this one is surface paint
    letters.select = False
    nt.nodes.active = bsdf
    nt.links.new(uvw.outputs["Vector"], letters.inputs["Vector"])
    stroke = nt.nodes.new("ShaderNodeMapRange")
    stroke.inputs["From Min"].default_value = 0.46
    stroke.inputs["From Max"].default_value = 0.54
    nt.links.new(letters.outputs["Color"], stroke.inputs["Value"])
    nsep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord.outputs["Normal"], nsep.inputs["Vector"])
    front = nt.nodes.new("ShaderNodeMath")
    front.operation = "LESS_THAN"
    front.inputs[1].default_value = -0.9
    nt.links.new(nsep.outputs["Y"], front.inputs[0])
    ink_fac = nt.nodes.new("ShaderNodeMath")
    ink_fac.operation = "MULTIPLY"
    nt.links.new(stroke.outputs["Result"], ink_fac.inputs[0])
    nt.links.new(front.outputs["Value"], ink_fac.inputs[1])
    ink = nt.nodes.new("ShaderNodeMix")
    ink.data_type = "RGBA"
    _sock(ink.inputs, "B_Color").default_value = (0.045, 0.032, 0.024, 1.0)
    nt.links.new(ink_fac.outputs["Value"], _sock(ink.inputs, "Factor_Float"))
    nt.links.new(_sock(paint.outputs, "Result_Color"), _sock(ink.inputs, "A_Color"))

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(mask.outputs["Color"], _sock(mix.inputs, "Factor_Float"))
    nt.links.new(_sock(ink.outputs, "Result_Color"), _sock(mix.inputs, "A_Color"))
    nt.links.new(grain, _sock(mix.inputs, "B_Color"))
    nt.links.new(_sock(mix.outputs, "Result_Color"), bsdf.inputs["Base Color"])
    return mat


def signpost_materials():
    """(wood, board, iron): shared by the check, the render and inspection."""
    wood = wood_material("SignpostWood")
    board = board_material("SignpostBoard")
    metal = principled(
        "SignpostIron", (0.17, 0.165, 0.155, 1.0), 0.80, 0.46,
        noise_scale=18.0, wear=(0.20, 0.085, 0.032, 1.0),
    )
    return wood, board, metal


def assign_slots(obj, wood, board, metal):
    mats = obj.data.materials
    wanted = (wood, board, metal)
    for i, mat in enumerate(wanted):
        if i < len(mats):
            mats[i] = mat
        else:
            mats.append(mat)


def world_bbox(obj):
    mat = obj.matrix_world
    pts = [mat @ v.co for v in obj.data.vertices]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def uv_stats(mesh):
    uv = mesh.uv_layers.active
    if uv is None:
        return 0.0, 0.0, 1.0, 1.0, 0, 1.0
    data = uv.data
    us = [loop.uv[0] for loop in data]
    vs = [loop.uv[1] for loop in data]
    aabbs = []
    for poly in mesh.polygons:
        pu = [data[i].uv[0] for i in poly.loop_indices]
        pv = [data[i].uv[1] for i in poly.loop_indices]
        aabbs.append((min(pu), min(pv), max(pu), max(pv)))
    overlap = 0.0
    for i in range(len(aabbs)):
        a = aabbs[i]
        for j in range(i + 1, len(aabbs)):
            b = aabbs[j]
            x0 = max(a[0], b[0])
            y0 = max(a[1], b[1])
            x1 = min(a[2], b[2])
            y1 = min(a[3], b[3])
            overlap += max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return min(us), min(vs), max(us), max(vs), overlap, len(aabbs)


def make_lod(obj, name, ratio, skip_decimate):
    mesh = obj.data.copy()
    lod = bpy.data.objects.new(name, mesh)
    lod.matrix_world = obj.matrix_world.copy()
    bpy.context.scene.collection.objects.link(lod)
    if not skip_decimate and 0.0 < ratio < 1.0:
        mod = lod.modifiers.new("DecimateBudget", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
    return lod


def convex_hull_collider(obj, name):
    # bmesh.ops.convex_hull can list the same element in geom_interior and
    # geom_unused; once deleted it is invalid and a second delete raises
    # ReferenceError. Filter on is_valid before each delete.
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        # Hull the points, not the surface: convex_hull keeps source faces
        # lying on the hull, which made colliders non-manifold (#386).
        for edge in list(bm.edges):
            bm.edges.remove(edge)
        result = bmesh.ops.convex_hull(bm, input=list(bm.verts))
        interior = [g for g in result.get("geom_interior") or [] if g.is_valid]
        if interior:
            bmesh.ops.delete(bm, geom=interior, context="VERTS")
        unused = [g for g in result.get("geom_unused") or [] if g.is_valid]
        if unused:
            bmesh.ops.delete(bm, geom=unused, context="VERTS")
        loose = [v for v in bm.verts if v.is_valid and not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()
    collider = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(collider)
    collider.matrix_world = obj.matrix_world.copy()
    return collider


def face_area(me, poly):
    vs = [me.vertices[i].co for i in poly.vertices]
    if len(vs) < 3:
        return 0.0
    v0 = vs[0]
    area = 0.0
    for i in range(1, len(vs) - 1):
        area += (vs[i] - v0).cross(vs[i + 1] - v0).length * 0.5
    return area


def hygiene_audit(me):
    nv, ne, nf = len(me.vertices), len(me.edges), len(me.polygons)
    ngons = sum(1 for p in me.polygons if len(p.vertices) > 4)
    zero_area = sum(1 for p in me.polygons if face_area(me, p) <= AREA_EPS)
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        loose_v = sum(1 for v in bm.verts if len(v.link_edges) == 0)
        loose_e = sum(1 for e in bm.edges if len(e.link_faces) == 0)
        nonman = sum(1 for e in bm.edges if not e.is_manifold)
        ret = bmesh.ops.find_doubles(bm, verts=list(bm.verts), dist=DOUBLES_EPS)
        doubles = len(ret.get("targetmap") or {})
    finally:
        bm.free()
    return {
        "nv": nv, "ne": ne, "nf": nf, "ngons": ngons,
        "loose_v": loose_v, "loose_e": loose_e, "nonman": nonman,
        "zero_area": zero_area, "doubles": doubles, "euler": nv - ne + nf,
    }


def zfight_pairs(me):
    """Coplanar face pairs from *different shells* — the z-fighting budget.

    Cross-shell, not merely share-no-vertex: two quads on one flat face of
    a chamfered box share no vertex and are coplanar by construction.
    Z-fighting is two separate bodies landing on one plane. Combinatorics
    and constants copied from showcase/hay-bale (do not import across
    pieces); candidate pairs come from a KD-tree range query at
    COPLANAR_CENTRE_MAX.
    """
    owner = {}
    for si, g in enumerate(shells(me)):
        for vi in g:
            owner[vi] = si
    faces = [(p.normal.copy(), p.center.copy(), owner.get(p.vertices[0], -1))
             for p in me.polygons]
    kd = KDTree(len(faces))
    for i, (_n, c, _s) in enumerate(faces):
        kd.insert(c, i)
    kd.balance()
    hits = 0
    for i, (ni, ci, si) in enumerate(faces):
        for _co, j, _d in kd.find_range(ci, COPLANAR_CENTRE_MAX):
            if j <= i:
                continue
            nj, cj, sj = faces[j]
            if si == sj:
                continue
            if abs(abs(ni.dot(nj)) - 1.0) > COPLANAR_NORMAL_EPS:
                continue
            if abs(ni.dot(cj - ci)) > COPLANAR_PLANE_EPS:
                continue
            hits += 1
    return hits


def shells(me):
    neighbors = [[] for _ in range(len(me.vertices))]
    for edge in me.edges:
        a, b = edge.vertices
        neighbors[a].append(b)
        neighbors[b].append(a)
    seen = [False] * len(me.vertices)
    groups = []
    for start in range(len(me.vertices)):
        if seen[start]:
            continue
        seen[start] = True
        stack = [start]
        group = []
        while stack:
            current = stack.pop()
            group.append(current)
            for nxt in neighbors[current]:
                if not seen[nxt]:
                    seen[nxt] = True
                    stack.append(nxt)
        groups.append(group)
    return groups


def shell_aabb(me, group):
    pts = [me.vertices[i].co for i in group]
    return (
        min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts),
        max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts),
    )


def mat_of(me, group):
    member = set(group)
    for poly in me.polygons:
        if all(i in member for i in poly.vertices):
            return poly.material_index
    return None


def shell_bvh_gap(me, ga, gb):
    bm_a = bmesh.new()
    bm_b = bmesh.new()
    try:
        bm_a.from_mesh(me)
        bm_b.from_mesh(me)
        keep_a, keep_b = set(ga), set(gb)
        drop_a = [f for f in bm_a.faces if not all(v.index in keep_a for v in f.verts)]
        drop_b = [f for f in bm_b.faces if not all(v.index in keep_b for v in f.verts)]
        if drop_a:
            bmesh.ops.delete(bm_a, geom=drop_a, context="FACES")
        if drop_b:
            bmesh.ops.delete(bm_b, geom=drop_b, context="FACES")
        if not bm_a.faces or not bm_b.faces:
            return 1e9
        tree = BVHTree.FromBMesh(bm_b)
        best = 1e9
        for v in bm_a.verts:
            hit = tree.find_nearest(v.co)
            if hit[0] is not None:
                best = min(best, hit[3])
        for f in bm_a.faces:
            hit = tree.find_nearest(f.calc_center_median())
            if hit[0] is not None:
                best = min(best, hit[3])
        return best
    finally:
        bm_a.free()
        bm_b.free()


def add_stray_vert(me):
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        bm.verts.new((0.0, 0.0, POST_H * 0.55))
        bm.to_mesh(me)
        me.update()
    finally:
        bm.free()


def joint_audit(me):
    groups = shells(me)
    posts = []
    boards = []
    shoes = []
    straps = []
    for g in groups:
        a = shell_aabb(me, g)
        dx, dy, dz = a[3] - a[0], a[4] - a[1], a[5] - a[2]
        mat = mat_of(me, g)
        if mat == WOOD_IDX and dz > 0.80 and dx < 0.22 and dy < 0.22:
            posts.append((g, a))
        elif mat == BOARD_IDX and dx > 0.25:
            boards.append((g, a))
        elif mat == METAL_IDX and a[2] < 0.08 and dz < 0.08:
            shoes.append((g, a))
        elif mat == METAL_IDX and a[2] > 0.70:
            straps.append((g, a))
    board_gap = 0.0
    for bg, _ in boards:
        best = 1e9
        for pg, _ in posts:
            best = min(best, shell_bvh_gap(me, bg, pg))
        if best < 1e8:
            board_gap = max(board_gap, best)
    strap_gap = 0.0
    for sg, _ in straps:
        best = 1e9
        for pg, _ in posts:
            best = min(best, shell_bvh_gap(me, sg, pg))
        if best < 1e8:
            strap_gap = max(strap_gap, best)
    board_dy = max((a[4] - a[1] for _, a in boards), default=0.0)
    shoe_z = min((a[2] for _, a in shoes), default=1.0)
    return {
        "posts": len(posts),
        "boards": len(boards),
        "shoes": len(shoes),
        "straps": len(straps),
        "board_gap": board_gap if boards and posts else 1e9,
        "strap_gap": strap_gap if straps and posts else 1e9,
        "board_dy": board_dy,
        "shoe_z": shoe_z,
    }


def setup_bake_image(obj, target_mat, size=BAKE_RES):
    if not obj.data.uv_layers:
        return None, None
    img = bpy.data.images.new("SignNrm", size, size, alpha=True, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    nodes = target_mat.node_tree.nodes
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = img
    nodes.active = tex
    tex.select = True
    obj.active_material_index = WOOD_IDX
    return img, tex


def bake_normal(high, low):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)
    high.select_set(True)
    low.select_set(True)
    bpy.context.view_layer.objects.active = low
    return bpy.ops.object.bake(
        type="NORMAL",
        use_selected_to_active=True,
        cage_extrusion=CAGE_EXTRUSION,
        use_cage=False,
        normal_space="TANGENT",
        margin=4,
        margin_type="ADJACENT_FACES",
        use_clear=True,
        target="IMAGE_TEXTURES",
    )


def export_unity(path, objects):
    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.export_scene.gltf(filepath=path, use_selection=True, export_yup=True,
                              export_apply=True, export_draco_mesh_compression_enable=False,
                              export_animations=False)


def check(
    skip_decimate,
    lift_z=False,
    stray_vert=False,
    short_shoe=False,
    gap_board=False,
    float_strap=False,
    yaw_boards=False,
):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    kw = dict(
        short_shoe=short_shoe,
        gap_board=gap_board,
        float_strap=float_strap,
        yaw_boards=yaw_boards,
    )
    low = build_signpost_mesh("SignpostLow", bevel_offset=0.004, bevel_segments=2, **kw)
    high = build_signpost_mesh("SignpostHigh", bevel_offset=0.004, bevel_segments=4, **kw)
    wood, board, metal = signpost_materials()
    paint_planks(low.data)
    paint_planks(high.data)
    assign_slots(low, wood, board, metal)
    assign_slots(high, wood, board, metal)

    if stray_vert:
        add_stray_vert(low.data)
    if lift_z:
        _co = [0.0] * (len(low.data.vertices) * 3)
        low.data.vertices.foreach_get("co", _co)
        _co[2::3] = [z + 0.05 for z in _co[2::3]]
        low.data.vertices.foreach_set("co", _co)
        low.data.update()

    if low.data is None or len(low.data.polygons) < 6:
        return fail("signpost mesh did not build", 3), None, None, None, None, None

    base_tris = triangle_count(low.data)
    mats = [s for s in low.data.materials if s is not None]
    nmat = len(mats)
    distinct_mats = len({id(s) for s in mats})
    idx_counts = {}
    for poly in low.data.polygons:
        idx_counts[poly.material_index] = idx_counts.get(poly.material_index, 0) + 1
    print(f"measured mat_index_counts={idx_counts}")
    u0, v0, u1, v1, overlap, nfaces = uv_stats(low.data)
    bb = world_bbox(low)
    size_x = bb[3] - bb[0]
    size_y = bb[4] - bb[1]
    size_z = bb[5] - bb[2]

    img, tex = setup_bake_image(low, wood)
    if img is None:
        return fail("signpost has no UV layer", 3), None, None, None, None, None
    bake_result = bake_normal(high, low)

    lod1 = make_lod(low, "SignpostLOD1", LOD1_TARGET, skip_decimate)
    lod2 = make_lod(low, "SignpostLOD2", LOD2_TARGET, skip_decimate)
    bpy.context.view_layer.update()
    lod1_tris = evaluated_triangle_count(lod1)
    lod2_tris = evaluated_triangle_count(lod2)
    r1 = lod1_tris / base_tris if base_tris else 0.0
    r2 = lod2_tris / base_tris if base_tris else 0.0

    collider_src = build_signpost_mesh(
        "SignpostColSrc", bevel_offset=0.0, bevel_segments=1, **kw
    )
    collider = convex_hull_collider(collider_src, "SignpostCollider")
    bpy.data.objects.remove(collider_src, do_unlink=True)
    col_tris = triangle_count(collider.data)

    export_path = os.path.join(
        tempfile.gettempdir(),
        f"bdt_signpost_{os.getpid()}.glb",
    )
    if os.path.exists(export_path):
        os.remove(export_path)
    export_unity(export_path, [low, collider])
    export_size = os.path.getsize(export_path) if os.path.isfile(export_path) else 0
    # Blender points TMPDIR at the working directory, so the export must not
    # outlive the measurement.
    if os.path.exists(export_path):
        os.remove(export_path)

    hyg = hygiene_audit(low.data)
    zf = zfight_pairs(low.data)
    jnt = joint_audit(low.data)

    print(f"blender={tuple(bpy.app.version)} skip_decimate={skip_decimate}")
    print(
        f"measured base_tris={base_tris} lod1_tris={lod1_tris} "
        f"lod2_tris={lod2_tris} r1={r1:.4f} r2={r2:.4f}"
    )
    print(
        f"measured nmat={nmat} uv=({u0:.4f},{v0:.4f})-({u1:.4f},{v1:.4f}) "
        f"overlap={overlap:.6f} nfaces={nfaces}"
    )
    print(
        f"measured bbox=({size_x:.4f},{size_y:.4f},{size_z:.4f}) "
        f"outer={OUTER_SIZE} zmin={bb[2]:.4f}"
    )
    print(
        f"measured collider_tris={col_tris} bake={bake_result} "
        f"bake_has_data={img.has_data} export_bytes={export_size}"
    )
    print(
        f"measured hygiene loose_v={hyg['loose_v']} loose_e={hyg['loose_e']} "
        f"nonman={hyg['nonman']} zero_area={hyg['zero_area']} "
        f"doubles={hyg['doubles']} ngons={hyg['ngons']} zfight={zf}"
    )
    print(
        f"measured posts={jnt['posts']} boards={jnt['boards']} "
        f"shoes={jnt['shoes']} straps={jnt['straps']} "
        f"board_gap={jnt['board_gap']:.5f} strap_gap={jnt['strap_gap']:.5f} "
        f"board_dy={jnt['board_dy']:.4f} shoe_z={jnt['shoe_z']:.5f}"
    )

    if not (BASE_TRIS_MIN <= base_tris <= BASE_TRIS_MAX):
        return fail(
            f"base tris {base_tris} not in [{BASE_TRIS_MIN}, {BASE_TRIS_MAX}]",
            4,
        ), None, None, None, None, None
    if nmat != MATERIAL_COUNT or distinct_mats != MATERIAL_COUNT:
        return fail(
            f"material slots {nmat} distinct {distinct_mats} != {MATERIAL_COUNT}",
            5,
        ), None, None, None, None, None
    if idx_counts.get(METAL_IDX, 0) < METAL_FACES_MIN:
        return fail(
            f"metal faces {idx_counts.get(METAL_IDX, 0)} < {METAL_FACES_MIN}",
            5,
        ), None, None, None, None, None
    if idx_counts.get(BOARD_IDX, 0) < BOARD_FACES_MIN:
        return fail(
            f"board faces {idx_counts.get(BOARD_IDX, 0)} < {BOARD_FACES_MIN}",
            5,
        ), None, None, None, None, None
    if idx_counts.get(WOOD_IDX, 0) < WOOD_FACES_MIN:
        return fail(
            f"wood faces {idx_counts.get(WOOD_IDX, 0)} < {WOOD_FACES_MIN}",
            5,
        ), None, None, None, None, None
    if u0 < -UV_EPS or v0 < -UV_EPS or u1 > 1.0 + UV_EPS or v1 > 1.0 + UV_EPS:
        return fail(
            f"UVs outside 0..1: ({u0:.4f},{v0:.4f})-({u1:.4f},{v1:.4f})",
            6,
        ), None, None, None, None, None
    if overlap > UV_OVERLAP_MAX:
        return fail(
            f"UV AABB overlap {overlap:.6f} > {UV_OVERLAP_MAX}",
            7,
        ), None, None, None, None, None
    if (
        bb[2] > ZMIN_EPS
        or jnt["shoes"] < SHOE_COUNT
        or jnt["shoe_z"] > SHOE_ZMIN_MAX
    ):
        return fail(
            f"grounded zmin={bb[2]:.5f} shoes={jnt['shoes']} "
            f"shoe_z={jnt['shoe_z']:.5f}",
            16,
        ), None, None, None, None, None
    if jnt["boards"] < 2 or jnt["posts"] < 1 or jnt["board_gap"] > BOARD_GAP_MAX:
        return fail(
            f"board gap {jnt['board_gap']:.5f} boards={jnt['boards']} "
            f"posts={jnt['posts']}",
            17,
        ), None, None, None, None, None
    if jnt["straps"] < 1 or jnt["strap_gap"] > STRAP_GAP_MAX:
        return fail(
            f"strap gap {jnt['strap_gap']:.5f} straps={jnt['straps']}",
            18,
        ), None, None, None, None, None
    if jnt["board_dy"] > BOARD_DY_MAX:
        return fail(
            f"board dy {jnt['board_dy']:.4f} > {BOARD_DY_MAX}",
            19,
        ), None, None, None, None, None
    if (
        abs(size_x - OUTER_SIZE[0]) > BBOX_TOL
        or abs(size_y - OUTER_SIZE[1]) > BBOX_TOL
        or abs(size_z - OUTER_SIZE[2]) > BBOX_TOL
    ):
        return fail(
            f"bbox ({size_x:.4f},{size_y:.4f},{size_z:.4f}) "
            f"off outer {OUTER_SIZE}",
            8,
        ), None, None, None, None, None
    if not (LOD1_RATIO_MIN <= r1 <= LOD1_RATIO_MAX):
        return fail(
            f"LOD1 ratio {r1:.4f} not in [{LOD1_RATIO_MIN}, {LOD1_RATIO_MAX}] "
            "(--skip-decimate is the designed fail)",
            9,
        ), None, None, None, None, None
    if not (LOD2_RATIO_MIN <= r2 <= LOD2_RATIO_MAX):
        return fail(
            f"LOD2 ratio {r2:.4f} not in [{LOD2_RATIO_MIN}, {LOD2_RATIO_MAX}]",
            9,
        ), None, None, None, None, None
    if col_tris > COLLIDER_TRIS_MAX:
        return fail(
            f"collider tris {col_tris} > {COLLIDER_TRIS_MAX}",
            11,
        ), None, None, None, None, None
    if bake_result != {"FINISHED"} or not img.has_data:
        return fail(
            f"bake failed result={bake_result} has_data={img.has_data}",
            12,
        ), None, None, None, None, None
    if export_size <= 0:
        return fail("export file missing or empty", 13), None, None, None, None, None
    if (
        hyg["loose_v"] or hyg["loose_e"] or hyg["nonman"] or hyg["zero_area"]
        or hyg["doubles"] or hyg["ngons"] or zf
    ):
        return fail(
            f"hygiene loose_v={hyg['loose_v']} loose_e={hyg['loose_e']} "
            f"nonman={hyg['nonman']} zero_area={hyg['zero_area']} "
            f"doubles={hyg['doubles']} ngons={hyg['ngons']} zfight={zf}",
            15,
        ), None, None, None, None, None
    return 0, low, high, wood, tex, collider


def wire_normal(mat, tex):
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    nrm = nt.nodes.new("ShaderNodeNormalMap")
    nrm.inputs["Strength"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], nrm.inputs["Color"])
    nt.links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])


def render_still(low, wood, tex, path, engine):
    scene = bpy.context.scene
    wire_normal(wood, tex)
    for ob in list(scene.objects):
        if ob.type == "MESH" and ob != low:
            ob.hide_render = True
            ob.hide_viewport = True

    low.rotation_euler.z = math.radians(-12.0)

    floor_me = bpy.data.meshes.new("Floor")
    bm = bmesh.new()
    try:
        # Oversized so no edge of the set can enter frame; at 14 m the wall's
        # left edge showed in the corner of the hero.
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=60.0)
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
    wall.location = (0.0, 8.5, 0.0)
    wall.rotation_euler = (math.radians(90), 0.0, 0.0)
    scene.collection.objects.link(wall)

    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (
        0.02, 0.021, 0.025, 1.0,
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

    light("Key", (-3.6, -5.0, 5.4), 1150.0, 4.0, (1.0, 0.94, 0.86), (50, 0, -36))
    light("Fill", (5.0, -3.4, 2.4), 168.0, 8.0, (0.72, 0.82, 1.0), (62, 0, 50))
    # cool rim from behind left, so the dark edges part from the backdrop
    light("Rim", (-2.6, 3.6, 3.2), 260.0, 2.0, (0.62, 0.78, 1.0), (62, 0, 216))
    light("Wedge", (2.2, 4.0, 3.8), 600.0, 5.5, (1.0, 0.70, 0.40), (-70, 0, 198))

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (2.80, -3.40, 1.35)
    scene.collection.objects.link(cam)
    aim = bpy.data.objects.new("Aim", None)
    aim.location = (0.0, 0.0, 0.82)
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
    scene.render.image_settings.file_format = (
        "WEBP" if path.lower().endswith(".webp") else "PNG"
    )
    if path.lower().endswith(".webp"):
        scene.render.image_settings.quality = 90
    scene.render.filepath = path
    scene.view_settings.view_transform = "Standard"

    fcode = gallery_framing.check_framing(
        scene, cam, hero=[low], elements=[low], stage=[floor, wall],
    )
    if fcode:
        return fcode
    # asset-quality floors (examples/gallery_asset_quality.py) return 11,
    # which this piece's numbering already spends; remap at the call site
    if gallery_asset_quality.check_asset_quality(scene, cam, [low], stage=[floor, wall]):
        return 20
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        return fail("render produced no file", 14)
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None)
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--skip-decimate", action="store_true")
    p.add_argument("--stray-vert", action="store_true")
    p.add_argument("--lift-z", action="store_true")
    p.add_argument("--short-shoe", action="store_true")
    p.add_argument("--gap-board", action="store_true")
    p.add_argument("--float-strap", action="store_true")
    p.add_argument("--yaw-boards", action="store_true")
    args = p.parse_args(argv)

    code, low, _high, wood, tex, _col = check(
        args.skip_decimate,
        lift_z=args.lift_z,
        stray_vert=args.stray_vert,
        short_shoe=args.short_shoe,
        gap_board=args.gap_board,
        float_strap=args.float_strap,
        yaw_boards=args.yaw_boards,
    )
    if code:
        return code
    if args.output:
        rcode = render_still(low, wood, tex, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")
    print("signpost OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        traceback.print_exc()
        print(f"FATAL: {e}", file=sys.stderr)
        sys.exit(1)
