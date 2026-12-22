"""Drivers chained wheel to wheel run a clock movement whose teeth never touch.

A runnable example. Nothing in this clock is keyframed. The pendulum and the
escape wheel are driven from the frame number; every other wheel is driven by
the one it meshes with, through ``-angle * teeth / teeth``. A half-second
pendulum (248.5 mm) lets the 30-tooth escape wheel turn once in 30 seconds, and
8:96 and 8:80 pinion pairs slow that to one turn an hour for the minute hand.
Another two pairs, 12:36 and 10:40, turn the hour hand once in twelve. Checks, on
the evaluated objects:

- 3: the hands show the time: closed form at nine instants over twelve hours;
- 4: in all five gear pairs no tooth passes through another, at sixteen steps
  across one tooth pitch of each pair;
- 5: the escapement is dead-beat: through a whole period, sampled eight times a
  frame, no tooth of the escape wheel enters a pallet.

The traps: meshing gears turn opposite ways. Drop the minus sign from both pairs
of the motion work and the hands still tell the right time, because two mistakes
cancel, but the teeth run through each other: ``--same-sense`` fails 4. So does
``--no-phase``, which cuts every wheel with a tooth at twelve o'clock instead of
turning it to fit its neighbour. ``--wrong-ratio`` miscounts one wheel by a tooth
and fails 3. ``--smooth-escape`` turns the escape wheel evenly and fails 5.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python driver_clock_movement.py --
    blender --background --python driver_clock_movement.py -- --same-sense   # must fail
    blender --background --python driver_clock_movement.py -- --output c.png --engine cycles
"""
import argparse
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

# One unit is 10 cm. Arbors run along Y; angles are clockwise seen from the front,
# which is a positive rotation about +Y.
FPS, BEAT = 24, 12                                   # frames in one half-second swing
PENDULUM = 9.81 * (BEAT / FPS / math.pi) ** 2 * 10   # 2.485 units
ESCAPE_TEETH, ESCAPE_R = 30, 0.62
SWING = math.radians(3.0)
PALLET = 0.085 * ESCAPE_R                            # thickness of a pallet
CLEAR = math.radians(0.35)                           # both pallets clear the teeth by this at mid-swing
DROP = (0.46, 0.54)                                  # the part of a beat in which the wheel escapes


def place(origin, distance, degrees):
    a = math.radians(degrees)
    return (origin[0] + distance * math.sin(a), origin[1] + distance * math.cos(a))


# (driven, driver, module): the wheels in mesh, by name; distances follow from teeth
TEETH = {"Great": 96, "MinutePinion": 12, "Centre": 96, "ThirdPinion": 8, "Third": 80, "EscapePinion": 8,
         "Cannon": 12, "MotionWheel": 36, "MotionPinion": 10, "Hour": 40}
MODULE = {"Great": .030, "MinutePinion": .030, "Centre": .022, "ThirdPinion": .022, "Third": .020,
          "EscapePinion": .020, "Cannon": .0125, "MotionWheel": .0125, "MotionPinion": .012, "Hour": .012}
PAIRS = [("Great", "MinutePinion"), ("Centre", "ThirdPinion"), ("Third", "EscapePinion"),
         ("MotionWheel", "Cannon"), ("Hour", "MotionPinion")]


def pitch_radius(name):
    return MODULE[name] * TEETH[name] / 2


def reach(a, b):
    return pitch_radius(a) + pitch_radius(b)


MINUTE = (-0.47, 2.52)
GREAT = place(MINUTE, reach("Great", "MinutePinion"), 242)
THIRD = place(MINUTE, reach("Centre", "ThirdPinion"), 112)
ESCAPE = place(THIRD, reach("Third", "EscapePinion"), 54)
MOTION = place(MINUTE, reach("Cannon", "MotionWheel"), 200)
PALLETS = (ESCAPE[0], ESCAPE[1] + math.sqrt(2) * ESCAPE_R)     # tangents to the wheel at +-45 degrees meet here
CENTRE = {"Great": GREAT, "MinutePinion": MINUTE, "Centre": MINUTE, "ThirdPinion": THIRD, "Third": THIRD,
          "EscapePinion": ESCAPE, "Cannon": MINUTE, "MotionWheel": MOTION, "MotionPinion": MOTION, "Hour": MINUTE}
# Y of each wheel's middle and its thickness, front to back
SLAB = {"Hour": (-.975, .035), "MotionPinion": (-.975, .070), "MotionWheel": (-.875, .035), "Cannon": (-.875, .070),
        "Escape": (-.50, .045), "Third": (-.24, .050), "EscapePinion": (-.24, .12), "Centre": (.04, .055),
        "ThirdPinion": (.04, .13), "Great": (.42, .080), "MinutePinion": (.42, .16)}


def epicycloid(r, rho, height):
    """(radius, angle) along the epicycloid a circle of radius rho draws rolling
    on a circle of radius r, from the pitch circle out to ``height`` above it."""
    out = []
    for k in range(60):
        u = k * 0.012 * (rho / r) ** 0.5
        x = (r + rho) * math.cos(u) - rho * math.cos((r + rho) / rho * u)
        y = (r + rho) * math.sin(u) - rho * math.sin((r + rho) / rho * u)
        rad = math.hypot(x, y)
        if rad > r + height:
            break
        out.append((rad, math.atan2(y, x)))
    return out


def wheel_outline(name, mate):
    """One tooth of a clock wheel, as (radius, angle) pairs: an epicycloid drawn
    by half the pinion's pitch circle, standing on radial flanks. That curve and
    the pinion's radial leaves are conjugate, so the pair turns at a constant ratio."""
    r, n, m = pitch_radius(name), TEETH[name], MODULE[name]
    half = math.pi / 2 / n
    tip = [(rad, a) for rad, a in epicycloid(r, pitch_radius(mate) / 2, 1.3 * m) if a < half * .82]
    flank = [(r - 1.5 * m, -half)] + [(rad, a - half) for rad, a in tip[::2]]
    return flank + [(rad, -a) for rad, a in flank[::-1]]


def pinion_outline(name, mate):
    """One pinion leaf: radial flanks 1.2 modules apart under a round top."""
    r, m = pitch_radius(name), MODULE[name]
    half = .60 * m / r
    top = [(r + .60 * m * math.sin(a), -half * math.cos(a)) for a in (math.pi * k / 10 for k in range(11))]
    return [(r - 1.75 * m, -half)] + top + [(r - 1.75 * m, half)]


def toothed(name, teeth, outline, bore, depth, offset):
    """A toothed ring: ``outline`` repeated round the rim, closed on a round
    bore. Each tooth is capped as a polygon of its own, so undercut teeth stay
    undercut; the web below them is a plain ring from root to bore."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        k, ends = len(outline), (outline[0][1], outline[-1][1])
        rim, hole = [], []
        for y in (-depth / 2, depth / 2):
            turns = [offset + math.tau * t / teeth for t in range(teeth)]
            rim.append([bm.verts.new((rad * math.sin(t + a), y, rad * math.cos(t + a))) for t in turns for rad, a in outline])
            hole.append([bm.verts.new((bore * math.sin(t + a), y, bore * math.cos(t + a))) for t in turns for a in ends])
        n, h = teeth * k, teeth * 2
        for i in range(n):
            bm.faces.new((rim[0][i], rim[0][(i + 1) % n], rim[1][(i + 1) % n], rim[1][i]))
        for i in range(h):
            j = (i + 1) % h
            bm.faces.new((hole[0][i], hole[1][i], hole[1][j], hole[0][j]))
            t, last = divmod(i, 2)
            p, q = (t * k + k - 1, (t + 1) % teeth * k) if last else (t * k, t * k + k - 1)
            for side in (0, 1):
                bm.faces.new((rim[side][p], rim[side][q], hole[side][j], hole[side][i]))
        for t in range(teeth):
            for side in (0, 1):
                bm.faces.new(rim[side][t * k:t * k + k])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
    finally:
        bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def pallet_mesh():
    """Two pallets: sectors about the pallet arbor whose faces, one pallet
    thickness apart, are arcs centred on it. A tooth resting on such an arc is
    not pushed back as the anchor swings on: that is what dead-beat means."""
    me = bpy.data.meshes.new("Anchor")
    bm = bmesh.new()
    try:
        for side in (-1, 1):
            rows = []
            for k in range(9):
                a = math.radians(180) + side * -(math.radians(45) + CLEAR + math.radians(13) * k / 8)
                rows.append([bm.verts.new((r * math.sin(a), y, r * math.cos(a))) for r, y in
                             ((ESCAPE_R - PALLET / 2, -.05), (ESCAPE_R + PALLET / 2, -.05),
                              (ESCAPE_R + PALLET / 2, .05), (ESCAPE_R - PALLET / 2, .05))])
            for a, b in zip(rows, rows[1:]):
                for i in range(4):
                    bm.faces.new((a[i], a[(i + 1) % 4], b[(i + 1) % 4], b[i]))
            bm.faces.new(rows[0])
            bm.faces.new(rows[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
    finally:
        bm.free()
    return me


def drive(ob, expression, source=None):
    """Drive ob's rotation about its arbor, reading ``source``'s if given."""
    fc = ob.driver_add("rotation_euler", 1)
    fc.driver.type = "SCRIPTED"
    if source is not None:
        var = fc.driver.variables.new()
        var.name, var.type = "a", "SINGLE_PROP"
        var.targets[0].id = source
        var.targets[0].data_path = "rotation_euler.y"
    fc.driver.expression = expression


def build(wrong_ratio=False, same_sense=False, no_phase=False, smooth_escape=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_end = 1048574
    offset = {"Centre": 0.0, "Third": 0.0, "Cannon": 0.0, "MotionPinion": 0.0, "Great": 0.0}

    def fit(a, b):
        """Turn wheel b so a space of it faces the tooth wheel a would have on
        the line of centres."""
        if no_phase:
            return 0.0
        (xa, za), (xb, zb) = CENTRE[a], CENTRE[b]
        line = math.atan2(xb - xa, zb - za)
        return line + math.pi + math.pi / TEETH[b] + (line - offset[a]) * TEETH[a] / TEETH[b]

    parts = {}
    for a, b in (("Centre", "ThirdPinion"), ("Third", "EscapePinion"), ("Great", "MinutePinion"),
                 ("Cannon", "MotionWheel"), ("MotionPinion", "Hour")):
        offset[b] = fit(a, b)
    for wheel, pinion in PAIRS:
        for name, mate, outline in ((wheel, pinion, wheel_outline(wheel, pinion)), (pinion, wheel, pinion_outline(pinion, wheel))):
            r, m = pitch_radius(name), MODULE[name]
            bore = r - 4.6 * m if name == wheel else r * .42
            ob = toothed(name, TEETH[name], outline, bore, SLAB[name][1], offset[name])
            ob.location = (CENTRE[name][0], SLAB[name][0], CENTRE[name][1])
            parts[name] = ob
    # Escape wheel: undercut teeth, tips leading. A tip rests on the entry pallet's outer
    # face, half a pallet short of 45 degrees, with a hair of clearance.
    rest = -math.pi / 4 - (PALLET / 2 + .0016) / ESCAPE_R
    d = math.radians
    tooth = [(.80 * ESCAPE_R, d(-9.3)), (.815 * ESCAPE_R, d(-6.6)), (.90 * ESCAPE_R, d(-3.6)), (ESCAPE_R, d(-.75)),
             (ESCAPE_R, 0.0), (.90 * ESCAPE_R, d(-1.3)), (.81 * ESCAPE_R, d(-2.5))]
    ob = toothed("Escape", ESCAPE_TEETH, tooth, .70 * ESCAPE_R, SLAB["Escape"][1], rest)
    ob.location = (ESCAPE[0], SLAB["Escape"][0], ESCAPE[1])
    parts["Escape"] = ob
    ob = bpy.data.objects.new("Anchor", pallet_mesh())
    ob.location = (PALLETS[0], SLAB["Escape"][0], PALLETS[1])
    scene.collection.objects.link(ob)
    parts["Anchor"] = ob

    # The clock. ``frame`` is the only input; all of these are simple expressions,
    # so they run without Python auto-execution.
    step = math.tau / ESCAPE_TEETH / 2
    beats = f"frame/{BEAT}"
    drive(parts["Anchor"], f"-{SWING!r}*cos(pi*{beats})")
    if smooth_escape:
        drive(parts["Escape"], f"{step!r}*{beats}")
    else:
        drive(parts["Escape"], f"{step!r}*(floor({beats})+smoothstep({DROP[0]},{DROP[1]},{beats}-floor({beats})))")
    turn = {**TEETH, "Third": 81 if wrong_ratio else 80}
    sign = "" if same_sense else "-"
    drive(parts["EscapePinion"], "a", parts["Escape"])                          # same arbor
    drive(parts["Third"], f"-a*{TEETH['EscapePinion']}/{turn['Third']}", parts["EscapePinion"])
    drive(parts["ThirdPinion"], "a", parts["Third"])
    drive(parts["Centre"], f"-a*{TEETH['ThirdPinion']}/{TEETH['Centre']}", parts["ThirdPinion"])
    drive(parts["MinutePinion"], "a", parts["Centre"])
    drive(parts["Great"], f"-a*{TEETH['MinutePinion']}/{TEETH['Great']}", parts["MinutePinion"])
    drive(parts["Cannon"], "a", parts["Centre"])
    drive(parts["MotionWheel"], f"{sign}a*{TEETH['Cannon']}/{TEETH['MotionWheel']}", parts["Cannon"])
    drive(parts["MotionPinion"], "a", parts["MotionWheel"])
    drive(parts["Hour"], f"{sign}a*{TEETH['MotionPinion']}/{TEETH['Hour']}", parts["MotionPinion"])
    return parts


def at_frame(frame):
    whole = math.floor(frame)
    bpy.context.scene.frame_set(whole, subframe=frame - whole)
    return bpy.context.evaluated_depsgraph_get()


def bearing(ob, dg):
    """Clockwise angle from twelve o'clock of the object's own Z axis."""
    z = ob.evaluated_get(dg).matrix_world.col[2]
    return math.atan2(z.x, z.z)


def tree(ob, dg):
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        mw = ev.matrix_world
        return BVHTree.FromPolygons([mw @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
    finally:
        ev.to_mesh_clear()


def check(parts):
    """The check. Returns 0 or an exit code."""
    hour = 3600 * FPS
    worst = 0.0
    for h in (0, 0.25, 1, 2.5, 3, 6.75, 9, 10.145, 12):
        dg = at_frame(round(h * hour / BEAT) * BEAT)               # on a beat: the wheel is at rest
        t = bpy.context.scene.frame_current / hour
        for name, want in (("Cannon", math.tau * t), ("Hour", math.tau * t / 12)):
            err = abs(math.remainder(bearing(parts[name], dg) - want, math.tau))
            worst = max(worst, err)
            if err > 1e-4:
                print(f"ERROR: after {t:.3f} h the {'minute' if name == 'Cannon' else 'hour'} hand is "
                      f"{math.degrees(err):.2f} deg from the time", file=sys.stderr)
                return 3
    steps = 16
    for wheel, pinion in PAIRS:
        turns = {"Great": 1 / 8, "Centre": 1, "Third": 12, "MotionWheel": 1 / 3, "Hour": 1 / 12}[wheel]   # per hour
        pitch = hour / turns / TEETH[wheel]                        # frames for one tooth to pass
        for k in range(steps):
            dg = at_frame(pitch * k / steps)
            hits = tree(parts[wheel], dg).overlap(tree(parts[pinion], dg))
            if hits:
                print(f"ERROR: {wheel} and {pinion} run through each other: {len(hits)} face pairs cross, "
                      f"step {k} of {steps} in a tooth pitch", file=sys.stderr)
                return 4
    for k in range(2 * BEAT * 8):
        dg = at_frame(k / 8)
        hits = tree(parts["Escape"], dg).overlap(tree(parts["Anchor"], dg))
        if hits:
            print(f"ERROR: an escape-wheel tooth is inside a pallet at frame {k / 8} ({len(hits)} face pairs)", file=sys.stderr)
            return 5
    print(f"hands_err={worst:.1e} rad over 12 h, pairs={len(PAIRS)} x {steps} steps clear, escapement clear over "
          f"{2 * BEAT * 8} samples, pendulum={PENDULUM * 100:.1f} mm")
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
        ob.modifiers.new("FlatFaces", "WEIGHTED_NORMAL").keep_sharp = True    # bevels round, faces stay flat
        if matrix:
            ob.matrix_world = matrix
        bpy.context.scene.collection.objects.link(ob)
        return ob


def brushed(name, color, rough, turned=True):
    """Metal finished on a lathe: fine rings about the arbor (local Y)."""
    mat = principled(name, color, 1.0, rough)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tc, sep = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])

    def m(op, a, c=None):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((a, c)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            elif v is not None:
                nt.links.new(v, n.inputs[i])
        return n.outputs[0]
    radius = m("SQRT", m("ADD", m("POWER", sep.outputs["X"], 2.0), m("POWER", sep.outputs["Z"], 2.0)))
    ring = nt.nodes.new("ShaderNodeTexNoise")
    ring.noise_dimensions = "1D"
    ring.inputs["Detail"].default_value = 6.0
    nt.links.new(m("MULTIPLY", radius, 60.0 if turned else 4.0), ring.inputs["W"])
    rr = nt.nodes.new("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value, rr.inputs["To Max"].default_value = rough * .75, rough * 1.35
    nt.links.new(ring.outputs["Fac"], rr.inputs["Value"])
    nt.links.new(rr.outputs["Result"], b.inputs["Roughness"])
    return mat


def child(ob, name, p, mats):
    """Attach a render-only solid to a driven part, in the part's own space."""
    c = p.object(name, mats)
    c.parent = ob
    return c


def crossings(ob, name, bore, hub, arms, depth, mats, offset=0.0):
    """Hub and tapered spokes that carry a toothed rim."""
    p = Parts()
    p.turn((0, -depth * 1.1, 0), (0, 1, 0), [(hub * .86, 0), (hub, depth * .2), (hub, depth * 2.0), (hub * .86, depth * 2.2)], 0, 40)
    for k in range(arms):
        a = offset + math.tau * k / arms
        u, v = Vector((math.sin(a), 0, math.cos(a))), Vector((math.cos(a), 0, -math.sin(a)))
        w0, w1, end = hub * .52, hub * .36, bore + .012
        poly = [(hub * .5, -w0), (bore * .55, -w1), (bore * .90, -w1 * 1.25), (end, -w1 * 2.1),
                (end, w1 * 2.1), (bore * .90, w1 * 1.25), (bore * .55, w1), (hub * .5, w0)]
        p.prism(poly, -depth * .42, depth * .42, 0, .004, lambda x, y, c, u=u, v=v: u * x + v * y + Vector((0, c, 0)))
    return child(ob, name, p, mats)


def frame_side(y, front, mats):
    """One cast side: a bed rail, tapered standards up to the bearings, bushes."""
    p = Parts()
    t = .055
    p.prism([(-3.05, .34), (2.0, .34), (2.0, .52), (1.92, .60), (-2.97, .60), (-3.05, .52)], y - t * 1.5, y + t * 1.5, 0, .018)
    posts = [(GREAT, .20, .17), (MINUTE, .17, .13), (THIRD, .15, .11), (PALLETS, .155, .10)]
    for (x, z), foot, head in posts:
        p.prism([(x - foot * 1.5, .55), (x + foot * 1.5, .55), (x + foot * .78, .82), (x + head * .62, z), (x - head * .62, z), (x - foot * .78, .82)],
                y - t, y + t, 0, .014)
        p.turn((x, y - t * 1.25, z), (x, 9, z), [(head * .92, 0), (head, .012), (head, t * 2.5 - .012), (head * .92, t * 2.5)], 0, 40)
    p.turn((ESCAPE[0], y - t * 1.25, ESCAPE[1]), (ESCAPE[0], 9, ESCAPE[1]), [(.115, 0), (.125, .012), (.125, t * 2.5 - .012), (.115, t * 2.5)], 0, 40)
    out = -1 if front else 1
    for x, z in (GREAT, MINUTE, THIRD, ESCAPE, PALLETS):            # bronze bushes
        p.turn((x, y + out * t * 1.0, z), (x, y + out * 9, z), [(.074, 0), (.074, .034), (.064, .042), (.030, .042)], 1, 32)
    return p.object("FrameFront" if front else "FrameBack", mats)


def text(name, body, size, mat, matrix, extrude=.002):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body, cu.size, cu.extrude, cu.align_x, cu.align_y = body, size, extrude, "CENTER", "CENTER"
    cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    ob.matrix_world = matrix
    bpy.context.scene.collection.objects.link(ob)
    return ob


def dial(mats):
    """Open chapter ring: enamel, minute track, Roman hours."""
    x, z = MINUTE
    y, r0, r1 = -1.075, .86, 1.22
    p = Parts()
    ring = [(r0, .0), (r1, .0), (r1 + .02, .012), (r1 + .02, .05), (r0 - .02, .05), (r0 - .02, .012)]
    segs = 128
    rows = [[p.bm.verts.new((x + r * math.sin(a), y + d, z + r * math.cos(a))) for r, d in ring] for a in (math.tau * k / segs for k in range(segs))]
    for k in range(segs):
        a, b = rows[k], rows[(k + 1) % segs]
        for i in range(6):
            f = p.bm.faces.new((a[i], a[(i + 1) % 6], b[(i + 1) % 6], b[i]))
            f.material_index, f.smooth = (0 if i == 0 else 1), True
    for k in range(60):                                             # minute track
        a, five = math.tau * k / 60, k % 5 == 0
        u, v = Vector((math.sin(a), 0, math.cos(a))), Vector((math.cos(a), 0, -math.sin(a)))
        q = Vector((x, y - .0025, z))
        w, lo = (.0095, 1.125) if five else (.0045, 1.148)
        f = p.bm.faces.new([p.bm.verts.new(q + u * r + v * s) for r, s in ((lo, -w), (lo, w), (1.192, w), (1.192, -w))])
        f.material_index = 2
    for s in (-1, 1):                                               # stays to the front frame
        for zz in (-.99, .93):
            p.rod((x + s * .42, y + .03, z + zz * 1.06), (x + s * .42, -.70, z + zz * 1.06), .022, 1, 20)
    out = [p.object("ChapterRing", mats)]
    for k, numeral in enumerate(("XII", "I", "II", "III", "IIII", "V", "VI", "VII", "VIII", "IX", "X", "XI")):
        a = math.tau * k / 12
        u, v = Vector((math.sin(a), 0, math.cos(a))), Vector((math.cos(a), 0, -math.sin(a)))
        m = Matrix((v, u, v.cross(u))).transposed().to_4x4()
        m = Matrix.Translation(Vector((x, y - .001, z)) + u * .985) @ m @ Matrix.Diagonal((.80, 1.0, 1.0, 1.0))
        out.append(text(f"Hour{k}", numeral, .235, mats[2], m))
    return out


def hand(parent, name, y, length, width, mats, minute):
    """A blued spade hand, in the arbor's own space (twelve o'clock is +Z)."""
    p = Parts()
    dy = y - parent.location.y
    w = width
    poly = [(-w * .55, 0), (-w * .36, length * .60), (-w * 1.25, length * .70), (-w * 1.05, length * .79), (-w * .22, length * .90), (0, length),
            (w * .22, length * .90), (w * 1.05, length * .79), (w * 1.25, length * .70), (w * .36, length * .60), (w * .55, 0)]
    if minute:
        poly = [(-w * .5, -length * .20), (-w * .32, length * .72), (-w * .95, length * .80), (-w * .16, length * .92), (0, length),
                (w * .16, length * .92), (w * .95, length * .80), (w * .32, length * .72), (w * .5, -length * .20)]
    p.prism(poly, dy - .008, dy + .008, 0, .003)
    p.turn((0, dy - .016, 0), (0, 9, 0), [(.062, 0), (.070, .006), (.070, .030)], 0, 32)
    return child(parent, name, p, mats)


def render_still(parts, path, engine):
    scene = bpy.context.scene
    stage = studio(scene, wall_y=7.5)
    at_frame((10 * 3600 + 8 * 60 + 36) * FPS + 2)                    # 10:08:36, just after a beat
    brass = brushed("TurnedBrass", (.83, .57, .23), .24)
    steel = brushed("CutSteel", (.56, .57, .60), .26)
    iron = principled("FrameGreen", (.018, .060, .046), 0.0, .38)
    iron.node_tree.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = .5
    bronze = principled("Bronze", (.62, .34, .14), 1.0, .30)
    enamel = principled("Enamel", (.80, .77, .68), 0.0, .22)
    ink = principled("NumeralBlack", (.012, .012, .014), 0.0, .4)
    blued = principled("BluedSteel", (.030, .075, .34), 1.0, .24)
    hemp = principled("Rope", (.36, .25, .13), 0.0, .85)

    spokes = {"Great": (6, .24), "Centre": (6, .15), "Third": (5, .13), "Escape": (5, .10), "MotionWheel": (4, .07), "Hour": (4, .10)}
    hero = []
    for name, ob in parts.items():
        mat = blued if name == "Anchor" else steel if "Pinion" in name or name == "Cannon" else brass
        ob.data.materials.append(mat)
        hero.append(ob)
        if name in spokes:
            arms, hub = spokes[name]
            bore = .70 * ESCAPE_R if name == "Escape" else pitch_radius(name) - 4.6 * MODULE[name]
            hero.append(crossings(ob, f"{name}.Crossings", bore, hub, arms, SLAB[name][1] * .8, [brass], .3))
    # arbors, each turning with its wheel
    for name, y0, y1, r in (("Great", -.86, .86, .055), ("Centre", -1.17, .86, .038), ("Third", -.84, .84, .034),
                            ("Escape", -.84, .84, .030), ("Anchor", -1.08, .84, .030), ("MotionWheel", -1.02, -.70, .026)):
        ob, p = parts[name], Parts()
        p.rod((0, y0 - ob.location.y, 0), (0, y1 - ob.location.y, 0), r, 0, 32, .006)
        hero.append(child(ob, f"{name}.Arbor", p, [steel]))
    # anchor arms, pendulum rod and bob swing with the pallets
    p = Parts()
    for s in (-1, 1):
        a, b = math.radians(180) - s * math.radians(50), math.radians(180) - s * math.radians(58)
        root = [(.055 * math.cos(a), -.055 * math.sin(a)), (-.055 * math.cos(b) * .6, .055 * math.sin(b) * .6)]
        p.prism([(root[0][0], root[0][1]), ((ESCAPE_R + .02) * math.sin(a), (ESCAPE_R + .02) * math.cos(a)),
                 ((ESCAPE_R + .035) * math.sin(b), (ESCAPE_R + .035) * math.cos(b)), (s * -.05, .100)], -.044, .044, 0, .008)
    p.turn((0, -.075, 0), (0, 1, 0), [(.085, 0), (.095, .01), (.095, .14), (.085, .15)], 0, 40)
    hero.append(child(parts["Anchor"], "Anchor.Arms", p, [blued]))
    p, y = Parts(), -1.02 - parts["Anchor"].location.y
    p.box((0, y, -PENDULUM / 2 - .06), (.062, .022, PENDULUM + .10), 1, .006)
    p.turn((0, y - .050, 0), (0, 9, 0), [(.075, 0), (.088, .010), (.088, .09), (.075, .10)], 0, 40)
    lens = [(.02, -.075), (.12, -.070), (.22, -.054), (.29, -.030), (.315, -.010), (.315, .010), (.29, .030), (.22, .054), (.12, .070), (.02, .075)]
    p.turn((0, y - .0, -PENDULUM), (0, 9, -PENDULUM), lens, 0, 96)
    p.turn((0, y, -PENDULUM - .32), (0, y, -9), [(.030, 0), (.055, .01), (.055, .05), (.030, .06), (.018, .07), (.018, .13)], 0, 32)
    hero.append(child(parts["Anchor"], "Pendulum", p, [brass, steel]))
    # the barrel and its rope turn with the great wheel
    great, p = parts["Great"], Parts()
    y0, y1 = -.60 - great.location.y, .32 - great.location.y
    p.turn((0, y0, 0), (0, 9, 0), [(.56, 0), (.58, .012), (.58, .045), (.42, .055), (.42, y1 - y0 - .055), (.58, y1 - y0 - .045), (.58, y1 - y0 - .012), (.56, y1 - y0)], 0, 72)
    hero.append(child(great, "Barrel", p, [brass]))
    turns, cu = 11, bpy.data.curves.new("BarrelRope", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", .034, 4
    pts = [(.452 * math.sin(a), y0 + .095 + .072 * a / math.tau, .452 * math.cos(a)) for a in (math.tau * k / 48 for k in range(48 * turns - 20))]
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    sp.points.foreach_set("co", [c for q in pts for c in (*q, 1.0)])
    cu.materials.append(hemp)
    rope = bpy.data.objects.new("BarrelRope", cu)
    rope.parent = great
    scene.collection.objects.link(rope)
    hero.append(rope)

    hero += [frame_side(-.74, True, [iron, bronze]), frame_side(.74, False, [iron, bronze])]
    p = Parts()                                                      # cross stretchers and feet
    for x in (-2.85, 1.80):
        p.rod((x, -.74, .46), (x, .74, .46), .055, 0, 32)
        for y in (-.74, .74):
            p.turn((x, y, 0), (x, y, 1), [(.13, 0), (.15, .02), (.15, .07), (.085, .13), (.075, .26), (.11, .35)], 0, 40)
        for s in (-1, 1):
            p.turn((x, s * .82, .46), (x, s * 9, .46), [(.080, 0), (.080, .045), (.055, .06)], 1, 6)
    hero.append(p.object("Stretchers", [iron, steel]))
    hero += dial([enamel, brass, ink])
    hero.append(hand(parts["Hour"], "HourHand", -1.105, .80, .068, [blued], False))
    hero.append(hand(parts["Cannon"], "MinuteHand", -1.145, 1.17, .050, [blued], True))
    p, c = Parts(), parts["Cannon"]
    p.turn((0, -1.195 - c.location.y, 0), (0, 9, 0), [(.018, 0), (.040, .012), (.046, .030), (.046, .050)], 0, 32)
    hero.append(child(c, "HandNut", p, [brass]))

    area_light(scene, "Key", (-3.6, -6.0, 5.4), (-.4, 0, 1.9), 560, 2.6, (1.0, 0.95, 0.87))
    area_light(scene, "Fill", (5.4, -5.0, 2.6), (0, 0, 1.8), 130, 4.0, (0.72, 0.84, 1.0))
    area_light(scene, "Rim", (2.4, 4.2, 5.0), (-.3, 0, 2.0), 360, 2.0, (0.80, 0.90, 1.0))
    area_light(scene, "Glow", (-4.6, 2.6, 2.4), (-.8, .2, 1.8), 120, 1.6, (1.0, 0.90, 0.78))
    area_light(scene, "Wedge", (3.6, 4.8, 2.2), (4.2, 7.5, 2.0), 230, 2.8, (1.0, 0.63, 0.34))
    return shoot(scene, path, engine, (2.9, -13.3, 4.0), (-.45, 0, 1.84), 56, hero, stage, 7, cycles_samples=96)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--wrong-ratio", action="store_true", help="falsification: one wheel's teeth miscounted by one")
    p.add_argument("--same-sense", action="store_true", help="falsification: motion work driven without its minus signs")
    p.add_argument("--no-phase", action="store_true", help="falsification: wheels not turned to fit their neighbours")
    p.add_argument("--smooth-escape", action="store_true", help="falsification: escape wheel turns evenly")
    args = p.parse_args(argv)

    parts = build(args.wrong_ratio, args.same_sense, args.no_phase, args.smooth_escape)
    code = check(parts)
    if code:
        return code
    if args.output:
        code = render_still(parts, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("driver-clock-movement OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
