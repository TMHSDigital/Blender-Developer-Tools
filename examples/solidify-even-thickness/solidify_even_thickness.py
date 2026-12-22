"""Solidify Even Thickness keeps a folded shell's thickness constant — a runnable example.

Witnesses the Solidify modifier's ``use_even_offset`` contract on an open,
folded strip (a zigzag profile extruded along Y, folded at bend angles of
60, 90 and 120 degrees). In the default Simple (``'EXTRUDE'``) mode with
``offset = -1`` the original surface stays put and each vertex gets a copy
pushed ``thickness`` along its vertex normal. At a fold the vertex normal is
the bisector of the two face normals, which meet at the bend angle phi, so:

- without even offset the copy moves t along the bisector and the shell's
  perpendicular thickness at the fold is t * cos(phi / 2) — 0.866 t, 0.707 t
  and 0.5 t at the three folds;
- with ``use_even_offset`` the copy moves t / cos(phi / 2) along the bisector
  and the thickness is exactly t at every fold.

The check computes both closed forms from the profile itself (face planes
from the segment directions, never from Blender's normals), reads the
evaluated shells through the depsgraph (``evaluated_get`` + ``to_mesh`` /
``to_mesh_clear``) and requires agreement to 1e-5. Four checks, in run order:

- 3: topology — 2N evaluated verts, the first N are the untouched original
  surface (offset -1), copy i is vert N + i;
- 4: the even shell is exactly t thick at every fold and free edge;
- 5: the plain shell is t * cos(phi / 2) thick at every fold;
- 6: the thinning is real (the witness cannot pass vacuously).

``--no-even`` leaves ``use_even_offset`` off on the shell the check expects
to be even, so check 4 fails with the measured thickness. That is the
falsifier — and the trap: a script that solidifies a bent panel by
``thickness`` gets half that thickness at a 120-degree fold.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python solidify_even_thickness.py --                 # check only
    blender --background --python solidify_even_thickness.py -- --no-even       # must fail
    blender --background --python solidify_even_thickness.py -- --output s.png  # + render
"""
import bpy, bmesh, sys, os, math, argparse
from mathutils import Matrix, Vector

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

THICKNESS = 0.16
# Profile segment headings in the XZ plane (degrees from +X): the bends
# between consecutive segments are 60, 90 and 120 degrees.
HEADINGS = (-30.0, 30.0, -60.0, 60.0)
SEG_LEN = 0.7
DEPTH = 1.1            # extrusion along Y
Y_CUTS = 3             # rows of quads along Y
TOL = 1e-5
MIN_THINNING = 0.02    # check 6's floor on t - min(plain fold thickness)
SHELL_GAP = 2.45       # render only: the plain shell's offset to the left
Y_AXIS = Vector((0.0, 1.0, 0.0))


def profile_points():
    pts = [Vector((0.0, 0.0, 0.0))]
    for h in HEADINGS:
        a = math.radians(h)
        pts.append(pts[-1] + SEG_LEN * Vector((math.cos(a), 0.0, math.sin(a))))
    return pts


def segment_normals(pts):
    """Unit face normals of each strip segment, from the profile alone."""
    return [(pts[k + 1] - pts[k]).cross(Y_AXIS).normalized() for k in range(len(pts) - 1)]


def build_shell(name, even):
    pts = profile_points()
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        rows = []
        for j in range(Y_CUTS + 1):
            y = -DEPTH / 2 + DEPTH * j / Y_CUTS
            rows.append([bm.verts.new((p.x, y, p.z)) for p in pts])
        for j in range(Y_CUTS):
            for i in range(len(pts) - 1):
                bm.faces.new((rows[j][i], rows[j][i + 1], rows[j + 1][i + 1], rows[j + 1][i]))
        bm.to_mesh(me)
    finally:
        bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    mod = obj.modifiers.new("Solidify", 'SOLIDIFY')
    mod.solidify_mode = 'EXTRUDE'
    mod.thickness = THICKNESS
    mod.offset = -1.0
    mod.use_even_offset = even
    return obj


def build_scene(no_even=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    even = build_shell("EvenShell", even=not no_even)
    plain = build_shell("PlainShell", even=False)
    return even, plain


def evaluated_local_coords(obj):
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    me = ev.to_mesh()
    try:
        return [v.co.copy() for v in me.vertices]
    finally:
        ev.to_mesh_clear()


def fold_thickness(obj):
    """[(profile index, bend angle phi, measured thickness, copy displacement)]
    for every profile vertex of every row; free-edge verts report phi = 0."""
    pts = profile_points()
    normals = segment_normals(pts)
    n = len(obj.data.vertices)
    got = evaluated_local_coords(obj)
    rows = []
    for i in range(n):
        p = obj.data.vertices[i].co
        q = got[n + i]
        k = i % len(pts)
        adj = [normals[s] for s in (k - 1, k) if 0 <= s < len(normals)]
        phi = adj[0].angle(adj[1]) if len(adj) == 2 else 0.0
        thick = min(abs((q - p).dot(nrm)) for nrm in adj)
        rows.append((k, phi, thick, (q - p).length))
    return got, rows


def check(even_obj, plain_obj):
    bpy.context.view_layer.update()
    t = THICKNESS

    # 3: topology — original surface kept, copy i at N + i
    for obj in (even_obj, plain_obj):
        n = len(obj.data.vertices)
        got = evaluated_local_coords(obj)
        if len(got) != 2 * n:
            print(f"ERROR: {obj.name}: {len(got)} evaluated verts, expected 2N = {2 * n}",
                  file=sys.stderr)
            return 3
        drift = max((got[i] - obj.data.vertices[i].co).length for i in range(n))
        if drift > TOL:
            print(f"ERROR: {obj.name}: original surface moved by {drift:.3e} (offset -1 keeps it)",
                  file=sys.stderr)
            return 3

    # 4: even shell — thickness t everywhere, copy at t / cos(phi/2) along the bisector
    _, rows = fold_thickness(even_obj)
    worst = max(rows, key=lambda r: abs(r[2] - t))
    if abs(worst[2] - t) > TOL:
        print(f"ERROR: even shell is {worst[2]:.4f} thick at the {math.degrees(worst[1]):.0f}-degree "
              f"fold, expected {t:.4f} (use_even_offset={even_obj.modifiers[0].use_even_offset})",
              file=sys.stderr)
        return 4
    dworst = max(abs(d - t / math.cos(phi / 2)) for _, phi, _, d in rows)
    if dworst > TOL:
        print(f"ERROR: even-shell copy displacement off t / cos(phi/2) by {dworst:.3e}",
              file=sys.stderr)
        return 4

    # 5: plain shell — t * cos(phi/2) at every fold, t on the free edges
    _, prow = fold_thickness(plain_obj)
    perr = max(abs(th - t * math.cos(phi / 2)) for _, phi, th, _ in prow)
    if perr > TOL:
        print(f"ERROR: plain shell off the t*cos(phi/2) closed form by {perr:.3e}", file=sys.stderr)
        return 5

    # 6: the thinning the witness rests on is real
    thinnest = min(th for _, _, th, _ in prow)
    if t - thinnest < MIN_THINNING:
        print(f"ERROR: plain shell thins by only {t - thinnest:.4f} < {MIN_THINNING}",
              file=sys.stderr)
        return 6

    folds = sorted({(round(math.degrees(phi)), th) for _, phi, th, _ in prow if phi > 0})
    plain = ", ".join(f"{deg} deg {th:.4f}" for deg, th in folds)
    print(f"solidify t={t}: even shell {t:.4f} at every fold (max err {abs(worst[2] - t):.1e}); "
          f"plain shell {plain} = t*cos(phi/2) (max err {perr:.1e})")
    return 0


# ---------------------------------------------------------------------------
# Render staging only (runs after the check; never part of it): the two shells
# as desk racks folded from plywood. The plies on each cut edge are strips laid
# between the shell's two evaluated surfaces, so they crowd where it is thin.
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


PLIES = 9
BOARD = 0.17                                      # top of the oak board


def wood(name, dark, light, stretch, rough=.45, coat=.15):
    """Long-grain wood in object space: fine pores over broad bands."""
    mat = principled(name, light, 0.0, rough)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = coat, .25
    tc, mp, fine, broad = (nt.nodes.new(t) for t in ("ShaderNodeTexCoord", "ShaderNodeMapping", "ShaderNodeTexNoise", "ShaderNodeTexNoise"))
    mp.inputs["Scale"].default_value = stretch
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    for n, scale, detail in ((fine, 9.0, 8.0), (broad, 1.6, 3.0)):
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = scale, detail
        n.inputs["Distortion"].default_value = .4
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
    add = nt.nodes.new("ShaderNodeMath")
    add.operation = "MULTIPLY_ADD"
    add.inputs[1].default_value = .55
    half = nt.nodes.new("ShaderNodeMath")
    half.operation, half.inputs[1].default_value = "MULTIPLY", .45
    nt.links.new(broad.outputs["Fac"], half.inputs[0])
    nt.links.new(fine.outputs["Fac"], add.inputs[0])
    nt.links.new(half.outputs[0], add.inputs[2])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = .36, .62
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*dark, 1), (*light, 1)
    nt.links.new(add.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return mat


def ply_edges(obj, mats):
    """Strips on the four cut edges, each between two evenly spaced levels from
    the original surface (vertex i) to Solidify's copy (vertex N + i)."""
    got, n, c = evaluated_local_coords(obj), len(obj.data.vertices), len(HEADINGS) + 1
    rows = n // c
    edges = [([i for i in range(c)], Vector((0, -1, 0))), ([(rows - 1) * c + i for i in range(c)], Vector((0, 1, 0)))]
    first, last = (Vector((math.cos(math.radians(HEADINGS[k])), 0, math.sin(math.radians(HEADINGS[k])))) for k in (0, -1))
    edges += [([r * c for r in range(rows)], -first), ([r * c + c - 1 for r in range(rows)], last)]
    me = bpy.data.meshes.new("Plies")
    verts, faces, idx = [], [], []
    for ids, out in edges:
        for p in range(PLIES):
            base = len(verts)
            for i in ids:
                a, b = got[i], got[n + i]
                verts += [a.lerp(b, p / PLIES) + out * .003, a.lerp(b, (p + 1) / PLIES) + out * .003]
            faces += [(base + 2 * q, base + 2 * q + 1, base + 2 * q + 3, base + 2 * q + 2) for q in range(len(ids) - 1)]
            idx += [p % 2] * (len(ids) - 1)
    me.from_pydata(verts, [], faces)
    me.polygons.foreach_set("material_index", idx)
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new("Plies", me)
    ob.matrix_world = obj.matrix_world.copy()
    bpy.context.scene.collection.objects.link(ob)
    return ob


def letter(origin, up, normal, size, sheet, lift, skew, extra=None):
    """One envelope or card leaning on a fold wall; ``up`` runs up the wall."""
    w, h = size
    t = .012
    side = Vector((0, 1, 0))
    up2 = (up * math.cos(skew) + side * math.sin(skew)).normalized()
    side2 = normal.cross(up2)
    o = origin + normal * (lift + t / 2) + up * .02
    p = Parts()
    p.prism([(-w / 2, 0), (w / 2, 0), (w / 2, h), (-w / 2, h)], -t / 2, t / 2, 0, .002, lambda a, b, c: o + side2 * a + up2 * b + normal * c)

    def patch(poly, mat, z=.0012):
        p.bm.faces.new([p.bm.verts.new(o + side2 * a + up2 * b + normal * (t / 2 + z)) for a, b in poly]).material_index = mat
    if extra == "stamp":
        s, y = (1 if side2.y < 0 else -1), h - .07
        x = s * (w / 2 - .06)
        patch([(x, y), (x - s * .15, y), (x - s * .15, y - .19), (x, y - .19)], 1)
        patch([(x - s * .018, y - .018), (x - s * .132, y - .018), (x - s * .132, y - .172), (x - s * .018, y - .172)], 2, .002)
        for k, length in enumerate((.42, .34, .26)):
            q = h * .46 - k * .075
            patch([(-s * .10, q), (s * (length - .10), q), (s * (length - .10), q - .012), (-s * .10, q - .012)], 3)
    elif extra == "flap":
        for a, b in (((-w / 2 + .01, h - .012), (0, h * .46)), ((w / 2 - .01, h - .012), (0, h * .46))):
            d = Vector((b[0] - a[0], b[1] - a[1])).normalized()
            q = Vector((-d.y, d.x)) * .005
            patch([(a[0] - q.x, a[1] - q.y), (b[0] - q.x, b[1] - q.y), (b[0] + q.x, b[1] + q.y), (a[0] + q.x, a[1] + q.y)], 3)
        patch([(math.cos(a) * .055, h * .47 + math.sin(a) * .055) for a in (math.tau * k / 24 for k in range(24))], 2, .003)
    elif extra == "stripe":
        for k in range(4):
            patch([(-w / 2 + .03, h - .05 - .05 * k), (w / 2 - .03, h - .05 - .05 * k), (w / 2 - .03, h - .062 - .05 * k), (-w / 2 + .03, h - .062 - .05 * k)], 2)
    return p.object("Letter", sheet)


def pencil(center, yaw, length, mats):
    """Hexagonal pencil along Y: lacquer, cedar cone, lead, ferrule, rubber."""
    d = Vector((math.sin(yaw), math.cos(yaw), 0))
    a, r = center - d * length / 2, .037
    p = Parts()
    p.turn(a, a + d, [(r * 1.0, 0), (r * 1.04, .012), (r * 1.04, .085), (r, .10)], 3, 24)               # rubber
    p.turn(a + d * .10, a + d, [(r * 1.08, 0), (r * 1.08, .03), (r * 1.0, .04), (r * 1.08, .05), (r * 1.08, .12)], 2, 24)
    p.turn(a + d * .22, a + d, [(r * 1.06, 0), (r * 1.06, length - .22 - .19)], 0, 6)
    p.turn(a + d * (length - .19), a + d * 9, [(r * 1.0, 0), (r * .26, .145)], 1, 24)
    p.turn(a + d * (length - .046), a + d * 9, [(r * .26, 0), (r * .05, .046)], 4, 24)
    return p.object("Pencil", mats)


def render_still(even_obj, plain_obj, path, engine):
    scene = bpy.context.scene
    stage = studio(scene, wall_y=7.0)
    birch = wood("BirchFace", (.50, .33, .17), (.70, .50, .29), (3.0, .35, 3.0), .42, .3)
    light_ply, dark_ply = principled("PlyLight", (.74, .55, .33), 0, .6), principled("PlyCross", (.20, .095, .036), 0, .65)
    oak = wood("SmokedOak", (.030, .017, .010), (.095, .052, .028), (.30, 4.0, 4.0), .40, .25)
    brass = principled("Brass", (.83, .57, .24), 1.0, .26)
    ink = principled("Engraving", (.02, .013, .008), 0.0, .7)
    red = principled("RedPencil", (.90, .035, .025), 0.0, .5)
    red.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (.9, .035, .02, 1)
    red.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = .5

    pts, hero = profile_points(), []
    span = pts[-1].x
    even_local, plain_obj.location = evaluated_local_coords(even_obj), (-SHELL_GAP, 0, 0)
    drop = min(c.z for c in even_local)
    for obj in (even_obj, plain_obj):
        obj.data.materials.append(birch)
        obj.location.z = BOARD + .075 - drop                       # both folded surfaces at one height
        hero.append(obj)
    bpy.context.view_layer.update()
    for obj in (even_obj, plain_obj):
        hero.append(ply_edges(obj, [light_ply, dark_ply]))
        mw, got, n = obj.matrix_world, evaluated_local_coords(obj), len(obj.data.vertices)
        p = Parts()                                                # turned feet under the two low folds
        for k in (1, 3):
            under = mw @ got[n + k]
            for y in (-DEPTH * .32, DEPTH * .32):
                h = under.z - BOARD
                p.turn((under.x, y, BOARD), (under.x, y, 9), [(.085, 0), (.092, .008), (.092, .020), (.040, .032), (.034, h - .010), (.060, h + .012), (.060, h + .022)], 0, 40)
        hero.append(p.object("Feet", [brass]))

    # the inner face a t-thick sheet would have, pencilled on the thin rack's edge
    n, lift = len(even_obj.data.vertices), Vector((0, -.009, 0))
    line = [plain_obj.matrix_world @ c + lift for c in even_local[n:n + len(pts)]]
    p = Parts()
    for a, b in zip(line, line[1:]):
        p.rod(a, b, .0085, 0, 12, 0)
    hero.append(p.object("NominalLine", [red]))

    p = Parts()
    x0, x1, y0 = -SHELL_GAP - .38, span + .38, -DEPTH / 2 - .42
    p.box(((x0 + x1) / 2, 0, BOARD / 2 + .01), (x1 - x0, 2 * -y0, BOARD - .02), 0, .022, None, 4)
    board = p.object("Board", [oak])
    hero.append(board)
    p = Parts()
    for obj, label in ((plain_obj, "use_even_offset = False"), (even_obj, "use_even_offset = True")):
        cx = obj.location.x + span / 2
        p.box((cx, y0 - .004, BOARD / 2 + .01), (1.62, .012, .115), 0, .004)
        cu = bpy.data.curves.new("Label", "FONT")
        cu.body, cu.size, cu.extrude, cu.align_x, cu.align_y = label, .105, .001, "CENTER", "CENTER"
        cu.materials.append(ink)
        t = bpy.data.objects.new("Label", cu)
        t.location, t.rotation_euler = (cx, y0 - .0115, BOARD / 2 + .012), (math.pi / 2, 0, 0)
        scene.collection.objects.link(t)
    hero.append(p.object("LabelPlates", [principled("PlateBrass", (.80, .58, .27), .35, .5)]))

    # desk things, resting on the original surface the two racks share
    a = math.radians(HEADINGS[3])
    up, nrm = Vector((math.cos(a), 0, math.sin(a))), Vector((-math.sin(a), 0, math.cos(a)))
    paper = {k: principled(k, c, 0, .75) for k, c in (("Cream", (.72, .64, .48)), ("Kraft", (.42, .25, .115)), ("Sky", (.27, .42, .50)),
                                                     ("White", (.75, .74, .70)), ("Moss", (.10, .20, .13)), ("Rust", (.55, .12, .04)))}
    post = [(("Kraft", "White", "Rust"), (1.02, 1.16), "flap", .02), (("Sky", "White", "Rust"), (.94, 1.02), None, -.025),
            (("Cream", "White", "Moss"), (1.00, .82), "stamp", .015)]
    post2 = [(("Moss", "White", "Cream"), (.98, 1.12), None, -.02), (("White", "Cream", "Rust"), (1.02, .98), "stripe", .02),
             (("Kraft", "White", "Sky"), (.96, .80), "stamp", -.012)]
    rubber, lead = principled("Rubber", (.62, .23, .19), 0, .8), principled("Graphite", (.03, .03, .035), .4, .4)
    cedar, tin = principled("Cedar", (.62, .38, .19), 0, .7), principled("Ferrule", (.76, .74, .62), 1.0, .28)
    for obj, mail, lacquers in ((plain_obj, post, ((.75, .33, .02), (.05, .16, .19))), (even_obj, post2, ((.50, .045, .03), (.75, .33, .02)))):
        o = obj.matrix_world @ pts[3]
        for k, (cols, size, extra, skew) in enumerate(mail):
            lift2 = .012 + .034 * k
            hero.append(letter(o + up * (.02 + .03 * k), up, nrm, size, [paper[cols[0]], paper[cols[1]], paper[cols[2]], ink], lift2, skew, extra))
        v = obj.matrix_world @ pts[1]
        r, wall = .0395, Vector((-math.sin(math.radians(HEADINGS[0])), 0, math.cos(math.radians(HEADINGS[0]))))
        slope = -Vector((math.cos(math.radians(HEADINGS[0])), 0, math.sin(math.radians(HEADINGS[0]))))
        spots = [v + Vector((0, -.10, r / math.sin(math.radians(60)))), v + slope * .16 + wall * r + Vector((0, .02, 0))]
        for spot, col, length in zip(spots, lacquers, (1.62, 1.36)):
            hero.append(pencil(spot, math.pi, length, [principled("Lacquer", col, 0, .22), cedar, tin, rubber, lead]))

    c = Vector(((span - SHELL_GAP) / 2, 0, .75))
    area_light(scene, "Key", (-4.6, -5.0, 5.6), c, 460, 2.8, (1.0, .95, .87))
    area_light(scene, "Fill", (3.0, -7.4, 1.6), c, 150, 4.0, (.74, .85, 1.0))
    area_light(scene, "Rim", (1.6, 4.0, 4.6), c, 300, 2.4, (.78, .88, 1.0))
    area_light(scene, "Wedge", (4.4, 4.6, 2.0), (5.4, 7.0, 1.7), 200, 2.5, (1.0, .63, .34))
    return shoot(scene, path, engine, (c.x - 2.7, -10.2, 3.1), (c.x + .03, 0, .72), 62, hero, stage, 7, cycles_samples=96)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="optional: render a still PNG here")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"),
                   help="render engine for --output (cycles for GPU-less hosts)")
    p.add_argument("--no-even", action="store_true",
                   help="leave use_even_offset off on the shell checked as even (must fail)")
    args = p.parse_args(argv)

    even_obj, plain_obj = build_scene(no_even=args.no_even)
    code = check(even_obj, plain_obj)
    if code:
        return code

    if args.output:
        rcode = render_still(even_obj, plain_obj, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")

    print("solidify-even-thickness OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
