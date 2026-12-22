"""Four eased keys and a CYCLES modifier swing a Newton's cradle for ever.

A runnable example. A pendulum's small swing is a cosine, and Blender's SINE
interpolation is exactly a quarter of one: ``EASE_IN`` leaves the key at rest
speed and arrives at full speed, ``EASE_OUT`` is the mirror image. So each outer
ball needs only its extreme and its two contacts keyed, and the F-curve between
them is the closed form A * cos(2 pi t / T), not an approximation of it. The
CYCLES F-modifier then repeats that one period for the whole timeline.

The string length is not a free number: L = g * (T / 2 pi) ** 2 for a period of
16 frames at 24 fps is 110.4 mm, a desk cradle's. Checks, on the evaluated
objects, half-frames included:

- 3: over the first period both outer balls follow the closed form;
- 4: five periods later they still do, so the curve repeats instead of holding;
- 5: neighbouring balls touch when they hang and never overlap in any frame;
- 6: the speed handed over at contact is the speed that arrived.

The traps: keys come out BEZIER, and with SINE chosen the default ``AUTO``
easing eases every segment *in*, so the rising ball leaves at rest. Neither
raises. ``--bezier`` and ``--auto-easing`` fail 3. An F-curve holds its last
value past its last key; ``--no-cycles`` fails 4. ``--tight`` spaces the balls
5 percent under a diameter and fails 5.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python fcurve_cycles_cradle.py --
    blender --background --python fcurve_cycles_cradle.py -- --no-cycles   # must fail
    blender --background --python fcurve_cycles_cradle.py -- --output c.png --engine cycles
"""
import argparse
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

# One unit is 10 cm.
FPS, PERIOD = 24, 16                                  # frames; 0.667 s
LENGTH = 9.81 * (PERIOD / FPS / math.tau) ** 2 * 10   # 1.1045 units = 110.4 mm
RADIUS, BALLS = 0.11, 5                               # 22 mm steel balls
SWING = math.radians(34)
PIVOT_Z = 0.30 + RADIUS + 0.13 + LENGTH               # rails above the walnut base
FIRST = 1
ANGLE_TOL, GAP_TOL, SPEED_TOL = 2e-6, 2e-5, 0.02


def closed_form(ball, frame):
    """Swing angle (radians, + is to the right) of one ball at a frame."""
    c = math.cos(math.tau * (frame - FIRST) / PERIOD)
    if ball == 0:
        return -SWING * max(c, 0.0)      # the left ball owns the positive half-wave
    if ball == BALLS - 1:
        return -SWING * min(c, 0.0)      # the right ball the negative one
    return 0.0


def build(bezier=False, auto_easing=False, no_cycles=False, tight=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    pitch = 2 * RADIUS * (0.95 if tight else 1.0)
    balls = []
    for i in range(BALLS):
        me = bpy.data.meshes.new(f"Ball{i}")
        bm = bmesh.new()
        try:                             # modelled hanging from its pivot, so rotation is the swing
            bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=RADIUS,
                                      matrix=Matrix.Translation((0, 0, -LENGTH)))
            for f in bm.faces:
                f.smooth = True
            bm.to_mesh(me)
        finally:
            bm.free()
        ob = bpy.data.objects.new(f"Ball{i}", me)
        ob.location = ((i - (BALLS - 1) / 2) * pitch, 0.0, PIVOT_Z)
        scene.collection.objects.link(ob)
        balls.append(ob)

    # (quarter of the period, angle, easing towards the next key)
    q = PERIOD // 4
    tracks = {
        0: [(0, -SWING, "EASE_IN"), (q, 0.0, "EASE_IN"), (3 * q, 0.0, "EASE_OUT"), (4 * q, -SWING, "EASE_IN")],
        BALLS - 1: [(0, 0.0, "EASE_IN"), (q, 0.0, "EASE_OUT"), (2 * q, SWING, "EASE_IN"), (3 * q, 0.0, "EASE_IN"),
                    (4 * q, 0.0, "EASE_IN")],
    }
    for i, keys in tracks.items():
        ob = balls[i]
        for at, angle, _ease in keys:
            ob.rotation_euler.y = -angle         # +Y rotation swings a hanging ball to -X
            ob.keyframe_insert("rotation_euler", index=1, frame=FIRST + at)
        # Slotted actions (4.4+): curves live in the slot's channelbag
        ad = ob.animation_data
        curve = ad.action.layers[0].strips[0].channelbag(ad.action_slot).fcurves[0]
        for point, (_at, _angle, ease) in zip(curve.keyframe_points, keys):
            point.interpolation = "BEZIER" if bezier else "SINE"
            point.easing = "AUTO" if auto_easing else ease
        if not no_cycles:
            curve.modifiers.new("CYCLES")        # REPEAT before and after is the default
        curve.update()
    return balls


def centres(balls, frame):
    """Evaluated world centre of every ball at a (possibly fractional) frame."""
    whole = math.floor(frame)
    bpy.context.scene.frame_set(whole, subframe=frame - whole)
    dg = bpy.context.evaluated_depsgraph_get()
    return [b.evaluated_get(dg).matrix_world @ Vector((0, 0, -LENGTH)) for b in balls]


def angles(balls, frame):
    return [math.atan2(c.x - b.location.x, PIVOT_Z - c.z) for b, c in zip(balls, centres(balls, frame))]


def check(balls):
    """The check. Returns 0 or an exit code."""
    halves = [k / 2 for k in range(2 * PERIOD + 1)]
    worst = [0.0, 0.0]
    for k, (periods, code) in enumerate(((0, 3), (5, 4))):
        for h in halves:
            f = FIRST + periods * PERIOD + h
            for i, got in enumerate(angles(balls, f)):
                err = abs(got - closed_form(i, f))
                worst[k] = max(worst[k], err)
                if err > ANGLE_TOL:
                    what = "leaves the cosine" if code == 3 else "stopped repeating the first period"
                    print(f"ERROR: ball {i} {what} at frame {f}: {math.degrees(got):.3f} deg, closed form "
                          f"{math.degrees(closed_form(i, f)):.3f}", file=sys.stderr)
                    return code
    tightest = math.inf
    for h in halves:
        c = centres(balls, FIRST + h)
        gaps = [(b - a).length - 2 * RADIUS for a, b in zip(c, c[1:])]
        tightest = min(tightest, *gaps)
        if min(gaps) < -GAP_TOL or max(gaps[1:-1]) > GAP_TOL:
            print(f"ERROR: at frame {FIRST + h} neighbours are {min(gaps):+.4f} apart, "
                  f"0 is touching", file=sys.stderr)
            return 5
    contact, d = FIRST + PERIOD // 4, 0.05
    arriving = (angles(balls, contact)[0] - angles(balls, contact - d)[0]) / d
    leaving = (angles(balls, contact + d)[-1] - angles(balls, contact)[-1]) / d
    if abs(leaving / arriving - 1) > SPEED_TOL or abs(arriving / (SWING * math.tau / PERIOD) - 1) > SPEED_TOL:
        print(f"ERROR: {arriving:.4f} rad/frame arrives at contact and {leaving:.4f} leaves", file=sys.stderr)
        return 6
    print(f"balls={BALLS} length={LENGTH * 100:.1f} mm period={PERIOD} frames err_first={worst[0]:.1e} "
          f"err_sixth={worst[1]:.1e} min_gap={tightest:+.1e} speed_in={arriving:.4f} out={leaving:.4f} rad/frame")
    return 0


# --------------------------------------------------------------------------
# Render staging only (runs after the check; never part of it)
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
        if matrix:
            ob.matrix_world = matrix
        bpy.context.scene.collection.objects.link(ob)
        return ob


def walnut():
    """Oiled walnut, its figure running along X."""
    mat = principled("Walnut", (.08, .035, .016), 0.0, .34)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = .45, .16
    tc, mp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (.55, 5.0, 5.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 2.4, 9.0
    noise.inputs["Distortion"].default_value = 1.1
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = .32, .70
    ramp.color_ramp.elements[0].color = (.030, .012, .006, 1)
    ramp.color_ramp.elements[1].color = (.190, .086, .038, 1)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return mat


def tube(name, runs, radius, mat, cyclic=False):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.use_fill_caps = "3D", radius, 6, True
    for pts in runs:
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        sp.points.foreach_set("co", [c for p in pts for c in (*p, 1.0)])
        sp.use_smooth, sp.use_cyclic_u = True, cyclic
    cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def render_still(balls, path, engine):
    scene = bpy.context.scene
    stage = studio(scene, wall_y=7.0)
    scene.frame_set(FIRST + PERIOD // 2)                 # the right ball at the top of its swing
    steel = principled("PolishedSteel", (.80, .81, .83), 1.0, .045)
    chrome = principled("FrameChrome", (.74, .75, .78), 1.0, .12)
    nylon = principled("Line", (.72, .74, .78), 0.0, .35)
    felt = principled("Felt", (.012, .013, .014), 0.0, .95)
    depth, half, rail_r = .62, .94, .034

    p = Parts()                                          # base board on felt feet
    p.box((0, 0, .165), (2.16, 1.56, .23), 0, .035, None, 5)
    for x in (-.9, .9):
        for y in (-.6, .6):
            p.turn((x, y, 0), (x, y, 1), [(.075, 0), (.085, .008), (.085, .06)], 1, 32)
    hero = [p.object("Base", [walnut(), felt])]

    hoops, bend = [], .16                                # two bent-rod hoops
    for y in (-depth, depth):
        pts = [(-half, y, .26)] + [(-half + bend - bend * math.cos(a), y, PIVOT_Z - bend + bend * math.sin(a))
                                  for a in (math.pi / 2 * k / 14 for k in range(15))]
        hoops.append(pts + [(-x, yy, z) for x, yy, z in pts[::-1]])
    hero.append(tube("Hoops", hoops, rail_r, chrome))
    p = Parts()                                          # turned collars where the hoops enter the base
    for x in (-half, half):
        for y in (-depth, depth):
            p.turn((x, y, .278), (x, y, 1), [(.075, 0), (.080, .006), (.080, .026), (.070, .036), (.044, .042)], 0, 40)
    hero.append(p.object("Collars", [chrome]))

    p_pin = Parts()
    for ob in balls:
        ob.data.materials.append(steel)
        top = -LENGTH + RADIUS
        # a V of line from a small eye on the ball to a ferrule on each rail
        line = tube(f"{ob.name}.Line", [[(0, s * depth, 0), (0, 0, top + .030)] for s in (-1, 1)], .0042, nylon)
        line.parent = ob
        eye = Parts()
        eye.turn((0, 0, top - .006), (0, 0, 1), [(.026, 0), (.026, .010), (.014, .016), (.014, .032), (.009, .040)], 0, 24)
        eye = eye.object(f"{ob.name}.Eye", [chrome])
        eye.parent = ob
        hero += [ob, line, eye]
        for y in (-depth, depth):
            x = ob.location.x
            p_pin.turn((x - .022, y, PIVOT_Z), (x + 1, y, PIVOT_Z), [(rail_r + .004, 0), (rail_r + .012, .006), (rail_r + .012, .038), (rail_r + .004, .044)], 0, 32)
    hero.append(p_pin.object("Ferrules", [chrome]))

    # Polished steel shows its surroundings, so the lights are the shading: a long
    # soft box overhead, a tall strip each side, and dark stage between them.
    area_light(scene, "Key", (-2.6, -3.2, 4.0), (0, 0, .8), 150, 2.4, (1.0, 0.95, 0.87))
    area_light(scene, "Overhead", (.3, .3, 4.4), (.1, 0, .6), 85, 1.6, (1.0, 0.98, 0.95))
    area_light(scene, "Fill", (4.2, -2.6, 1.6), (0, 0, .8), 34, 2.2, (0.70, 0.84, 1.0))
    area_light(scene, "Rim", (1.8, 3.4, 2.6), (0, 0, .9), 110, 1.6, (0.80, 0.90, 1.0))
    area_light(scene, "Wedge", (2.6, 4.4, 1.8), (3.2, 7.0, 1.5), 130, 2.4, (1.0, 0.63, 0.34))
    return shoot(scene, path, engine, (-2.75, -7.0, 2.55), (.08, 0, .71), 62, hero, stage, 7, cycles_samples=96)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--bezier", action="store_true", help="falsification: keys left on BEZIER interpolation")
    p.add_argument("--auto-easing", action="store_true", help="falsification: SINE keys left on AUTO easing")
    p.add_argument("--no-cycles", action="store_true", help="falsification: no CYCLES modifier")
    p.add_argument("--tight", action="store_true", help="falsification: balls closer than a diameter")
    args = p.parse_args(argv)

    balls = build(args.bezier, args.auto_easing, args.no_cycles, args.tight)
    code = check(balls)
    if code:
        return code
    if args.output:
        code = render_still(balls, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("fcurve-cycles-cradle OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
