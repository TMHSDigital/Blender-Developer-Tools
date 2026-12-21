"""Lattice deform with linear interpolation is exact trilinear interpolation — a runnable example.

Witnesses the Lattice modifier contract on a 2x2x2 lattice (``points_u``,
``points_v`` and ``points_w`` all 2). With ``interpolation_type_u/v/w`` set
to ``'KEY_LINEAR'`` a mesh vertex inside the lattice moves to the trilinear
interpolation of the eight *deformed* control points (``LatticePoint.co_deform``)
at the vertex's normalized rest coordinates (u, v, w) in lattice space.
The check computes that closed form independently in Python for every
evaluated vertex (``evaluated_get`` + ``to_mesh`` / ``to_mesh_clear``) and
requires agreement to 1e-5 in world space, through a lattice object that is
itself translated and non-uniformly scaled.

Three checks, in run order:

- 3: with no control point moved, the modifier is the identity;
- 4: with the four top corners moved, every vertex lands on the trilinear point;
- 5: the deformation is not trivially small (the witness cannot pass vacuously).

``--bspline`` leaves the lattice on its default ``'KEY_BSPLINE'``
interpolation, which smooths over the control points instead of
interpolating them, so the evaluated mesh no longer matches the trilinear
closed form and check 4 fails with the measured error. That is the
falsifier — and the trap: a script that sets ``co_deform`` and expects the
corner to "pull" the mesh linearly gets a softer, smaller motion.

The deformed mesh is a longcase clock (one mesh, about 60 joined parts), so
the still reads at a glance: a straight clock, and the same clock pulled
crooked by its cage.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python lattice_deform.py --                 # check only
    blender --background --python lattice_deform.py -- --bspline       # must fail
    blender --background --python lattice_deform.py -- --output l.png  # + render
"""
import bpy, bmesh, sys, os, math, argparse
from mathutils import Vector

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

# The lattice: a box in world space, as a translated, non-uniformly scaled
# 2x2x2 lattice object (its points sit at +-0.5 in lattice-local space).
LAT_LOC = Vector((0.0, 0.0, 1.55))
LAT_SCALE = Vector((0.90, 0.66, 2.90))
# The four top corners moved (lattice-local offsets): (u, v, w) index -> offset.
# The clock leans right, its hood flares and its roof line tips.
MOVES = {
    (0, 0, 1): Vector((0.46, -0.10, -0.050)),
    (1, 0, 1): Vector((0.86, -0.10, 0.035)),
    (0, 1, 1): Vector((0.46, 0.10, -0.050)),
    (1, 1, 1): Vector((0.86, 0.10, 0.035)),
}
TOL = 1e-5
MIN_DISPLACEMENT = 0.05  # world units; check 5's floor
TWIN_GAP = 1.75          # render only: the undeformed twin's offset to the left


def corner_index(u, v, w, n=2):
    """LatticePoint order: u fastest, then v, then w."""
    return u + n * (v + n * w)


# --------------------------------------------------------------------------
# The clock: one mesh of many closed parts, authored in world space inside the
# lattice box. Proportions follow an 18th-century longcase clock (about
# 2.2 m tall and 0.5 m wide), scaled to the cage.
# --------------------------------------------------------------------------
WOOD, BRASS, DIAL, INK, GLASSBACK = range(5)
Z0 = LAT_LOC.z - LAT_SCALE.z / 2


class Parts:
    """Collects closed parts into one bmesh. Each part carries a rest-space
    ``grain`` coordinate whose X runs along the part's own long axis, so the
    wood figure follows every board and stays with it when the cage deforms."""

    def __init__(self, bm):
        self.bm = bm
        self.grain = bm.verts.layers.float_vector.new("grain")
        self.count = 0

    def finish(self, verts, mat, smooth, along=None):
        self.count += 1
        co = [v.co.copy() for v in verts]
        if along is None:
            ext = [max(c[k] for c in co) - min(c[k] for c in co) for k in range(3)]
            along = ext.index(max(ext))
        a, b, c = along, (along + 1) % 3, (along + 2) % 3
        shift = Vector((1.7, 0.63, 0.41)) * self.count
        for v, q in zip(verts, co):
            v[self.grain] = Vector((q[a], q[b], q[c])) + shift
        for f in {f for v in verts for f in v.link_faces}:
            f.material_index = mat
            f.smooth = smooth

    def box(self, x0, x1, y0, y1, z0, z1, mat=WOOD, bevel=0.006, along=None):
        res = bmesh.ops.create_cube(self.bm, size=1.0)
        for v in res["verts"]:
            v.co = Vector((x0 + (v.co.x + 0.5) * (x1 - x0), y0 + (v.co.y + 0.5) * (y1 - y0),
                           z0 + (v.co.z + 0.5) * (z1 - z0)))
        edges = list({e for v in res["verts"] for e in v.link_edges})
        out = bmesh.ops.bevel(self.bm, geom=edges, offset=bevel, segments=2, profile=0.5,
                              affect='EDGES', clamp_overlap=True)
        verts = list({v for f in out["faces"] for v in f.verts})
        self.finish(verts, mat, True, along)

    def lathe(self, base, axis, profile, mat, segs=24):
        """Closed surface of revolution: ``profile`` is (radius, height) pairs."""
        rot = Vector((0, 0, 1)).rotation_difference(Vector(axis)).to_matrix()
        base, rings = Vector(base), []
        for r, h in profile:
            if r <= 0.0:
                rings.append([self.bm.verts.new(base + rot @ Vector((0, 0, h)))])
            else:
                rings.append([self.bm.verts.new(base + rot @ Vector(
                    (r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), h)))
                    for i in range(segs)])
        for lo, hi in zip(rings, rings[1:]):
            for i in range(segs):
                j = (i + 1) % segs
                quad = [lo[i % len(lo)], lo[j % len(lo)], hi[j % len(hi)], hi[i % len(hi)]]
                self.bm.faces.new(list(dict.fromkeys(quad)))
        self.finish([v for ring in rings for v in ring], mat, True)

    def arch(self, half_w, z0, rise, y0, y1, mat=WOOD, n=20):
        """A segmental pediment: flat below, arched above."""
        pts = [(-half_w, z0), (half_w, z0)]
        pts += [(half_w * math.cos(math.pi * i / n) if i not in (0, n) else half_w * (1 if i == 0 else -1),
                 z0 + 0.03 + rise * math.sin(math.pi * i / n) ** 0.9) for i in range(n + 1)]
        front = [self.bm.verts.new((x, y0, z)) for x, z in pts]
        back = [self.bm.verts.new((x, y1, z)) for x, z in pts]
        self.bm.faces.new(front)
        self.bm.faces.new(back[::-1])
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            self.bm.faces.new((front[j], front[i], back[i], back[j]))
        self.finish(front + back, mat, True, along=0)


def ball_finial(p, x, y, z, s=1.0):
    p.lathe((x, y, z), (0, 0, 1), [(0, 0), (0.026 * s, 0), (0.026 * s, 0.010 * s),
            (0.012 * s, 0.020 * s), (0.012 * s, 0.032 * s)]
            + [(0.034 * s * math.sin(a), (0.064 - 0.034 * math.cos(a)) * s)
               for a in (math.radians(d) for d in range(25, 166, 14))]
            + [(0.006 * s, 0.112 * s), (0, 0.124 * s)], BRASS)


def clock_mesh():
    me = bpy.data.meshes.new("Clock")
    bm = bmesh.new()
    try:
        p = Parts(bm)
        z = Z0
        # base: skirt with bracket feet, box, raised front panel, cap mould
        for sx in (-1, 1):
            p.box(min(sx * .33, sx * .21), max(sx * .33, sx * .21), -.215, .205, z, z + .075, along=0)
        p.box(-.335, .335, -.22, .21, z + .06, z + .13, along=0)
        p.box(-.30, .30, -.19, .19, z + .12, z + .66, along=2)
        p.box(-.215, .215, -.204, -.18, z + .20, z + .585, bevel=.013, along=2)
        p.box(-.315, .315, -.205, .20, z + .655, z + .685, bevel=.012, along=0)
        p.box(-.27, .27, -.17, .175, z + .68, z + .72, bevel=.014, along=0)
        # trunk: back board, two stiles and two rails framing a dark well
        t0, t1 = z + .71, z + 1.80
        p.box(-.215, .215, -.02, .15, t0, t1, along=2)
        for sx in (-1, 1):
            p.box(min(sx * .22, sx * .135), max(sx * .22, sx * .135), -.15, .0, t0, t1, along=2)
            p.lathe((sx * .222, -.150, t0 + .05), (0, 0, 1),
                    [(0, 0), (.017, 0), (.017, .03), (.012, .04), (.012, t1 - t0 - .14),
                     (.017, t1 - t0 - .13), (.017, t1 - t0 - .10), (0, t1 - t0 - .10)], WOOD, 16)
        p.box(-.145, .145, -.145, .0, t0, t0 + .11, along=0)
        p.box(-.145, .145, -.145, .0, t1 - .10, t1, along=0)
        p.box(-.14, .14, -.026, -.016, t0 + .10, t1 - .09, GLASSBACK, .002)
        # pendulum and two brass weights hanging in the well
        p.lathe((0.0, -.075, t0 + .30), (0, 0, 1), [(0, 0), (.0055, 0), (.0055, t1 - t0 - .41),
                                                    (0, t1 - t0 - .41)], BRASS, 12)
        p.lathe((0.0, -.062, t0 + .27), (0, -1, 0), [(0, 0), (.078, 0), (.084, .008), (.078, .017),
                                                     (.050, .025), (0, .029)], BRASS, 40)
        for sx, drop in ((-1, .50), (1, .36)):
            zt = t1 - drop
            p.lathe((sx * .088, -.072, zt - .17), (0, 0, 1),
                    [(0, 0), (.022, 0), (.026, .006), (.026, .164), (.022, .17), (.004, .176),
                     (.004, t1 - .1 - zt + .17), (0, t1 - .1 - zt + .17)], BRASS, 20)
        # throat mould and hood
        p.box(-.27, .27, -.185, .175, t1 - .005, t1 + .035, bevel=.014, along=0)
        p.box(-.315, .315, -.215, .195, t1 + .03, t1 + .06, bevel=.011, along=0)
        h0, h1 = t1 + .055, t1 + .70
        p.box(-.275, .275, -.165, .18, h0, h1, along=2)
        cz = h0 + .315
        # square dial surround, brass bezel, painted dial, hour marks, hands
        for x0, x1, a, b, ax in ((-.265, -.215, h0 + .02, h1 - .02, 2), (.215, .265, h0 + .02, h1 - .02, 2),
                                 (-.22, .22, h0 + .02, h0 + .09, 0), (-.22, .22, h1 - .10, h1 - .02, 0)):
            p.box(x0, x1, -.195, -.155, a, b, along=ax)
        p.box(-.218, .218, -.172, -.160, h0 + .085, h1 - .095, BRASS, .002)
        R = .205
        p.lathe((0, -.168, cz), (0, -1, 0), [(0, 0), (R, 0), (R + .004, .008), (R - .004, .014),
                                             (R - .014, .010), (R - .016, .006), (0, .006)], BRASS, 64)
        p.lathe((0, -.172, cz), (0, -1, 0), [(0, 0), (R - .017, 0), (R - .017, .0045), (0, .0045)], DIAL, 64)
        for h in range(12):
            a = math.radians(30 * h)
            c, s_ = math.cos(a), math.sin(a)
            r0, w = (.125, .0085) if h % 3 == 0 else (.140, .0055)
            ring = []
            for y in (-.1755, -.1785):
                ring.append([bm.verts.new((r * s_ + t * c, y, cz + r * c - t * s_))
                             for r, t in ((r0, -w), (r0, w), (.170, w * 1.35), (.170, -w * 1.35))])
            bm.faces.new(ring[1])
            bm.faces.new(ring[0][::-1])
            for i in range(4):
                j = (i + 1) % 4
                bm.faces.new((ring[1][j], ring[1][i], ring[0][i], ring[0][j]))
            p.finish(ring[0] + ring[1], INK, False)
        for ang, ln, w, y in ((-52.0, .105, .009, -.181), (54.0, .158, .0065, -.186)):  # ten past ten
            a = math.radians(ang)
            c, s_ = math.cos(a), math.sin(a)
            shape = ((-.03, -w * .5), (-.03, w * .5), (ln * .62, w * .55), (ln * .74, w * 1.7), (ln, 0.0),
                     (ln * .74, -w * 1.7), (ln * .62, -w * .55))
            f = [bm.verts.new((r * s_ + t * c, y - .003, cz + r * c - t * s_)) for r, t in shape]
            b = [bm.verts.new((r * s_ + t * c, y, cz + r * c - t * s_)) for r, t in shape]
            bm.faces.new(f)
            bm.faces.new(b[::-1])
            for i in range(len(shape)):
                j = (i + 1) % len(shape)
                bm.faces.new((f[j], f[i], b[i], b[j]))
            p.finish(f + b, INK, False)
        p.lathe((0, -.176, cz), (0, -1, 0), [(0, 0), (.011, 0), (.011, .014), (.006, .018), (0, .018)], BRASS, 20)
        # free-standing hood columns with brass capitals
        for sx in (-1, 1):
            x, L = sx * .292, h1 - h0
            p.lathe((x, -.192, h0), (0, 0, 1), [(0, 0), (.021, 0), (.021, .035), (.015, .045), (0, .045)], BRASS, 20)
            p.lathe((x, -.192, h0 + .04), (0, 0, 1), [(0, 0), (.0155, 0), (.0165, (L - .08) * .4),
                                                      (.013, L - .08), (0, L - .08)], WOOD, 20)
            p.lathe((x, -.192, h1 - .045), (0, 0, 1), [(0, 0), (.015, 0), (.021, .010), (.021, .045), (0, .045)], BRASS, 20)
        # cornice, arched pediment, finials
        p.box(-.325, .325, -.225, .20, h1 - .003, h1 + .03, bevel=.010, along=0)
        p.box(-.355, .355, -.255, .215, h1 + .025, h1 + .058, bevel=.012, along=0)
        p.arch(.325, h1 + .055, .125, -.215, -.165)
        p.box(-.31, .31, -.17, .19, h1 + .05, h1 + .085, along=0)
        p.lathe((0, -.213, h1 + .135), (0, -1, 0), [(0, 0), (.036, 0), (.036, .005), (.026, .010),
                                                    (.012, .009), (0, .015)], BRASS, 32)
        ball_finial(p, -.315, -.19, h1 + .055)
        ball_finial(p, .315, -.19, h1 + .055)
        ball_finial(p, 0.0, -.19, h1 + .200, 1.15)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
    finally:
        bm.free()
    me.set_sharp_from_angle(angle=math.radians(35.0))
    return me


def build_scene(bspline=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    lat = bpy.data.lattices.new("Cage")
    lat.points_u = lat.points_v = lat.points_w = 2
    if not bspline:
        lat.interpolation_type_u = 'KEY_LINEAR'
        lat.interpolation_type_v = 'KEY_LINEAR'
        lat.interpolation_type_w = 'KEY_LINEAR'
    lat_obj = bpy.data.objects.new("Cage", lat)
    lat_obj.location = LAT_LOC
    lat_obj.scale = LAT_SCALE
    scene.collection.objects.link(lat_obj)

    obj = bpy.data.objects.new("Clock", clock_mesh())
    scene.collection.objects.link(obj)
    mod = obj.modifiers.new("Lattice", 'LATTICE')
    mod.object = lat_obj
    return obj, lat_obj


def evaluated_world_coords(obj):
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    me = ev.to_mesh()
    try:
        mw = ev.matrix_world
        return [mw @ v.co for v in me.vertices]
    finally:
        ev.to_mesh_clear()


def trilinear(lat_obj, corners, world_rest):
    """Closed form, independent of Blender's deform code: normalized rest
    coordinates in lattice space, then the trilinear blend of the deformed
    corners, mapped back to world."""
    local = lat_obj.matrix_world.inverted() @ world_rest
    u, v, w = (local[k] + 0.5 for k in range(3))
    out = Vector((0.0, 0.0, 0.0))
    for (i, j, k), co in corners.items():
        weight = (u if i else 1 - u) * (v if j else 1 - v) * (w if k else 1 - w)
        out += weight * co
    return lat_obj.matrix_world @ out


def check(obj, lat_obj):
    bpy.context.view_layer.update()
    rest = [obj.matrix_world @ v.co for v in obj.data.vertices]

    # 3: an undeformed lattice is the identity
    ident = evaluated_world_coords(obj)
    err0 = max((a - b).length for a, b in zip(ident, rest))
    if err0 > TOL:
        print(f"ERROR: undeformed lattice moved the mesh (max {err0:.3e} > {TOL:.0e})",
              file=sys.stderr)
        return 3

    lat = lat_obj.data
    for (i, j, k), off in MOVES.items():
        pt = lat.points[corner_index(i, j, k)]
        pt.co_deform = Vector(pt.co) + off
    corners = {(i, j, k): Vector(lat.points[corner_index(i, j, k)].co_deform)
               for i in (0, 1) for j in (0, 1) for k in (0, 1)}
    lat.update_tag()
    obj.update_tag()
    bpy.context.view_layer.update()

    # 4: every vertex on the trilinear closed form
    got = evaluated_world_coords(obj)
    if len(got) != len(rest):
        print(f"ERROR: vertex count changed {len(rest)} -> {len(got)}", file=sys.stderr)
        return 4
    errs = [(g - trilinear(lat_obj, corners, r)).length for g, r in zip(got, rest)]
    worst = max(range(len(errs)), key=errs.__getitem__)
    interp = (lat.interpolation_type_u, lat.interpolation_type_v, lat.interpolation_type_w)
    if errs[worst] > TOL:
        print(f"ERROR: {sum(e > TOL for e in errs)}/{len(errs)} verts off the trilinear "
              f"closed form; max {errs[worst]:.4f} at vert {worst} (interpolation {interp})",
              file=sys.stderr)
        return 4

    # 5: the witness moved the mesh by a real amount
    disp = max((g - r).length for g, r in zip(got, rest))
    if disp < MIN_DISPLACEMENT:
        print(f"ERROR: max displacement {disp:.4f} < {MIN_DISPLACEMENT}", file=sys.stderr)
        return 5

    print(f"lattice 2x2x2 {interp}: identity max {err0:.2e}; {len(errs)} verts on the "
          f"trilinear closed form, max err {errs[worst]:.2e}; max displacement {disp:.4f}")
    return 0


# ---------------------------------------------------------------------------
# Render staging only (runs after the check; never part of it)
# ---------------------------------------------------------------------------

def principled(name, base, rough, metal=0.0, noise=None, coat=0.0, emit=None):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*base, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if coat:
        b.inputs["Coat Weight"].default_value = coat
    if emit:
        b.inputs["Emission Color"].default_value = (*emit[0], 1.0)
        b.inputs["Emission Strength"].default_value = emit[1]
    if noise:
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = noise
        tex.inputs["Detail"].default_value = 8.0
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value = max(rough - 0.08, 0.0)
        mr.inputs["To Max"].default_value = rough + 0.14
        nt.links.new(tex.outputs["Fac"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])
    return mat


def walnut():
    """Polished walnut figured along each board: ``grain`` holds rest-space
    coordinates with X along the board, so the figure shears with the cage."""
    mat = principled("ClockWalnut", (0.2, 0.08, 0.03), 0.34, coat=0.35)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "grain"

    def noise(scale, stretch, detail, dist=0.0):
        m = nt.nodes.new("ShaderNodeMapping")
        m.inputs["Scale"].default_value = stretch
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Distortion"].default_value = dist
        nt.links.new(attr.outputs["Vector"], m.inputs["Vector"])
        nt.links.new(m.outputs["Vector"], n.inputs["Vector"])
        return n.outputs["Fac"]

    figure = noise(5.0, (0.35, 3.2, 3.2), 5.0, 0.7)
    pores = noise(60.0, (0.06, 3.0, 3.0), 3.0)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    e[0].position, e[0].color = 0.30, (0.050, 0.018, 0.008, 1.0)
    e[1].position, e[1].color = 0.74, (0.340, 0.145, 0.052, 1.0)
    mid = e.new(0.50)
    mid.color = (0.165, 0.062, 0.022, 1.0)
    nt.links.new(figure, ramp.inputs["Fac"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.35, 0.6
    mr.inputs["To Min"].default_value = 0.62
    nt.links.new(pores, mr.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = 'SCALE'
    nt.links.new(ramp.outputs["Color"], mul.inputs[0])
    nt.links.new(mr.outputs["Result"], mul.inputs["Scale"])
    nt.links.new(mul.outputs["Vector"], b.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.10
    bump.inputs["Distance"].default_value = 0.002
    nt.links.new(pores, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return mat


def tube_mesh(name, segments, radius, sides=10):
    """Render-only rods along line segments (lattices do not render)."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        for a, b in segments:
            axis = b - a
            res = bmesh.ops.create_cone(bm, cap_ends=True, segments=sides,
                                        radius1=radius, radius2=radius, depth=axis.length)
            rot = Vector((0, 0, 1)).rotation_difference(axis.normalized()).to_matrix()
            mid = (a + b) / 2
            for vert in res["verts"]:
                vert.co = rot @ vert.co + mid
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
    finally:
        bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    return me


def sphere_mesh(name, centers, radius):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        for c in centers:
            res = bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=14, radius=radius)
            for vert in res["verts"]:
                vert.co += c
        bm.to_mesh(me)
    finally:
        bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    return me


def box_mesh(name, lo, hi):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        res = bmesh.ops.create_cube(bm, size=1.0)
        for vert in res["verts"]:
            vert.co = Vector(tuple(lo[k] + (vert.co[k] + 0.5) * (hi[k] - lo[k]) for k in range(3)))
        bm.to_mesh(me)
    finally:
        bm.free()
    return me


def cage_edges(points):
    """The 12 edges of a 2x2x2 cage given corner positions keyed (i, j, k)."""
    edges = []
    for i in (0, 1):
        for j in (0, 1):
            edges.append((points[(i, j, 0)], points[(i, j, 1)]))
            edges.append((points[(i, 0, j)], points[(i, 1, j)]))
            edges.append((points[(0, i, j)], points[(1, i, j)]))
    return edges


def render_still(obj, lat_obj, path, engine):
    scene = bpy.context.scene
    mw = lat_obj.matrix_world
    lat = lat_obj.data
    rest = {(i, j, k): mw @ Vector(lat.points[corner_index(i, j, k)].co)
            for i in (0, 1) for j in (0, 1) for k in (0, 1)}
    moved = {(i, j, k): mw @ Vector(lat.points[corner_index(i, j, k)].co_deform)
             for i in (0, 1) for j in (0, 1) for k in (0, 1)}

    # slot order matches WOOD, BRASS, DIAL, INK, GLASSBACK
    for mat in (walnut(),
                principled("ClockBrass", (0.80, 0.52, 0.20), 0.26, metal=1.0, noise=14.0),
                principled("DialEnamel", (0.78, 0.73, 0.62), 0.35, coat=0.4),
                principled("DialInk", (0.012, 0.012, 0.016), 0.45),
                principled("ClockWell", (0.018, 0.012, 0.010), 0.7)):
        obj.data.materials.append(mat)

    steel = principled("CageSteel", (0.58, 0.60, 0.64), 0.22, metal=1.0)
    ghost = principled("RestCage", (0.16, 0.17, 0.19), 0.6, metal=0.3)
    orange = principled("MovedCorner", (1.0, 0.42, 0.04), 0.3,
                        emit=((1.0, 0.45, 0.06), 1.5))
    joint = principled("CageJoint", (0.30, 0.31, 0.34), 0.3, metal=1.0)
    plinth_wood = principled("PlinthEbony", (0.022, 0.019, 0.018), 0.32, noise=6.0, coat=0.2)

    parts = []

    def add(name, me, mat):
        me.materials.append(mat)
        ob = bpy.data.objects.new(name, me)
        scene.collection.objects.link(ob)
        parts.append(ob)
        return ob

    add("DeformedCage", tube_mesh("DeformedCage", cage_edges(moved), 0.011), steel)
    # the rest cage, thin and dark: what the two corners were moved away from
    rest_only = [(a, b) for a, b in cage_edges(rest)]
    add("RestCage", tube_mesh("RestCage", rest_only, 0.006), ghost)
    still = [moved[key] for key in moved if key not in MOVES]
    add("CageJoints", sphere_mesh("CageJoints", still, 0.026), joint)
    add("MovedCorners", sphere_mesh("MovedCorners", [moved[key] for key in MOVES], 0.042),
        orange)
    # a travel rod from each moved corner back to its rest position
    add("Travel", tube_mesh("Travel", [(rest[key], moved[key]) for key in MOVES], 0.008),
        orange)

    # Render-only "before" twin: the same column, unmodified, in its rest cage,
    # one cage-width to the left, so the still reads rest -> deformed.
    shift = Vector((-TWIN_GAP, 0.0, 0.0))
    twin_me = obj.data.copy()
    twin = bpy.data.objects.new("RestClock", twin_me)
    twin.location = shift
    scene.collection.objects.link(twin)
    parts.append(twin)
    rest_twin = {key: co + shift for key, co in rest.items()}
    add("TwinCage", tube_mesh("TwinCage", cage_edges(rest_twin), 0.011), steel)
    add("TwinJoints", sphere_mesh("TwinJoints", list(rest_twin.values()), 0.026), joint)

    lo_z = LAT_LOC.z - LAT_SCALE.z / 2
    half_x = LAT_SCALE.x / 2 + 0.22
    plinth = add("Plinth", box_mesh("Plinth", (-TWIN_GAP - half_x, -0.62, 0.0),
                                    (half_x, 0.62, lo_z - 0.002)), plinth_wood)
    bev = plinth.modifiers.new("Chamfer", 'BEVEL')
    bev.width = 0.03
    bev.segments = 2

    floor_me = bpy.data.meshes.new("Floor")
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=30.0)
        bm.to_mesh(floor_me)
    finally:
        bm.free()
    fmat = bpy.data.materials.new("Studio")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        fmat.use_nodes = True
    fb = fmat.node_tree.nodes["Principled BSDF"]
    fb.inputs["Base Color"].default_value = (0.03, 0.032, 0.037, 1.0)
    fb.inputs["Roughness"].default_value = 0.7
    floor_me.materials.append(fmat)
    floor = bpy.data.objects.new("Floor", floor_me)
    scene.collection.objects.link(floor)
    wall = bpy.data.objects.new("Wall", floor_me.copy())
    wall.location = (0.0, 7.5, 0.0)
    wall.rotation_euler = (math.radians(90), 0.0, 0.0)
    scene.collection.objects.link(wall)

    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.021, 0.025, 1.0)
    scene.world = world

    centre = Vector((-TWIN_GAP / 2, 0.0, LAT_LOC.z))

    def light(name, loc, energy, size, col, aim):
        ld = bpy.data.lights.new(name, 'AREA')
        ld.energy = energy; ld.size = size; ld.color = col
        ob = bpy.data.objects.new(name, ld)
        ob.location = loc
        ob.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        scene.collection.objects.link(ob)

    light("Key", (-4.5, -5.0, 6.5), 520.0, 4.0, (1.0, 0.96, 0.9), centre)
    light("Fill", (5.5, -4.5, 2.5), 110.0, 7.0, (0.75, 0.85, 1.0), centre)
    light("Rim", (1.5, 4.0, 6.0), 380.0, 3.0, (0.6, 0.78, 1.0), centre)
    light("Wedge", (2.5, 4.5, 3.0), 420.0, 5.0, (1.0, 0.76, 0.5), (4.5, 7.5, 1.0))

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (centre.x - 2.6, -9.6, 2.55)
    scene.collection.objects.link(cam)
    aim = bpy.data.objects.new("Aim", None)
    aim.location = centre + Vector((0.05, 0.0, -0.15))
    scene.collection.objects.link(aim)
    tr = cam.constraints.new('TRACK_TO')
    tr.target = aim
    tr.track_axis = 'TRACK_NEGATIVE_Z'
    tr.up_axis = 'UP_Y'
    scene.camera = cam

    # AgX would wash the glaze and the orange accent toward pastel (docs/VISUAL-STYLE.md)
    gallery_framing.configure_still(scene, path, engine, cycles_samples=48, eevee_samples=64)
    bpy.context.view_layer.update()
    # Layer 1 framing gate (silhouette matte) — exit 10 on violation, before
    # the beauty render so a defective composition ships no artifact
    fcode = gallery_framing.check_framing(
        scene, cam,
        hero=[obj] + parts,
        elements=[obj] + parts,
        stage=[floor, wall],
    )
    if fcode:
        return fcode
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        print("ERROR: render produced no file", file=sys.stderr)
        return 6
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="optional: render a still PNG here")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"),
                   help="render engine for --output (cycles for GPU-less hosts)")
    p.add_argument("--bspline", action="store_true",
                   help="keep the default KEY_BSPLINE interpolation (must fail)")
    args = p.parse_args(argv)

    obj, lat_obj = build_scene(bspline=args.bspline)
    code = check(obj, lat_obj)
    if code:
        return code

    if args.output:
        rcode = render_still(obj, lat_obj, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")

    print("lattice-deform OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback; traceback.print_exc(); print(f"FATAL: {e}", file=sys.stderr); sys.exit(1)
