"""Game-ready well bucket — a showcase piece, not an example.

An oak well bucket full of water: sixteen tapered staves, two of them left tall
as ears for the iron bail, three riveted hoops, a boarded bottom set into the
staves, a copper dipper hooked over the rim and a coil of rope on the ground.
Every part is a closed shell carried through UVs, a normal bake, an LOD chain,
a collider and a Unity glTF export.

Budgets are declared below and recomputed from the finished mesh. The ones that
matter for a bucket: every hoop grips every stave, the bottom sits in all of
them, the bail passes through both ears, and it holds what a bucket holds.

    blender --background --python wooden_bucket.py --
    blender --background --python wooden_bucket.py -- --loose-hoops
    blender --background --python wooden_bucket.py -- --output bucket.png --engine cycles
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

PIECE = "Bucket"

# Metres. An iron bound oak well bucket is 13 inches across and 11 inches high.
R_TOP, R_FOOT, HEIGHT, STAVE_T = 0.166, 0.143, 0.280, 0.0155
N_STAVES, EAR = 16, 0.062                                 # staves 0 and 8 stand this much above the rim
HOOPS = ((0.037, 0.026), (0.128, 0.022), (0.234, 0.027))   # height of the middle, width
HOOP_T, HOOP_BITE = 0.0020, 0.0010
FLOOR_Z, FLOOR_T, N_FLOOR = 0.022, 0.016, 4
WATER_Z = 0.222
PIVOT_Z, BAIL_LEAN = 0.312, math.radians(9.0)
LADLE_A, LADLE_R = math.radians(-118.0), 0.040
COIL_AT, ROPE_R = (0.335, -0.030), 0.0078

TRIS = (41500, 44500)
OUTER_SIZE = (0.6552, 0.4177, 0.4991)
BBOX_TOL = 0.006
LOD_TARGETS = (0.50, 0.22)
LOD_BANDS = ((0.32, 0.62), (0.10, 0.35))
HULL_ANGLE = 24.0
COLLIDER_TRIS_MAX = 500
BAKE_RES = 1024
CAGE_EXTRUSION = 0.001
ZMIN_EPS = 1e-4
SUPPORT_Z = 1e-3
BALANCE_MIN = 0.12
DOUBLES_EPS = 1e-6
AREA_EPS = 1e-12
COPLANAR_NORMAL_EPS = 1e-4
COPLANAR_PLANE_EPS = 2e-5
COPLANAR_CENTRE_MAX = 0.004

WOOD_IDX, IRON_IDX, WATER_IDX, COPPER_IDX, ROPE_IDX, GRIP_IDX, LEAF_IDX = range(7)
WOODS = (WOOD_IDX, GRIP_IDX)
DENSITY = {WOOD_IDX: 700, IRON_IDX: 7800, WATER_IDX: 1000, COPPER_IDX: 8900, ROPE_IDX: 600, GRIP_IDX: 690, LEAF_IDX: 400}
SUPPORTS = ("Stave", "Rope")
STANDING = (("Stave", "Floor", "Hoop", "Water", "Leaf", "EarPlate", "Bail", "Grip", "Ladle"),)
HULLS = (("Stave",), ("Bail", "Grip"), ("LadleBowl",), ("Rope",))
FAILS = {16: "--lift-z and --short-stave", 17: "--loose-hoops", 18: "--push-ladle", 19: "--high-floor", 20: "--pointed-foot"}
SHOT = {
    "turn": 0.0, "scale": 0.8, "lens": 51.0, "camera": (-0.50, -1.46, 0.92), "aim": (0.135, -0.02, 0.195),
    "lights": (("Key", (-2.1, -1.3, 1.9), 105, 0.6, (1.0, 0.94, 0.85)), ("Fill", (2.0, -2.0, 1.0), 13, 2.0, (0.74, 0.85, 1.0)),
               ("Rim", (1.5, 2.0, 1.9), 95, 0.8, (0.70, 0.83, 1.0)), ("Wedge", (2.6, 9.0, 0.6), 130, 1.2, (1.0, 0.62, 0.32))),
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

    def prism(self, name, mat, outline, xf, depth, bevel=0.002, corner=None, grain=(0, 0, 1), crease=20.0, paint=None):
        """A flat plate: ``outline`` in local XY with its corners cut, ``depth`` along local Z, both rims bevelled."""
        pts = [Vector(p) for p in outline]
        cut = []
        for a, b, c in zip(pts[-1:] + pts[:-1], pts, pts[1:] + pts[:1]):
            u, v = a - b, c - b
            if corner and u.angle(v, math.pi) < math.radians(130.0):
                cut += [b + u.normalized() * corner, b + v.normalized() * corner]
            else:
                cut.append(b)
        turn = sum(a.cross(b) for a, b in zip(cut, cut[1:] + cut[:1]))
        inward = []                                       # mitred inward offset of each corner
        for a, b, c in zip(cut[-1:] + cut[:-1], cut, cut[1:] + cut[:1]):
            u, v = (b - a).normalized(), (c - b).normalized()
            m, n = Vector((-u.y, u.x)), Vector((-v.y, v.x))
            inward.append((m + n) / max(1.0 + m.dot(n), 0.2) * math.copysign(1.0, turn))
        rings = []
        for z, inset in ((0.0, bevel), (bevel, 0.0), (depth - bevel, 0.0), (depth, bevel)) if bevel else ((0.0, 0.0), (depth, 0.0)):
            ring = [p + d * inset for p, d in zip(cut, inward)]
            rings.append([xf @ Vector((p.x, p.y, z)) for p in ring])
        return self.skin(name, mat, rings, xf.to_3x3() @ Vector(grain), crease=crease, paint=paint)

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
    """Wooden parts at least twice as long as wide whose grain is off their length."""
    bad, seen = [], 0
    for name, rec in parts.items():
        if rec["mat"] not in WOODS:
            continue
        co = np.array(rec["pts"])
        co = co - co.mean(axis=0)
        val, vec = np.linalg.eigh(co.T @ co)
        if val[2] < 2.0 ** 2 * val[1]:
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
    img = bpy.data.images.new("BucketNrm", size, size, alpha=True, float_buffer=False)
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


# --- the bucket -------------------------------------------------------------


def radius(z):
    """Outside radius of the staves at height z."""
    return R_FOOT + (R_TOP - R_FOOT) * z / HEIGHT


def stave_spans():
    """(start, end) angle of each stave: uneven widths, the same on both halves so the ears face each other."""
    w = [1.0 + 0.5 * (frac((k % 8) * 0.6180339887 + 0.2) - 0.5) for k in range(N_STAVES)]
    total = sum(w)
    a = -math.tau * w[0] / total / 2
    out = []
    for x in w:
        out.append((a, a + math.tau * x / total))
        a = out[-1][1]
    return out


def stave_at(angle):
    for k, (a, b) in enumerate(stave_spans()):
        if (angle - a) % math.tau < b - a:
            return f"Stave{k:02d}"
    return "Stave00"


def polar(r, a, z):
    return Vector((r * math.cos(a), r * math.sin(a), z))


def add_staves(kit, broken):
    for k, (a0, a1) in enumerate(stave_spans()):
        am = (a0 + a1) / 2
        tip = HEIGHT + 0.0012 * (2 * frac(k * 0.7548776662) - 1)
        foot = 0.003 if broken == "short_stave" and k == 5 else 0.0
        stations = [(foot, 0.0015, 1.0), (foot + 0.0015, 0.0, 1.0), (0.020, 0.0, 1.0), (0.10, 0.0, 1.0), (0.19, 0.0, 1.0)]
        if k % 8:
            stations += [(tip - 0.0025, 0.0, 1.0), (tip, 0.0025, 1.0)]
        else:                                             # an ear: runs on past the rim, its corners cut off
            stations += [(HEIGHT + 0.022, 0.0, 1.0), (HEIGHT + EAR - 0.016, 0.0, 0.92), (HEIGHT + EAR - 0.0025, 0.0, 0.62), (HEIGHT + EAR, 0.0025, 0.58)]
        rings = []
        for z, cut, wide in stations:
            ro = radius(z) - cut
            if broken == "pointed_foot" and z < 0.02:
                ro = 0.060 - cut
            ri = ro - STAVE_T + 2 * cut
            h = (a1 - a0) / 2 * wide - (0.0003 + cut * 0.7) / ro
            b = 0.0012 / ro
            sec = [(-h, ri + 0.0015), (-h, ro - 0.0011), (-h + b, ro), (0.0, ro), (h - b, ro), (h, ro - 0.0011),
                   (h, ri + 0.0015), (h - b, ri), (0.0, ri), (-h + b, ri)]
            rings.append([polar(r, am + a, z) for a, r in sec])
        kit.skin(f"Stave{k:02d}", WOOD_IDX, rings, (0, 0, 1), crease=20.0)


def rivet(kit, name, at, axis):
    kit.lathe(name, IRON_IDX, [(0.0030, -0.0006), (0.0046, 0.0), (0.0048, 0.0006), (0.0039, 0.0019), (0.0019, 0.0026)], place(at, axis), 12, crease=60.0)


def add_hoops(kit, loose):
    seg, n = 96, 0
    for j, (z0, w) in enumerate(HOOPS):
        rings = []
        for i in range(seg):
            ring = []
            for dz, dr in ((-w / 2 + 0.0007, HOOP_T), (w / 2 - 0.0007, HOOP_T), (w / 2, HOOP_T - 0.0007), (w / 2, 0.0), (-w / 2, 0.0), (-w / 2, HOOP_T - 0.0007)):
                ring.append(polar(radius(z0 + dz) - HOOP_BITE + loose + dr, math.tau * i / seg, z0 + dz))
            rings.append(ring)
        kit.skin(f"Hoop{j}", IRON_IDX, rings, closed=True, crease=35.0)
        for d in (-0.017, 0.017):                         # where the strip laps and is riveted
            a = math.radians(-82 - 9 * j) + d / radius(z0)
            for dz in (-w * 0.2, w * 0.2):
                rivet(kit, f"Rivet{n}@Hoop{j}", polar(radius(z0 + dz) - HOOP_BITE + loose + HOOP_T - 0.0003, a, z0 + dz), polar(1, a, -0.08))
                n += 1


def slab(r, y0, y1, n=9):
    """The slice of a disc between two lines: right edge up, left edge down."""
    b = 0.002
    lo, hi = max(y0, -r + 1e-4), min(y1, r - 1e-4)
    right = []
    for i in range(n + 1):
        y = lo + b * (y0 > -r) + (hi - lo - b * (y0 > -r) - b * (y1 < r)) * i / n
        right.append(Vector((math.sqrt(max(r * r - y * y, 1e-8)), y)))
    if y0 > -r:
        right.insert(0, Vector((right[0].x - b * 0.7, y0)))
    if y1 < r:
        right.append(Vector((right[-1].x - b * 0.8, y1)))
    return right + [Vector((-p.x, p.y)) for p in reversed(right)]


def add_floor(kit, z, broken):
    r = radius(z) - STAVE_T + 0.004
    h = 2 * r / N_FLOOR
    for k in range(N_FLOOR):
        y0, y1 = -r + k * h, -r + (k + 1) * h
        y0, y1 = (y0 - 1 if k == 0 else y0 + 0.0003), (y1 + 1 if k == N_FLOOR - 1 else y1 - 0.0003)
        kit.prism(f"Floor{k}", WOOD_IDX, slab(r, y0, y1), Matrix.Translation((0, 0, z + 0.0004 * frac(k * 0.618))), FLOOR_T,
                  bevel=None if broken == "sharp_board" and k == 0 else 0.0018, grain=(1, 0, 0))


def add_water(kit, floor_z):
    def ripple(k, r, z, a):                               # rings spreading from a drip off the middle
        if k < 3:
            return r, z
        d = math.hypot(r * math.cos(a) - 0.030, r * math.sin(a) + 0.035)
        return r, z + 0.0011 * math.cos(d * 330.0) * math.exp(-d * 17.0)
    rim = radius(WATER_Z) - STAVE_T + 0.0012
    low = floor_z + FLOOR_T - 0.001
    prof = [(0.05, low), (radius(low) - STAVE_T + 0.0012, low), (rim, WATER_Z - 0.0005)] + [(rim * (1.0 - i / 34.0), WATER_Z) for i in range(1, 34)]
    kit.lathe("Water", WATER_IDX, prof, segs=72, crease=60.0, shape=ripple)
    leaf = [(-0.024, 0.0), (-0.017, 0.0075), (-0.006, 0.0112), (0.006, 0.0098), (0.016, 0.0055), (0.026, 0.0),
            (0.016, -0.0055), (0.006, -0.0098), (-0.006, -0.0112), (-0.017, -0.0075)]
    xf = Matrix.Translation((-0.052, 0.030, WATER_Z - 0.0006)) @ Matrix.Rotation(0.7, 4, "Z") @ Matrix.Rotation(0.03, 4, "X")
    kit.prism("LeafBlade", LEAF_IDX, leaf, xf, 0.0014, bevel=0.0004, grain=(1, 0, 0))
    kit.tube("LeafStem", LEAF_IDX, [xf @ Vector(p) for p in ((-0.046, 0.006, 0.004), (-0.036, 0.002, 0.0022), (-0.024, 0, 0.0014), (0.0, 0, 0.0015), (0.022, 0, 0.0012))],
             [0.0010, 0.0009, 0.0008, 0.0007, 0.0003], 6, crease=80.0)


def add_bail(kit):
    slope = math.atan2(R_TOP - R_FOOT, HEIGHT)
    for e, side in enumerate((-1, 1)):
        xf = Matrix.Translation((side * (radius(PIVOT_Z) - 0.0006), 0, PIVOT_Z)) @ Matrix.Rotation(side * (math.pi / 2 + slope), 4, "Y")
        plate = [Vector((x * side, y)) for x, y in ((-0.026, -0.009), (-0.012, -0.012), (0.006, -0.0135), (0.030, -0.0115), (0.040, -0.006), (0.040, 0.006),
                                                       (0.030, 0.0115), (0.006, 0.0135), (-0.012, 0.012), (-0.026, 0.009))]
        kit.prism(f"EarPlate{e}", IRON_IDX, plate, xf, 0.0026, bevel=0.0007)
        rivet(kit, f"Rivet9{e}@EarPlate{e}", xf @ Vector((side * 0.030, 0, 0.0024)), xf.to_3x3() @ Vector((0, 0, 1)))
        rivet(kit, f"Rivet8{e}@EarPlate{e}", xf @ Vector((side * -0.017, 0, 0.0024)), xf.to_3x3() @ Vector((0, 0, 1)))
    # one iron rod: hooked up inside one ear, out through it, over the top and back in through the other
    out = radius(PIVOT_Z) + 0.016
    half = [(out - 0.041, 0.024), (out - 0.0405, 0.010), (out - 0.035, 0.002), (out - 0.026, 0.0), (out - 0.010, 0.0), (out - 0.002, 0.004), (out, 0.014)]
    arch = [(out * math.cos(t) ** 0.85, 0.014 + 0.160 * math.sin(t) ** 0.9) for t in (math.radians(d) for d in (12, 24, 36, 48, 60, 70))]
    side = half + arch
    ctrl = [(x, z) for x, z in side] + [(0.028, 0.1745), (0.0, 0.1745), (-0.028, 0.1745)] + [(-x, z) for x, z in reversed(side)]
    turn = Matrix.Translation((0, 0, PIVOT_Z)) @ Matrix.Rotation(-BAIL_LEAN, 4, "X")
    path = [turn @ Vector((p.x, 0, p.y)) for p in smooth_path([(x, z, 0) for x, z in ctrl], 5)]
    kit.tube("Bail", IRON_IDX, path, 0.0042, 12, crease=60.0, up=(0, 1, 0))
    grip = [(0.0070, 0.0), (0.0105, 0.0012), (0.0125, 0.006), (0.0118, 0.012), (0.0108, 0.0145), (0.0122, 0.018), (0.0140, 0.032), (0.0148, 0.050)]
    kit.lathe("Grip", GRIP_IDX, grip + [(r, 0.104 - z) for r, z in reversed(grip[:-1])], turn @ place((-0.052, 0, 0.1745), (1, 0, 0)), 24, crease=40.0)


def add_ladle(kit, inward):
    """A copper dipper hooked over the rim, its bowl hanging outside."""
    lean = Vector((math.cos(LADLE_A), math.sin(LADLE_A), 0))
    r_hang = radius(HEIGHT) + 0.0045 - inward
    bowl = LADLE_R
    at = lean * (r_hang + LADLE_R + 0.0006) + Vector((0, 0, 0.104))
    t = 0.0013
    prof = [(0.010, -bowl * 0.80)] + [(bowl * math.sin(a), -bowl * 0.80 * math.cos(a)) for a in (math.radians(d) for d in (24, 36, 48, 60, 72, 82, 90))]
    prof += [(bowl, 0.008), (bowl + 0.0012, 0.0092), (bowl + 0.0010, 0.0106), (bowl - t, 0.0106), (bowl - t, 0.0)]
    prof += [((bowl - t) * math.sin(a), -(bowl * 0.80 - t) * math.cos(a)) for a in (math.radians(d) for d in (80, 68, 56, 44, 32, 20, 10))]
    kit.lathe("LadleBowl", COPPER_IDX, prof, Matrix.Translation(at), 40, crease=50.0)
    z0 = at.z
    ctrl = [(r_hang - 0.0004, z0 - 0.012), (r_hang, z0 + 0.004), (r_hang, z0 + 0.050), (r_hang, z0 + 0.110), (r_hang, HEIGHT - 0.012), (r_hang - 0.0015, HEIGHT + 0.0025),
            (r_hang - 0.0085, HEIGHT + 0.0068), (r_hang - 0.0180, HEIGHT + 0.0060), (r_hang - 0.0250, HEIGHT - 0.003), (r_hang - 0.0278, HEIGHT - 0.022), (r_hang - 0.0278, HEIGHT - 0.030)]
    path = [lean * p.x + Vector((0, 0, p.y)) for p in smooth_path([(r, z, 0) for r, z in ctrl], 6)]
    m = len(path)
    flat = [(0.24 * math.cos(a), math.sin(a)) for a in (math.tau * i / 14 for i in range(14))]
    wide = [0.0088 - 0.0040 * min(1.0, i / (m * 0.45)) + 0.0010 * (i > m * 0.55) for i in range(m)]
    kit.tube("LadleHandle", COPPER_IDX, path, wide, section=flat, up=lean, crease=60.0)
    for i, dz in enumerate((-0.0035, 0.0055)):            # the bowl is riveted to the handle from inside
        kit.lathe(f"LadleRivet{i}", COPPER_IDX, [(0.0016, -0.0032), (0.0026, -0.0004), (0.0026, 0.0004), (0.0018, 0.0014), (0.0008, 0.0018)],
                  place(lean * (r_hang + 0.0018) + Vector((0, 0, z0 + dz)), lean), 10, crease=60.0)


def add_rope(kit):
    cx, cy = COIL_AT
    gap, r0 = ROPE_R * 2.06, 0.112
    path = [(cx - 0.215, cy - 0.215, ROPE_R), (cx - 0.150, cy - 0.205, ROPE_R), (cx - 0.075, cy - 0.170, ROPE_R)]
    a0 = math.radians(-90)
    n = 14
    for i in range(int(3.0 * n) + 1):                     # three turns in on the floor
        a = a0 + math.tau * i / n
        r = r0 + gap - gap * i / n
        path.append((cx + r * math.cos(a), cy + r * math.sin(a), ROPE_R))
    r1 = r0 + gap - 3.0 * gap
    for i in range(1, int(2.6 * n)):                      # and out again on top, lying in the grooves
        a = a0 + math.tau * i / n
        up = min(1.0, i / 4.0)
        path.append((cx + (r1 + gap * (i / n)) * math.cos(a), cy + (r1 + gap * (i / n)) * math.sin(a), ROPE_R + ROPE_R * 1.92 * up))
    pts = smooth_path(path, 11)

    def lay(a):                                           # three strands: a deep groove between each pair
        return 0.66 + 0.34 * abs(math.cos(1.5 * a)) ** 0.7
    strands = [(lay(a) * math.cos(a), lay(a) * math.sin(a)) for a in (math.tau * i / 12 for i in range(12))]
    low = min(p.z for p in pts)
    pts = [p + Vector((0, 0, ROPE_R - low)) for p in pts]
    kit.tube("Rope", ROPE_IDX, pts, ROPE_R, section=strands, twist=0.54, up=(0, 0, 1), crease=50.0)
    a, b = pts[0], pts[2]
    kit.lathe("RopeWhipping", GRIP_IDX, [(ROPE_R * 0.9, 0.0), (ROPE_R * 0.99, 0.001), (ROPE_R * 0.99, 0.013), (ROPE_R * 0.9, 0.014)], place(a + (b - a).normalized() * 0.004, b - a), 16)


def build_mesh(name, broken=""):
    kit = Kit(broken)
    z = 0.090 if broken == "high_floor" else FLOOR_Z
    add_floor(kit, z, broken)
    add_staves(kit, broken)
    add_hoops(kit, 0.003 if broken == "loose_hoops" else 0.0)
    add_water(kit, z)
    add_bail(kit)
    add_ladle(kit, 0.008 if broken == "push_ladle" else 0.0)
    add_rope(kit)
    return kit.finish(name), kit.names


def joints(parts):
    staves = named(parts, "Stave")
    out = [(h, s) for h in named(parts, "Hoop") for s in staves]
    for f in named(parts, "Floor"):                       # each bottom board sits in the staves at both ends
        for pick in (max, min):
            p = pick(parts[f]["pts"], key=lambda p: p.x)
            out.append((f, stave_at(math.atan2(p.y, p.x))))
    out += [("Water", s) for s in staves] + [("LeafBlade", "Water"), ("LeafStem", "LeafBlade"), ("Bail", "Grip")]
    for e, s in enumerate(("Stave08", "Stave00")):
        out += [(f"EarPlate{e}", s), ("Bail", s), ("Bail", f"EarPlate{e}")]
    out += [("LadleBowl", "LadleHandle"), ("LadleRivet0", "LadleBowl"), ("LadleRivet1", "LadleBowl"), ("RopeWhipping", "Rope")]
    return out + [(n, n.split("@")[1]) for n in named(parts, "Rivet")]


def clearances(parts):
    solid = named(parts, "Stave") + named(parts, "Hoop")
    out = [(a, s) for a in ("LadleBowl", "LadleHandle") for s in solid] + [("Rope", s) for s in solid + ["LadleBowl"]]
    return out + [("Bail", h) for h in named(parts, "Hoop") + ["Water", "LadleHandle"]]


def real_sizes(parts):
    """Width and height without the ears, and the litres it holds to the brim."""
    pts = np.array([p for k in named(parts, "Stave") if k not in ("Stave00", "Stave08") for p in parts[k]["pts"]])
    ground = float(pts[:, 2].min())
    r, z = np.hypot(pts[:, 0], pts[:, 1]), pts[:, 2] - ground
    levels = [0.10, 0.19]
    inner = np.polyfit(levels, [float(r[np.abs(z - v) < 6e-5].min()) for v in levels], 1)
    floor = max(p.z for k in named(parts, "Floor") for p in parts[k]["pts"]) - ground
    zs = np.linspace(floor, HEIGHT, 200)
    litres = float(np.mean(np.pi * np.polyval(inner, zs) ** 2) * (HEIGHT - floor) * 1000.0)
    return [("width", 2 * float(r.max()), 0.320, 0.340), ("height", float(z.max()), 0.270, 0.290), ("litres", litres, 14.0, 18.0)]


def prop_materials():
    water = new_material("BucketWater", (0.010, 0.014, 0.012), 0.0, 0.03)      # deep water: dark, all reflection
    water.node_tree.nodes["Principled BSDF"].inputs["IOR"].default_value = 1.333
    return (wood_material("BucketOak", (0.070, 0.034, 0.015), (0.300, 0.170, 0.080), scale=1.2, wear=0.65),
            mottled("BucketIron", (0.050, 0.034, 0.026), (0.19, 0.165, 0.150), 40.0, metallic=0.85, rough=(0.36, 0.62), bump=0.25), water,
            mottled("BucketCopper", (0.36, 0.115, 0.050), (0.78, 0.36, 0.20), 45.0, metallic=1.0, rough=(0.18, 0.36), bump=0.08),
            mottled("BucketRope", (0.27, 0.170, 0.080), (0.47, 0.325, 0.170), 420.0, rough=(0.7, 0.9), bump=0.5),
            wood_material("BucketAsh", (0.085, 0.035, 0.013), (0.30, 0.150, 0.062), scale=1.8, coat=0.2, wear=0.4),
            mottled("BucketLeaf", (0.30, 0.045, 0.006), (0.62, 0.190, 0.016), 60.0, rough=(0.6, 0.8), bump=0.2))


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
        look = Vector((3.6 * k, 16.0 * k, 1.6 * k)) if name == "Wedge" else aim
        ob.rotation_euler = (look - ob.location).to_track_quat("-Z", "Y").to_euler()
        ob.visible_camera = False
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
    group.add_argument("--short-stave", action="store_true", help="one stave 3 mm short of the ground (exit 16)")
    group.add_argument("--loose-hoops", action="store_true", help="hoops 3 mm too wide for the staves (exit 17)")
    group.add_argument("--push-ladle", action="store_true", help="the dipper pushed 8 mm into the hoops (exit 18)")
    group.add_argument("--high-floor", action="store_true", help="a bottom set 9 cm up, so it holds too little (exit 19)")
    group.add_argument("--pointed-foot", action="store_true", help="staves drawn in to a narrow foot (exit 20)")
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
