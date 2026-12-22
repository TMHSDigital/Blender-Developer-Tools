"""Game-ready shipping crate — a showcase piece, not an example.

A wine merchant's crate just opened: twelve bottles stood in straw, the lid
prised off and lying beside it with its nails still in, one bottle out on the
lid and the crowbar on the ground. Boards, cleats, skids, rope, nails, glass,
wax and straw are separate closed parts carried through UVs, a normal bake, an
LOD chain, a collider and a Unity glTF export.

Budgets are declared below and recomputed from the finished mesh. The ones that
matter for a crate: every board reaches what it is nailed to, no bottle touches
another or a wall, and the tallest bottle clears the lid that has to go back on.

    blender --background --python shipping_crate.py --
    blender --background --python shipping_crate.py -- --tall-bottles
    blender --background --python shipping_crate.py -- --output crate.png --engine cycles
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
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import convex_hull_2d
from mathutils.kdtree import KDTree

_REPO = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir)
)
sys.path.insert(0, os.path.join(_REPO, "examples"))
sys.dont_write_bytecode = True
import gallery_framing  # noqa: E402
import gallery_asset_quality  # noqa: E402

PIECE = "Crate"

# Metres. A 750 ml Bordeaux bottle is about 300 mm tall and 75 mm across.
BOTTLE_H, BOTTLE_R = 0.300, 0.0375
PITCH = 0.088
INNER = (0.364, 0.276)
END_T, SIDE_T, CLEAT_T, CLEAT_W = 0.016, 0.012, 0.014, 0.036
SKID_H, FLOOR_T = 0.022, 0.012
WALL_Z0 = 0.024
BOARD_H, BOARD_GAP, N_BOARDS = 0.0752, 0.0084, 4
WALL_H = N_BOARDS * BOARD_H + (N_BOARDS - 1) * BOARD_GAP
BITE = 0.0008
STRAW_Z = 0.236
LID_AT, LID_TURN, LID_T = (0.475, -0.075, 0.0), math.radians(-24.0), 0.012
SEED = 18

TRIS = (48000, 53500)
OUTER_SIZE = (0.953, 0.581, 0.351)
BBOX_TOL = 0.015
LOD_TARGETS = (0.50, 0.22)
LOD_BANDS = ((0.32, 0.62), (0.10, 0.35))
HULL_ANGLE = 6.0
COLLIDER_TRIS_MAX = 220
BAKE_RES = 1024
CAGE_EXTRUSION = 0.002
ZMIN_EPS = 1e-4
SUPPORT_Z = 1e-3
BALANCE_MIN = 0.05
DOUBLES_EPS = 1e-6
AREA_EPS = 1e-12
COPLANAR_NORMAL_EPS = 1e-4
COPLANAR_PLANE_EPS = 2e-5
COPLANAR_CENTRE_MAX = 0.010

WOOD_IDX, IRON_IDX, GLASS_IDX, WAX_IDX, STRAW_IDX, ROPE_IDX, PAPER_IDX = range(7)
WOODS = (WOOD_IDX,)
DENSITY = {WOOD_IDX: 480, IRON_IDX: 7800, GLASS_IDX: 1000, WAX_IDX: 900, STRAW_IDX: 60, ROPE_IDX: 600, PAPER_IDX: 800}
SUPPORTS = ("Skid", "Batten", "Crowbar")
STANDING = (("Skid", "Floor", "Side", "End", "Cleat", "Straw", "Bottle", "Wax"), ("Batten", "LidBoard"))
HULLS = (("Skid", "Side", "End", "Cleat"), ("Batten", "LidBoard"))
FAILS = {16: "--lift-z and --float-skid", 17: "--short-sides", 18: "--crowd-bottles", 19: "--tall-bottles",
         20: "--shift-skids"}
SHOT = {
    "turn": 0.0, "scale": 0.55, "lens": 57.0, "camera": (-0.74, -1.62, 1.02), "aim": (0.175, -0.115, 0.105),
    "lights": (("Key", (-2.2, -2.6, 3.4), 190, 1.3, (1.0, 0.94, 0.85)), ("Fill", (3.2, -2.4, 1.6), 26, 3.0, (0.74, 0.85, 1.0)),
               ("Rim", (1.6, 3.0, 2.6), 95, 1.4, (0.70, 0.83, 1.0))),
}


# --- parts ------------------------------------------------------------------


class Kit:
    """Builds named closed shells into one bmesh.

    Every part is a skin over a list of rings, so boards, turnings, staves,
    hoops and ropes share one path: manifold by construction, one UV strip
    each, bevels included. The part number and the grain direction are stored
    on the faces, and the audits read them back from the finished mesh.
    """

    def __init__(self, broken=""):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.isl = self.bm.faces.layers.int.new("UVIsland")
        self.part = self.bm.faces.layers.int.new("Part")
        self.names, self.grain, self.paint, self.crease = [], [], {}, []
        self.broken = broken

    def skin(self, name, mat, rings, grain=(0, 0, 1), closed=False, crease=30.0, paint=None, flat_caps=False):
        """Rings of points joined in order; open ends are fanned to their middle."""
        bm = self.bm
        self.names.append(name)
        self.grain.append(Vector(grain).normalized())
        self.crease.append(crease)
        idx = len(self.names)
        if paint:
            self.paint[idx] = paint
        n = len(rings[0])
        vs = [[bm.verts.new(p) for p in ring] for ring in rings]
        s = [0.0]
        for a, b in zip(rings, rings[1:]):
            s.append(s[-1] + max((Vector(b[0]) - Vector(a[0])).length, 1e-5))
        quads = [(k, k + 1, s[k], s[k + 1]) for k in range(len(vs) - 1)]
        if closed:
            quads.append((len(vs) - 1, 0, s[-1], s[-1] + (Vector(rings[0][0]) - Vector(rings[-1][0])).length))
        for k, m, sa, sb in quads:
            for i in range(n):
                j = (i + 1) % n
                self._face((vs[k][i], vs[k][j], vs[m][j], vs[m][i]),
                           ((sa, i / n), (sa, (i + 1) / n), (sb, (i + 1) / n), (sb, i / n)), mat, idx)
        if closed:
            return idx
        for ring, src, u, du in ((vs[0], rings[0], 0.0, -1.0), (vs[-1], rings[-1], s[-1], 1.0)):
            if flat_caps:                                 # concave section: one polygon, triangulated later
                f = bm.faces.new(ring)
                f.material_index, f[self.part] = mat, idx
                continue
            mid = sum((Vector(p) for p in src), Vector()) / n
            v = bm.verts.new(mid)
            r = max((Vector(src[0]) - mid).length, 1e-5)
            for i in range(n):
                j = (i + 1) % n
                self._face((ring[i], ring[j], v), ((u, i / n), (u, (i + 1) / n), (u + du * r, (i + 0.5) / n)), mat, idx)
        return idx

    def _face(self, verts, uvs, mat, idx):
        f = self.bm.faces.new(verts)
        f.material_index, f[self.part], f[self.isl] = mat, idx, idx
        for loop, c in zip(f.loops, uvs):
            loop[self.uv].uv = c

    def board(self, name, mat, p0, p1, width, thick, up=(0, 0, 1), bevel=0.002, steps=1, warp=None,
              taper=1.0, paint=None, grain=None):
        """A board from p0 to p1: ``thick`` along ``up``, ``width`` across, every edge bevelled.

        ``taper`` scales the width at p1; ``warp`` moves each point after shaping.
        """
        p0, p1 = Vector(p0), Vector(p1)
        d = (p1 - p0).normalized()
        n = (Vector(up) - d * Vector(up).dot(d)).normalized()
        w = d.cross(n)
        length = (p1 - p0).length
        sharp = self.broken == "sharp_board" and not any(x.startswith("_sharp") for x in self.names)
        b = min(bevel, thick * 0.45, width * 0.45)
        if sharp:
            self.names.append("_sharp")                   # the part numbering keeps this slot empty
            self.grain.append(d)
            self.crease.append(30.0)
        ts = [0.0] + [k / steps for k in range(1, steps)] + [1.0]
        stations = [(t * length, 0.0) for t in ts]
        if not sharp:
            stations = [(0.0, b), (b, 0.0)] + stations[1:-1] + [(length - b, 0.0), (length, b)]
        rings = []
        for x, inset in stations:
            hw = width * 0.5 * (1.0 + (taper - 1.0) * x / length) - inset
            ht = thick * 0.5 - inset
            ring = []
            for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
                corner = [(hw, ht)] if sharp else (
                    [(hw, ht - b), (hw - b * 0.293, ht - b * 0.293), (hw - b, ht)] if sx * sy > 0
                    else [(hw - b, ht), (hw - b * 0.293, ht - b * 0.293), (hw, ht - b)])
                ring += [p0 + d * x + w * (sx * cw) + n * (sy * ct) for cw, ct in corner]
            rings.append([warp(p) for p in ring] if warp else ring)
        return self.skin(name, mat, rings, grain or d, crease=20.0, paint=paint)

    def lathe(self, name, mat, profile, xf=None, segs=32, crease=40.0, shape=None, grain=None, paint=None):
        """Turn an (r, z) profile about local Z, placed by ``xf``."""
        xf = xf or Matrix()
        rings = []
        for k, (r, z) in enumerate(profile):
            ring = []
            for i in range(segs):
                a = math.tau * i / segs
                rr, zz = shape(k, r, z, a) if shape else (r, z)
                ring.append(xf @ Vector((rr * math.cos(a), rr * math.sin(a), zz)))
            rings.append(ring)
        return self.skin(name, mat, rings, grain or xf.to_3x3() @ Vector((0, 0, 1)), crease=crease, paint=paint)

    def tube(self, name, mat, path, radius, segs=10, closed=False, section=None, up=None, twist=0.0, crease=40.0):
        """Sweep a round (or ``section``) outline along ``path``; ``radius`` may vary by point."""
        pts = [Vector(p) for p in path]
        n = len(pts)
        tan = []
        for k in range(n):
            a, b = pts[(k - 1) % n if closed else max(k - 1, 0)], pts[(k + 1) % n if closed else min(k + 1, n - 1)]
            tan.append((b - a).normalized())
        ref = Vector(up) if up else (Vector((0, 0, 1)) if abs(tan[0].z) < 0.9 else Vector((1, 0, 0)))
        rings = []
        for k, (p, t) in enumerate(zip(pts, tan)):
            ref = (Vector(up) if up else ref) - t * (Vector(up) if up else ref).dot(t)
            ref.normalize()
            side = t.cross(ref)
            r = radius[k] if isinstance(radius, (list, tuple)) else radius
            sec = section or [(math.cos(math.tau * i / segs), math.sin(math.tau * i / segs)) for i in range(segs)]
            c, s = math.cos(twist * k), math.sin(twist * k)
            rings.append([p + ref * (r * (x * c - y * s)) + side * (r * (x * s + y * c)) for x, y in sec])
        return self.skin(name, mat, rings, pts[-1] - pts[0] if not closed else (0, 0, 1), closed=closed, crease=crease)

    def finish(self, name):
        """Normals, creases, UVs and face attributes; returns the linked object."""
        bm = self.bm
        try:
            if self.broken == "stray_vert":
                bm.verts.new((0.0, 0.0, 0.1))
            triangulate_ngons(bm)
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            for f in bm.faces:
                f.smooth = True
            for e in bm.edges:
                if len(e.link_faces) == 2:
                    e.smooth = e.calc_face_angle(0.0) <= math.radians(self.crease[e.link_faces[0][self.part] - 1])
            pack_uvs(bm, {"uv": self.uv, "isl": self.isl})
            decal = bm.loops.layers.uv.new("Paint")
            tone = bm.faces.layers.float.new("Tone")
            grain = bm.faces.layers.float_vector.new("GrainDir")
            for f in bm.faces:
                k = f[self.part]
                f[tone] = frac(k * 0.6180339887 + 0.17)
                g = self.grain[k - 1]
                if self.broken == "cross_grain" and k == 1:
                    g = g.orthogonal().normalized()
                f[grain] = g
                rule = self.paint.get(k)
                hit = rule and f.normal.dot(Vector(rule[1])) > 0.5
                for loop in f.loops:
                    loop[decal].uv = rule[0](loop.vert.co) if hit else (-1.0, -1.0)
            bm.faces.layers.int.remove(bm.faces.layers.int["UVIsland"])
            me = bpy.data.meshes.new(name)
            bm.to_mesh(me)
            me.uv_layers.active = me.uv_layers["UVMap"]
        finally:
            bm.free()
        ob = bpy.data.objects.new(name, me)
        bpy.context.collection.objects.link(ob)
        return ob


def frac(x):
    return x - math.floor(x)


def place(at=(0, 0, 0), axis=(0, 0, 1), turn=0.0):
    """Matrix that stands local Z along ``axis`` at ``at``."""
    q = Vector((0, 0, 1)).rotation_difference(Vector(axis))
    return Matrix.Translation(at) @ q.to_matrix().to_4x4() @ Matrix.Rotation(turn, 4, "Z")


def smooth_path(ctrl, per=6, closed=False):
    """Catmull-Rom through the control points."""
    p = [Vector(c) for c in ctrl]
    n = len(p)
    out = []
    for k in range(n if closed else n - 1):
        if closed:
            a, b, c, d = p[k - 1], p[k], p[(k + 1) % n], p[(k + 2) % n]
        else:
            b, c = p[k], p[k + 1]
            a = p[k - 1] if k else b * 2 - c
            d = p[k + 2] if k + 2 < n else c * 2 - b
        for i in range(per):
            t = i / per
            out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                              + (3 * b - a - 3 * c + d) * t ** 3))
    return out if closed else out + [p[-1]]


def fail(msg, code):
    print(f"FAIL[{code}]: {msg}", file=sys.stderr)
    return code


def triangle_count(mesh):
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)


def evaluated_triangle_count(obj):
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    try:
        mesh.calc_loop_triangles()
        return len(mesh.loop_triangles)
    finally:
        ev.to_mesh_clear()


def pack_uvs(bm, ctx, margin=0.06):
    """One grid cell per UV island: strip islands by their layer tag, else a face each."""
    uv, isl = ctx["uv"], ctx["isl"]
    bm.faces.index_update()
    islands, order = {}, []
    for face in bm.faces:
        key = ("s", face[isl]) if face[isl] else ("f", face.index)
        if key not in islands:
            islands[key] = []
            order.append(key)
        islands[key].append(face)
    cols = max(1, math.ceil(math.sqrt(len(order))))
    rows = max(1, math.ceil(len(order) / cols))
    cw, ch = 1.0 / cols, 1.0 / rows
    pu, pv = margin * cw * 0.5, margin * ch * 0.5
    for idx, key in enumerate(order):
        faces = islands[key]
        coords = {}
        for face in faces:
            if face[isl]:
                coords[face.index] = [tuple(loop[uv].uv) for loop in face.loops]
                continue
            nrm = face.normal
            ax, ay, az = abs(nrm.x), abs(nrm.y), abs(nrm.z)
            pts = []
            for loop in face.loops:
                co = loop.vert.co
                if az >= ax and az >= ay:
                    pts.append((co.x, co.y))
                elif ax >= ay:
                    pts.append((co.y, co.z))
                else:
                    pts.append((co.x, co.z))
            coords[face.index] = pts
        allc = [c for cs in coords.values() for c in cs]
        minx, maxx = min(c[0] for c in allc), max(c[0] for c in allc)
        miny, maxy = min(c[1] for c in allc), max(c[1] for c in allc)
        dx, dy = max(maxx - minx, 1e-8), max(maxy - miny, 1e-8)
        ou, ov = (idx % cols) * cw + pu, (idx // cols) * ch + pv
        for face in faces:
            for loop, (x, y) in zip(face.loops, coords[face.index]):
                loop[uv].uv = (ou + (x - minx) / dx * (cw - 2 * pu),
                               ov + (y - miny) / dy * (ch - 2 * pv))


def assign_slots(obj, mats):
    slots = obj.data.materials
    for i, mat in enumerate(mats):
        if i < len(slots):
            slots[i] = mat
        else:
            slots.append(mat)


def triangulate_ngons(bm):
    faces = [f for f in bm.faces if len(f.verts) > 4]
    if faces:
        bmesh.ops.triangulate(bm, faces=faces)


# --- surface ----------------------------------------------------------------


def new_material(name, color=(0.5, 0.5, 0.5), metallic=0.0, roughness=0.6):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1.0)
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = roughness
    return mat


def grapher(mat):
    """A node adder: ``add(kind, {input: value or socket}, **props)``."""
    nt = mat.node_tree

    def add(kind, inputs=(), **props):
        node = nt.nodes.new(kind)
        for k, v in props.items():
            setattr(node, k, v)
        for k, v in dict(inputs).items():
            if isinstance(v, bpy.types.NodeSocket):
                nt.links.new(v, node.inputs[k])
            else:
                node.inputs[k].default_value = v
        node.select = False                               # the bake writes to the selected image node only
        return node
    return add


def color_ramp(add, fac, stops):
    node = add("ShaderNodeValToRGB", {"Fac": fac})
    el = node.color_ramp.elements
    while len(el) < len(stops):
        el.new(0.5)
    for e, (pos, col) in zip(el, stops):
        e.position, e.color = pos, (*col, 1.0)
    return node.outputs["Color"]


def blend(add, fac, a, b, mode="MIX"):
    node = add("ShaderNodeMix", data_type="RGBA", blend_type=mode)
    nt = node.id_data
    for ident, v in (("Factor_Float", fac), ("A_Color", a), ("B_Color", b)):
        sock = next(s for s in node.inputs if s.identifier == ident)
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, sock)
        else:
            sock.default_value = v if ident == "Factor_Float" else (*v, 1.0)
    return next(s for s in node.outputs if s.identifier == "Result_Color")


def wood_material(name, dark, light, scale=1.0, rough=(0.45, 0.70), coat=0.0, wear=0.35, bump=0.25,
                  paint=None, ink=(0.02, 0.018, 0.016)):
    """Timber whose figure runs along each part's own GrainDir.

    Growth rings are bands of a stretched noise, pores a much finer one. Each
    part is cut from its own place in the tree (Tone), end grain is darker, and
    ``paint`` is a mask image laid on through the Paint UVs.
    """
    mat = new_material(name, light)
    add = grapher(mat)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    co = add("ShaderNodeTexCoord").outputs["Object"]
    d = add("ShaderNodeAttribute", attribute_name="GrainDir").outputs["Vector"]
    tone = add("ShaderNodeAttribute", attribute_name="Tone").outputs["Fac"]

    def vmath(op, x, y=None, **kw):
        node = add("ShaderNodeVectorMath", {0: x} if y is None else {0: x, 1: y}, operation=op)
        if "scale" in kw:
            if isinstance(kw["scale"], bpy.types.NodeSocket):
                nt.links.new(kw["scale"], node.inputs["Scale"])
            else:
                node.inputs["Scale"].default_value = kw["scale"]
        return node

    def fmath(op, x, y=0.0, z=0.0):
        return add("ShaderNodeMath", {0: x, 1: y, 2: z}, operation=op).outputs[0]

    along = vmath("DOT_PRODUCT", co, d).outputs["Value"]
    q = vmath("SUBTRACT", co, vmath("SCALE", d, scale=fmath("MULTIPLY", along, 0.965)).outputs[0]).outputs[0]
    seed = add("ShaderNodeTexWhiteNoise", {"W": tone}, noise_dimensions="1D").outputs["Color"]
    q = vmath("ADD", q, vmath("SCALE", seed, scale=7.0).outputs[0]).outputs[0]
    broad = add("ShaderNodeTexNoise", {"Vector": q, "Scale": 9.0 * scale, "Detail": 3.0, "Roughness": 0.5,
                                       "Distortion": 0.6}).outputs["Fac"]
    rings = fmath("MULTIPLY_ADD", fmath("SINE", fmath("MULTIPLY", broad, 90.0)), 0.5, 0.5)
    pores = add("ShaderNodeTexNoise", {"Vector": q, "Scale": 260.0 * scale, "Detail": 4.0, "Roughness": 0.65}).outputs["Fac"]
    fig = fmath("ADD", fmath("MULTIPLY", rings, 0.36), fmath("MULTIPLY_ADD", pores, 0.90, fmath("MULTIPLY", broad, 0.25)))
    mid = tuple((x + y) * 0.5 for x, y in zip(dark, light))
    col = color_ramp(add, fig, ((0.42, dark), (0.62, mid), (0.92, light)))
    # tone per part, dirt in broad patches, darker end grain
    gain = fmath("MULTIPLY_ADD", tone, 0.42, 0.74)
    col = vmath("SCALE", col, scale=gain).outputs[0]
    dirt = add("ShaderNodeTexNoise", {"Vector": co, "Scale": 5.5 * scale, "Detail": 6.0, "Roughness": 0.62}).outputs["Fac"]
    dirt = add("ShaderNodeMapRange", {"Value": dirt, "From Min": 0.48, "From Max": 0.75}).outputs[0]
    col = blend(add, fmath("MULTIPLY", dirt, wear), col, tuple(c * 0.35 for c in dark))
    nrm = add("ShaderNodeTexCoord").outputs["Normal"]
    end = fmath("ABSOLUTE", vmath("DOT_PRODUCT", nrm, d).outputs["Value"])
    end = add("ShaderNodeMapRange", {"Value": end, "From Min": 0.75, "From Max": 0.95}).outputs[0]
    col = blend(add, fmath("MULTIPLY", end, 0.45), col, tuple(c * 0.6 for c in dark))
    if paint is not None:
        uv = add("ShaderNodeUVMap", uv_map="Paint").outputs[0]
        img = add("ShaderNodeTexImage", {"Vector": uv}, image=paint, extension="CLIP", interpolation="Cubic")
        spray = add("ShaderNodeTexNoise", {"Vector": co, "Scale": 95.0, "Detail": 5.0}).outputs["Fac"]
        bite = add("ShaderNodeMapRange", {"Value": spray, "From Min": 0.30, "From Max": 0.50,
                                          "To Min": 0.45, "To Max": 0.95}).outputs[0]
        col = blend(add, fmath("MULTIPLY", img.outputs["Color"], bite), col, ink)
    nt.links.new(col, b.inputs["Base Color"])
    ro = add("ShaderNodeMapRange", {"Value": fig, "From Min": 0.3, "From Max": 0.9, "To Min": rough[1], "To Max": rough[0]})
    nt.links.new(ro.outputs[0], b.inputs["Roughness"])
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.25
    bp = add("ShaderNodeBump", {"Height": fig, "Strength": bump, "Distance": 0.0012}, name="TimberBump")
    nt.links.new(bp.outputs[0], b.inputs["Normal"])
    return mat


def mottled(name, dark, light, scale=30.0, metallic=0.0, rough=(0.4, 0.6), bump=0.0, spots=(0.35, 0.70)):
    """Two colors through a fine noise that also drives roughness: iron, brass, clay, leather."""
    mat = new_material(name, light, metallic)
    add = grapher(mat)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    co = add("ShaderNodeTexCoord").outputs["Object"]
    n = add("ShaderNodeTexNoise", {"Vector": co, "Scale": scale, "Detail": 8.0, "Roughness": 0.6}).outputs["Fac"]
    nt.links.new(color_ramp(add, n, ((spots[0], dark), (spots[1], light))), b.inputs["Base Color"])
    ro = add("ShaderNodeMapRange", {"Value": n, "From Min": 0.3, "From Max": 0.7, "To Min": rough[1], "To Max": rough[0]})
    nt.links.new(ro.outputs[0], b.inputs["Roughness"])
    if bump:
        bp = add("ShaderNodeBump", {"Height": n, "Strength": bump, "Distance": 0.001})
        nt.links.new(bp.outputs[0], b.inputs["Normal"])
    return mat


def text_mask(name, lines, width, height, stencil=0.0):
    """Lettering drawn into a mask image: (text, x, y, cap height) in 0..1 of the height.

    The glyphs come from Blender's own font as triangles and are filled here,
    so nothing is rendered. ``stencil`` cuts the bridges a stencil plate needs,
    as a share of the letter height.
    """
    buf = np.zeros((height, width), dtype=np.float32)
    for text, cx, cy, cap in lines:
        if not text:                                      # a rule: ``cap`` thick, nearly the full width
            half = max(1, int(cap * height * 0.5))
            buf[int(cy * height) - half:int(cy * height) + half, int(0.07 * width):int(0.93 * width)] = 1.0
            continue
        cu = bpy.data.curves.new(name, "FONT")
        cu.body, cu.align_x, cu.align_y, cu.resolution_u = text, "CENTER", "BOTTOM_BASELINE", 6
        cu.space_character = 1.12
        ob = bpy.data.objects.new(name, cu)
        me = ob.to_mesh()
        me.calc_loop_triangles()
        co = np.empty(len(me.vertices) * 3, dtype=np.float32)
        me.vertices.foreach_get("co", co)
        tri = np.empty(len(me.loop_triangles) * 3, dtype=np.int32)
        me.loop_triangles.foreach_get("vertices", tri)
        p = co.reshape(-1, 3)[:, :2]
        k = cap * height / (p[:, 1].max() - min(0.0, p[:, 1].min()))
        p = p * k + np.array((cx * height, (cy - cap * 0.5) * height))
        for a, b, c in p[tri.reshape(-1, 3)]:
            x0, y0 = np.maximum(np.floor(np.minimum(np.minimum(a, b), c)).astype(int), 0)
            x1, y1 = np.ceil(np.maximum(np.maximum(a, b), c)).astype(int) + 1
            yy, xx = np.mgrid[y0:min(y1, height), x0:min(x1, width)] + 0.5
            side = [(q[0] - r[0]) * (yy - r[1]) - (q[1] - r[1]) * (xx - r[0]) for r, q in ((a, b), (b, c), (c, a))]
            hit = np.all([s >= 0 for s in side], axis=0) | np.all([s <= 0 for s in side], axis=0)
            buf[y0:min(y1, height), x0:min(x1, width)][hit] = 1.0
        if stencil:
            mid = int(cy * height)
            half = max(1, int(stencil * cap * height * 0.5))
            x0, x1 = int(p[:, 0].min()), int(p[:, 0].max())
            buf[mid - half:mid + half, max(x0, 0):x1] = 0.0
        ob.to_mesh_clear()
        bpy.data.objects.remove(ob)
        bpy.data.curves.remove(cu)
    img = bpy.data.images.new(name, width, height, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(np.repeat(buf.ravel(), 4))
    img.pack()
    return img


# --- measurement ------------------------------------------------------------


def world_bbox(obj):
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs, ys, zs = [c.x for c in corners], [c.y for c in corners], [c.z for c in corners]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def uv_stats(mesh):
    uv = mesh.uv_layers.active
    if uv is None:
        return 0.0, 0.0, 1.0, 1.0, 0.0, 0
    data = uv.data
    us = [loop.uv[0] for loop in data]
    vs = [loop.uv[1] for loop in data]
    aabbs = []
    for poly in mesh.polygons:
        pu = [data[i].uv[0] for i in poly.loop_indices]
        pv = [data[i].uv[1] for i in poly.loop_indices]
        aabbs.append((min(pu), min(pv), max(pu), max(pv)))
    span = max(1e-6, max(a[2] - a[0] for a in aabbs), max(a[3] - a[1] for a in aabbs))
    buckets = {}
    for i, a in enumerate(aabbs):
        for c in range(int(a[0] // span), int(a[2] // span) + 1):
            for r in range(int(a[1] // span), int(a[3] // span) + 1):
                buckets.setdefault((c, r), []).append(i)
    overlap = 0.0
    seen = set()
    for members in buckets.values():
        for ii in range(len(members)):
            for jj in range(ii + 1, len(members)):
                i, j = members[ii], members[jj]
                key = (i, j) if i < j else (j, i)
                if key in seen:
                    continue
                seen.add(key)
                a, b = aabbs[i], aabbs[j]
                overlap += max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(
                    0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return min(us), min(vs), max(us), max(vs), overlap, len(aabbs)


def face_area(me, poly):
    idxs = poly.vertices
    v0 = me.vertices[idxs[0]].co
    area = 0.0
    for i in range(1, len(idxs) - 1):
        area += (me.vertices[idxs[i]].co - v0).cross(me.vertices[idxs[i + 1]].co - v0).length * 0.5
    return area


def hygiene_audit(me):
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
    return {"ngons": ngons, "loose_v": loose_v, "loose_e": loose_e,
            "nonman": nonman, "zero_area": zero_area, "doubles": doubles}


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
            cur = stack.pop()
            group.append(cur)
            for nxt in neighbors[cur]:
                if not seen[nxt]:
                    seen[nxt] = True
                    stack.append(nxt)
        groups.append(group)
    return groups


def zfight_pairs(me):
    """Coplanar face pairs from *different shells* (copied from showcase/grindstone)."""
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


def read_parts(me, names):
    """{part name: {pts, polys, mat, grain}} read back from the finished mesh."""
    npoly = len(me.polygons)
    ids = [0] * npoly
    me.attributes["Part"].data.foreach_get("value", ids)
    grain = [0.0] * (npoly * 3)
    me.attributes["GrainDir"].data.foreach_get("vector", grain)
    out = {}
    for p in me.polygons:
        name = names[ids[p.index] - 1]
        rec = out.setdefault(name, {"remap": {}, "pts": [], "polys": [], "mat": p.material_index,
                                    "grain": Vector(grain[p.index * 3:p.index * 3 + 3])})
        poly = []
        for i in p.vertices:
            if i not in rec["remap"]:
                rec["remap"][i] = len(rec["pts"])
                rec["pts"].append(me.vertices[i].co.copy())
            poly.append(rec["remap"][i])
        rec["polys"].append(poly)
    for rec in out.values():
        rec["lo"] = Vector([min(p[a] for p in rec["pts"]) for a in range(3)])
        rec["hi"] = Vector([max(p[a] for p in rec["pts"]) for a in range(3)])
        rec["mid"] = (rec["lo"] + rec["hi"]) * 0.5
    return out


def touching(parts, a, b):
    """True when the surfaces of two parts pass through each other."""
    for k in (a, b):
        if "tree" not in parts[k]:
            parts[k]["tree"] = BVHTree.FromPolygons(parts[k]["pts"], parts[k]["polys"])
    return bool(parts[a]["tree"].overlap(parts[b]["tree"]))


def named(parts, prefix):
    return sorted(k for k in parts if k.startswith(prefix))


def grain_errors(parts):
    """Wooden parts at least 1.6 times longer than wide whose grain is off their length."""
    bad, seen = [], 0
    for name, rec in parts.items():
        if rec["mat"] not in WOODS:
            continue
        co = np.array(rec["pts"])
        co = co - co.mean(axis=0)
        val, vec = np.linalg.eigh(co.T @ co)
        if val[2] < 1.6 ** 2 * val[1]:
            continue
        seen += 1
        if abs(float(np.dot(vec[:, 2], rec["grain"]))) < 0.97:
            bad.append(name)
    return bad, seen


def balance_margin(parts, group):
    """How far inside its own footprint a free-standing group's centre of mass falls (m)."""
    mass, moment, foot = 0.0, Vector(), []
    for name in (k for p in group for k in named(parts, p)):
        rec = parts[name]
        o = rec["mid"]
        vol, mom = 0.0, Vector()
        for poly in rec["polys"]:
            a = rec["pts"][poly[0]] - o
            for i in range(1, len(poly) - 1):
                b, c = rec["pts"][poly[i]] - o, rec["pts"][poly[i + 1]] - o
                v = a.dot(b.cross(c)) / 6.0
                vol += v
                mom += (a + b + c) * (v / 4.0)
        m = abs(vol) * DENSITY[rec["mat"]]
        mass += m
        moment += (o + (mom / vol if abs(vol) > 1e-12 else Vector())) * m
        foot += rec["pts"]
    com = moment / mass
    low = min(p.z for p in foot)
    foot = [Vector((p.x, p.y)) for p in foot if p.z < low + 0.003]
    ring = [foot[i] for i in convex_hull_2d(foot)]
    at, core = Vector((com.x, com.y)), sum(ring, Vector((0.0, 0.0))) / len(ring)
    margin = 1e9
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (b - a).length > 1e-6:
            side = Vector((a.y - b.y, b.x - a.x)).normalized()
            side = side if side.dot(core - a) > 0 else -side
            margin = min(margin, side.dot(at - a))
    return margin, mass


def square_wood_edges(me):
    """Edges between two wood faces that meet within 5 degrees of 90."""
    count = 0
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        for e in bm.edges:
            if (len(e.link_faces) == 2 and all(f.material_index in WOODS for f in e.link_faces)
                    and abs(e.calc_face_angle(0.0) - math.pi / 2.0) <= math.radians(5.0)):
                count += 1
    finally:
        bm.free()
    return count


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


def setup_bake_image(obj, target_mat, size):
    img = bpy.data.images.new("CrateNrm", size, size, alpha=True, float_buffer=False)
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
        type="NORMAL", use_selected_to_active=True, cage_extrusion=CAGE_EXTRUSION,
        use_cage=False, normal_space="TANGENT", margin=4,
        margin_type="ADJACENT_FACES", use_clear=True, target="IMAGE_TEXTURES",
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


def hull_collider(me, names, name):
    """One convex hull for each group in HULLS, joined in a single mesh."""
    parts = read_parts(me, names)
    bm = bmesh.new()
    try:
        for group in HULLS:
            vs = [bm.verts.new(p) for pre in group for k in named(parts, pre) for p in parts[k]["pts"]]
            ret = bmesh.ops.convex_hull(bm, input=vs)
            drop = {v for v in ret["geom_interior"] + ret["geom_unused"] if isinstance(v, bmesh.types.BMVert)}
            bmesh.ops.delete(bm, geom=[v for v in vs if v in drop], context="VERTS")
        bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(HULL_ANGLE), verts=list(bm.verts), edges=list(bm.edges))
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    col = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(col)
    return col


# --- the crate --------------------------------------------------------------


def wobble(k, amount):
    """Closed-form offset: no two boards sit at quite the same depth."""
    return amount * (2.0 * frac(k * 0.7548776662 + 0.31) - 1.0)


def bottle_profile(h):
    r, n = BOTTLE_R, 0.0145
    s = h / 0.300
    return [(0.022, 0.004), (r - 0.004, 0.0), (r - 0.001, 0.0012), (r, 0.004), (r, 0.10 * s), (r, 0.186 * s),
            (r * 0.985, 0.194 * s), (r * 0.93, 0.202 * s), (r * 0.82, 0.210 * s), (r * 0.66, 0.218 * s), (r * 0.52, 0.226 * s),
            (r * 0.43, 0.235 * s), (n + 0.0004, 0.246 * s), (n, 0.262 * s), (n, 0.288 * s), (n + 0.0016, 0.289 * s),
            (n + 0.0016, 0.297 * s), (n, h - 0.0012), (n - 0.002, h)]


def add_bottle(kit, name, at, h, turn, lean=(0.0, 0.0), segs=20):
    xf = place(at, (lean[0], lean[1], 1.0), turn)
    kit.lathe(f"Bottle{name}", GLASS_IDX, bottle_profile(h), xf, segs, crease=60.0)
    n, z = 0.0145, h

    def drips(k, r, zz, a):                               # the lower edge runs in tongues
        run = 0.0055 * math.sin(3 * a + turn) + 0.0040 * math.sin(7 * a + 2.1 * turn) + 0.0018 * math.sin(11 * a)
        return r, zz + (run if k < 3 else 0.0)
    kit.lathe(f"Wax{name}", WAX_IDX,
              [(n - 0.001, z - 0.036), (n + 0.0014, z - 0.0365), (n + 0.0024, z - 0.034), (n + 0.0020, z - 0.020),
               (n + 0.0022, z - 0.0125), (n + 0.0036, z - 0.0105), (n + 0.0036, z - 0.003), (n + 0.0024, z + 0.0004),
               (n - 0.001, z + 0.0016)], xf, segs, crease=60.0, shape=drips)
    return xf


def add_label(kit, name, xf, z0, z1, front, half=math.radians(52)):
    """A paper label curved round the bottle, with its lettering in the Paint UVs."""
    rings = []
    for i in range(17):
        a = front - half + 2 * half * i / 16
        rings.append([xf @ Vector((r * math.cos(a), r * math.sin(a), z))
                      for r, z in ((BOTTLE_R - 0.0004, z0), (BOTTLE_R + 0.0005, z0), (BOTTLE_R + 0.0005, z1), (BOTTLE_R - 0.0004, z1))])
    inv = xf.inverted()

    def uv(co):
        p = inv @ co
        return ((math.atan2(p.y, p.x) - front + math.pi) % math.tau - math.pi + half) / (2 * half), (p.z - z0) / (z1 - z0)
    face = xf.to_3x3() @ Vector((math.cos(front), math.sin(front), 0.0))
    kit.skin(f"Label{name}", PAPER_IDX, rings, crease=30.0, paint=(uv, face))


def add_nail(kit, target, at, axis, k):
    """A round head seated in ``target``, very slightly off square."""
    ax = Vector(axis) + Vector((wobble(k, 0.05), wobble(k + 40, 0.05), wobble(k + 80, 0.05)))
    kit.lathe(f"Nail{k}@{target}", IRON_IDX, [(0.0016, -0.004), (0.0030, 0.0), (0.0034, 0.0005), (0.0030, 0.0012), (0.0014, 0.0017)],
              place(at, ax.normalized()), 9, crease=40.0)
    return k + 1


def add_straw(kit, rng, k, at, direction, length, sag):
    """One stalk: a thin three-sided tube with a bend in it."""
    d = Vector(direction).normalized()
    side = d.cross(Vector((0, 0, 1)))
    side = side.normalized() if side.length > 1e-3 else Vector((1, 0, 0))
    bend = side * rng.uniform(-0.35, 0.35) + Vector((0, 0, sag))
    pts = [Vector(at) + d * (length * t) + bend * (length * 1.6 * t * (1 - t)) for t in (0.0, 0.35, 0.7, 1.0)]
    r = rng.uniform(0.0007, 0.0012)
    if at[2] < 0.01:                                      # on the ground: every stalk at its own height
        pts = [Vector((p.x, p.y, max(p.z, r + 0.0002 + 0.0009 * frac(k * 0.618 + 0.3 * i)))) for i, p in enumerate(pts)]
    kit.tube(f"Stalk{k}", STRAW_IDX, pts, [r, r, r * 0.9, r * 0.6], 3, crease=180.0)


def build_mesh(name, broken=""):
    kit = Kit(broken)
    rng = random.Random(SEED)
    ix, iy = INNER
    xe, yo = ix / 2 + END_T, iy / 2 + SIDE_T              # outer face of the ends, of the sides
    board_z = [WALL_Z0 + BOARD_H / 2 + k * (BOARD_H + BOARD_GAP) for k in range(N_BOARDS)]
    nail = 0

    for k, (lo, hi) in enumerate(((-1, 1), (1, -1))):     # skids run front to back
        x = lo * (ix / 2 - 0.05)
        if broken == "shift_skids":
            x = 0.06 + 0.10 * k
        z0 = 0.004 if broken == "float_skid" and k else 0.0
        kit.board(f"Skid{k}", WOOD_IDX, (x, -yo + 0.004, (z0 + SKID_H) / 2), (x, yo - 0.004, (z0 + SKID_H) / 2), 0.045, SKID_H - z0, bevel=0.003)
    fw = (iy - 3 * 0.004) / 4
    for k in range(4):
        y = -iy / 2 + fw / 2 + k * (fw + 0.004)
        kit.board(f"Floor{k}", WOOD_IDX, (-ix / 2 - 0.004, y, SKID_H + FLOOR_T / 2 - BITE), (ix / 2 + 0.004, y, SKID_H + FLOOR_T / 2 - BITE + wobble(k, 0.0002)),
                  fw, FLOOR_T)
    for s, sx in (("L", -1), ("R", 1)):
        for k, z in enumerate(board_z):
            x = sx * (ix / 2 + END_T / 2 + wobble(k + 3, 0.0004))
            kit.board(f"End{s}{k}", WOOD_IDX, (x, -iy / 2 + wobble(k, 0.0004), z), (x, iy / 2 + wobble(k + 9, 0.0004), z), BOARD_H, END_T, up=(1, 0, 0))
        for c, sy in enumerate((-1, 1)):
            x, y = sx * (xe + CLEAT_T / 2 - BITE), sy * (yo - CLEAT_W / 2 - 0.0006)
            kit.board(f"Cleat{s}{c}", WOOD_IDX, (x, y, WALL_Z0 - 0.0014), (x, y, WALL_Z0 + WALL_H + 0.0011), CLEAT_W, CLEAT_T, up=(1, 0, 0), bevel=0.0025)
            for k, z in enumerate(board_z):
                nail = add_nail(kit, f"Cleat{s}{c}", (sx * (xe + CLEAT_T - BITE), y + wobble(nail, 0.004), z + wobble(nail + 5, 0.012)), (sx, 0, 0), nail)
        yc = yo - CLEAT_W                                 # rope from cleat to cleat, hanging clear of the boards
        loop = [(sx * (xe + 0.009), -yc - 0.018, 0.262), (sx * (xe + 0.0095), -yc + 0.004, 0.260), (sx * (xe + 0.020), -yc * 0.80, 0.236),
                (sx * (xe + 0.026), -yc * 0.42, 0.205), (sx * (xe + 0.027), 0.0, 0.196), (sx * (xe + 0.026), yc * 0.42, 0.205),
                (sx * (xe + 0.020), yc * 0.80, 0.236), (sx * (xe + 0.0095), yc - 0.004, 0.260), (sx * (xe + 0.009), yc + 0.018, 0.262)]
        lobes = [(1.0 + 0.16 * math.cos(3 * a), a) for a in (math.tau * i / 18 for i in range(18))]
        kit.tube(f"Rope{s}", ROPE_IDX, smooth_path(loop, 7), 0.0062, closed=False, twist=0.42,
                 section=[(r * math.cos(a), r * math.sin(a)) for r, a in lobes], crease=70.0)
    reach = xe - (END_T + 0.003 if broken == "short_sides" else 0.0004)

    def front_uv(co):
        return (co.x + xe) / (2 * xe), (co.z - WALL_Z0) / WALL_H
    for s, sy in (("F", -1), ("B", 1)):
        for k, z in enumerate(board_z):
            y = sy * (iy / 2 + SIDE_T / 2 - BITE + wobble(k + 6 * (sy > 0), 0.0006))
            kit.board(f"Side{s}{k}", WOOD_IDX, (-reach + wobble(k, 0.0003), y, z), (reach + wobble(k + 4, 0.0003), y, z), BOARD_H, SIDE_T, up=(0, 1, 0),
                      paint=(front_uv, (0, -1, 0)) if sy < 0 else None)
            for sx in (-1, 1):
                for dz in (-0.021, 0.021):
                    nail = add_nail(kit, f"Side{s}{k}", (sx * (xe - 0.009 + wobble(nail, 0.002)), sy * (iy / 2 + SIDE_T - BITE), z + dz + wobble(nail + 2, 0.004)),
                                    (0, sy, 0), nail)

    pitch = 0.072 if broken == "crowd_bottles" else PITCH
    h = BOTTLE_H + (0.020 if broken == "tall_bottles" else 0.0)
    stand = SKID_H + FLOOR_T - BITE - 0.0004
    for i in range(4):
        for j in range(3):
            if (i, j) != (3, 0):
                n = i * 3 + j
                add_bottle(kit, n, ((i - 1.5) * pitch + wobble(n, 0.002), (j - 1) * pitch + wobble(n + 7, 0.002), stand), h, n * 2.4,
                           (wobble(n + 2, 0.008), wobble(n + 5, 0.008)))
    kit.board("StrawBed", STRAW_IDX, (-ix / 2 + 0.002, 0, (stand + STRAW_Z) / 2 + 0.002), (ix / 2 - 0.002, 0, (stand + STRAW_Z) / 2 + 0.002),
              iy - 0.004, STRAW_Z - stand - 0.004)
    k = 0
    for _ in range(760):                                  # the top: stalks every way, heaped at the walls and in the empty place
        x, y = rng.uniform(-ix / 2 + 0.01, ix / 2 - 0.01), rng.uniform(-iy / 2 + 0.01, iy / 2 - 0.01)
        a = rng.uniform(0, math.tau)
        z = STRAW_Z + rng.uniform(-0.004, 0.022)
        ln = min(rng.uniform(0.035, 0.085), 0.9 * max(0.03, min(
            (ix / 2 - x * math.copysign(1, math.cos(a))) / max(abs(math.cos(a)), 1e-3),
            (iy / 2 - y * math.copysign(1, math.sin(a))) / max(abs(math.sin(a)), 1e-3))))
        add_straw(kit, rng, k, (x, y, z), (math.cos(a), math.sin(a), rng.uniform(-0.15, 0.22)), ln, rng.uniform(-0.10, 0.25))
        k += 1
    for _ in range(170):                                  # ends poking out between the boards
        gap = rng.randrange(N_BOARDS - 1)
        z = WALL_Z0 + (gap + 1) * BOARD_H + (gap + 0.5) * BOARD_GAP + rng.uniform(-0.002, 0.002)
        if z > STRAW_Z + 0.01:
            z -= BOARD_H + BOARD_GAP
        if rng.random() < 0.62:
            sy = -1 if rng.random() < 0.7 else 1
            at, out = (rng.uniform(-ix / 2 + 0.02, ix / 2 - 0.02), sy * (iy / 2 - 0.012), z), (rng.uniform(-1.6, 1.6), sy, rng.uniform(-0.05, 0.05))
        else:
            sx = -1 if rng.random() < 0.7 else 1
            at, out = (sx * (ix / 2 - 0.012), rng.uniform(-0.085, 0.085), z), (sx, rng.uniform(-1.4, 1.4), rng.uniform(-0.05, 0.05))
        add_straw(kit, rng, k, at, out, rng.uniform(0.028, 0.060), rng.uniform(-0.25, 0.0))
        k += 1
    for _ in range(46):                                   # and some on the ground
        a, r = rng.uniform(0, math.tau), rng.uniform(0.0, 0.10)
        at = (rng.uniform(-0.20, 0.40), -0.255 - r, 0.0016 + rng.uniform(0, 0.001))
        add_straw(kit, rng, k, at, (math.cos(a), math.sin(a), 0.0), rng.uniform(0.03, 0.07), 0.05)
        k += 1

    # The lid, right way up on its battens, and what was left on it.
    lid = Matrix.Translation(LID_AT) @ Matrix.Rotation(LID_TURN, 4, "Z")

    def at(x, y, z):
        return lid @ Vector((x, y, z))
    lw = (2 * yo - 2 * 0.004) / 3
    for b, sx in enumerate((-1, 1)):
        kit.board(f"Batten{b}", WOOD_IDX, at(sx * 0.125, -yo + 0.022, 0.0075), at(sx * 0.125, yo - 0.022, 0.0075), 0.036, 0.015, bevel=0.0025)
    for b in range(3):
        y = -yo + lw / 2 + b * (lw + 0.004)
        z = 0.015 + LID_T / 2 - BITE
        kit.board(f"LidBoard{b}", WOOD_IDX, at(-xe + wobble(b, 0.0015), y, z), at(xe + wobble(b + 3, 0.0015), y, z + wobble(b, 0.0003)), lw, LID_T)
        for sx in (-1, 1):
            for dy in (-0.028, 0.028):
                nail = add_nail(kit, f"LidBoard{b}", at(sx * 0.125 + wobble(nail, 0.006), y + dy, 0.015 + LID_T - BITE), (0, 0, 1), nail)
    xf = add_bottle(kit, "Out", at(0.075, 0.030, 0.015 + LID_T - BITE - 0.0006), BOTTLE_H, 1.0, segs=32)
    add_label(kit, "Out", xf, 0.062, 0.150, math.radians(-122.0) - 1.0)

    # A 380 mm crowbar of 16 mm hexagon steel, lying on its flats.
    bar = smooth_path([(-0.215, -0.335, 0.0075), (-0.13, -0.318, 0.0075), (-0.02, -0.296, 0.0075), (0.075, -0.277, 0.0075), (0.118, -0.272, 0.0075),
                       (0.146, -0.284, 0.0075), (0.152, -0.310, 0.0075), (0.143, -0.332, 0.0075)], 6)
    n = len(bar)
    flat = [0.0086 * min(1.0, 0.42 + 0.58 * min(t / 5.0, (n - 1 - t) / 6.0)) for t in range(n)]
    hexa = [(math.sin(math.radians(60 * i)), math.cos(math.radians(60 * i))) for i in range(6)]
    kit.tube("Crowbar", IRON_IDX, [(p.x, p.y, 0.866 * r) for p, r in zip(bar, flat)], flat, up=(0, 0, 1), section=hexa, crease=25.0)
    return kit.finish(name), kit.names


def joints(parts):
    out = []
    for k in range(N_BOARDS):
        out += [(f"Side{s}{k}", f"End{e}{k}") for s in "FB" for e in "LR"]
        out += [(f"End{e}{k}", f"Cleat{e}{c}") for e in "LR" for c in (0, 1)]
    out += [(f"Floor{k}", f"Skid{s}") for k in range(4) for s in (0, 1)]
    out += [(f"LidBoard{k}", f"Batten{b}") for k in range(3) for b in (0, 1)]
    out += [(f"Rope{e}", f"Cleat{e}{c}") for e in "LR" for c in (0, 1)]
    out += [(w, "Bottle" + w[3:]) for w in named(parts, "Wax")] + [("LabelOut", "BottleOut"), ("BottleOut", "LidBoard1")]
    return out + [(n, n.split("@")[1]) for n in named(parts, "Nail")]


def clearances(parts):
    bottles = [b for b in named(parts, "Bottle") if b != "BottleOut"]
    walls = named(parts, "Side") + named(parts, "End")
    return ([(a, b) for i, a in enumerate(bottles) for b in bottles[i + 1:]] + [(b, w) for b in bottles for w in walls]
            + [("Crowbar", b) for b in named(parts, "LidBoard") + named(parts, "Side")])


def real_sizes(parts):
    b = parts["BottleOut"]
    inside = [parts[k] for k in named(parts, "Wax") if k != "WaxOut"]
    room = min(parts[k]["hi"].z for k in ("SideF3", "SideB3", "EndL3", "EndR3")) - max(p["hi"].z for p in inside)
    return [("bottle_h", b["hi"].z - b["lo"].z, 0.289, 0.311), ("bottle_d", b["hi"].x - b["lo"].x, 0.0735, 0.0765),
            ("under_lid", room, 0.004, 0.030)]


def glass_material(name):
    """Dark green glass, full of wine: black through the middle, green at the edge."""
    mat = new_material(name, roughness=0.05)
    add = grapher(mat)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    face = add("ShaderNodeLayerWeight", {"Blend": 0.42}).outputs["Facing"]
    nt.links.new(color_ramp(add, face, ((0.05, (0.006, 0.012, 0.005)), (0.55, (0.020, 0.058, 0.018)), (1.0, (0.075, 0.170, 0.050)))),
                 b.inputs["Base Color"])
    b.inputs["Coat Weight"].default_value = 1.0
    b.inputs["Coat Roughness"].default_value = 0.03
    return mat


def paper_material(name, mask):
    mat = mottled(name, (0.60, 0.50, 0.33), (0.80, 0.73, 0.57), 40.0, rough=(0.8, 0.9))
    add = grapher(mat)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    img = add("ShaderNodeTexImage", {"Vector": add("ShaderNodeUVMap", uv_map="Paint").outputs[0]}, image=mask, extension="CLIP")
    nt.links.new(blend(add, img.outputs["Color"], b.inputs["Base Color"].links[0].from_socket, (0.17, 0.018, 0.014)), b.inputs["Base Color"])
    return mat


def straw_material(name):
    mat = new_material(name, roughness=0.6)
    add = grapher(mat)
    nt = mat.node_tree
    tone = add("ShaderNodeAttribute", attribute_name="Tone").outputs["Fac"]
    nt.links.new(color_ramp(add, tone, ((0.0, (0.30, 0.175, 0.050)), (0.5, (0.52, 0.34, 0.11)), (1.0, (0.72, 0.53, 0.22)))),
                 nt.nodes["Principled BSDF"].inputs["Base Color"])
    return mat


def prop_materials():
    aspect = 2 * (INNER[0] / 2 + END_T) / WALL_H
    row = [(BOARD_H / 2 + k * (BOARD_H + BOARD_GAP)) / WALL_H for k in range(N_BOARDS)]
    marks = text_mask("CrateStencil", [("PORT ROYAL", aspect / 2, row[2], 0.108), ("VIN ROUGE", aspect / 2, row[1], 0.090),
                                       ("No 17", aspect / 2, row[0], 0.090)], int(900 * aspect), 900, stencil=0.09)
    lab = 2 * math.radians(52) * BOTTLE_R / 0.088
    label = text_mask("CrateLabel", [("CHATEAU", lab / 2, 0.80, 0.085), ("Port Royal", lab / 2, 0.58, 0.125), ("1847", lab / 2, 0.34, 0.12),
                                     ("GRAND VIN", lab / 2, 0.14, 0.055), ("", 0, 0.94, 0.012), ("", 0, 0.055, 0.012), ("", 0, 0.225, 0.006)],
                      int(700 * lab), 700)
    return (wood_material("CrateWood", (0.20, 0.095, 0.036), (0.56, 0.35, 0.17), paint=marks),
            mottled("CrateIron", (0.030, 0.026, 0.024), (0.17, 0.155, 0.145), 60.0, metallic=0.85, rough=(0.38, 0.62), bump=0.3),
            glass_material("CrateGlass"), new_material("CrateWax", (0.33, 0.012, 0.010), 0.0, 0.30), straw_material("CrateStraw"),
            mottled("CrateRope", (0.17, 0.105, 0.045), (0.46, 0.33, 0.17), 160.0, rough=(0.8, 0.9), bump=0.5),
            paper_material("CratePaper", label))


def check(broken=""):
    """Build, run the pipeline, measure everything, and return the first broken budget."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    nothing = (None,) * 4
    low, names = build_mesh(f"{PIECE}Low", broken)
    high, _names = build_mesh(f"{PIECE}High", "" if broken == "stray_vert" else broken)
    mats = prop_materials()
    assign_slots(low, mats)
    assign_slots(high, mats)
    if broken == "lift_z":
        low.data.transform(Matrix.Translation((0, 0, 0.05)))
    bpy.context.view_layer.update()
    if len(low.data.polygons) < 6 or not low.data.uv_layers:
        return (fail("mesh did not build, or has no UV layer", 3),) + nothing

    base = triangle_count(low.data)
    slots = [s for s in low.data.materials if s is not None]
    counts = [0] * len(mats)
    for p in low.data.polygons:
        counts[p.material_index] += 1
    u0, v0, u1, v1, overlap, _n = uv_stats(low.data)
    bb = world_bbox(low)
    size = tuple(bb[k + 3] - bb[k] for k in range(3))

    img, tex = setup_bake_image(low, mats[WOOD_IDX], BAKE_RES)
    bake = bake_normal(high, low)
    lods = [make_lod(low, f"{PIECE}LOD{k + 1}", r, broken == "skip_decimate") for k, r in enumerate(LOD_TARGETS)]
    bpy.context.view_layer.update()
    ratios = [evaluated_triangle_count(o) / base for o in lods]
    collider = hull_collider(high.data, names, f"{PIECE}Collider")
    col_tris = triangle_count(collider.data)

    path = os.path.join(tempfile.gettempdir(), f"bdt_{PIECE.lower()}_{os.getpid()}.glb")
    export_unity(path, [low, collider])
    nbytes = os.path.getsize(path) if os.path.isfile(path) else 0
    if nbytes:
        os.remove(path)

    hyg = hygiene_audit(low.data)
    zf = zfight_pairs(low.data)
    parts = read_parts(low.data, names)
    loose = [(a, b) for a, b in joints(parts) if not touching(parts, a, b)]
    hits = [(a, b) for a, b in clearances(parts) if touching(parts, a, b)]
    feet = {k: parts[k]["lo"].z for pre in SUPPORTS for k in named(parts, pre)}
    sizes = real_sizes(parts)
    margins = [balance_margin(parts, g) for g in STANDING]
    grain_bad, grain_n = grain_errors(parts)
    square = square_wood_edges(low.data)

    print(f"blender={tuple(bpy.app.version)} broken={broken or None}")
    print(f"measured tris={base} lod={[round(r, 4) for r in ratios]} faces={counts} parts={len(parts)}")
    print(f"measured uv=({u0:.3f},{v0:.3f})-({u1:.3f},{v1:.3f}) overlap={overlap:.6f} bbox={tuple(round(s, 4) for s in size)} "
          f"zmin={bb[2]:.5f} collider={col_tris} bake={bake} export={nbytes}")
    print(f"measured hygiene={hyg} zfight={zf} joints={len(joints(parts))} loose={len(loose)} hits={len(hits)} "
          f"feet={len(feet)} grain={grain_n} square={square}")
    print("measured " + " ".join(f"{k}={v:.4f}" for k, v, _lo, _hi in sizes)
          + " balance=" + ",".join(f"{m:.3f}" for m, _ in margins) + " kg=" + ",".join(f"{k:.1f}" for _, k in margins))

    def no(msg, code):
        return (fail(msg, code),) + nothing
    if not TRIS[0] <= base <= TRIS[1]:
        return no(f"base tris {base} not in {TRIS}", 4)
    if len(slots) != len(mats) or len(set(slots)) != len(mats) or min(counts) == 0:
        return no(f"{len(set(slots))} materials of {len(mats)}, faces {counts}", 5)
    if min(u0, v0) < -1e-4 or max(u1, v1) > 1.0 + 1e-4:
        return no("UVs outside 0..1", 6)
    if overlap > 1e-5:
        return no(f"UV overlap {overlap:.6f}", 7)
    if any(abs(a - b) > BBOX_TOL for a, b in zip(size, OUTER_SIZE)):
        return no(f"bbox {tuple(round(s, 4) for s in size)} off {OUTER_SIZE}", 8)
    if any(not lo <= r <= hi for r, (lo, hi) in zip(ratios, LOD_BANDS)):
        return no(f"LOD ratios {ratios} outside {LOD_BANDS} (--skip-decimate is the designed fail)", 9)
    if col_tris > COLLIDER_TRIS_MAX:
        return no(f"collider tris {col_tris} > {COLLIDER_TRIS_MAX}", 11)
    if bake != {"FINISHED"} or not img.has_data:
        return no(f"bake failed: {bake}", 12)
    if nbytes <= 0:
        return no("export file missing or empty", 13)
    if any(hyg.values()) or zf:
        return no(f"hygiene {hyg} zfight={zf} (--stray-vert is the designed fail)", 15)
    if abs(bb[2]) > ZMIN_EPS or max(feet.values()) > SUPPORT_Z:
        high_foot = max(feet, key=feet.get)
        return no(f"zmin {bb[2]:.5f}, highest foot {high_foot} at {feet[high_foot]:.5f} "
                  f"({FAILS[16]} are the designed fails)", 16)
    if loose:
        return no(f"{len(loose)} joints do not meet, first {loose[0]} ({FAILS[17]} is the designed fail)", 17)
    if hits:
        return no(f"{len(hits)} parts run into each other, first {hits[0]} ({FAILS[18]} is the designed fail)", 18)
    off = [f"{k} {v:.4f} not in [{lo}, {hi}]" for k, v, lo, hi in sizes if not lo <= v <= hi]
    if off:
        return no(f"size: {'; '.join(off)} ({FAILS[19]} is the designed fail)", 19)
    if min(m for m, _ in margins) < BALANCE_MIN:
        return no(f"centre of mass only {min(m for m, _ in margins):.4f} m inside the feet, need {BALANCE_MIN} "
                  f"({FAILS[20]} is the designed fail)", 20)
    if grain_bad or not grain_n:
        return no(f"grain runs across {grain_bad[:4]} (--cross-grain is the designed fail)", 21)
    if square:
        return no(f"{square} unbevelled wood edges (--sharp-board is the designed fail)", 22)
    return 0, low, mats, tex, names


def wire_normal(mat, tex):
    nt = mat.node_tree
    nrm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex.outputs["Color"], nrm.inputs["Color"])
    bump = nt.nodes.get("TimberBump")
    target = bump.inputs["Normal"] if bump else nt.nodes["Principled BSDF"].inputs["Normal"]
    nt.links.new(nrm.outputs["Normal"], target)


def render_still(low, mats, tex, path, engine):
    scene = bpy.context.scene
    wire_normal(mats[WOOD_IDX], tex)
    for ob in list(scene.objects):
        if ob.type == "MESH" and ob != low:
            ob.hide_render = ob.hide_viewport = True
    low.rotation_euler.z = math.radians(SHOT["turn"])
    k = SHOT["scale"]                                     # the subject's size in metres: the lights scale with it

    me = bpy.data.meshes.new("Studio")
    me.from_pydata([(-60, -60, 0), (60, -60, 0), (60, 60, 0), (-60, 60, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(new_material("Studio", (0.03, 0.032, 0.037), 0.0, 0.7))
    floor, wall = bpy.data.objects.new("Floor", me), bpy.data.objects.new("Wall", me)
    wall.location, wall.rotation_euler = (0.0, 16.0 * k, 0.0), (math.pi / 2, 0.0, 0.0)
    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.021, 0.025, 1.0)
    scene.world = world
    for o in (floor, wall):
        scene.collection.objects.link(o)

    aim = Vector(SHOT["aim"])
    for name, at, watts, size, color in SHOT["lights"]:
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.size, ld.color = watts * k * k, size * k, color
        ob = bpy.data.objects.new(name, ld)
        ob.location = Vector(at) * k
        look = Vector((4.0 * k, 16.0 * k, 1.0 * k)) if name == "Wedge" else aim
        ob.rotation_euler = (look - ob.location).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(ob)
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens, cam_data.clip_start = SHOT["lens"], 0.01
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = SHOT["camera"]
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    gallery_framing.configure_still(scene, path, engine, cycles_samples=128)
    bpy.context.view_layer.update()

    code = gallery_framing.check_framing(scene, cam, hero=[low], elements=[low], stage=[floor, wall])
    if code:
        return code
    if gallery_asset_quality.check_asset_quality(scene, cam, [low], stage=[floor, wall]):
        return 23
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        return fail("render produced no file", 14)
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None)
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    group = p.add_mutually_exclusive_group()
    group.add_argument("--skip-decimate", action="store_true", help="LODs keep every triangle (exit 9)")
    group.add_argument("--stray-vert", action="store_true", help="a loose vertex (exit 15)")
    group.add_argument("--lift-z", action="store_true", help="the whole prop 5 cm off the ground (exit 16)")
    group.add_argument("--float-skid", action="store_true", help="one skid 4 mm short (exit 16)")
    group.add_argument("--short-sides", action="store_true", help="side boards that stop before the ends (exit 17)")
    group.add_argument("--crowd-bottles", action="store_true", help="bottles set 72 mm apart (exit 18)")
    group.add_argument("--tall-bottles", action="store_true", help="bottles too tall for the lid (exit 19)")
    group.add_argument("--shift-skids", action="store_true", help="both skids under one half (exit 20)")
    group.add_argument("--cross-grain", action="store_true", help="one board's grain runs across it (exit 21)")
    group.add_argument("--sharp-board", action="store_true", help="one board without bevels (exit 22)")
    args = p.parse_args(argv)
    broken = next((k for k, on in vars(args).items() if on is True), "")

    code, low, mats, tex, _names = check(broken)
    if code:
        return code
    if args.output:
        code = render_still(low, mats, tex, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print(f"{PIECE} OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        traceback.print_exc()
        print(f"FATAL: {e}", file=sys.stderr)
        sys.exit(1)
