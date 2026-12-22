"""Game-ready orchard ladder — a showcase piece, not an example.

A three-legged fruit picker's ladder at apple harvest: two rails that spread
towards the ground, turned rungs driven through them, and a single back leg
hung on an iron bolt so it can be set in among the branches. A half bushel
splint basket of apples stands in front of it, and the picker's straw hat has
been left on top.

Budgets are declared below and recomputed from the finished mesh. The ones that
matter for a ladder: every rung comes through both rails, the rungs are one
foot apart, all three feet stand on the ground and it cannot tip.

    blender --background --python wooden_ladder.py --
    blender --background --python wooden_ladder.py -- --short-rungs
    blender --background --python wooden_ladder.py -- --output ladder.png --engine cycles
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

PIECE = "Ladder"

# Metres. A six foot tripod orchard ladder is 34 inches wide at the foot, with a rung every
# 12 inches; a half bushel basket is 14.5 inches across and 9.5 inches high.
LENGTH, BASE_W, TOP_W, RUNG_GAP, N_RUNGS = 1.830, 0.864, 0.250, 0.3048, 5
RUN = 0.340                                               # how far the rails lean back
RISE = (LENGTH ** 2 - RUN ** 2 - ((BASE_W - TOP_W) / 2) ** 2) ** 0.5
RAIL_X, RAIL_Y, PROP_Y = 0.040, 0.078, 0.790
BOLT_Z = RISE - 0.062
BASKET_AT, BASKET_R, BASKET_FOOT, BASKET_H = (0.330, -0.800), 0.184, 0.138, 0.241
APPLE_R, N_APPLES, N_SPLINTS = 0.0365, 46, 26

TRIS = (52500, 55500)
OUTER_SIZE = (1.1049, 1.8155, 1.8899)
BBOX_TOL = 0.010
LOD_TARGETS = (0.50, 0.22)
LOD_BANDS = ((0.32, 0.62), (0.10, 0.35))
HULL_ANGLE = 20.0
COLLIDER_TRIS_MAX = 1050
BAKE_RES = 1024
CAGE_EXTRUSION = 0.0015
ZMIN_EPS = 1e-4
SUPPORT_Z = 1e-3
BALANCE_MIN = 0.13
DOUBLES_EPS = 1e-6
AREA_EPS = 1e-12
COPLANAR_NORMAL_EPS = 1e-4
COPLANAR_PLANE_EPS = 2e-5
COPLANAR_CENTRE_MAX = 0.004

WOOD_IDX, RUNG_IDX, IRON_IDX, SPLINT_IDX, APPLE_IDX, STEM_IDX, LEAF_IDX, STRAW_IDX, RIBBON_IDX = range(9)
WOODS = (WOOD_IDX, RUNG_IDX, SPLINT_IDX)
DENSITY = {WOOD_IDX: 480, RUNG_IDX: 690, IRON_IDX: 7800, SPLINT_IDX: 550, APPLE_IDX: 800, STEM_IDX: 600, LEAF_IDX: 400, STRAW_IDX: 250, RIBBON_IDX: 400}
SUPPORTS = ("Rail", "Ferrule", "Splint", "Windfall")
STANDING = (("Rail", "Rung", "Peg", "Cap", "Prop", "Ferrule", "Bolt", "Nut", "Collar", "Hat"), ("Splint", "Band", "BasketFloor", "Apple"))
HULLS = (("Rail0",), ("Rail1",), ("Rung0",), ("Rung1",), ("Rung2",), ("Rung3",), ("Rung4",), ("Cap",), ("Prop",), ("Splint",))
FAILS = {16: "--lift-z and --short-rail", 17: "--short-rungs", 18: "--swell-apples", 19: "--wide-rungs", 20: "--tuck-leg"}
SHOT = {
    "turn": 42.0, "scale": 2.2, "lens": 41.5, "camera": (-0.01, -4.85, 1.95), "aim": (0.09, 0.04, 0.86),
    "lights": (("Key", (-1.17, -1.99, 1.9), 105, 0.6, (1.0, 0.92, 0.81)), ("Fill", (2.05, -1.38, 0.9), 13, 2.0, (0.74, 0.85, 1.0)),
               ("Rim", (0.33, 2.32, 1.7), 90, 0.8, (0.70, 0.83, 1.0))),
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
    img = bpy.data.images.new("LadderNrm", size, size, alpha=True, float_buffer=False)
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


# --- the ladder -------------------------------------------------------------


def rail_at(side, z):
    """Middle of a rail at height z."""
    t = z / RISE
    return Vector((side * ((BASE_W - RAIL_X) / 2 * (1 - t) + (TOP_W - RAIL_X) / 2 * t), RUN * t - 0.34, z))


def post(kit, name, mat, p0, p1, wx, wy, bevel=0.004):
    """A squared rail whose ends are cut level, so it stands flat however far it leans."""
    p0, p1 = Vector(p0), Vector(p1)
    n = (p1 - p0).z
    rings = []
    for z, inset in ((0.0, bevel), (bevel, 0.0), (n * 0.33, 0.0), (n * 0.66, 0.0), (n - bevel, 0.0), (n, bevel)):
        c = p0.lerp(p1, z / n)
        hx, hy = wx / 2 - inset, wy / 2 - inset
        ring = []
        for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            arc = [(hx, hy - bevel), (hx - bevel * 0.293, hy - bevel * 0.293), (hx - bevel, hy)]
            ring += [c + Vector((sx * x, sy * y, 0)) for x, y in (arc if sx * sy > 0 else reversed(arc))]
        rings.append(ring)
    kit.skin(name, mat, rings, p1 - p0, crease=20.0)


def rung_height(k, broken=""):
    slope = RISE / LENGTH
    return (k + 1) * (0.330 if broken == "wide_rungs" else RUNG_GAP) * slope


def add_ladder(kit, broken):
    for e, side in enumerate((-1, 1)):
        foot = 0.006 if broken == "short_rail" and e else 0.0
        post(kit, f"Rail{e}", WOOD_IDX, rail_at(side, foot), rail_at(side, RISE), RAIL_X, RAIL_Y)
    for k in range(N_RUNGS):
        a, b = (rail_at(s, rung_height(k, broken)) for s in (-1, 1))
        n = (b - a).length
        cut = 0.054 if broken == "short_rungs" else 0.0
        out = -RAIL_X / 2 - 0.006 + cut                   # the tenon stands 6 mm out of the rail
        prof = [(0.0105, out), (0.0122, out + 0.0016), (0.0125, 0.013 + cut), (0.0165, 0.0215 + cut), (0.0180, 0.030 + cut), (0.0185, n * 0.30), (0.0195, n * 0.5)]
        prof += [(r, n - z) for r, z in reversed(prof[:-1])]
        kit.lathe(f"Rung{k}", RUNG_IDX, prof, place(a, b - a), 28, crease=38.0)
        for e, p in enumerate((a, b)):                    # a peg through rail and tenon keeps it from turning
            kit.lathe(f"Peg{k}{e}", RUNG_IDX, [(0.0030, -0.012), (0.0042, 0.0), (0.0042, 0.0015), (0.0026, 0.0030)],
                      place(p + Vector((0, -RAIL_Y / 2, 0)), (0, -1, 0)), 12, crease=50.0)
    top = rail_at(0, RISE)
    kit.board("Cap", WOOD_IDX, (-TOP_W / 2 - 0.030, top.y, RISE + 0.0125), (TOP_W / 2 + 0.030, top.y, RISE + 0.0125), 0.118, 0.026, bevel=0.004)
    for i, (x, y) in enumerate(((-1, -0.018), (-1, 0.018), (1, -0.018), (1, 0.018))):
        kit.lathe(f"Nail{i}@Cap", IRON_IDX, [(0.0035, -0.006), (0.0060, -0.0004), (0.0060, 0.0006), (0.0040, 0.0020), (0.0015, 0.0025)],
                  Matrix.Translation((x * (TOP_W - RAIL_X) / 2, top.y + y, RISE + 0.0255)), 14, crease=60.0)
    # the back leg: a pole, hung between the rails on an iron bolt
    at = rail_at(0, BOLT_Z)
    foot = Vector((0.0, -0.015 if broken == "tuck_leg" else PROP_Y, 0.0))
    head = at + (at - foot).normalized() * 0.030
    lean = (head - foot) / (head.z - foot.z)
    shear = Matrix(((1, 0, lean.x, foot.x), (0, 1, lean.y, foot.y), (0, 0, 1, 0), (0, 0, 0, 1)))
    h = head.z
    prof = [(0.0130, 0.012), (0.0185, 0.0145), (0.0200, 0.018), (0.0215, 0.070), (0.0225, h * 0.3), (0.0240, h * 0.55), (0.0230, h * 0.8), (0.0225, h - 0.010), (0.0190, h - 0.002), (0.0150, h)]
    kit.lathe("Prop", WOOD_IDX, prof, shear, 28, crease=40.0)
    kit.lathe("Ferrule", IRON_IDX, [(0.0150, 0.0), (0.0195, 0.0020), (0.0222, 0.012), (0.0226, 0.060), (0.0220, 0.062), (0.0195, 0.0622), (0.0190, 0.030)], shear, 28, crease=40.0)
    half = rail_at(1, BOLT_Z).x
    kit.lathe("Bolt", IRON_IDX, [(0.0050, -half - 0.030), (0.0060, -half - 0.029), (0.0060, half + 0.029), (0.0050, half + 0.030)], place(at, (1, 0, 0)), 16, crease=40.0)
    for e, side in enumerate((-1, 1)):
        base = half + RAIL_X / 2
        kit.lathe(f"NutWasher{e}", IRON_IDX, [(0.010, -0.0012), (0.0150, -0.0008), (0.0150, 0.0012), (0.0140, 0.0018), (0.008, 0.0019)], place(at + Vector((side * base, 0, 0)), (side, 0, 0)), 24, crease=40.0)
        kit.lathe(f"Nut{e}", IRON_IDX, [(0.0090, 0.0014), (0.0108, 0.0024), (0.0108, 0.0085), (0.0092, 0.0098)], place(at + Vector((side * base, 0, 0)), (side, 0, 0)), 6, crease=20.0)
        kit.lathe(f"Collar{e}", RUNG_IDX, [(0.0120, 0.0245), (0.0140, 0.0260), (0.0140, half - RAIL_X / 2 - 0.001), (0.0120, half - RAIL_X / 2 + 0.0004)], place(at, (side, 0, 0)), 24, crease=38.0)


def add_hat(kit):
    """The picker's straw hat, left on the cap: rows of plait, a creased crown and a brim gone wavy."""
    top = rail_at(0, RISE)
    crown = [(0.0880, 0.0), (0.0868, 0.016), (0.0850, 0.034), (0.0825, 0.052), (0.0790, 0.068), (0.0730, 0.080), (0.0640, 0.0875), (0.0500, 0.0900), (0.0300, 0.0890)]

    def rows(pts, step, bump):                            # each row of plait stands a little proud of the last
        out, n = [], 0
        for a, b in zip(pts, pts[1:]):
            m = max(1, round(math.dist(a, b) / step))
            nx, nz = (b[1] - a[1]) / math.dist(a, b), -(b[0] - a[0]) / math.dist(a, b)
            for i in range(m):
                t, h = i / m, bump * (n % 2)
                out.append((a[0] + (b[0] - a[0]) * t + nx * h, a[1] + (b[1] - a[1]) * t + nz * h))
                n += 1
        return out + [pts[-1]]
    inside = [(q - 0.0022, z - 0.0022) for q, z in reversed(crown[1:])] + [(0.0868, 0.0), (0.0960, 0.0), (0.1300, 0.0), (0.1640, 0.0), (0.1665, 0.0010)]
    outer = rows([(0.1662, 0.0022), (0.1300, 0.0022), (0.0965, 0.0024)], 0.0036, 0.0008) + rows([(0.0905, 0.0050)] + crown[1:], 0.0036, 0.0008)

    def worn(k, q, z, a):
        out = max(0.0, (q - 0.100) / 0.066) ** 2
        dent = max(0.0, (z - 0.060) / 0.030) * max(0.0, 1.0 - abs(q * math.sin(a)) / 0.030)
        return q * (1.0 + 0.07 * math.cos(2 * a)), z + 0.0075 * out * (1.0 + math.cos(2 * a + 0.9)) - 0.012 * dent
    xf = Matrix.Translation((0.012, top.y - 0.004, RISE + 0.0274)) @ Matrix.Rotation(math.radians(24), 4, "Z")
    kit.lathe("Hat", STRAW_IDX, inside + outer, xf, 60, crease=70.0, shape=worn)
    ribbon = [(0.0880, 0.0055), (0.0905, 0.0060), (0.0898, 0.0240), (0.0872, 0.0245)]
    rings = []
    for i in range(60):
        a = math.tau * i / 60
        wide = 1.0 + 0.07 * math.cos(2 * a)
        rings.append([xf @ Vector((q * wide * math.cos(a), q * wide * math.sin(a), z)) for q, z in ribbon])
    kit.skin("HatRibbon", RIBBON_IDX, rings, closed=True, crease=35.0)


# --- the harvest ------------------------------------------------------------


def basket_radius(z):
    t = z / BASKET_H
    return BASKET_FOOT + (BASKET_R - 0.0045 - BASKET_FOOT) * (1.30 * t - 0.30 * t * t)


def add_basket(kit):
    x0, y0 = BASKET_AT
    xf = Matrix.Translation((x0, y0, 0))

    def ring_band(name, z, w, inner, t=0.0026):
        rings = []
        for i in range(64):
            a = math.tau * i / 64
            ring = []
            for dz, dr in ((-w / 2 + 0.0008, t), (w / 2 - 0.0008, t), (w / 2, t - 0.0008), (w / 2, 0.0), (-w / 2, 0.0), (-w / 2, t - 0.0008)):
                r = basket_radius(z + dz) + (dr - 0.0005 if not inner else -0.0022 + 0.0005 - dr)
                ring.append(xf @ Vector((r * math.cos(a), r * math.sin(a), z + dz)))
            rings.append(ring)
        kit.skin(name, SPLINT_IDX, rings, closed=True, crease=35.0)
    zs = [0.0, 0.0012, 0.06, 0.12, 0.18, BASKET_H - 0.0012, BASKET_H]
    for k in range(N_SPLINTS):
        am, rings = math.tau * k / N_SPLINTS, []
        for i, z in enumerate(zs):
            r, thin = basket_radius(z), 0.0006 * (i in (0, len(zs) - 1))
            half = math.pi / N_SPLINTS * (0.93 + 0.05 * frac(k * 0.618 + 0.3)) - thin / r
            ring = [(-half + 0.0006 / r, r - thin), (0.0, r - thin), (half - 0.0006 / r, r - thin), (half, r - 0.0007), (half, r - 0.0015),
                    (half - 0.0006 / r, r - 0.0022 + thin), (0.0, r - 0.0022 + thin), (-half + 0.0006 / r, r - 0.0022 + thin), (-half, r - 0.0015), (-half, r - 0.0007)]
            rings.append([xf @ Vector((q * math.cos(am + a), q * math.sin(am + a), z)) for a, q in ring])
        kit.skin(f"Splint{k:02d}", SPLINT_IDX, rings, rings[-1][1] - rings[0][1], crease=20.0)
    kit.lathe("BasketFloor", SPLINT_IDX, [(0.05, 0.010), (basket_radius(0.010) - 0.0040, 0.0100), (basket_radius(0.0125) - 0.0016, 0.0125), (basket_radius(0.0155) - 0.0016, 0.0155), (basket_radius(0.018) - 0.0040, 0.0180), (0.05, 0.0182)],
              xf, 48, grain=(1, 0, 0))
    ring_band("Band0", 0.026, 0.020, False)
    ring_band("Band1", 0.128, 0.018, False)
    ring_band("Band2", BASKET_H - 0.0135, 0.029, False, 0.0032)
    ring_band("Band3", BASKET_H - 0.0125, 0.026, True)
    for e, a in enumerate((math.radians(-20), math.radians(160))):
        c, s, r = math.cos(a), math.sin(a), basket_radius(BASKET_H - 0.02) + 0.0055
        ctrl = [xf @ Vector((q * c - w * s, q * s + w * c, z)) for q, w, z in (
            (r - 0.012, -0.046, 0.217), (r - 0.002, -0.046, 0.218), (r + 0.003, -0.047, 0.224), (r + 0.010, -0.049, 0.240), (r + 0.021, -0.040, 0.259), (r + 0.024, -0.026, 0.2635),
            (r + 0.024, 0.026, 0.2635), (r + 0.021, 0.040, 0.259), (r + 0.010, 0.049, 0.240), (r + 0.003, 0.047, 0.224), (r - 0.002, 0.046, 0.218), (r - 0.012, 0.046, 0.217))]
        kit.tube(f"BasketWire{e}", IRON_IDX, smooth_path(ctrl, 4), 0.0017, 8, up=(c, s, 0), crease=80.0)
        mid = xf @ Vector(((r + 0.024) * c, (r + 0.024) * s, 0.2635))
        kit.lathe(f"BasketGrip{e}", RUNG_IDX, [(0.0040, -0.031), (0.0058, -0.030), (0.0066, -0.012), (0.0068, 0.0), (0.0066, 0.012), (0.0058, 0.030), (0.0040, 0.031)], place(mid, (-s, c, 0)), 16, crease=45.0)


def pile():
    """Apples dropped one by one into the basket, each settling at the lowest free place."""
    rng, r, done = random.Random(11), APPLE_R, []
    while len(done) < N_APPLES:
        best = None
        for _ in range(500):
            a, q = rng.uniform(0, math.tau), (BASKET_R - r) * math.sqrt(rng.random())
            px, py, z = q * math.cos(a), q * math.sin(a), 0.0185 + r
            for sx, sy, sz in done:
                d2 = (px - sx) ** 2 + (py - sy) ** 2
                if d2 < 4 * r * r:
                    z = max(z, sz + math.sqrt(4 * r * r - d2))
            fits = q < basket_radius(max(z - r * 0.4, 0.0)) - 0.0065 - r if z < BASKET_H + r * 0.4 else q < BASKET_R - 0.018 - r * 0.6
            if fits and (best is None or z < best[2]):
                best = (px, py, z)
        done.append(best)
    return done


def add_apple(kit, name, at, r, axis, stalk=True, leaf=False):
    xf = place(at, axis, 0.0)
    prof = [(0.06, -0.80), (0.20, -0.86), (0.36, -0.88), (0.56, -0.80), (0.76, -0.61), (0.91, -0.32), (0.975, 0.0), (0.965, 0.26), (0.88, 0.53), (0.70, 0.73), (0.48, 0.80),
            (0.29, 0.75), (0.14, 0.62), (0.05, 0.50)]

    def lobes(k, q, z, a):                                # five soft ribs, strongest round the eye
        low = max(0.0, -z / r)
        return q * (1.0 - 0.018 * (1.0 + math.cos(5 * a)) * (0.35 + low)), z - 0.030 * r * low * (1.0 + math.cos(5 * a))
    kit.lathe(name, APPLE_IDX, [(q * r * 0.965, z * r * 0.965) for q, z in prof], xf, 20, crease=80.0, shape=lobes)
    if stalk:
        kit.tube(f"Stalk@{name}", STEM_IDX, [xf @ Vector(p) for p in ((0, 0, 0.44 * r), (0.0008, 0, 0.68 * r), (0.0022, 0.0006, 0.92 * r), (0.0050, 0.0010, 1.12 * r))],
                 [0.0011, 0.0010, 0.0010, 0.0016], 7, crease=80.0)
    if leaf:
        base = xf @ Vector((0.0012, 0, 0.74 * r))
        d = (xf.to_3x3() @ Vector((1.0, 0.35, 0.25))).normalized()
        up = (xf.to_3x3() @ Vector((0, 0, 1)))
        side = d.cross(up).normalized()
        n = side.cross(d)
        rings = []
        for t, w in ((0.0, 0.0010), (0.12, 0.004), (0.30, 0.0105), (0.50, 0.0130), (0.70, 0.0105), (0.88, 0.0050), (1.0, 0.0008)):
            c = base + d * (0.052 * t) + n * (0.010 * math.sin(math.pi * t * 0.9))
            rings.append([c + side * w + n * w * 0.25, c + n * 0.0004, c - side * w + n * w * 0.25, c - side * w + n * (w * 0.25 - 0.0006), c - n * 0.0005, c + side * w + n * (w * 0.25 - 0.0006)])
        kit.skin(f"Leaf@{name}", LEAF_IDX, rings, d, crease=80.0)


WINDFALLS = ((-0.020, -0.830, -0.9, -0.3), (0.045, -0.690, -0.5, 0.8), (0.640, -0.900, 0.5, 0.9), (-0.330, 0.800, -0.7, -0.2))


def add_apples(kit, broken):
    grow = 1.06 if broken == "swell_apples" else 1.0
    rng = random.Random(4)
    for k, (x, y, z) in enumerate(pile()):
        tilt = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.2, 1.3)))
        add_apple(kit, f"Apple{k:02d}", Vector((BASKET_AT[0] + x, BASKET_AT[1] + y, z)), APPLE_R * grow, tilt, stalk=False, leaf=False)
    for k, (x, y, dx, dy) in enumerate(WINDFALLS):        # lying on their sides, sat down on the ground
        first = len(kit.bm.verts)
        add_apple(kit, f"Windfall{k}", Vector((x, y, APPLE_R)), APPLE_R, (dx, dy, 0.55), leaf=k in (0, 1))
        kit.bm.verts.ensure_lookup_table()
        body = [f for f in kit.bm.faces if kit.names[f[kit.part] - 1] == f"Windfall{k}"]
        low = min(v.co.z for f in body for v in f.verts)
        for v in kit.bm.verts[first:]:
            v.co.z -= low


def build_mesh(name, broken=""):
    kit = Kit(broken)
    add_ladder(kit, broken)
    add_hat(kit)
    add_basket(kit)
    add_apples(kit, broken)
    return kit.finish(name), kit.names


def joints(parts):
    rails, splints = ("Rail0", "Rail1"), named(parts, "Splint")
    out = [(f"Rung{k}", r) for k in range(N_RUNGS) for r in rails] + [(f"Peg{k}{e}", rails[e]) for k in range(N_RUNGS) for e in (0, 1)]
    out += [("Cap", r) for r in rails] + [("Bolt", r) for r in rails] + [("Bolt", "Prop"), ("Hat", "Nail2@Cap"), ("Hat", "Nail3@Cap"), ("HatRibbon", "Hat"), ("Ferrule", "Prop")]
    out += [(f"NutWasher{e}", rails[e]) for e in (0, 1)] + [(f"Nut{e}", f"NutWasher{e}") for e in (0, 1)] + [(f"Collar{e}", rails[e]) for e in (0, 1)]
    out += [(b, s) for b in named(parts, "Band") for s in splints] + [("BasketFloor", s) for s in splints]
    out += [(f"BasketWire{e}", b) for e in (0, 1) for b in ("Band2", f"BasketGrip{e}")]
    out += [(n, n.replace("Leaf", "Stalk")) for n in named(parts, "Leaf")]
    return out + [(n, n.split("@")[1]) for p in ("Nail", "Stalk") for n in named(parts, p)]


def clearances(parts):
    apples = named(parts, "Apple")
    out = [(a, b) for i, a in enumerate(apples) for b in apples[i + 1:] if (parts[a]["mid"] - parts[b]["mid"]).length < 2.4 * APPLE_R]
    out += [(a, b) for a in apples for b in named(parts, "Splint") + ["BasketFloor", "Band3"]]
    return out + [(f"Rung{k}", "Prop") for k in range(N_RUNGS)]


def real_sizes(parts):
    """Length along the rail, width at the foot, spacing of the rungs, and the basket."""
    rails = [np.array(parts[f"Rail{e}"]["pts"]) for e in (0, 1)]
    ends = [[r[np.abs(r[:, 2] - z) < 1e-5].mean(axis=0) for z in (r[:, 2].min(), r[:, 2].max())] for r in rails]
    lengths = [float(np.linalg.norm(b - a)) for a, b in ends]
    feet = np.concatenate([r[r[:, 2] < r[:, 2].min() + 0.005] for r in rails])
    rungs = [np.array(parts[f"Rung{k}"]["pts"]) for k in range(N_RUNGS)]
    mids = [r[r[:, 0] > r[:, 0].max() - 1e-5].mean(axis=0) for r in rungs]
    gaps = [float(np.linalg.norm(b - a)) for a, b in zip(mids, mids[1:])]
    band = np.array(parts["Band2"]["pts"])
    return [("length", max(lengths), 1.80, 1.86), ("base", float(np.ptp(feet[:, 0])), 0.85, 0.88), ("rung_gap", max(gaps), 0.295, 0.315),
            ("basket", float(np.ptp(band[:, 0])), 0.355, 0.380)]


def apple_material():
    """Skin that runs from yellow at the stalk to red on the cheek; GrainDir is the apple's own axis."""
    mat = new_material("LadderApple", (0.5, 0.05, 0.02), 0.0, 0.28)
    add = grapher(mat)
    nt = mat.node_tree
    co = add("ShaderNodeTexCoord")
    axis = add("ShaderNodeAttribute", attribute_name="GrainDir").outputs["Vector"]
    tone = add("ShaderNodeAttribute", attribute_name="Tone").outputs["Fac"]
    up = add("ShaderNodeVectorMath", {0: co.outputs["Normal"], 1: axis}, operation="DOT_PRODUCT").outputs["Value"]
    patch = add("ShaderNodeTexNoise", {"Vector": co.outputs["Object"], "Scale": 26.0, "Detail": 3.0}).outputs["Fac"]
    fleck = add("ShaderNodeTexNoise", {"Vector": co.outputs["Object"], "Scale": 420.0, "Detail": 2.0}).outputs["Fac"]
    mix = add("ShaderNodeMath", {0: up, 1: 0.32, 2: patch}, operation="MULTIPLY_ADD").outputs[0]
    mix = add("ShaderNodeMath", {0: tone, 1: 0.24, 2: mix}, operation="MULTIPLY_ADD").outputs[0]
    mix = add("ShaderNodeMath", {0: fleck, 1: 0.16, 2: mix}, operation="MULTIPLY_ADD").outputs[0]
    nt.links.new(color_ramp(add, mix, ((0.50, (0.26, 0.008, 0.006)), (0.72, (0.52, 0.030, 0.012)), (0.90, (0.66, 0.20, 0.025)), (1.0, (0.60, 0.42, 0.060)))),
                 nt.nodes["Principled BSDF"].inputs["Base Color"])
    nt.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = 0.35
    return mat


def prop_materials():
    return (wood_material("LadderCedar", (0.105, 0.058, 0.030), (0.40, 0.255, 0.145), scale=0.9, wear=0.55),
            wood_material("LadderAsh", (0.120, 0.055, 0.022), (0.43, 0.260, 0.125), scale=1.4, coat=0.2, wear=0.45),
            mottled("LadderIron", (0.050, 0.036, 0.028), (0.19, 0.170, 0.155), 40.0, metallic=0.85, rough=(0.36, 0.60), bump=0.2),
            wood_material("LadderSplint", (0.200, 0.110, 0.045), (0.56, 0.380, 0.195), scale=1.8, wear=0.4),
            apple_material(), new_material("LadderStem", (0.060, 0.030, 0.014), 0.0, 0.7),
            mottled("LadderLeaf", (0.030, 0.085, 0.014), (0.095, 0.20, 0.035), 110.0, rough=(0.35, 0.55), bump=0.2),
            mottled("LadderStraw", (0.38, 0.225, 0.080), (0.70, 0.500, 0.240), 170.0, rough=(0.5, 0.75), bump=0.4),
            mottled("LadderRibbon", (0.020, 0.035, 0.075), (0.040, 0.065, 0.130), 300.0, rough=(0.6, 0.8), bump=0.2))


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
    group.add_argument("--short-rail", action="store_true", help="one rail 6 mm short (exit 16)")
    group.add_argument("--short-rungs", action="store_true", help="rungs that stop before the rails (exit 17)")
    group.add_argument("--swell-apples", action="store_true", help="apples grown 6 percent where they lie (exit 18)")
    group.add_argument("--wide-rungs", action="store_true", help="rungs 33 cm apart (exit 19)")
    group.add_argument("--tuck-leg", action="store_true", help="the back leg set down almost under the rails (exit 20)")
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
