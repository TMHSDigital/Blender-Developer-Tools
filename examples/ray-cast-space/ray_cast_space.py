"""Object.ray_cast is object-local, Scene.ray_cast is world space — a runnable example.

Witnesses the coordinate-space contract of the two ray casts, the one AI code
gets wrong most often: ``Scene.ray_cast(depsgraph, origin, direction)`` takes
and returns WORLD space, while ``Object.ray_cast(origin, direction)`` takes
and returns the object's LOCAL space. A target block carries a non-trivial
transform (translation, a turn about Z, non-uniform scale). Five rays aimed at
closed-form points on three of its faces are cast both ways:

- ``Scene.ray_cast`` must hit each closed-form world point, with the face's
  world normal (inverse-transpose of the object matrix) and the target object;
- ``Object.ray_cast``, fed the origin through ``matrix_world.inverted()`` and
  the direction through its 3x3 part only (directions do not translate), must
  hit the same polygon, and its local hit point mapped back by
  ``matrix_world`` (normal by the inverse-transpose) must land on the same
  world point and normal;
- the trap: the same WORLD origin/direction handed straight to
  ``Object.ray_cast`` must NOT reproduce the hit — every such cast misses or
  lands at least ``TRAP_MIN`` away, so the check proves the transform matters
  on this setup rather than passing by coincidence.

``--world-to-object`` feeds world coordinates to ``Object.ray_cast`` in the
checked path (the bug); the local-hit check catches it (exit 4) and prints
the measured error.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python ray_cast_space.py --                       # check only
    blender --background --python ray_cast_space.py -- --world-to-object     # must fail
    blender --background --python ray_cast_space.py -- --output r.png        # + render
"""
import bpy, bmesh, sys, os, math, argparse
from mathutils import Matrix, Vector

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

# The target: a unit-half-size cube (local coords in [-1, 1]^3) under a
# transform with every ingredient that separates local from world space.
TARGET_LOC = (0.35, 0.25, 0.80)
TARGET_ROT_Z = math.radians(32.0)
TARGET_SCALE = (1.55, 0.62, 0.62)

# Closed-form hit points, authored in LOCAL face coordinates, plus a tangent
# tilt so the rays arrive obliquely rather than straight down each normal.
# (face axis, face sign, local point on that face, tilt in local tangent space)
RAYS = (
    ("y", -1, (0.55, -1.0, 0.35), (0.35, 0.0, 0.25)),
    ("y", -1, (-0.45, -1.0, -0.30), (-0.30, 0.0, 0.20)),
    ("z", +1, (0.40, 0.30, 1.0), (0.25, -0.35, 0.0)),
    ("z", +1, (-0.60, -0.40, 1.0), (-0.20, -0.30, 0.0)),
    ("x", -1, (-1.0, -0.35, 0.30), (0.0, -0.30, 0.25)),
)
RAY_LEN = 1.7        # world distance from each ray origin to its hit
POS_TOL = 1e-4       # world-space hit tolerance
NRM_TOL = 1e-4       # 1 - dot(normal, expected)
TRAP_MIN = 0.25      # a world-coord Object.ray_cast must miss or land this far off


def build_target():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new("TargetBlock")
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=2.0)
        bm.to_mesh(me)
    finally:
        bm.free()
    obj = bpy.data.objects.new("TargetBlock", me)
    bpy.context.collection.objects.link(obj)
    obj.location = TARGET_LOC
    obj.rotation_euler = (0.0, 0.0, TARGET_ROT_Z)
    obj.scale = TARGET_SCALE
    bpy.context.view_layer.update()
    return obj


def world_rays(obj):
    """Closed-form world rays: (origin, direction, hit point, face normal).

    The hit point is the local face point through matrix_world; the world
    normal is the local face normal through the inverse-transpose 3x3. The
    origin sits RAY_LEN back along the (tilted) incoming direction, in the
    face's outer half-space, so on this convex block the first surface the
    ray meets is that face at that point.
    """
    mw = obj.matrix_world
    n_mat = mw.to_3x3().inverted().transposed()
    out = []
    for axis, sign, p_local, tilt in RAYS:
        n_local = Vector((0.0, 0.0, 0.0))
        n_local["xyz".index(axis)] = sign
        p = mw @ Vector(p_local)
        n = (n_mat @ n_local).normalized()
        incoming = (n_local + Vector(tilt))       # outward-ish, in local space
        d = -(mw.to_3x3() @ incoming).normalized()
        if d.dot(n) >= 0.0:
            raise ValueError(f"ray at {p_local} does not approach its face from outside")
        out.append((p - RAY_LEN * d, d, p, n))
    return out


def object_space(obj, origin, direction):
    """World ray -> the object's local space: the origin through the full
    inverse matrix, the direction through its 3x3 only (no translation)."""
    inv = obj.matrix_world.inverted()
    return inv @ origin, (inv.to_3x3() @ direction).normalized()


def check(obj, world_to_object=False):
    dg = bpy.context.evaluated_depsgraph_get()
    scene = bpy.context.scene
    mw = obj.matrix_world
    n_mat = mw.to_3x3().inverted().transposed()
    rays = world_rays(obj)

    # 1. Scene.ray_cast: world in, world out
    scene_hits = []
    for k, (o, d, p, n) in enumerate(rays):
        ok, loc, nrm, idx, hit_ob, _m = scene.ray_cast(dg, o, d)
        if not ok or hit_ob is None or hit_ob.name != obj.name:
            print(f"ERROR: Scene.ray_cast ray {k} missed the target", file=sys.stderr)
            return 3
        err, nerr = (loc - p).length, 1.0 - nrm.normalized().dot(n)
        if err > POS_TOL or nerr > NRM_TOL:
            print(f"ERROR: Scene.ray_cast ray {k} hit {tuple(round(c, 5) for c in loc)} "
                  f"(error {err:.6f} m, normal error {nerr:.6f}) vs closed form "
                  f"{tuple(round(c, 5) for c in p)}", file=sys.stderr)
            return 3
        scene_hits.append(idx)

    # 2. Object.ray_cast: local in, local out — map both ways
    worst = 0.0
    for k, (o, d, p, n) in enumerate(rays):
        if world_to_object:
            lo, ld = o, d                      # the bug: world coords as if local
        else:
            lo, ld = object_space(obj, o, d)
        ok, loc, nrm, idx = obj.ray_cast(lo, ld, depsgraph=dg)
        if not ok:
            print(f"ERROR: Object.ray_cast ray {k} missed (origin/direction not in "
                  f"object space?)", file=sys.stderr)
            return 4
        p_back = mw @ loc
        n_back = (n_mat @ nrm).normalized()
        err, nerr = (p_back - p).length, 1.0 - n_back.dot(n)
        worst = max(worst, err)
        if err > POS_TOL or nerr > NRM_TOL or idx != scene_hits[k]:
            print(f"ERROR: Object.ray_cast ray {k} mapped back to "
                  f"{tuple(round(c, 5) for c in p_back)}, error {err:.4f} m "
                  f"(normal error {nerr:.4f}, polygon {idx} vs Scene {scene_hits[k]})",
                  file=sys.stderr)
            return 4

    # 3. The trap must actually bite on this setup
    trap_min = math.inf
    for k, (o, d, p, n) in enumerate(rays):
        ok, loc, _nrm, _idx = obj.ray_cast(o, d, depsgraph=dg)
        dev = (mw @ loc - p).length if ok else math.inf
        trap_min = min(trap_min, dev)
    if trap_min < TRAP_MIN:
        print(f"ERROR: world coords fed to Object.ray_cast landed only {trap_min:.4f} m "
              f"from a true hit (< {TRAP_MIN}); the transform does not separate the "
              f"spaces", file=sys.stderr)
        return 5

    trap_txt = "all miss" if trap_min == math.inf else f"closest {trap_min:.3f} m off"
    print(f"rays={len(rays)} scene_hits=exact object_local_hits=exact "
          f"max_mapped_error={worst:.2e} m world_coords_trap={trap_txt}")
    return 0


# --------------------------------------------------------------------------
# Render staging only (not part of the check): a desktop laser scanner. The
# scan line is real: a fan of rays from the head, cast both ways and compared.
# --------------------------------------------------------------------------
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


VASE_LOC, VASE_TURN, VASE_SCALE = (0.55, 0.10, 0.31), math.radians(24.0), (1.22, 1.22, 2.05)
LASER = Vector((-1.20, -1.58, 1.78))
FAN = 260

# Half-section of a neck amphora, unit height: outside from the foot up, then
# back down inside the neck.
SECTION = ((.0, .0), (.172, .0), (.180, .012), (.176, .030), (.128, .046), (.100, .062), (.104, .085), (.165, .155), (.260, .250),
           (.352, .360), (.410, .470), (.428, .560), (.412, .640), (.358, .705), (.268, .752), (.186, .782), (.152, .806),
           (.140, .845), (.140, .890), (.156, .925), (.205, .950), (.226, .962), (.230, .982), (.214, .996), (.186, .994),
           (.150, .960), (.118, .900), (.112, .830), (.120, .790), (.0, .770))


def catmull(pts, steps):
    """Points along a Catmull-Rom curve through pts (tuples of any length)."""
    out = []
    for i in range(len(pts) - 1):
        a, b, c, d = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        for k in range(steps):
            t = k / steps
            out.append(tuple(.5 * (2 * q + (r - p) * t + (2 * p - 5 * q + 4 * r - s) * t * t + (3 * q - p - 3 * r + s) * t ** 3)
                             for p, q, r, s in zip(a, b, c, d)))
    return out + [pts[-1]]


def amphora(mat):
    """Modelled one unit tall; the object's scale, turn and offset make it a
    51 cm pot standing on the turntable, so local and world space differ."""
    me = bpy.data.meshes.new("Amphora")
    bm = bmesh.new()
    try:
        segs = 128
        rings = []
        for r, z in catmull(SECTION[1:-1], 6):
            rings.append([bm.verts.new((r * math.cos(a), r * math.sin(a), z)) for a in (math.tau * k / segs for k in range(segs))])
        for a, b in zip(rings, rings[1:]):
            for k in range(segs):
                bm.faces.new((a[k], a[(k + 1) % segs], b[(k + 1) % segs], b[k]))
        bm.faces.new(rings[0][::-1])
        bm.faces.new(rings[-1])
        for side in (-1, 1):                                  # strap handles, neck to shoulder
            path = catmull(((.120, .905), (.215, .925), (.318, .890), (.352, .815), (.338, .745), (.318, .700)), 8)
            prev = None
            for i, (x, z) in enumerate(path):
                q, p = path[min(i + 1, len(path) - 1)], path[max(i - 1, 0)]
                t = Vector((q[0] - p[0], 0, (q[1] - p[1]) * 1.68)).normalized()
                n = Vector((-t.z, 0, t.x))
                ring = [bm.verts.new((side * (x + n.x * .017 * math.cos(a)), .036 * math.sin(a), z + n.z * .010 * math.cos(a)))
                        for a in (math.tau * k / 16 for k in range(16))]
                if prev:
                    for k in range(16):
                        bm.faces.new((prev[k], prev[(k + 1) % 16], ring[(k + 1) % 16], ring[k]))
                prev = ring
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        for f in bm.faces:
            f.smooth = True
        bm.to_mesh(me)
    finally:
        bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new("Amphora", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location, ob.rotation_euler, ob.scale = VASE_LOC, (0, 0, VASE_TURN), VASE_SCALE
    bpy.context.view_layer.update()
    return ob


def painted_clay():
    """Terracotta with black slip, painted in the pot's own coordinates: solid
    bands, a zigzag on the belly, tongues at the foot."""
    mat = principled("PaintedClay", (.50, .19, .075), 0.0, .52)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tc, sep = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])

    def m(op, *v):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, x in enumerate(v):
            if isinstance(x, (int, float)):
                n.inputs[i].default_value = x
            else:
                nt.links.new(x, n.inputs[i])
        return n.outputs[0]
    x, y, z = sep.outputs
    turn = m("DIVIDE", m("ARCTAN2", y, x), math.tau)
    inside = (lambda lo, hi: m("MULTIPLY", m("GREATER_THAN", z, lo), m("LESS_THAN", z, hi)))
    def zigzag(count, mid, amp, half):
        tri = m("ABSOLUTE", m("SUBTRACT", m("FRACT", m("MULTIPLY", turn, count)), .5))       # 0..0.5
        return m("LESS_THAN", m("ABSOLUTE", m("SUBTRACT", z, m("MULTIPLY_ADD", tri, 4 * amp, mid - amp))), half)
    slip = m("MAXIMUM", inside(-1.0, .075), inside(.345, .362))
    for lo, hi in ((.385, .398), (.628, .641), (.664, .681), (.800, .880), (.945, 2.0)):
        slip = m("MAXIMUM", slip, inside(lo, hi))
    slip = m("MAXIMUM", slip, m("MULTIPLY", inside(.405, .620), zigzag(18, .5125, .072, .021)))
    slip = m("MAXIMUM", slip, m("MULTIPLY", inside(.075, .300),                                   # tongues, narrowing upwards
             m("LESS_THAN", m("ABSOLUTE", m("SUBTRACT", m("FRACT", m("MULTIPLY", turn, 24)), .5)),
               m("MULTIPLY", m("SUBTRACT", .300, z), 1.75))))
    slip = m("MAXIMUM", slip, m("MULTIPLY", inside(.690, .775),
             m("LESS_THAN", m("ABSOLUTE", m("SUBTRACT", m("FRACT", m("MULTIPLY", turn, 36)), .5)), .26)))
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 9.0, 9.0
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    clay = nt.nodes.new("ShaderNodeValToRGB")
    clay.color_ramp.elements[0].position, clay.color_ramp.elements[1].position = .35, .68
    clay.color_ramp.elements[0].color, clay.color_ramp.elements[1].color = (.42, .150, .058, 1), (.60, .245, .105, 1)
    nt.links.new(noise.outputs["Fac"], clay.inputs["Fac"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(slip, mix.inputs[0])
    nt.links.new(clay.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = (.014, .011, .010, 1)
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    nt.links.new(m("SUBTRACT", .60, m("MULTIPLY", slip, .30)), b.inputs["Roughness"])              # the slip fires glossier
    return mat


def glow(name, color, strength, alpha=1.0):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    em, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes["Material Output"]
    em.inputs["Color"].default_value, em.inputs["Strength"].default_value = (*color, 1.0), strength
    if alpha >= 1.0:
        nt.links.new(em.outputs[0], out.inputs["Surface"])
        return mat
    clear, mix = nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = alpha
    nt.links.new(clear.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    mat.surface_render_method = "BLENDED"
    return mat


def scan(vase):
    """Cast the laser fan at the pot through both APIs. Returns the good hits as
    runs of world points, and where the untransformed rays really struck."""
    scene, dg = bpy.context.scene, bpy.context.evaluated_depsgraph_get()
    mw, n_mat = vase.matrix_world, vase.matrix_world.to_3x3().inverted().transposed()
    flat = Vector((VASE_LOC[0], VASE_LOC[1], 0)) - Vector((LASER.x, LASER.y, 0))
    flat.normalize()
    good, bad = [[]], [[]]
    for k in range(FAN):
        pitch = math.radians(-37.0 + 53.0 * k / (FAN - 1))
        d = flat * math.cos(pitch) + Vector((0, 0, math.sin(pitch)))
        ok, loc, nrm, _i, hit, _m = scene.ray_cast(dg, LASER, d)
        lo, ld = object_space(vase, LASER, d)
        ok2, loc2, _n, _i = vase.ray_cast(lo, ld, depsgraph=dg)
        if ok and hit.name == vase.name:
            if not ok2 or (mw @ loc2 - loc).length > POS_TOL:
                raise RuntimeError(f"scan ray {k}: Object.ray_cast and Scene.ray_cast disagree")
            p = loc + nrm.normalized() * .004
            if good[-1] and (good[-1][-1] - p).length > .09:
                good.append([])
            good[-1].append(p)
        ok3, loc3, nrm3, _i = vase.ray_cast(LASER, d, depsgraph=dg)       # the bug: world coordinates as local
        if ok3:
            p = mw @ loc3 + (n_mat @ nrm3).normalized() * .004
            if bad[-1] and (bad[-1][-1] - p).length > .09:
                bad.append([])
            bad[-1].append(p)
    return [r for r in good if len(r) > 2], [r for r in bad if len(r) > 2]


def beam_line(name, runs, radius, mat):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", radius, 2
    for pts in runs:
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        sp.points.foreach_set("co", [c for p in pts for c in (*p, 1.0)])
    cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def scanner(mats):
    """Turntable, plinth, column and laser head."""
    SHELL, DARK, STEEL, LENS, MARK = range(5)
    p, up = Parts(), (lambda a, b, c: Vector((a, b, c)))
    cx, cy = VASE_LOC[0], VASE_LOC[1]
    aim = Vector((cx, cy, 0)) - Vector((LASER.x, LASER.y, 0))
    yaw = math.atan2(aim.y, aim.x)
    out = Vector((LASER.x, LASER.y, 0)) - aim.normalized() * .22
    side = Vector((-math.sin(yaw), math.cos(yaw), 0))
    # one plinth under both: a disc blended into a foot
    foot = [Vector((cx, cy, 0)) + Vector((1.12 * math.cos(a), 1.12 * math.sin(a), 0)) for a in
            (yaw + math.radians(d) for d in range(-140, 141, 7))]
    far = out - aim.normalized() * .34
    foot += [far + side * .42, far - side * .42]
    p.prism([(v.x, v.y) for v in foot], .035, .200, SHELL, .035, up, 5)
    for v in (far + side * .30, far - side * .30, Vector((cx + .75, cy - .6, 0)), Vector((cx + .75, cy + .6, 0)), Vector((cx - .1, cy - .95, 0))):
        p.turn((v.x + aim.normalized().x * .12, v.y + aim.normalized().y * .12, 0), (v.x + aim.normalized().x * .12, v.y + aim.normalized().y * .12, 1),
               [(.075, 0), (.085, .008), (.085, .045)], DARK, 24)
    p.turn((cx, cy, .195), (cx, cy, 1), [(.86, 0), (.86, .035), (.90, .040), (.90, .100), (.885, .115)], DARK, 128)
    for k in range(72):                                        # degree marks on the turntable's edge
        a, major = math.tau * k / 72, k % 6 == 0
        u, v = Vector((math.cos(a), math.sin(a), 0)), Vector((-math.sin(a), math.cos(a), 0))
        lo, w = (.79, .0065) if major else (.835, .0035)
        q = Vector((cx, cy, .3112))
        p.bm.faces.new([p.bm.verts.new(q + u * r + v * s) for r, s in ((lo, -w), (.872, -w), (.872, w), (lo, w))]).material_index = MARK
    rot = Matrix.Rotation(yaw, 3, "Z")
    p.box((out.x, out.y, 1.17), (.20, .30, 1.96), SHELL, .040, rot, 5)                         # column
    face = out + aim.normalized() * .101
    p.box((face.x, face.y, 1.15), (.012, .10, 1.72), DARK, .004, rot)                          # slide
    p.box((out.x, out.y, 2.165), (.24, .34, .035), DARK, .012, rot)
    for s in (-1, 1):
        q = face + side * s * .024
        p.rod((q.x, q.y, .32), (q.x, q.y, 1.99), .009, STEEL, 16)
    head = Vector((LASER.x, LASER.y, LASER.z)) - aim.normalized() * .050
    p.box(tuple(head), (.17, .44, .34), SHELL, .045, rot, 5)                                   # head
    front = head + aim.normalized() * .078
    p.box(tuple(front), (.02, .36, .26), DARK, .008, rot)
    for s, r in ((0, .045), (-.115, .058), (.115, .058)):                                      # laser between two cameras
        q = front + side * s
        d = aim.normalized()
        p.turn(q + d * .008, q + d, [(r, 0), (r, .020), (r * .82, .024), (r * .78, .012)], STEEL, 40)
        p.turn(q + d * .018, q + d, [(r * .78, 0), (r * .5, .006), (r * .2, .008)], LENS, 40)
    flank = -side if side.y > 0 else side                                                      # the side the camera sees
    for z, h in ((1.17, .006), (.62, .006)):                                                   # panel joints in the column
        p.box((out.x, out.y, z), (.206, .306, h), DARK, 0, rot)
    for k in range(7):                                                                         # cooling slots, column and head
        q = out + flank * .149
        p.box((q.x, q.y, .74 + k * .045), (.110, .010, .016), DARK, .004, rot)
        q = head + flank * .219
        p.box((q.x, q.y, head.z - .09 + k * .030), (.080, .010, .010), DARK, .003, rot)
    ctl = out + aim.normalized() * .62 + flank * .17                                           # jog dial and two keys on the foot
    p.turn((ctl.x, ctl.y, .198), (ctl.x, ctl.y, 1), [(.092, 0), (.092, .006), (.078, .010), (.074, .045), (.066, .052)], DARK, 48)
    for k in (1, 2):
        q = ctl + aim.normalized() * (.10 + .10 * k)
        p.turn((q.x, q.y, .198), (q.x, q.y, 1), [(.034, 0), (.034, .012), (.028, .017)], (MARK, STEEL)[k - 1], 32)
    p.turn((out.x, out.y, 2.18), (out.x, out.y, 9), [(.045, 0), (.045, .015), (.030, .020)], LENS, 24)
    return p.object("Scanner", mats)


def render_still(obj, path, engine):
    scene = bpy.context.scene
    bpy.data.objects.remove(obj)                               # the checked block has done its work
    vase = amphora(painted_clay())
    good, bad = scan(vase)
    stage = studio(scene, wall_y=7.0)
    shell = principled("ScannerShell", (.60, .60, .57), 0.0, .38)
    body = scanner([shell, principled("Anodised", (.030, .032, .036), .6, .42), principled("Rod", (.70, .71, .73), 1.0, .18),
                    principled("LensGlass", (.012, .010, .016), 0.0, .04), principled("Marks", (.75, .74, .70), 0.0, .5)])
    line = beam_line("ScanLine", good, .0075, glow("Laser", (1.0, .27, .02), 2.6))
    wrong = beam_line("WrongSpaceLine", bad, .0060, glow("WrongSpace", (1.0, .015, .06), 2.2))
    fan = bpy.data.meshes.new("LaserFan")                      # the sheet of light, pot side cut by the hits
    pts = [q for run in good for q in run]
    faces = [(0, k + 1, k + 2) for k in range(len(pts) - 1) if (pts[k + 1] - pts[k]).length < .30]
    fan.from_pydata([LASER, *pts], [], faces)
    fan.materials.append(glow("LaserSheet", (1.0, .34, .05), .55, .060))
    sheet = bpy.data.objects.new("LaserFan", fan)
    sheet.visible_shadow = False
    scene.collection.objects.link(sheet)
    hero = [vase, body, line] + ([wrong] if bad else [])
    print(f"scan: {len(pts)} of {FAN} rays on the pot, {sum(map(len, bad))} wrong-space hits")

    area_light(scene, "Key", (-2.6, -5.2, 5.0), (.2, 0, .9), 330, 2.4, (1.0, 0.95, 0.87))
    area_light(scene, "Fill", (5.2, -4.0, 2.2), (.2, 0, .9), 75, 4.0, (0.72, 0.84, 1.0))
    area_light(scene, "Rim", (2.4, 3.8, 3.8), (.2, 0, 1.2), 280, 1.8, (0.80, 0.90, 1.0))
    area_light(scene, "Wedge", (3.4, 4.4, 1.8), (3.8, 7.0, 1.7), 170, 2.4, (1.0, 0.63, 0.34))
    return shoot(scene, path, engine, (1.45, -10.3, 3.2), (-.17, 0, 1.0), 60, hero, stage, 6, cycles_samples=96)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="optional: render a still PNG here")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"),
                   help="render engine for --output (cycles for GPU-less hosts)")
    p.add_argument("--world-to-object", action="store_true",
                   help="feed world coords to Object.ray_cast in the checked path (must fail)")
    args = p.parse_args(argv)

    obj = build_target()
    code = check(obj, world_to_object=args.world_to_object)
    if code:
        return code

    if args.output:
        rcode = render_still(obj, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")

    print("ray-cast-space OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
