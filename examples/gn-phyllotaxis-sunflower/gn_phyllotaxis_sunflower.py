"""A sunflower head from one golden-angle spiral — a runnable example.

Witnesses a field-driven Geometry Nodes scatter against its closed form.
Vogel's model puts floret n of a sunflower at

    r = C * sqrt(n + 1/2),   theta = n * GOLDEN,   GOLDEN = pi * (3 - sqrt(5))

The tree computes exactly that from the Index field, and the check reads every
instance back from ``depsgraph.object_instances`` (instances never appear in
``scene.objects``):

- 3: the instance count is DISC + RAYS + BRACTS;
- 4: every instance sits on the closed form, in position;
- 5: the packing is even: no disc floret is closer to its neighbour than
  PACK_FLOOR * C. Only an irrational turn does this;
- 6: the spirals a sunflower shows are Fibonacci: the index gap between an
  outer floret and its nearest neighbours is a Fibonacci number.

``--degrees`` feeds the angle to Sine and Cosine in degrees (the node takes
radians) and fails 4. ``--rational-turn`` turns 135 degrees, 3/8 of a circle:
the positions are still "right", but the florets line up on eight spokes and 5 fails.
``--drop-rays`` stops the spiral at the disc and fails 3.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python gn_phyllotaxis_sunflower.py --
    blender --background --python gn_phyllotaxis_sunflower.py -- --rational-turn   # must fail
    blender --background --python gn_phyllotaxis_sunflower.py -- --output s.png    # + render
"""
import argparse
import math
import os
import sys

import bpy
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

GOLDEN = math.pi * (3.0 - math.sqrt(5.0))   # 137.507... degrees
DISC, RAYS, BRACTS = 987, 55, 34            # all Fibonacci numbers, as in the plant
C = 0.030                                   # spiral constant: disc radius = C * sqrt(DISC)
DOME = 0.20                                 # the disc is a shallow dome, z = -DOME * r^2
BUD_N, SEED_N = 150, 620                    # unopened buds, then seeds, then open florets
POS_TOL = 5e-4                              # theta reaches 2580 rad, where a float32 step is 2.4e-4
PACK_FLOOR = 1.45                           # in units of C; the ideal hexagonal packing is 1.905
FIBONACCI = {1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233}


def closed_form(n, turn=GOLDEN):
    r = C * math.sqrt(n + 0.5)
    return Vector((r * math.cos(n * turn), r * math.sin(n * turn), -DOME * r * r))


# --------------------------------------------------------------------------
# The parts the spiral instances: authored pointing up (+Z), or out (+X) for rays
# --------------------------------------------------------------------------
def loft(name, rings, mat, cap=True):
    """Closed tube through rings of equal point count."""
    n = len(rings[0])
    verts = [p for ring in rings for p in ring]
    faces = [(k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n, (k + 1) * n + i)
             for k in range(len(rings) - 1) for i in range(n)]
    if cap:
        faces += [tuple(range(n))[::-1], tuple((len(rings) - 1) * n + i for i in range(n))]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    me.shade_smooth()
    return me


def bud_mesh(mat):
    rings = [[(r * math.cos(a), r * math.sin(a), z) for a in (i * math.tau / 10 for i in range(10))]
             for r, z in ((.012, -.03), (.021, 0), (.022, .016), (.017, .030), (.008, .038), (.001, .040))]
    return loft("Bud", rings, mat)


def seed_mesh(mat):
    """The blunt, slightly four-sided top of an achene."""
    rings = []
    for r, z in ((.014, -.04), (.024, 0), (.0255, .018), (.023, .032), (.015, .042), (.003, .045)):
        rings.append([(r * (1 + .10 * math.cos(4 * a)) * math.cos(a),
                       r * .92 * (1 + .10 * math.cos(4 * a)) * math.sin(a), z)
                      for a in (i * math.tau / 16 for i in range(16))])
    return loft("Seed", rings, mat)


def floret_mesh(mat):
    """An open disc floret: a tube flaring into five pointed lobes."""
    rings = []
    for r, z, star in ((.010, -.03, 0), (.012, .015, 0), (.012, .040, .1), (.017, .054, .35),
                       (.026, .060, .62), (.021, .055, .6), (.009, .040, .1), (.004, .030, 0)):
        rings.append([(r * (1 + star * math.cos(5 * a)) * math.cos(a), r * (1 + star * math.cos(5 * a)) * math.sin(a), z)
                      for a in (i * math.tau / 20 for i in range(20))])
    return loft("Floret", rings, mat)


def blade_mesh(name, length, width, lift, droop, twist, pleats, mat, nu=22, nv=13):
    """A ray petal or a bract: a pleated, cupped blade running out along +X."""
    verts, faces = [], []
    for i in range(nu):
        t = i / (nu - 1)
        half = width / 2 * (math.sin(math.pi * min(1.0, t * .985 + .015) ** .80) ** .72 + .10 * (1 - t))
        x = length * t
        z = lift * math.sin(t * 1.9) * length - droop * t ** 2.6 * length
        a = twist * t
        for j in range(nv):
            v = 2 * j / (nv - 1) - 1
            y = half * v
            dz = .16 * half * v * v + .020 * length * math.cos(v * math.pi * pleats) * (1 - t * .75) * (1 - abs(v) ** 3) * .5
            verts.append((x, y * math.cos(a) - dz * math.sin(a), z + y * math.sin(a) + dz * math.cos(a)))
    for i in range(nu - 1):
        for j in range(nv - 1):
            k = i * nv + j
            faces.append((k, k + nv, k + nv + 1, k + 1))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    me.shade_smooth()
    return me


def gradient(mat, axis, lo, hi, stops, streak=0.0):
    """Base Color ramped along an object-space axis; ``streak`` adds long veins."""
    nt = mat.node_tree
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord.outputs["Object"], sep.inputs["Vector"])
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = lo, hi
    nt.links.new(sep.outputs[axis], rng.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = stops[0][0], (*stops[0][1], 1)
    el[1].position, el[1].color = stops[-1][0], (*stops[-1][1], 1)
    for pos, col in stops[1:-1]:
        el.new(pos).color = (*col, 1)
    fac = rng.outputs["Result"]
    if streak:
        m = nt.nodes.new("ShaderNodeMapping")
        m.inputs["Scale"].default_value = (1.5, 60.0, 0.0)
        noise = nt.nodes.new("ShaderNodeTexNoise")
        nt.links.new(coord.outputs["Object"], m.inputs["Vector"])
        nt.links.new(m.outputs["Vector"], noise.inputs["Vector"])
        add = nt.nodes.new("ShaderNodeMath")
        add.operation = "MULTIPLY_ADD"
        add.inputs[1].default_value = streak
        nt.links.new(noise.outputs["Fac"], add.inputs[0])
        nt.links.new(fac, add.inputs[2])
        fac = add.outputs["Value"]
    nt.links.new(fac, ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])


def flower_parts():
    """The collection the tree picks from. Names sort in pick order."""
    bud = principled("Bud", (0.2, 0.25, 0.05), 0.0, 0.55)
    gradient(bud, "Z", 0.0, 0.040, ((0.0, (.030, .035, .008)), (.6, (.13, .15, .025)), (1.0, (.34, .32, .06))))
    seed = principled("Seed", (0.02, 0.012, 0.01), 0.0, 0.38)
    gradient(seed, "Z", 0.0, 0.045, ((0.0, (.006, .004, .003)), (.7, (.035, .018, .010)), (1.0, (.17, .085, .035))))
    floret = principled("Floret", (0.6, 0.3, 0.03), 0.0, 0.6)
    gradient(floret, "Z", 0.0, 0.060, ((0.0, (.030, .012, .004)), (.6, (.22, .075, .008)), (1.0, (.80, .36, .018))))
    ray = principled("Ray", (0.8, 0.45, 0.02), 0.0, 0.5)
    gradient(ray, "X", 0.0, 0.8, ((0.0, (.50, .13, .004)), (.35, (.83, .34, .006)), (1.0, (.93, .52, .015))), .28)
    green = principled("Sepal", (0.08, 0.16, 0.03), 0.0, 0.6)
    gradient(green, "X", 0.0, 0.55, ((0.0, (.035, .075, .014)), (1.0, (.14, .25, .05))), .3)
    meshes = [("0_bud", bud_mesh(bud)), ("1_seed", seed_mesh(seed)), ("2_floret", floret_mesh(floret)),
              ("3_ray_a", blade_mesh("RayA", .80, .235, .20, .10, .16, 2.0, ray)),
              ("4_ray_b", blade_mesh("RayB", .73, .215, .34, .20, -.22, 2.5, ray)),
              ("5_ray_c", blade_mesh("RayC", .88, .225, .05, .10, .05, 2.0, ray)),
              ("6_ray_d", blade_mesh("RayD", .70, .200, .52, .06, .55, 1.5, ray)),
              ("7_ray_e", blade_mesh("RayE", .80, .240, .26, .50, -.45, 2.0, ray)),
              ("8_bract", blade_mesh("Bract", .50, .190, -.16, -.02, .10, 1.5, green))]
    coll = bpy.data.collections.new("FlowerParts")   # not linked: only the tree uses it
    for name, me in meshes:
        coll.objects.link(bpy.data.objects.new(name, me))
    return coll


def build_tree(coll, count, turn, degrees):
    ng = bpy.data.node_groups.new("Phyllotaxis", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nodes, links = ng.nodes, ng.links

    def val(x, node, i):
        if isinstance(x, (int, float)):
            node.inputs[i].default_value = x
        else:
            links.new(x, node.inputs[i])

    def m(op, a, b=None, c=None):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        for i, x in enumerate((a, b, c)):
            if x is not None:
                val(x, node, i)
        return node.outputs["Value"]

    n = nodes.new("GeometryNodeInputIndex").outputs["Index"]
    r = m("MULTIPLY", m("SQRT", m("ADD", n, 0.5)), C)
    theta = m("MULTIPLY", n, turn)
    if degrees:      # falsification: Sine and Cosine take radians
        theta = m("DEGREES", theta)
    pos = nodes.new("ShaderNodeCombineXYZ")
    links.new(m("MULTIPLY", r, m("COSINE", theta)), pos.inputs["X"])
    links.new(m("MULTIPLY", r, m("SINE", theta)), pos.inputs["Y"])
    links.new(m("MULTIPLY", m("MULTIPLY", r, r), -DOME), pos.inputs["Z"])
    points = nodes.new("GeometryNodePoints")
    points.inputs["Count"].default_value = count
    links.new(pos.outputs["Vector"], points.inputs["Position"])
    points.inputs["Radius"].default_value = 0.0

    # Lean outward with the dome's slope, then turn to face along the spiral arm.
    rot = nodes.new("ShaderNodeCombineXYZ")
    links.new(m("ARCTANGENT", m("MULTIPLY", r, 2 * DOME)), rot.inputs["Y"])
    links.new(theta, rot.inputs["Z"])

    # Which part: bud, seed, floret by index; rays cycle five shapes; then bracts.
    disc = m("ADD", m("GREATER_THAN", n, BUD_N - .5), m("GREATER_THAN", n, SEED_N - .5))
    is_ray, is_bract = m("GREATER_THAN", n, DISC - .5), m("GREATER_THAN", n, DISC + RAYS - .5)
    pick = m("MULTIPLY_ADD", is_ray, m("ADD", m("MODULO", m("MULTIPLY", n, 3.0), 5.0), 1.0), disc)
    pick = m("ADD", m("MULTIPLY", pick, m("SUBTRACT", 1.0, is_bract)), m("MULTIPLY", is_bract, 8.0))

    parts = nodes.new("GeometryNodeCollectionInfo")
    parts.inputs["Collection"].default_value = coll
    parts.inputs["Separate Children"].default_value = True
    parts.inputs["Reset Children"].default_value = True
    inst = nodes.new("GeometryNodeInstanceOnPoints")
    inst.inputs["Pick Instance"].default_value = True
    links.new(points.outputs[0], inst.inputs["Points"])
    links.new(parts.outputs[0], inst.inputs["Instance"])
    links.new(pick, inst.inputs["Instance Index"])
    links.new(rot.outputs["Vector"], inst.inputs["Rotation"])
    links.new(inst.outputs["Instances"], nodes.new("NodeGroupOutput").inputs["Geometry"])
    return ng


def build(turn, degrees, drop_rays):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new("Head")
    me.vertices.add(1)
    head = bpy.data.objects.new("Head", me)
    bpy.context.scene.collection.objects.link(head)
    count = DISC if drop_rays else DISC + RAYS + BRACTS
    head.modifiers.new("Phyllotaxis", "NODES").node_group = build_tree(flower_parts(), count, turn, degrees)
    bpy.context.view_layer.update()
    return head


def check(head, turn):
    """The check. Returns 0 or an exit code."""
    dg = bpy.context.evaluated_depsgraph_get()
    # persistent_id[0] is the instance's index: do not lean on iteration order
    got = {i.persistent_id[0]: i.matrix_world.translation.copy()
           for i in dg.object_instances if i.is_instance and i.parent and i.parent.original == head}
    want = DISC + RAYS + BRACTS
    if sorted(got) != list(range(want)):
        print(f"ERROR: {len(got)} instances, expected {DISC} + {RAYS} + {BRACTS} = {want}", file=sys.stderr)
        return 3
    worst, at = max(((got[n] - closed_form(n, turn)).length, n) for n in got)
    if worst > POS_TOL:
        print(f"ERROR: floret {at} is {worst:.4f} off r = C*sqrt(n + 1/2), theta = n*GOLDEN "
              f"(tol {POS_TOL})", file=sys.stderr)
        return 4
    tree = KDTree(DISC)
    for n in range(DISC):
        tree.insert(got[n], n)
    tree.balance()
    gap, at = min((tree.find_n(got[n], 2)[1][2] / C, n) for n in range(DISC))
    if gap < PACK_FLOOR:
        print(f"ERROR: florets bunch up: nearest neighbour {gap:.3f} C at floret {at}, "
              f"floor {PACK_FLOOR} C (turn {math.degrees(turn):.3f} deg)", file=sys.stderr)
        return 5
    seen = set()
    for n in range(DISC // 2, DISC - 150):   # clear of the rim, where neighbours are missing
        seen |= {abs(k - n) for _co, k, _d in tree.find_n(got[n], 5)[1:]}
    if not seen <= FIBONACCI:
        print(f"ERROR: spiral families {sorted(seen)} are not all Fibonacci", file=sys.stderr)
        return 6
    print(f"florets={want} max_err={worst:.2e} nearest={gap:.3f}C spirals={sorted(seen)}")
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
def stem_objects(scene, head):
    """Render only: the stem behind the head, in a turned stand."""
    green = principled("Stem", (0.075, 0.13, 0.03), 0.0, 0.62)
    walnut = principled("StandWalnut", (0.10, 0.045, 0.02), 0.0, 0.4)
    brass = principled("StandBrass", (0.80, 0.52, 0.22), 1.0, 0.28)
    back = head.matrix_world @ Vector((0, 0, -0.30))
    axis = (head.matrix_world.to_3x3() @ Vector((0, 0, -1))).normalized()
    base = Vector((back.x + axis.x * 0.62, back.y + axis.y * 0.62, 0.20))
    pts = [head.matrix_world @ Vector((0, 0, -0.12)), back, back + axis * 0.40, Vector((base.x, base.y, back.z - 0.75)),
           Vector((base.x, base.y, 0.9)), base]
    cu = bpy.data.curves.new("Stem", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth, cu.bevel_resolution, cu.resolution_u = 0.068, 6, 24
    sp = cu.splines.new("NURBS")
    sp.points.add(len(pts) - 1)
    for p, co, rad in zip(sp.points, pts, (3.0, 1.9, 1.25, 1.0, 1.0, 1.0)):
        p.co, p.radius = (*co, 1.0), rad
    sp.order_u, sp.use_endpoint_u = 4, True
    cu.materials.append(green)
    out = [bpy.data.objects.new("Stem", cu)]

    # the receptacle: a green cup closing the back of the head
    rim = C * math.sqrt(DISC + RAYS + BRACTS)
    prof = [(rim * s, -DOME * (rim * s) ** 2 - d) for s, d in
            ((1.0, .012), (1.02, .05), (.97, .11), (.82, .18), (.55, .25), (.25, .30), (.10, .32))]
    ring = 64
    rings = [[(r * math.cos(a), r * math.sin(a), z) for a in (i * math.tau / ring for i in range(ring))] for r, z in prof]
    bed = [(rim * s, -DOME * (rim * s) ** 2 - .012) for s in (.02, .3, .6, .85, 1.0)]
    rings = [[(r * math.cos(a), r * math.sin(a), z) for a in (i * math.tau / ring for i in range(ring))] for r, z in bed] + rings
    cup = bpy.data.objects.new("Receptacle", loft("Receptacle", rings, green))
    bed_mat = principled("Bed", (0.018, 0.010, 0.006), 0.0, 0.9)
    cup.data.materials.append(bed_mat)
    for poly in cup.data.polygons[:ring * (len(bed) - 1)]:
        poly.material_index = 1
    cup.data.polygons[-2].material_index = 1
    cup.matrix_world = head.matrix_world
    out.append(cup)

    def turned(name, profile, mat):
        rs = [[(base.x + r * math.cos(a), base.y + r * math.sin(a), z) for a in (i * math.tau / 72 for i in range(72))]
              for r, z in profile]
        me = loft(name, rs, mat)
        me.set_sharp_from_angle(angle=math.radians(40))
        return bpy.data.objects.new(name, me)
    out.append(turned("StandFoot", ((.60, 0), (.62, .015), (.62, .07), (.59, .095), (.50, .11), (.46, .14), (.20, .19), (.15, .24), (.02, .245)), walnut))
    out.append(turned("StandCollar", ((.115, .22), (.125, .23), (.125, .36), (.115, .375), (.075, .375)), brass))

    leaf = principled("Leaf", (0.06, 0.13, 0.03), 0.0, 0.55)
    gradient(leaf, "X", 0.0, 0.9, ((0.0, (.05, .105, .02)), (1.0, (.10, .19, .04))), .3)
    for k, (h, yaw, size) in enumerate(((1.02, 200, 1.0), (0.76, -14, 0.86))):
        ob = bpy.data.objects.new(f"Leaf{k}", blade_mesh(f"Leaf{k}", .92, .62, .42, .52, .12 - .3 * k, 3.0, leaf))
        ob.matrix_world = (Matrix.Translation((base.x, base.y, h)) @ Matrix.Rotation(math.radians(yaw), 4, "Z")
                           @ Matrix.Scale(size, 4))
        out.append(ob)
    for ob in out:
        scene.collection.objects.link(ob)
    return out


def render_still(head, path, engine):
    scene = bpy.context.scene
    stage = studio(scene)
    head.matrix_world = (Matrix.Translation((0.0, 0.0, 2.12)) @ Matrix.Rotation(math.radians(-34), 4, "Z")
                         @ Matrix.Rotation(math.radians(62), 4, "X"))
    bpy.context.view_layer.update()
    props = stem_objects(scene, head)
    area_light(scene, "Key", (-3.6, -4.2, 5.6), (0, 0, 2.2), 420, 2.2, (1.0, 0.95, 0.87))
    area_light(scene, "Fill", (4.5, -4.5, 2.0), (0, 0, 2.0), 60, 5.0, (0.75, 0.85, 1.0))
    area_light(scene, "Rim", (2.4, 3.4, 4.6), (0, 0, 2.3), 230, 1.6, (0.85, 0.90, 1.0))
    area_light(scene, "Wedge", (3.0, 5.2, 2.2), (3.6, 9.0, 2.4), 260, 3.0, (1.0, 0.63, 0.34))
    return shoot(scene, path, engine, (0.0, -13.7, 3.3), (0.10, 0.0, 1.80), 70, [head] + props, stage, 7)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--degrees", action="store_true", help="falsification: degrees into Sine/Cosine")
    p.add_argument("--rational-turn", action="store_true", help="falsification: a 3/8 turn, 135 degrees")
    p.add_argument("--drop-rays", action="store_true", help="falsification: no rays or bracts")
    args = p.parse_args(argv)

    turn = math.radians(135.0) if args.rational_turn else GOLDEN
    head = build(turn, args.degrees, args.drop_rays)
    code = check(head, turn)
    if code:
        return code
    if args.output:
        code = render_still(head, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("gn-phyllotaxis-sunflower OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
