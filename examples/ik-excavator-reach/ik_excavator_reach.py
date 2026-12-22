"""Two-bone IK reaches the target exactly, and the pole decides which way it bends.

A runnable example. A mini excavator's boom and stick are a two-bone chain
driven by an IK constraint. For a target at distance d from the boom pivot the
elbow has a closed form (law of cosines), so the solver can be checked against
geometry instead of by eye. For each target the evaluated pose is read back:

- 3: the stick's tip lands on the target within REACH_TOL;
- 4: the elbow sits where the law of cosines puts it, on the pole's side,
  within ELBOW_TOL;
- 5: a target beyond boom + stick is not reached: the arm goes straight at it
  and falls short by exactly d - (boom + stick);
- 6: the pose is on the evaluated armature: the bone's rest data never moves.

The traps: ``chain_count`` defaults to 0, which means the whole chain up to the
root, so the slewing house bone joins in and turns with the arm. ``--whole-chain``
leaves it there and fails 4. The pole angle is measured from the first bone's
own X axis, not from the pole object, so a pole target alone is not enough:
``--no-pole-angle`` leaves it at 0, folds the elbow out of the arm's plane and
fails 4. ``--no-ik`` mutes the constraint and fails 3.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python ik_excavator_reach.py --
    blender --background --python ik_excavator_reach.py -- --no-pole-angle  # must fail
    blender --background --python ik_excavator_reach.py -- --output e.png   # + render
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

# A 1.7-tonne class machine, metres: 1.0 m wide, 2.3 m tall canopy, dig depth 2.2 m
PIVOT = Vector((0.62, 0.0, 0.98))    # boom foot pin; the arm works in the XZ plane
BOOM, STICK = 1.72, 1.02
TARGETS = {                          # stick-tip positions, all in the arm's plane
    "dig": Vector((2.55, 0.0, 0.565)),
    "carry": Vector((1.95, 0.0, 1.30)),
    "dump": Vector((2.35, 0.0, 2.35)),
}
TOO_FAR = Vector((4.60, 0.0, 1.40))
SHOWN = "dig"
REACH_TOL, ELBOW_TOL = 2e-3, 4e-3


def elbow_closed_form(target):
    """Law of cosines, elbow above the pivot-target line."""
    line = target - PIVOT
    d = line.length
    along = (BOOM ** 2 - STICK ** 2 + d ** 2) / (2 * d)
    rise = math.sqrt(BOOM ** 2 - along ** 2)
    u = line / d
    return PIVOT + u * along + Vector((-u.z, 0.0, u.x)) * rise


def build(whole_chain, no_pole_angle, no_ik):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    arm = bpy.data.armatures.new("ExcavatorRig")
    rig = bpy.data.objects.new("ExcavatorRig", arm)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rest_elbow = PIVOT + Vector((math.cos(0.9), 0, math.sin(0.9))) * BOOM
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        house = arm.edit_bones.new("house")
        house.head, house.tail = (0.0, 0.0, 0.42), (0.0, 0.0, 0.92)
        boom = arm.edit_bones.new("boom")
        boom.head, boom.tail, boom.parent = PIVOT, rest_elbow, house
        stick = arm.edit_bones.new("stick")
        stick.head, stick.parent, stick.use_connect = rest_elbow, boom, True
        stick.tail = rest_elbow + Vector((math.cos(-0.7), 0, math.sin(-0.7))) * STICK
        for b in (boom, stick):       # Z up, X sideways: the roll a bone drawn in side view gets
            b.align_roll((0.0, 0.0, 1.0))
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    goal = bpy.data.objects.new("BucketGoal", None)
    pole = bpy.data.objects.new("ElbowPole", None)
    pole.location = PIVOT + Vector((0.9, 0.0, 4.0))
    for ob in (goal, pole):
        scene.collection.objects.link(ob)
    ik = rig.pose.bones["stick"].constraints.new("IK")
    ik.target, ik.pole_target = goal, pole
    ik.chain_count = 0 if whole_chain else 2
    ik.pole_angle = 0.0 if no_pole_angle else pole_angle(rig)
    ik.iterations = 500
    ik.use_stretch = False
    ik.mute = no_ik
    return rig, goal


def pole_angle(rig):
    """From the boom's own X axis to the side the elbow should take, measured
    clockwise about the bone. The usual counter-clockwise angle has the wrong
    sign, and at 90 degrees that puts the elbow on the opposite side."""
    boom = rig.data.bones["boom"]
    axis = (boom.tail_local - boom.head_local).normalized()
    x = boom.matrix_local.to_3x3() @ Vector((1, 0, 0))
    up = Vector((0, 0, 1)) - axis * axis.z
    return -math.atan2(axis.dot(x.cross(up)), x.dot(up))    # clockwise about the bone


def solved(rig, goal, target):
    """Evaluated world (elbow, tip) for one target."""
    goal.location = target
    bpy.context.view_layer.update()
    ev = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    stick = ev.pose.bones["stick"]
    return ev.matrix_world @ stick.head, ev.matrix_world @ stick.tail


def check(rig, goal):
    """The check. Returns 0 or an exit code."""
    rest = [b.tail_local.copy() for b in rig.data.bones]
    worst_tip = worst_elbow = 0.0
    for name, target in TARGETS.items():
        elbow, tip = solved(rig, goal, target)
        miss = (tip - target).length
        if miss > REACH_TOL:
            print(f"ERROR: {name}: the stick's tip is {miss:.4f} m from the target, tol {REACH_TOL}", file=sys.stderr)
            return 3
        off = (elbow - elbow_closed_form(target)).length
        if off > ELBOW_TOL:
            print(f"ERROR: {name}: the elbow is {off:.4f} m off the law of cosines, tol {ELBOW_TOL} "
                  f"(at {tuple(round(c, 3) for c in elbow)})", file=sys.stderr)
            return 4
        worst_tip, worst_elbow = max(worst_tip, miss), max(worst_elbow, off)
    _elbow, tip = solved(rig, goal, TOO_FAR)
    short = (tip - TOO_FAR).length
    want = (TOO_FAR - PIVOT).length - (BOOM + STICK)
    if abs(short - want) > ELBOW_TOL:
        print(f"ERROR: out of reach by {want:.4f} m but the tip stops {short:.4f} m short", file=sys.stderr)
        return 5
    if any((b.tail_local - r).length > 0 for b, r in zip(rig.data.bones, rest)):
        print("ERROR: solving moved the rest bones", file=sys.stderr)
        return 6
    solved(rig, goal, TARGETS[SHOWN])
    print(f"targets={len(TARGETS)} tip_err={worst_tip:.2e} elbow_err={worst_elbow:.2e} "
          f"overreach={want:.4f} short={short:.4f}")
    return 0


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
# --------------------------------------------------------------------------
# The machine (render only). Every part is a closed solid; the arm's parts are
# authored in bone space (u along the bone, v to its upper side) and placed
# from the evaluated pose.
# --------------------------------------------------------------------------
PAINT, DARK, RUBBER, STEEL, CHROME, PIN, GLASS, EDGE = range(8)


class Parts:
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


def arc(cx, cy, r, a0, a1, n):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def undercarriage(mats):
    p = Parts()
    front, rear, mid, r = .60, -.60, .215, .185
    straight, half_turn = front - rear, math.pi * r
    loop = 2 * straight + 2 * half_turn
    shoes = 40
    for y in (-.385, .385):
        for k in range(shoes):                 # walk the stadium, one rubber shoe at a time
            s = (k + .5) / shoes * loop
            if s < straight:
                x, z, ang = rear + s, mid - r, math.pi
            elif s < straight + half_turn:
                a = (s - straight) / r - math.pi / 2
                x, z, ang = front + r * math.cos(a), mid + r * math.sin(a), a - math.pi / 2
            elif s < 2 * straight + half_turn:
                x, z, ang = front - (s - straight - half_turn), mid + r, 0.0
            else:
                a = (s - 2 * straight - half_turn) / r + math.pi / 2
                x, z, ang = rear + r * math.cos(a), mid + r * math.sin(a), a - math.pi / 2
            rot = Matrix.Rotation(-ang, 3, "Y")
            p.box((x, y, z), (loop / shoes * .97, .23, .022), RUBBER, .004, rot)
            p.box(Vector((x, y, z)) + rot @ Vector((0, 0, .019)), (.026, .225, .022), RUBBER, .005, rot)
        for x, rad in ((front, .160), (rear, .160), (-.30, .062), (0, .062), (.30, .062)):
            z = mid if rad > .1 else mid - r + .013 + rad
            for side in (-1, 1):
                p.turn((x, y + side * .025, z), (x, y + side, z), [(rad, 0), (rad, .050), (rad * .93, .062), (rad * .80, .062),
                       (rad * .74, .046), (rad * .42, .046), (rad * .36, .070), (rad * .30, .076)], DARK, 40)
        p.prism([(-.44, .16), (.44, .16), (.47, .20), (.44, .335), (-.44, .335), (-.47, .20)], y - .085, y + .085, PAINT, .014)
    p.box((0, 0, .27), (.62, .62, .15), DARK, .02)
    p.turn((0, 0, .34), (0, 0, 1), [(.27, 0), (.27, .05), (.25, .055), (.25, .10), (.29, .105), (.29, .15)], STEEL, 64)
    # dozer blade: a curved mouldboard on two arms
    face = arc(1.20, .25, .235, 226, 134, 10)
    back = [(x - .028, z) for x, z in face[::-1]]
    p.prism(face + back, -.49, .49, PAINT, .004)
    p.box((1.030, 0, .072), (.05, .98, .035), EDGE, .006)
    for y in (-.21, .21):
        p.prism([(.30, .20), (.985, .16), (.985, .27), (.30, .30)], y - .028, y + .028, PAINT, .008)
    return p.object("Undercarriage", mats)


def house(mats):
    p = Parts()
    up = (lambda a, b, c: Vector((a, b, c)))
    plan = arc(-.02, 0, .60, 118, 242, 20) + [(.40, -.47), (.52, -.36), (.52, .36), (.40, .47)]
    p.prism(plan, .49, .555, DARK, .010, up)
    hood = arc(-.02, 0, .595, 122, 238, 20) + [(-.12, -.49), (-.12, .49)]
    p.prism(hood, .565, .97, PAINT, .075, up, 6)
    p.prism(arc(-.02, 0, .60, 130, 230, 16) + [(-.30, -.44), (-.30, .44)], .60, .74, DARK, .012, up)   # counterweight
    for s in (-1, 1):                                                  # louvred side panel, rear lamp, grab rail
        for k in range(7):
            p.box((-.325 + k * .030, s * .489, .75), (.013, .012, .15), DARK, .003)
        p.box((-.565, s * .20, .83), (.03, .13, .045), PIN, .008, Matrix.Rotation(math.radians(s * -19), 3, "Z"))
        rail = [(-.05, s * .455, .56), (-.05, s * .455, .99), (.17, s * .455, .99), (.23, s * .455, .93), (.23, s * .455, .56)]
        for a, b in zip(rail, rail[1:]):
            p.rod(a, b, .013, DARK, 16)
    p.prism([(-.30, .955), (-.12, .955), (-.14, 1.00), (-.28, 1.00)], -.17, .17, DARK, .012)           # filler hatch
    p.prism([(-.12, .56), (.12, .56), (.12, .80), (-.08, .80), (-.12, .86)], -.27, .27, DARK, .02)     # seat box
    p.box((.03, 0, .845), (.40, .40, .10), RUBBER, .042, None, 5)
    p.box((-.165, 0, 1.08), (.10, .38, .40), RUBBER, .046, Matrix.Rotation(math.radians(-10), 3, "Y"), 5)
    for y in (-.31, .31):                                              # consoles, levers, armrests
        p.prism([(.00, .56), (.17, .56), (.20, .86), (.27, .91), (.26, .955), (-.06, .955), (-.07, .90), (-.01, .86)], y - .045, y + .045, DARK, .016, None, 3)
        p.rod((.20, y, .95), (.23, y, 1.10), .010, STEEL, 12)
        p.turn((.23, y, 1.09), (.245, y, 1.2), [(.014, 0), (.021, .02), (.024, .06), (.018, .085), (.006, .092)], RUBBER, 16)
    for y in (-.07, .07):                                              # travel levers
        p.rod((.40, y, .56), (.36, y, 1.02), .009, STEEL, 12)
        p.turn((.36, y, 1.01), (.352, y, 1.1), [(.012, 0), (.018, .02), (.018, .08), (.006, .09)], RUBBER, 16)
    for y in (-.43, .43):                                              # canopy posts and roof
        p.rod((-.36, y * .96, .92), (-.33, y * .96, 2.18), .024, DARK)
        p.rod((.40, y, .55), (.34, y, 2.18), .024, DARK)
        p.rod((-.35, y * .96, 1.46), (.365, y, 1.38), .016, DARK)
    p.box((.0, 0, 2.215), (.96, 1.00, .062), PAINT, .029, None, 4)
    p.box((.0, 0, 2.247), (.72, .76, .03), PAINT, .012)
    for y in (-.34, .34):
        p.turn((.46, y, 2.155), (1, y, 2.155), [(.030, 0), (.045, .012), (.045, .05), (.038, .055)], DARK, 24)
        p.turn((.512, y, 2.155), (1, y, 2.155), [(.037, 0), (.034, .006)], GLASS, 24)
    # swing post carrying the boom foot
    p.prism([(.44, .50), (.70, .50), (.80, .62), (.80, .72), (.70, .80), (.68, 1.02), (.62, 1.05), (.56, 1.02), (.52, .84), (.44, .78)],
            -.125, -.085, PAINT, .010)
    p.prism([(.44, .50), (.70, .50), (.80, .62), (.80, .72), (.70, .80), (.68, 1.02), (.62, 1.05), (.56, 1.02), (.52, .84), (.44, .78)],
            .085, .125, PAINT, .010)
    p.box((.56, 0, .58), (.24, .20, .14), PAINT, .012)
    return p.object("House", mats)


def pin(p, u, v, half, mat=PIN, r=.030):
    for s in (-1, 1):
        p.turn((u, s * (half - .012), v), (u, s, v), [(r * 1.35, 0), (r * 1.35, .018), (r * 1.2, .024), (r * .6, .024), (r * .5, .018)], mat, 28)


def boom_object(mats, m):
    p = Parts()
    top = [(-.055, .055), (.30, .27), (.66, .365), (1.02, .325), (1.40, .19), (BOOM + .03, .055)]
    low = [(BOOM + .055, -.01), (BOOM + .02, -.055), (1.36, .035), (1.00, .150), (.68, .185), (.36, .115), (.04, -.055), (-.05, -.03)]
    p.prism(top + low, -.070, .070, PAINT, .014)
    for s in (-1, 1):                               # doubler plates at the knee
        p.prism([(.48, .235), (.66, .33), (.86, .325), (.82, .215), (.66, .215)], s * .072 - .006, s * .072 + .006, PAINT, .004)
        p.prism([(.60, .32), (.76, .32), (.72, .455), (.65, .455)], s * .052 - .012, s * .052 + .012, PAINT, .006)
        p.prism([(.60, .22), (.74, .22), (.70, .110), (.64, .110)], s * .052 - .012, s * .052 + .012, PAINT, .006)
    pin(p, 0, 0, .137)
    pin(p, BOOM, 0, .095)
    pin(p, .685, .425, .070, STEEL, .020)
    pin(p, .67, .135, .070, STEEL, .020)
    p.turn((1.10, 0, .10), (1.35, 0, -.02), [(.030, 0), (.046, .02), (.046, .07), (.038, .075)], DARK, 24)   # work lamp
    return p.object("Boom", mats, m)


def stick_object(mats, m):
    p = Parts()
    poly = [(-.235, .115), (-.205, .165), (-.10, .165), (.16, .125), (.62, .075), (STICK + .03, .045), (STICK + .05, 0),
            (STICK + .03, -.045), (.40, -.055), (.05, -.075), (-.06, -.060), (-.20, .060)]
    p.prism(poly, -.055, .055, PAINT, .012)
    for s in (-1, 1):
        p.prism([(.10, .11), (.26, .095), (.22, .205), (.15, .210)], s * .040 - .010, s * .040 + .010, PAINT, .005)
        p.prism([(-.10, .09), (.13, .06), (.13, -.075), (-.03, -.085)], s * .071 - .010, s * .071 + .010, PAINT, .006)
    pin(p, -.195, .115, .066, STEEL, .020)
    pin(p, .185, .175, .058, STEEL, .018)
    pin(p, .80, .02, .066, STEEL, .016)
    return p.object("Stick", mats, m)


def bucket_object(mats, tip, curl):
    """Origin on the stick's tip pin; the mouth opens along local -X,
    toward the operator, as a backhoe digs."""
    p = Parts()
    back = (lambda a, h, c: Vector((-a, c, h)))
    shell = [(.10, .055), (-.02, .075), (-.10, .03)] + arc(.045, -.215, .235, 140, 262, 12) + [(.25, -.425)]
    inner = [(.25, -.405)] + arc(.045, -.215, .212, 260, 142, 12) + [(-.075, .015), (-.012, .050), (.10, .032)]
    p.prism(shell + inner, -.205, .205, PAINT, .003, back)
    side = [(.10, .055), (-.02, .075), (-.10, .03)] + arc(.045, -.215, .235, 140, 262, 12) + [(.25, -.425), (.262, -.32), (.19, -.10)]
    for s in (-1, 1):
        p.prism(side, s * .213 - .010, s * .213 + .010, PAINT, .004, back)
        p.prism([(-.115, -.02), (.03, -.02), (.045, .035), (.0, .065), (-.115, .175), (-.150, .150)], s * .072 - .011, s * .072 + .011, PAINT, .006, back)
    p.box((-.262, 0, -.416), (.10, .430, .026), EDGE, .006)                 # cutting edge
    for k in range(4):                                                     # an adapter welded over the lip, a tooth pinned on it
        y = -.171 + k * .114
        p.prism([(.205, -.436), (.300, -.436), (.332, -.428), (.332, -.392), (.300, -.380), (.205, -.392)], y - .029, y + .029, DARK, .006, back)
        p.prism([(.318, -.446), (.372, -.445), (.446, -.424), (.446, -.412), (.380, -.374), (.318, -.370)], y - .036, y + .036, EDGE, .007, back)
        for s in (-1, 1):
            p.turn((-.345, y + s * .030, -.408), (-.345, y + s, -.408), [(.011, 0), (.011, .010), (.007, .013)], DARK, 16)
    for s in (-1, 1):                                                      # side cutters on the leading edges
        p.prism([(.200, -.120), (.268, -.300), (.268, -.395), (.225, -.395), (.165, -.125)], s * .222 - .010, s * .222 + .010, EDGE, .004, back)
    pin(p, 0, 0, .090)
    pin(p, .115, .135, .090, STEEL, .018)
    return p.object("Bucket", mats, Matrix.Translation(tip) @ Matrix.Rotation(curl, 4, "Y"))


def ram(mats, name, a, b, r, extend):
    """A hydraulic cylinder from pin a to pin b; ``extend`` is the barrel's share."""
    a, b = Vector(a), Vector(b)
    d = b - a
    p = Parts()
    knee = a + d * extend
    side = Vector((0, 1, 0))
    p.turn(a + d.normalized() * r * .8, b, [(r * .8, 0), (r, .01), (r, (knee - a).length - r * 2.2), (r * 1.14, (knee - a).length - r * 2.1),
                                          (r * 1.14, (knee - a).length - r * .9), (r * .7, (knee - a).length - r * .8)], DARK)
    p.rod(knee - d.normalized() * r * 1.2, b, r * .52, CHROME)
    for q in (a, b):
        p.rod(q - side * .032, q + side * .032, r * 1.15, DARK, 28)
    return p.object(name, mats)


def hose(name, pts, mat, r=.011):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.resolution_u = "3D", r, 3, 16
    sp = cu.splines.new("NURBS")
    sp.points.add(len(pts) - 1)
    for q, co in zip(sp.points, pts):
        q.co = (*co, 1)
    sp.order_u, sp.use_endpoint_u = 4, True
    cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def worn_paint():
    """Machine enamel, scuffed toward the ground, with a clear coat."""
    mat = principled("MachineEnamel", (0.78, 0.36, 0.018), 0.0, 0.34)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = .5, .18
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 7.0, 9.0
    nt.links.new(geo.outputs["Position"], noise.inputs["Vector"])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs["Vector"])
    low = nt.nodes.new("ShaderNodeMapRange")            # dust climbs from the tracks
    low.inputs["From Min"].default_value, low.inputs["From Max"].default_value = .75, .0
    nt.links.new(sep.outputs["Z"], low.inputs["Value"])
    mask = nt.nodes.new("ShaderNodeMath")
    mask.operation, mask.use_clamp = "MULTIPLY_ADD", True
    nt.links.new(noise.outputs["Fac"], mask.inputs[0])
    mask.inputs[1].default_value = 1.6
    off = nt.nodes.new("ShaderNodeMath")
    off.operation = "SUBTRACT"
    nt.links.new(low.outputs["Result"], off.inputs[0])
    off.inputs[1].default_value = 1.02
    nt.links.new(off.outputs["Value"], mask.inputs[2])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(mask.outputs["Value"], mix.inputs[0])
    mix.inputs[6].default_value, mix.inputs[7].default_value = (.78, .36, .018, 1), (.23, .16, .095, 1)
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value, rough.inputs["To Max"].default_value = .32, .85
    nt.links.new(mask.outputs["Value"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], b.inputs["Roughness"])
    return mat


def bone_frame(a, b):
    """u along a->b, v to its upper side, Y kept as the pin axis."""
    u = (b - a).normalized()
    y = Vector((0, 1, 0))
    m = Matrix((u, y, u.cross(y))).transposed().to_4x4()
    return Matrix.Translation(a) @ m


def render_still(rig, path, engine):
    scene = bpy.context.scene
    stage = studio(scene, wall_y=7.0)
    ev = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    foot, elbow = ev.pose.bones["boom"].head.copy(), ev.pose.bones["stick"].head.copy()
    tip = ev.pose.bones["stick"].tail.copy()
    mats = [worn_paint(), principled("FrameBlack", (.022, .023, .026), .3, .42), principled("TrackRubber", (.016, .016, .017), 0, .78),
            principled("WornSteel", (.42, .40, .38), 1.0, .42), principled("RamChrome", (.80, .81, .83), 1.0, .10),
            principled("PinCap", (.62, .035, .015), 0.0, .35), principled("LampGlass", (.85, .85, .80), 0.0, .08),
            principled("GroundEdge", (.62, .60, .57), .55, .38)]     # steel scoured bright by the ground
    fb, fs = bone_frame(foot, elbow), bone_frame(elbow, tip)
    curl = math.radians(-24)
    fk = Matrix.Translation(tip) @ Matrix.Rotation(curl, 4, "Y")
    at = (lambda f, u, v: f @ Vector((u, 0, v)))
    link, horn = at(fs, .80, .02), at(fk, .115, .135)
    rocker = link + (horn - link) * .45 + (fs.to_3x3() @ Vector((0, 0, 1))) * .15
    hero = [undercarriage(mats), house(mats), boom_object(mats, fb), stick_object(mats, fs), bucket_object(mats, tip, curl),
            ram(mats, "BoomRam", (.745, 0, .67), at(fb, .67, .135), .040, .60),
            ram(mats, "StickRam", at(fb, .685, .425), at(fs, -.195, .115), .036, .62),
            ram(mats, "BucketRam", at(fs, .185, .175), rocker, .030, .66)]
    p = Parts()
    for s in (-1, 1):
        for a, b in ((link, rocker), (rocker, horn)):
            d = (b - a).normalized()
            n = Vector((-d.z, 0, d.x)) * .024
            q = [a - d * .024 + n, a - d * .024 - n, b + d * .024 - n, b + d * .024 + n]
            p.prism([(c.x, c.z) for c in q], s * .046 - .008, s * .046 + .008, STEEL, .005)
    pin(p, rocker.x, rocker.z, .062, STEEL, .016)
    hero.append(p.object("BucketLink", mats))
    for k, y in enumerate((-.045, .045)):
        hero.append(hose(f"Hose{k}", [Vector((.50, y, .84)), Vector((.50, y, 1.10)), at(fb, .06, .20) + Vector((0, y, 0)),
                                      at(fb, .34, .33) + Vector((0, y, 0)), at(fb, .66, .385) + Vector((0, y, 0)),
                                      at(fb, 1.04, .345) + Vector((0, y, 0)), at(fb, 1.42, .205) + Vector((0, y, 0)),
                                      at(fb, BOOM - .02, .19) + Vector((0, y, 0)), at(fs, .02, .20) + Vector((0, y, 0)),
                                      at(fs, .16, .14) + Vector((0, y, 0))], mats[RUBBER]))
    area_light(scene, "Key", (-1.2, -4.8, 4.6), (.9, 0, .9), 330, 2.0, (1.0, 0.95, 0.87))
    area_light(scene, "Fill", (5.6, -4.0, 1.8), (1.2, 0, .8), 80, 4.0, (0.72, 0.84, 1.0))
    area_light(scene, "Rim", (-1.6, 3.6, 3.6), (.6, 0, 1.2), 300, 1.8, (0.85, 0.92, 1.0))
    area_light(scene, "Wedge", (3.4, 4.2, 1.8), (3.6, 7.0, 1.7), 170, 2.4, (1.0, 0.63, 0.34))
    return shoot(scene, path, engine, (3.9, -7.6, 2.35), (.92, 0, 1.0), 58, hero, stage, 7)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--whole-chain", action="store_true", help="falsification: chain_count left at 0")
    p.add_argument("--no-pole-angle", action="store_true", help="falsification: pole_angle left at 0")
    p.add_argument("--no-ik", action="store_true", help="falsification: the constraint is muted")
    args = p.parse_args(argv)

    rig, goal = build(args.whole_chain, args.no_pole_angle, args.no_ik)
    code = check(rig, goal)
    if code:
        return code
    if args.output:
        code = render_still(rig, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("ik-excavator-reach OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
