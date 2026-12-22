"""A rigid-body domino run, simulated headless and measured frame by frame.

A runnable example. 132 dominoes of the real 48 x 24 x 7.5 mm proportion stand
a constant arc length apart on an Archimedean spiral; a rolling ball tips the
outermost one. The run is simulated by Blender's rigid-body world, read back
through the depsgraph at every frame, and checked:

- 3: nothing moves until the ball arrives: every domino is still upright;
- 4: at the last frame every domino has fallen;
- 5: they fall in order, one after another, along the whole spiral;
- 6: the wave settles to a steady speed: over the middle of the run, each
  quarter takes the same time within SPEED_BAND.

The traps: the rigid-body world only advances from one frame to the next.
``--jump`` goes straight to the last frame with one ``frame_set``, nothing is
simulated, no error is raised, and it fails 4. The point cache ends at frame 250
whatever the scene's range is, so a longer run freezes there: ``--default-cache``
fails 4 with the wave stopped partway. ``--wide`` stands the dominoes further
apart than they are tall and fails 4. A BOX shape is centred on the object's
origin whatever the mesh does, so ``--offset-table`` puts the collision box half
a unit above the table top, shoves every domino over at once and fails 3.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python rigid_body_domino_spiral.py --
    blender --background --python rigid_body_domino_spiral.py -- --jump      # must fail
    blender --background --python rigid_body_domino_spiral.py -- --output d.png --engine cycles
"""
import argparse
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

# One unit is 10 cm, so the solver works at a size it is stable at.
THICK, WIDE, TALL = 0.075, 0.24, 0.48
COUNT, SPACING = 132, 0.205             # arc length from one domino to the next
R_INNER, ARM_PITCH = 0.42, 0.44         # spiral: r grows by ARM_PITCH every turn
FPS, LAST = 60, 700
BALL_R, ROLL = 0.27, 24                 # the ball rolls in for ROLL frames, then stops
FALLEN, TIPPING, UPRIGHT = math.radians(50), math.radians(12), math.radians(0.5)
SPEED_BAND = 0.25


def spiral(spacing):
    """COUNT (position, heading) pairs from the outside in, a constant arc
    length apart: r = R_INNER + b * theta, stepped by ds = sqrt(r^2 + b^2) dtheta."""
    b = ARM_PITCH / math.tau
    theta, out, fine = 0.0, [], 40
    for _ in range(COUNT):
        r = R_INNER + b * theta
        radial = Vector((math.cos(theta), math.sin(theta), 0))
        along = Vector((-math.sin(theta), math.cos(theta), 0)) * r + radial * b
        out.append((radial * r, -along.normalized()))        # heading inwards
        for _ in range(fine):
            theta += spacing / fine / math.hypot(R_INNER + b * theta, b)
    return out[::-1]


def domino_mesh():
    me = bpy.data.meshes.new("Domino")
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, verts=bm.verts, vec=(THICK, WIDE, TALL))
        bm.to_mesh(me)
    finally:
        bm.free()
    return me


def build(wide=False, default_cache=False, offset_table=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_end = LAST
    path = spiral(1.15 * TALL if wide else SPACING)
    me = domino_mesh()
    dominoes = []
    for i, (at, heading) in enumerate(path):
        ob = bpy.data.objects.new(f"Domino.{i:03d}", me)
        ob.location = (at.x, at.y, TALL / 2)
        ob.rotation_euler.z = math.atan2(heading.y, heading.x)    # local +X is the way it falls
        scene.collection.objects.link(ob)
        dominoes.append(ob)

    # A BOX shape is centred on the object's origin, not on its mesh. The table is a
    # slab from z = -1 to 0, so its origin has to sit at -0.5.
    drop = 0.0 if offset_table else 0.5
    table_me = bpy.data.meshes.new("Table")
    table_me.from_pydata([(x, y, z + drop) for z in (-1, 0) for x, y in ((-20, -20), (20, -20), (20, 20), (-20, 20))], [],
                         [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    table = bpy.data.objects.new("Table", table_me)
    table.location.z = -drop
    ball_me = bpy.data.meshes.new("Ball")
    bm = bmesh.new()
    try:
        bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=BALL_R)
        bm.to_mesh(ball_me)
    finally:
        bm.free()
    ball = bpy.data.objects.new("Ball", ball_me)
    for ob in (table, ball):
        scene.collection.objects.link(ob)

    # The ball is animated, not simulated: it rolls up to the first domino and
    # half a thickness past it, which is enough to tip it.
    at, heading = path[0]
    stop = at - heading * (THICK / 2 + BALL_R - 0.075)
    for frame, d in ((1, 0.55), (ROLL, 0.0)):
        p = stop - heading * d
        ball.location = (p.x, p.y, BALL_R)
        ball.keyframe_insert("location", frame=frame)

    bpy.ops.rigidbody.world_add()
    world = scene.rigidbody_world
    world.substeps_per_frame, world.solver_iterations = 10, 20
    if not default_cache:
        world.point_cache.frame_end = LAST        # 250 unless you say so
    view = bpy.context.view_layer
    for group, kind in ((dominoes, "ACTIVE"), ([table, ball], "PASSIVE")):
        for ob in view.objects:
            ob.select_set(False)
        for ob in group:
            ob.select_set(True)
        view.objects.active = group[0]
        bpy.ops.rigidbody.objects_add(type=kind)
    for ob in dominoes:
        rb = ob.rigid_body
        rb.collision_shape, rb.mass = "BOX", 0.011
        rb.friction, rb.restitution = 0.35, 0.05
        rb.use_margin, rb.collision_margin = True, 0.001     # the 0.04 default is half a domino
    for ob, shape in ((table, "BOX"), (ball, "SPHERE")):
        ob.rigid_body.collision_shape = shape
        ob.rigid_body.friction = 0.6
    table.rigid_body.use_margin, table.rigid_body.collision_margin = True, 0.001
    ball.rigid_body.kinematic = True
    return dominoes, ball


def tilts(dominoes):
    """Angle of every domino's own Z axis from vertical, off the evaluated pose."""
    dg = bpy.context.evaluated_depsgraph_get()
    return [math.acos(max(-1.0, min(1.0, ob.evaluated_get(dg).matrix_world.col[2].normalized().z)))
            for ob in dominoes]


def check(dominoes, jump=False):
    """The check. Returns (exit code, frame each domino tipped at)."""
    scene = bpy.context.scene
    tipped = [None] * COUNT
    frames = (1, LAST) if jump else range(1, LAST + 1)
    now = [0.0] * COUNT
    for f in frames:
        scene.frame_set(f)
        now = tilts(dominoes)
        if f == ROLL // 2 and max(now) > UPRIGHT:
            print(f"ERROR: a domino leans {math.degrees(max(now)):.2f} deg before the ball arrives", file=sys.stderr)
            return 3, tipped
        for i, a in enumerate(now):
            if tipped[i] is None and a > TIPPING:
                tipped[i] = f
        if min(now) > FALLEN and f > max(t or LAST for t in tipped) + 20:
            break                                 # all down and settled
    up = [i for i, a in enumerate(now) if a < FALLEN]
    if up:
        print(f"ERROR: {len(up)} of {COUNT} dominoes still stand at frame {scene.frame_current}, "
              f"from number {up[0]} on", file=sys.stderr)
        return 4, tipped
    late = [i for i in range(1, COUNT) if tipped[i] < tipped[i - 1]]
    if late:
        print(f"ERROR: domino {late[0]} tipped before the one in front of it", file=sys.stderr)
        return 5, tipped
    marks = [tipped[int(COUNT * q)] for q in (0.15, 0.35, 0.55, 0.75, 0.95)]
    spans = [b - a for a, b in zip(marks, marks[1:])]
    mean = sum(spans) / len(spans)
    if max(abs(s / mean - 1) for s in spans) > SPEED_BAND:
        print(f"ERROR: the wave is not steady: equal stretches took {spans} frames", file=sys.stderr)
        return 6, tipped
    speed = 0.2 * COUNT * SPACING / (mean / FPS)
    print(f"dominoes={COUNT} fallen={COUNT} first={tipped[0]} last={tipped[-1]} stretches={spans} frames "
          f"wave={speed:.2f} units/s")
    return 0, tipped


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
PIPS = {0: (), 1: ((0, 0),), 2: ((-1, -1), (1, 1)), 3: ((-1, -1), (0, 0), (1, 1)),
        4: ((-1, -1), (-1, 1), (1, -1), (1, 1)), 5: ((-1, -1), (-1, 1), (0, 0), (1, -1), (1, 1)),
        6: ((-1, -1), (-1, 0), (-1, 1), (1, -1), (1, 0), (1, 1))}
BODY, INK, BRASS = range(3)


def tile_mesh(low, high, mats):
    """A rounded tile with drilled, painted pips, a score line and a brass
    spinner on the face that ends up on top (local -X)."""
    me = bpy.data.meshes.new(f"Tile{low}{high}")
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, verts=bm.verts, vec=(THICK, WIDE, TALL))
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.011, segments=4, profile=0.6, affect="EDGES")
        face = -THICK / 2

        def disc(y, z, r, depth, mat, dome):
            rings = [(r, -0.0006), (r * .82, depth * .55), (r * .5, depth), (0.0, depth * 1.12)]
            prev = None
            for rad, d in rings:
                x = face - 0.0004 + (d if not dome else -d)
                if rad:
                    ring = [bm.verts.new((x, y + rad * math.cos(a), z + rad * math.sin(a)))
                            for a in (math.tau * k / 20 for k in range(20))]
                    new = [] if prev is None else [bm.faces.new((prev[k], prev[(k + 1) % 20], ring[(k + 1) % 20], ring[k]))
                                                   for k in range(20)]
                    prev = ring
                else:
                    tip = bm.verts.new((x, y, z))
                    new = [bm.faces.new((prev[k], prev[(k + 1) % 20], tip)) for k in range(20)]
                for f in new:
                    f.material_index = mat

        # A pip is a painted dot just proud of the face: at 2 mm across, the
        # shading of a real dimple and of a painted dot are the same few pixels.
        for n, mid in ((low, -TALL / 4), (high, TALL / 4)):
            for a, b in PIPS[n]:
                disc(a * .064, mid + b * .062, .0185, .0012, INK, True)
        disc(0, 0, .017, .007, BRASS, True)
        for s in (-1, 1):
            quad = [bm.verts.new((face - .0008, y, z)) for y, z in
                    ((s * .025, -.0035), (s * .100, -.0035), (s * .100, .0035), (s * .025, .0035))]
            bm.faces.new(quad).material_index = INK
        for f in bm.faces:
            f.smooth = True
        bm.to_mesh(me)
    finally:
        bm.free()
    me.set_sharp_from_angle(angle=math.radians(50))
    for m in mats:
        me.materials.append(m)
    return me


def tile_material():
    """Lacquered tile whose colour comes from the object, so 132 objects share
    28 meshes and one material."""
    mat = principled("TileLacquer", (.8, .8, .8), 0.0, .24)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = .6, .08
    info = nt.nodes.new("ShaderNodeObjectInfo")
    nt.links.new(info.outputs["Color"], b.inputs["Base Color"])
    return mat


def run_colour(t):
    """Teal at the start of the run, through ivory, to orange at its heart."""
    stops = ((0.0, (.012, .130, .150)), (.30, (.040, .330, .340)), (.55, (.78, .70, .52)), (.78, (.90, .36, .040)),
             (1.0, (.62, .075, .018)))
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if t <= b:
            k = (t - a) / (b - a)
            return (*(x + (y - x) * k for x, y in zip(ca, cb)), 1.0)
    return (*stops[-1][1], 1.0)


def render_still(dominoes, ball, tipped, path, engine):
    scene = bpy.context.scene
    shown = tipped[int(COUNT * .60)] + 6                  # the wave is well into the spiral
    for f in range(1, shown + 1):
        scene.frame_set(f)                                # step to it: the cache is already there
    dg = bpy.context.evaluated_depsgraph_get()
    poses = [ob.evaluated_get(dg).matrix_world.copy() for ob in dominoes]
    ball_at = ball.evaluated_get(dg).matrix_world.translation.copy()
    bpy.ops.rigidbody.world_remove()                      # stage plain copies of the simulated pose
    for ob in [*dominoes, ball, bpy.data.objects["Table"]]:
        bpy.data.objects.remove(ob)

    stage = studio(scene, wall_y=9.0)
    mats = [tile_material(), principled("PipInk", (.010, .010, .011), 0.0, .35),
            principled("SpinnerBrass", (.80, .55, .22), 1.0, .25)]
    deck = [(a, b) for b in range(7) for a in range(b + 1)]        # the 28 tiles of a double-six set
    meshes = {}
    hero = []
    for i, m in enumerate(poses):
        pair = deck[(i * 11) % len(deck)]
        me = meshes.setdefault(pair, None) or tile_mesh(*pair, mats)
        meshes[pair] = me
        ob = bpy.data.objects.new(f"Tile.{i:03d}", me)
        ob.matrix_world = m
        ob.color = run_colour(i / (COUNT - 1))
        scene.collection.objects.link(ob)
        hero.append(ob)
    me = bpy.data.meshes.new("SteelBall")
    bm = bmesh.new()
    try:
        bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=BALL_R)
        for f in bm.faces:
            f.smooth = True
        bm.to_mesh(me)
    finally:
        bm.free()
    me.materials.append(principled("BallSteel", (.78, .79, .81), 1.0, .07))
    steel = bpy.data.objects.new("SteelBall", me)
    steel.location = ball_at
    scene.collection.objects.link(steel)
    hero.append(steel)

    area_light(scene, "Key", (-3.6, -2.2, 4.6), (0, 0, .2), 330, 1.8, (1.0, 0.95, 0.87))
    area_light(scene, "Fill", (4.6, -4.0, 2.6), (0, 0, .2), 60, 4.0, (0.72, 0.84, 1.0))
    area_light(scene, "Rim", (1.6, 4.4, 3.0), (0, 0, .2), 210, 2.0, (0.80, 0.90, 1.0))
    area_light(scene, "Wedge", (3.0, 6.0, 2.2), (3.6, 9.0, 1.8), 210, 2.8, (1.0, 0.63, 0.34))
    return shoot(scene, path, engine, (-1.35, -5.85, 4.45), (-.03, -.15, .10), 50, hero, stage, 7, cycles_samples=96)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--jump", action="store_true", help="falsification: one frame_set to the last frame")
    p.add_argument("--default-cache", action="store_true", help="falsification: point cache left ending at 250")
    p.add_argument("--wide", action="store_true", help="falsification: dominoes further apart than they are tall")
    p.add_argument("--offset-table", action="store_true", help="falsification: table origin on its surface, not its centre")
    args = p.parse_args(argv)

    dominoes, ball = build(args.wide, args.default_cache, args.offset_table)
    code, tipped = check(dominoes, args.jump)
    if code:
        return code
    if args.output:
        code = render_still(dominoes, ball, tipped, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("rigid-body-domino-spiral OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
