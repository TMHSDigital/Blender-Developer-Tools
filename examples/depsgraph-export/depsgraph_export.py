"""Depsgraph-evaluated export — a runnable example.

Witnesses the depsgraph lifetime contract AND that modifiers actually ship in
exports. Builds a rotary telephone whose housing and handset are sparse quad
control cages under SUBSURF modifiers (the dial, cradle and cord are plain
modeled parts), measures every mesh through
evaluated_get().to_mesh() (each paired with to_mesh_clear()), exports the
scene through wm.obj_export, and asserts:

- each cage's evaluated vertex count equals the Catmull-Clark closed form
  computed from its own topology (V, E, F, face corners) at the modifier's
  level — so the evaluated mesh is exactly the subdivided cage,
  not merely "bigger";
- the exported OBJ vertex count equals the summed EVALUATED counts of every
  mesh object (modifier-applied), not the summed base counts.

``--unevaluated`` exports with ``apply_modifiers=False`` and still asserts
the OBJ vertex count equals the depsgraph-evaluated meshes. That is the
falsifier. ``--obj`` is a path
selector, not a falsifier.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python depsgraph_export.py --                 # check only
    blender --background --python depsgraph_export.py -- --unevaluated   # must fail
    blender --background --python depsgraph_export.py -- --output d.png  # + render
"""
import bpy, bmesh, sys, os, math, argparse, tempfile
from mathutils import Matrix, Vector

# Shared Layer 1 framing + asset-quality measurement (render path only) — see
# gallery_framing.py / gallery_asset_quality.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing
import gallery_asset_quality

SUBSURF_LEVELS = 2

# ---------------------------------------------------------------------------
# The two control cages. Each is the surface of a small lattice box, so every
# face is a quad and the solid is closed: a lattice of nx * ny * nz cells has
# 2 * (nx * ny + ny * nz + nx * nz) + 2 surface points. ``shape`` moves them.
# One unit is 10 cm; the phone faces -Y.
# ---------------------------------------------------------------------------
def lattice_cage(me, nx, ny, nz, shape):
    bm = bmesh.new()
    try:
        verts = {}

        def v(i, j, k):
            if (i, j, k) not in verts:
                verts[i, j, k] = bm.verts.new(shape(i, j, k))
            return verts[i, j, k]
        for i in range(nx):
            for j in range(ny):
                bm.faces.new((v(i, j, 0), v(i, j + 1, 0), v(i + 1, j + 1, 0), v(i + 1, j, 0)))
                bm.faces.new((v(i, j, nz), v(i + 1, j, nz), v(i + 1, j + 1, nz), v(i, j + 1, nz)))
        for i in range(nx):
            for k in range(nz):
                bm.faces.new((v(i, 0, k), v(i + 1, 0, k), v(i + 1, 0, k + 1), v(i, 0, k + 1)))
                bm.faces.new((v(i, ny, k), v(i, ny, k + 1), v(i + 1, ny, k + 1), v(i + 1, ny, k)))
        for j in range(ny):
            for k in range(nz):
                bm.faces.new((v(0, j, k), v(0, j, k + 1), v(0, j + 1, k + 1), v(0, j + 1, k)))
                bm.faces.new((v(nx, j, k), v(nx, j + 1, k), v(nx, j + 1, k + 1), v(nx, j, k + 1)))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
    finally:
        bm.free()


# Housing: (y, z) of the top surface from the front lip, up the dial slope,
# over the cradle deck and down the back.
DECK = ((-1.06, .17), (-1.00, .27), (-.60, .50), (.02, .86), (.14, .90), (.62, .90), (.74, .84))
FOOT_Y = (-1.12, -.98, -.55, .00, .45, .90, 1.02)
ACROSS = (-1.0, -.88, -.42, .42, .88, 1.0)
LEVEL = (0.0, .10, .55, .90, 1.0)


def half_width(z):
    return 1.12 - .56 * max(0.0, z / .90) ** 1.15


def housing_shape(i, j, k):
    (yt, zt), yb, w, u = DECK[j], FOOT_Y[j], LEVEL[k], ACROSS[i]
    z = zt * w
    y = yb + (yt - yb) * w ** 1.25
    corner = 1.0 - (.10 if j in (0, 6) and i in (0, 5) else 0.0)     # round the plan corners
    lip = .985 if k == 0 else 1.0
    return u * half_width(z) * corner * lip, y * (corner if j in (0, 6) else 1.0) * lip, z + .06


# Handset: stations along X as (x, middle z, half depth, half height)
GRIP = ((-1.12, 1.300, .20, .070), (-1.06, 1.325, .27, .105), (-.84, 1.375, .29, .135), (-.60, 1.435, .235, .140), (-.36, 1.485, .150, .130),
        (0, 1.505, .135, .125), (.36, 1.485, .150, .130), (.60, 1.435, .235, .140), (.84, 1.375, .29, .135), (1.06, 1.325, .27, .105), (1.12, 1.300, .20, .070))


def handset_shape(i, j, k):
    x, z, hy, hz = GRIP[i]
    a, b = (-1, 0, 1)[j], (-1, 0, 1)[k]
    if a and b:
        a, b = a * .82, b * .82
    return x, CRADLE_Y + a * hy, z + b * hz


CRADLE_Y = .38


def catmull_clark_vcount(V, E, F, S, levels):
    """Vertex count after `levels` Catmull-Clark steps, from topology alone.

    One step adds a vertex per edge and per face: V' = V + E + F. Each face
    of n corners splits into n quads, so F' = S (face corners), E' = 2E + S,
    and every later face is a quad: S' = 4F'.
    """
    for _ in range(levels):
        V, E, F, S = V + E + F, 2 * E + S, S, 4 * S
    return V


# ---------------------------------------------------------------------------
# Plain modelled parts
# ---------------------------------------------------------------------------
class Parts:
    """Closed solids collected in one bmesh, bevelled as they are added."""

    def __init__(self):
        self.bm = bmesh.new()

    def _finish(self, faces, mat, bevel, segments=2):
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)      # a new face has no normal, so no edge angle
        edges = {e for f in faces for e in f.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > .5}
        if bevel:
            out = bmesh.ops.bevel(self.bm, geom=list(edges), offset=bevel, segments=segments, profile=.6,
                                  affect="EDGES", clamp_overlap=True)
            faces = {f for f in faces if f.is_valid} | set(out["faces"])
            faces |= {g for f in list(faces) for e in f.edges for g in e.link_faces}
        for f in faces:
            f.material_index = mat
            f.smooth = True

    def prism(self, poly, lo, hi, mat, bevel=.008, frame=None, segments=2):
        """Extrude a polygon given in (a, b) from lo to hi. ``frame`` maps
        (a, b, c) to space; the default is the XZ plane extruded along Y."""
        frame = frame or (lambda a, b, c: Vector((a, c, b)))
        rings = [[self.bm.verts.new(frame(a, b, c)) for a, b in poly] for c in (lo, hi)]
        n = len(poly)
        faces = [self.bm.faces.new(rings[0]), self.bm.faces.new(rings[1][::-1])]
        faces += [self.bm.faces.new((rings[0][i], rings[1][i], rings[1][(i + 1) % n], rings[0][(i + 1) % n]))
                  for i in range(n)]
        self._finish(faces, mat, bevel, segments)

    def box(self, c, s, mat, bevel=.008, rot=None, segments=2):
        rot = rot or Matrix.Identity(3)
        poly = [(-s[0] / 2, -s[2] / 2), (s[0] / 2, -s[2] / 2), (s[0] / 2, s[2] / 2), (-s[0] / 2, s[2] / 2)]
        self.prism(poly, -s[1] / 2, s[1] / 2, mat, bevel, lambda a, b, d: Vector(c) + rot @ Vector((a, d, b)), segments)

    def turn(self, p0, p1, profile, mat, segs=32):
        """Revolve (radius, distance along p0->p1) pairs."""
        p0, d = Vector(p0), (Vector(p1) - Vector(p0)).normalized()
        q = d.to_track_quat("Z", "Y").to_matrix()
        rings = [[self.bm.verts.new(p0 + q @ Vector((r * math.cos(a), r * math.sin(a), h)))
                  for a in (i * math.tau / segs for i in range(segs))] for r, h in profile]
        faces = [self.bm.faces.new(rings[0][::-1]), self.bm.faces.new(rings[-1])]
        for a, b in zip(rings, rings[1:]):
            faces += [self.bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i])) for i in range(segs)]
        self._finish(faces, mat, 0)

    def rod(self, p0, p1, r, mat, segs=24, chamfer=.004):
        length = (Vector(p1) - Vector(p0)).length
        self.turn(p0, p1, [(r - chamfer, 0), (r, chamfer), (r, length - chamfer), (r - chamfer, length)], mat, segs)

    def object(self, name, mats, matrix=None):
        me = bpy.data.meshes.new(name)
        try:
            bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
            self.bm.to_mesh(me)
        finally:
            self.bm.free()
        me.set_sharp_from_angle(angle=math.radians(32))
        for m in mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(name, me)
        ob.modifiers.new("FlatFaces", "WEIGHTED_NORMAL").keep_sharp = True    # bevels round, faces stay flat
        if matrix:
            ob.matrix_world = matrix
        bpy.context.scene.collection.objects.link(ob)
        return ob


def curve_mesh(name, curve, mat, matrix):
    """Bake a curve or text datablock to a plain mesh object: the exporter
    counts below are of meshes only."""
    tmp = bpy.data.objects.new(name, curve)
    bpy.context.scene.collection.objects.link(tmp)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp)
    me.name = name
    me.materials.clear()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    ob.matrix_world = matrix
    bpy.context.scene.collection.objects.link(ob)
    return ob


def finger_wheel(mat, matrix):
    """A disc with ten finger holes: one filled 2D curve, extruded, rounded."""
    cu = bpy.data.curves.new("Phone.FingerWheel", "CURVE")
    cu.dimensions, cu.fill_mode, cu.extrude, cu.bevel_depth, cu.bevel_resolution = "2D", "BOTH", .007, .007, 2
    rings = [((0, 0), .520, 96)] + [((HOLE_R * math.cos(a), HOLE_R * math.sin(a)), .078, 32) for a in HOLES]
    for (cx, cy), r, n in rings:
        sp = cu.splines.new("POLY")
        sp.points.add(n - 1)
        sp.points.foreach_set("co", [c for k in range(n) for c in (cx + r * math.cos(math.tau * k / n), cy + r * math.sin(math.tau * k / n), 0, 1)])
        sp.use_cyclic_u = True
    ob = curve_mesh("Phone.FingerWheel", cu, mat, matrix)
    ob.data.polygons.foreach_set("use_smooth", [True] * len(ob.data.polygons))
    ob.data.set_sharp_from_angle(angle=math.radians(40))
    return ob


HOLE_R = .385
HOLES = [math.radians(62 + 27 * k) for k in range(10)]              # 1 at the upper right, 0 beside the stop


def coil(p, path, turns, radius, wire, mat, sides=8, per_turn=14):
    """A coiled cord along ``path`` (points), straight for a little at each end."""
    pts = [Vector(q) for q in path]
    run = [0.0]
    for a, b in zip(pts, pts[1:]):
        run.append(run[-1] + (b - a).length)

    def at(t):
        d = max(0.0, min(1.0, t)) * run[-1]
        i = max(0, min(len(pts) - 2, next((k for k, r in enumerate(run) if r > d), len(pts) - 1) - 1))
        return pts[i].lerp(pts[i + 1], (d - run[i]) / (run[i + 1] - run[i]))
    n, line, side = turns * per_turn, [], Vector((1, 0, 0))
    for k in range(n + 1):
        t = k / n
        d = (at(t + .004) - at(t - .004)).normalized()
        side = (side - d * side.dot(d)).normalized()
        a, r = math.tau * k / per_turn, radius * min(1.0, 14 * t, 14 * (1 - t))
        line.append(at(t) + side * math.cos(a) * r + d.cross(side) * math.sin(a) * r)
    prev, up = None, Vector((0, 0, 1))
    for k, q in enumerate(line):
        d = (line[min(k + 1, n)] - line[max(k - 1, 0)]).normalized()
        up = (up - d * up.dot(d)).normalized()
        e = d.cross(up)
        ring = [p.bm.verts.new(q + up * math.cos(b) * wire + e * math.sin(b) * wire) for b in (math.tau * j / sides for j in range(sides))]
        if prev:
            for j in range(sides):
                f = p.bm.faces.new((prev[j], prev[(j + 1) % sides], ring[(j + 1) % sides], ring[j]))
                f.material_index, f.smooth = mat, True
        else:
            p.bm.faces.new(ring[::-1]).material_index = mat
        prev = ring
    p.bm.faces.new(prev).material_index = mat


def catmull(pts, steps):
    """Points along a Catmull-Rom curve through pts."""
    out, pts = [], [Vector(q) for q in pts]
    for i in range(len(pts) - 1):
        a, b, c, d = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        for k in range(steps):
            t = k / steps
            out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return out + [pts[-1]]


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    coll = bpy.context.scene.collection
    shell = principled("Phone.Shell", (.008, .115, .150), 0.0, .20)
    black = principled("Phone.Bakelite", (.012, .012, .014), 0.0, .30)
    chrome = principled("Phone.Chrome", (.78, .78, .80), 1.0, .13)
    ivory = principled("Phone.Ivory", (.78, .74, .62), 0.0, .35)
    accent = principled("Phone.Label", (.90, .30, .03), 0.0, .45)

    shell.node_tree.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = .6

    cages = []
    for name, cells, shape in (("Phone.Housing", (5, 6, 4), housing_shape), ("Phone.Handset", (10, 2, 2), handset_shape)):
        me = bpy.data.meshes.new(name)
        lattice_cage(me, *cells, shape)
        me.materials.append(shell)
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        ss = ob.modifiers.new("Subdivide", "SUBSURF")
        ss.levels = ss.render_levels = SUBSURF_LEVELS
        cages.append(ob)
    housing = cages[0]

    # The dial sits on the EVALUATED slope: ray-cast the subdivided surface,
    # not the cage, or it floats above the shell.
    dg = bpy.context.evaluated_depsgraph_get()
    hit, loc, nrm, _i = housing.ray_cast(Vector((0, -.50, 5)), Vector((0, 0, -1)), depsgraph=dg)
    if not hit:
        raise RuntimeError("no housing under the dial")
    x, z = Vector((1, 0, 0)), nrm
    frame = Matrix.Translation(loc) @ Matrix((x, z.cross(x), z)).transposed().to_4x4()
    p = Parts()
    p.turn((0, 0, -.06), (0, 0, 1), [(.615, 0), (.615, .068), (.600, .085), (.565, .092), (.552, .078)], 0, 96)
    p.turn((0, 0, .012), (0, 0, 1), [(.55, 0), (.55, .010)], 1, 96)
    p.turn((0, 0, .02), (0, 0, 1), [(.05, 0), (.05, .06)], 0, 24)
    p.object("Phone.DialPlate", [chrome, ivory], frame)
    finger_wheel(chrome, frame @ Matrix.Translation((0, 0, .072)))
    for k, a in enumerate(HOLES):
        cu = bpy.data.curves.new("Phone.Digit", "FONT")
        cu.body, cu.size, cu.align_x, cu.align_y = str((k + 1) % 10), .115, "CENTER", "CENTER"
        curve_mesh(f"Phone.Digit{(k + 1) % 10}", cu, black, frame @ Matrix.Translation((HOLE_R * math.cos(a), HOLE_R * math.sin(a), .0232)))
    p = Parts()                                                       # paper label under a chrome ring, finger stop
    p.turn((0, 0, .080), (0, 0, 1), [(.225, 0), (.225, .016), (.212, .022), (.196, .016), (.196, .008)], 0, 64)
    p.turn((0, 0, .084), (0, 0, 1), [(.197, 0), (.197, .006)], 1, 64)
    p.turn((0, 0, .090), (0, 0, 1), [(.075, 0), (.075, .0012)], 2, 40)
    a = math.radians(-27)
    u, w = Vector((math.cos(a), math.sin(a), 0)), Vector((-math.sin(a), math.cos(a), 0))
    p.prism([(.335, .096), (.560, .096), (.590, .060), (.600, .020), (.625, .020), (.615, .075), (.580, .116), (.335, .116)], -.022, .022, 0, .004,
            lambda q, h, c: u * q + w * c + Vector((0, 0, h)))
    p.object("Phone.DialHub", [chrome, ivory, accent], frame)

    p = Parts()                                                       # cradle forks and hook plungers
    for s in (-1, 1):
        y, fork = CRADLE_Y, []
        fork += [(y - .30, .90), (y + .30, .90), (y + .31, 1.32), (y + .285, 1.40), (y + .235, 1.40), (y + .205, 1.31), (y + .185, 1.20), (y + .12, 1.150),
                 (y - .12, 1.150), (y - .185, 1.20), (y - .205, 1.31), (y - .235, 1.40), (y - .285, 1.40), (y - .31, 1.32)]
        p.prism(fork, s * .385 - .055, s * .385 + .055, 0, .022, lambda a, b, c: Vector((c, a, b)), 3)
        p.rod((s * .385, y, 1.10), (s * .385, y, 1.33), .040, 1, 24, .008)
    p.object("Phone.Cradle", [shell, chrome])

    p = Parts()                                                       # ear and mouth caps, screwed on under the grip
    for s in (-1, 1):
        tilt = Vector((-s * .20, 0, -1)).normalized()
        c = Vector((s * .85, CRADLE_Y, 1.33))
        p.turn(c, c + tilt, [(.235, 0), (.262, .06), (.272, .10), (.272, .118), (.262, .124), (.262, .132), (.272, .138), (.278, .200), (.262, .232), (.220, .246), (.185, .236)], 0, 64)
        q = tilt.to_track_quat("Z", "Y").to_matrix()
        for ring, count in ((.06, 6), (.125, 12)):
            for k in range(count):
                g = math.tau * k / count
                o = c + q @ Vector((ring * math.cos(g), ring * math.sin(g), .2335))
                p.turn(o, o + tilt, [(.013, 0), (.013, .003)], 1, 10)
    p.object("Phone.Caps", [shell, black])

    p = Parts()                                                       # base plate and rubber feet
    p.prism([(-1.03, -.98), (1.03, -.98), (1.03, .92), (-1.03, .92)], .035, .085, 0, .012, lambda a, b, c: Vector((a, b, c)))
    for sx in (-1, 1):
        for sy in (-.84, .78):
            p.turn((sx * .86, sy, 0), (sx * .86, sy, 1), [(.085, 0), (.095, .010), (.095, .045)], 0, 32)
    p.object("Phone.Base", [black])

    p = Parts()                                                       # coiled cord, mouthpiece to housing
    path = catmull(((-1.10, .38, 1.24), (-1.24, .30, 1.10), (-1.42, .02, .55), (-1.52, -.34, .14), (-1.42, -.80, .085), (-1.62, -1.12, .085), (-1.95, -.90, .085),
                    (-1.98, -.30, .085), (-1.70, .22, .085), (-1.32, .62, .100), (-1.02, .72, .170), (-.86, .72, .20)), 10)
    coil(p, path, 74, .058, .0175, 0)
    p.turn((-1.06, .38, 1.27), (-1.13, .37, 1.215), [(.045, 0), (.045, .05), (.034, .10), (.026, .12)], 0, 24)
    p.object("Phone.Cord", [black])
    return cages


def mesh_objects():
    return sorted((o for o in bpy.context.scene.objects if o.type == 'MESH'),
                  key=lambda o: o.name)


def check(cages, obj_path, unevaluated=False):
    base_total = 0
    eval_total = 0
    cage_eval = {}
    # depsgraph lifetime contract: evaluate, read, then release with
    # to_mesh_clear — once per object, never holding two temporaries
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in mesh_objects():
        ev = ob.evaluated_get(dg)
        em = ev.to_mesh()
        try:
            n = len(em.vertices)
        finally:
            ev.to_mesh_clear()  # must be paired; releases the temporary mesh
        base_total += len(ob.data.vertices)
        eval_total += n
        if ob in cages:
            cage_eval[ob] = n

    # A per-run name, removed before and after: a fixed name let a previous
    # run's OBJ satisfy the "file exists" check below when this export wrote
    # nothing, and Blender points TMPDIR at the working directory (#404).
    out = obj_path or os.path.join(tempfile.gettempdir(),
                                   f"depsgraph_export_{os.getpid()}.obj")
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    sidecars = [out, os.path.splitext(out)[0] + ".mtl"]
    for path in sidecars:
        if os.path.exists(path):
            os.remove(path)
    try:
        # obj_export writes the evaluated (modifier-applied) geometry by default
        bpy.ops.wm.obj_export(
            filepath=out,
            export_selected_objects=False,
            apply_modifiers=not unevaluated,
        )
        if not (os.path.exists(out) and os.path.getsize(out) > 0):
            print("ERROR: no OBJ written", file=sys.stderr)
            return 4
        exported = 0
        with open(out, encoding="utf-8") as f:
            for line in f:
                if line.startswith("v "):
                    exported += 1
    finally:
        if not obj_path:
            for path in sidecars:
                if os.path.exists(path):
                    os.remove(path)

    print(f"base_vcount={base_total} eval_vcount={eval_total} exported_vcount={exported}")
    for ob in cages:
        me = ob.data
        V, E, F, S = len(me.vertices), len(me.edges), len(me.polygons), len(me.loops)
        got, expected = cage_eval[ob], catmull_clark_vcount(V, E, F, S, SUBSURF_LEVELS)
        print(f"{ob.name} cage V={V} E={E} F={F} S={S} levels={SUBSURF_LEVELS} eval_vcount={got} closed_form={expected}")
        if got <= V:
            print(f"ERROR: evaluated {ob.name} did not apply the modifier", file=sys.stderr)
            return 3
        if got != expected:
            print(f"ERROR: evaluated {ob.name} ({got}) != Catmull-Clark closed form ({expected})", file=sys.stderr)
            return 7
    if exported != eval_total:
        print(f"ERROR: export ({exported}) != evaluated ({eval_total}); modifier did not ship",
              file=sys.stderr)
        return 5
    return 0


# ---------------------------------------------------------------------------
# Render staging only (runs after the check; never part of it): the cages the
# .blend stores beside the telephone the OBJ ships.
# ---------------------------------------------------------------------------
def principled(name, color, metallic, roughness):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def studio(scene, wall_y=9.0):
    """The gallery's dark floor and wall (docs/VISUAL-STYLE.md)."""
    me = bpy.data.meshes.new("Studio")
    s = 40.0
    me.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(principled("Studio", (0.03, 0.032, 0.037), 0.0, 0.7))
    floor = bpy.data.objects.new("Floor", me)
    wall = bpy.data.objects.new("Wall", me)
    wall.location = (0.0, wall_y, 0.0)
    wall.rotation_euler = (math.pi / 2, 0.0, 0.0)
    for ob in (floor, wall):
        scene.collection.objects.link(ob)
    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.021, 0.025, 1.0)
    scene.world = world
    return [floor, wall]


def area_light(scene, name, loc, aim, energy, size, color):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy, ld.size, ld.color = energy, size, color
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(ob)
    return ob


def shoot(scene, path, engine, cam_loc, aim, lens, hero, stage, code, cycles_samples=48):
    """Frame, gate and render. Returns 0, 10 (framing) or ``code`` (no file)."""
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = lens
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = cam_loc
    cam.rotation_euler = (Vector(aim) - Vector(cam_loc)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    gallery_framing.configure_still(scene, path, engine, cycles_samples=cycles_samples)
    bpy.context.view_layer.update()
    rc = gallery_framing.check_framing(scene, cam, hero=hero, elements=hero, stage=stage)
    if rc:
        return rc
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        print("ERROR: render produced no file", file=sys.stderr)
        return code
    return 0
def wire_cage(cages, matrix, wire_mat, face_mat):
    """Every cage edge as a rod, every cage vertex as a bead, over faint faces."""
    p, out = Parts(), []
    for ob in cages:
        me = ob.data
        for e in me.edges:
            a, b = (me.vertices[i].co for i in e.vertices)
            p.turn(a, b, [(.0105, 0), (.0105, (b - a).length)], 0, 8)
        for v in me.vertices:
            for f in bmesh.ops.create_icosphere(p.bm, subdivisions=2, radius=.027, matrix=Matrix.Translation(v.co))["verts"]:
                for g in f.link_faces:
                    g.smooth = True
        faces = me.copy()
        faces.materials.clear()
        faces.materials.append(face_mat)
        faces.polygons.foreach_set("use_smooth", [False] * len(faces.polygons))
        skin = bpy.data.objects.new("Cage.Faces", faces)
        skin.matrix_world = matrix
        bpy.context.scene.collection.objects.link(skin)
        out.append(skin)
    return out + [p.object("Cage.Wire", [wire_mat], matrix)]


def ghost(color, alpha):
    mat = principled("Cage.Ghost", color, 0.0, .35)
    nt = mat.node_tree
    mix, clear = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent")
    mix.inputs[0].default_value = alpha
    nt.links.new(clear.outputs[0], mix.inputs[1])
    nt.links.new(nt.nodes["Principled BSDF"].outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    mat.surface_render_method = "BLENDED"
    return mat


def render_still(cages, path, engine):
    scene = bpy.context.scene
    product = mesh_objects()
    stage = studio(scene, wall_y=7.0)
    wire = principled("Cage.Wire", (1.0, .33, .03), 0.0, .4)
    b = wire.node_tree.nodes["Principled BSDF"]
    b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = (1.0, .30, .03, 1), .45
    left = wire_cage(cages, Matrix.Translation((-1.88, .72, 0)) @ Matrix.Rotation(math.radians(24), 4, "Z"), wire, ghost((.02, .20, .26), .22))
    place = Matrix.Translation((1.55, -.10, 0)) @ Matrix.Rotation(math.radians(-20), 4, "Z")
    for ob in product:
        ob.matrix_world = place @ ob.matrix_world
    bpy.context.view_layer.update()

    c = Vector((0, 0, .7))
    area_light(scene, "Key", (-3.6, -5.2, 5.6), c, 420, 2.6, (1.0, .95, .87))
    area_light(scene, "Fill", (5.4, -4.6, 2.4), c, 110, 4.0, (.74, .85, 1.0))
    area_light(scene, "Rim", (2.0, 4.2, 4.2), c, 330, 2.2, (.78, .88, 1.0))
    area_light(scene, "Wedge", (4.0, 4.6, 1.9), (4.8, 7.0, 1.6), 190, 2.5, (1.0, .63, .34))
    cam_loc, aim, lens = (.35, -11.2, 5.3), (-.10, 0, .60), 60
    # Asset-quality floors on the shipped telephone (exit 11), before the still
    eye = bpy.data.objects.new("QualityCam", bpy.data.cameras.new("QualityCam"))
    eye.data.lens, eye.location = lens, cam_loc
    eye.rotation_euler = (Vector(aim) - Vector(cam_loc)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(eye)
    bpy.context.view_layer.update()
    code = gallery_asset_quality.check_asset_quality(scene, eye, hero=product, stage=stage)
    if code:
        return code
    return shoot(scene, path, engine, cam_loc, aim, lens, product + left, stage, 6, cycles_samples=96)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="optional: render a still PNG here")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"),
                   help="render engine for --output (cycles for GPU-less hosts)")
    p.add_argument("--obj", default=None,
                   help="optional: write the exported OBJ here (else a temp path)")
    p.add_argument("--unevaluated", action="store_true",
                   help="export with apply_modifiers=False (must fail)")
    args = p.parse_args(argv)

    cages = build()
    code = check(cages, args.obj, unevaluated=args.unevaluated)
    if code:
        return code

    if args.output:
        rcode = render_still(cages, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")

    print("depsgraph-export OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
