"""Geometry Nodes zone pairing — a runnable example.

Witnesses Repeat Zone and For Each Element from
``skills/geometry-nodes-python``: ``pair_with_output`` is load-bearing, and
the evaluated mesh must match a closed form. Tree-structure checks are
vacuous — a For Each whose Group Output reads the *main* Geometry socket
passes "nodes exist and are linked" while shipping the unevaluated grid.

Each zone repeats a toy: the Repeat Zone couples wagons into a train, the For
Each Element stacks rings on a peg. The toys are authored meshes read through
Object Info, so W and R below are their own vertex counts.

* Repeat: start with one wagon, each iteration Joins another translated by
  ``(Iteration + 1) * STEP``. verts = W * (1 + N), unique X-centers at
  ``k * STEP`` for k = 0..N.
* For Each Element: one ring per POINT, offset in Z by ``Index * STEP`` and
  scaled in XY by ``1 - Index * TAPER``. verts = R * P, unique Z-centers at
  ``i * STEP``, and the outer radius of ring i on that taper.

Count alone is not enough: Joining N+1 wagons at the origin hits the vert
count with one X-center. The center axis is the second witness.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python gn_zone_iterate.py --
    blender --background --python gn_zone_iterate.py -- --output z.png
"""
import bpy, bmesh, sys, os, math, argparse
from mathutils import Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True
import gallery_framing

REPEAT_N = 3
REPEAT_STEP = 1.20
WAGON_HALF = 0.56          # half length: under STEP / 2, so centers are unambiguous

FOREACH_P = 6
FOREACH_STEP = 0.36
FOREACH_TAPER = 0.105
RING_R = 0.82              # outer radius of ring 0
RING_HALF = 0.175          # half height


def sock(node, collection, identifier):
    for s in getattr(node, collection):
        if s.identifier == identifier:
            return s
    raise RuntimeError(f"{node.bl_idname} has no {collection} {identifier!r}")


def eval_mesh(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        coords = [(v.co.x, v.co.y, v.co.z) for v in me.vertices]
        faces = len(me.polygons)
    finally:
        ev.to_mesh_clear()
    return coords, faces


def centers_ok(coords, centers, half, axis, per_center):
    """Every vert on `axis` sits in exactly one center ± half; each center
    holds one toy's worth of verts."""
    counts = [0] * len(centers)
    worst = 0.0
    for co in coords:
        dists = [abs(co[axis] - c) for c in centers]
        i = min(range(len(centers)), key=lambda k: dists[k])
        worst = max(worst, dists[i])
        if dists[i] > half + 1e-3:
            return False, counts, dists[i]
        counts[i] += 1
    return all(c == per_center for c in counts), counts, worst


# --------------------------------------------------------------------------
# The toys: closed turned and sawn parts joined into one mesh per toy
# --------------------------------------------------------------------------
BODY, BEECH, DARK, STEEL = range(4)


class Toy:
    def __init__(self):
        self.bm = bmesh.new()

    def _done(self, verts, mat):
        for f in {f for v in verts for f in v.link_faces}:
            f.material_index = mat
            f.smooth = True

    def box(self, x, y, z, sx, sy, sz, mat, bevel=0.03):
        """A sawn block centred on (x, y, z), all edges sanded round."""
        res = bmesh.ops.create_cube(self.bm, size=1.0)
        for v in res["verts"]:
            v.co = Vector((x + v.co.x * sx, y + v.co.y * sy, z + v.co.z * sz))
        out = bmesh.ops.bevel(self.bm, geom=list({e for v in res["verts"] for e in v.link_edges}),
                              offset=bevel, segments=4, profile=0.5, affect="EDGES", clamp_overlap=True)
        self._done({v for f in out["faces"] for v in f.verts}, mat)

    def lathe(self, base, axis, profile, mat, segs=32, closed=False):
        """Turn (radius, height) pairs about ``axis`` through ``base``.
        ``closed`` joins the last ring to the first (a ring with a bore)."""
        rot = Vector((0, 0, 1)).rotation_difference(Vector(axis)).to_matrix()
        base, rings = Vector(base), []
        for r, h in profile:
            n = segs if r > 0.0 else 1
            rings.append([self.bm.verts.new(base + rot @ Vector(
                (r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), h)))
                for i in range(n)])
        pairs = list(zip(rings, rings[1:])) + ([(rings[-1], rings[0])] if closed else [])
        for lo, hi in pairs:
            for i in range(segs):
                j = (i + 1) % segs
                quad = [lo[i % len(lo)], lo[j % len(lo)], hi[j % len(hi)], hi[i % len(hi)]]
                self.bm.faces.new(list(dict.fromkeys(quad)))
        self._done([v for ring in rings for v in ring], mat)

    def wheel(self, x, side, z, r, y):
        self.lathe((x, side * y, z), (0, side, 0),
                   [(0, 0), (r * .94, 0), (r, .012), (r, .078), (r * .93, .09), (r * .62, .09),
                    (r * .56, .074), (r * .30, .074), (r * .26, .10), (0, .10)], DARK)
        self.lathe((x, side * y, z), (0, side, 0),
                   [(0, .09), (.030, .09), (.030, .112), (.018, .124), (0, .126)], STEEL, 16)

    def mesh(self, name, mats):
        me = bpy.data.meshes.new(name)
        try:
            bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
            self.bm.to_mesh(me)
        finally:
            self.bm.free()
        me.set_sharp_from_angle(angle=math.radians(38.0))
        for m in mats:
            me.materials.append(m)
        return me


def wagon_mesh(mats):
    """An open wagon carrying two peg passengers; extents x +-WAGON_HALF."""
    t = Toy()
    t.box(0, 0, .245, .96, .46, .11, BEECH)
    for side in (-1, 1):
        t.box(0, side * .262, .415, .98, .06, .28, BODY, .024)
        t.box(side * .462, 0, .395, .06, .47, .24, BODY, .024)
        for x in (-.27, .27):
            t.wheel(x, side, .165, .165, .235)
        t.lathe((side * .27, -.24, .165), (0, 1, 0), [(0, 0), (.03, 0), (.03, .48), (0, .48)], STEEL, 16)
    # coupling: a hook-and-eye peg at each end, inside the wagon's own span
    t.lathe((-.555, 0, .245), (1, 0, 0), [(0, 0), (.040, 0), (.052, .012), (.052, .03), (.022, .045),
                                          (.022, .09), (0, .09)], STEEL, 20)
    t.lathe((.465, 0, .245), (1, 0, 0), [(0, 0), (.022, 0), (.022, .045), (.052, .06), (.052, .078),
                                         (.040, .09), (0, .09)], STEEL, 20)
    for x, h in ((-.21, .0), (.21, .05)):
        t.lathe((x, 0, .29), (0, 0, 1), [(0, 0), (.115, 0), (.120, .02), (.112, .12 + h), (.090, .24 + h),
                                         (.055, .30 + h), (.05, .31 + h), (0, .31 + h)], BODY)
        t.lathe((x, 0, .29 + .285 + h), (0, 0, 1),
                [(0, 0)] + [(.105 * math.sin(a), .105 - .105 * math.cos(a))
                            for a in (math.radians(d) for d in range(12, 180, 12))] + [(0, .21)], BEECH)
    return t.mesh("Wagon", mats)


def ring_mesh(mats):
    """A turned ring with a bore, centred on the origin."""
    t = Toy()
    rc, a, b = (RING_R + .20) / 2, (RING_R - .20) / 2, RING_HALF
    prof = []
    for i in range(28):   # a superellipse section: fat, flat enough to stack
        th = 2 * math.pi * i / 28
        c, s_ = math.cos(th), math.sin(th)
        prof.append((rc + a * math.copysign(abs(c) ** .62, c), b * math.copysign(abs(s_) ** .72, s_)))
    t.lathe((0, 0, 0), (0, 0, 1), prof, BODY, 72, closed=True)
    return t.mesh("Ring", mats)


def engine_mesh(mats):
    """Render-only locomotive for the front of the train."""
    t = Toy()
    t.box(-.02, 0, .245, 1.16, .46, .11, BEECH)
    t.lathe((-.60, 0, .56), (1, 0, 0), [(0, 0), (.17, 0), (.215, .03), (.225, .07), (.225, .74), (0, .74)], BODY, 48)
    for x in (-.44, -.12):
        t.lathe((x, 0, .56), (1, 0, 0), [(0, -.02), (.232, -.02), (.236, -.01), (.236, .01), (.232, .02), (0, .02)], STEEL, 48)
    t.box(.31, 0, .60, .44, .50, .62, BODY, .035)
    t.box(.30, 0, .945, .60, .62, .085, BEECH, .035)
    for side in (-1, 1):
        t.box(.31, side * .243, .72, .24, .03, .20, DARK, .012)
        t.wheel(.31, side, .235, .235, .235)
        t.wheel(-.12, side, .165, .165, .235)
        t.wheel(-.46, side, .165, .165, .235)
        t.box(.07, side * .352, .20, .60, .03, .045, STEEL, .012)
    t.lathe((-.42, 0, .74), (0, 0, 1), [(0, 0), (.075, 0), (.070, .17), (.105, .27), (.115, .31), (.100, .335),
                                        (.070, .335), (.060, .30), (0, .30)], DARK)
    t.lathe((-.10, 0, .75), (0, 0, 1), [(0, 0), (.085, 0), (.085, .07), (.070, .12), (.035, .15), (0, .158)], STEEL)
    t.lathe((-.60, 0, .56), (-1, 0, 0), [(0, 0), (.055, 0), (.055, .03), (.03, .045), (0, .048)], STEEL, 24)
    t.lathe((-.60, 0, .245), (-1, 0, 0), [(0, 0), (.03, 0), (.03, .05), (.075, .06), (.08, .075), (.07, .09), (0, .09)], DARK, 24)
    return t.mesh("Engine", mats)


def add_toy_input(tree, toy):
    """Object Info, not a primitive: the zone repeats the toy's own mesh."""
    info = tree.nodes.new("GeometryNodeObjectInfo")
    info.inputs["Object"].default_value = toy
    return info.outputs["Geometry"]


def build_repeat_tree(n, toy, pair=True, offset=True):
    tree = bpy.data.node_groups.new("RepeatZone", "GeometryNodeTree")
    tree.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    go = tree.nodes.new("NodeGroupOutput")
    first = add_toy_input(tree, toy)
    rin = tree.nodes.new("GeometryNodeRepeatInput")
    rout = tree.nodes.new("GeometryNodeRepeatOutput")
    if pair:
        if not rin.pair_with_output(rout):
            raise RuntimeError("RepeatInput.pair_with_output failed")
    rin.inputs["Iterations"].default_value = n

    join = tree.nodes.new("GeometryNodeJoinGeometry")
    added = add_toy_input(tree, toy)
    if offset and pair:
        add = tree.nodes.new("ShaderNodeMath")
        add.operation = "ADD"
        add.inputs[1].default_value = 1.0
        mul = tree.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = REPEAT_STEP
        comb = tree.nodes.new("ShaderNodeCombineXYZ")
        xf = tree.nodes.new("GeometryNodeTransform")
        tree.links.new(rin.outputs["Iteration"], add.inputs[0])
        tree.links.new(add.outputs["Value"], mul.inputs[0])
        tree.links.new(mul.outputs["Value"], comb.inputs["X"])
        tree.links.new(added, xf.inputs["Geometry"])
        tree.links.new(comb.outputs["Vector"], xf.inputs["Translation"])
        added = xf.outputs["Geometry"]

    # Unpaired Repeat Input has no Geometry sockets. Leave the output empty
    # so evaluation cannot silently pass the first wagon through.
    if pair:
        tree.links.new(first, rin.inputs["Geometry"])
        tree.links.new(rin.outputs["Geometry"], join.inputs[0])
        tree.links.new(added, join.inputs[0])
        tree.links.new(join.outputs["Geometry"], rout.inputs["Geometry"])
        tree.links.new(rout.outputs["Geometry"], go.inputs["Geometry"])
    return tree


def build_foreach_tree(count, toy, pair=True, use_generation=True):
    tree = bpy.data.node_groups.new("ForEachZone", "GeometryNodeTree")
    tree.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    go = tree.nodes.new("NodeGroupOutput")
    line = tree.nodes.new("GeometryNodeMeshLine")
    line.inputs["Count"].default_value = count
    # degenerate line — elements exist; Index, not position, places the rings
    line.inputs["Offset"].default_value = (0.0, 0.0, 0.0)

    fin = tree.nodes.new("GeometryNodeForeachGeometryElementInput")
    fout = tree.nodes.new("GeometryNodeForeachGeometryElementOutput")
    if pair:
        if not fin.pair_with_output(fout):
            raise RuntimeError("ForeachInput.pair_with_output failed")
    fout.domain = "POINT"

    # Z = Index * STEP, XY scale = 1 - Index * TAPER: both read the zone's Index
    mul = tree.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = FOREACH_STEP
    comb = tree.nodes.new("ShaderNodeCombineXYZ")
    taper = tree.nodes.new("ShaderNodeMath")
    taper.operation = "MULTIPLY_ADD"
    taper.inputs[1].default_value = -FOREACH_TAPER
    taper.inputs[2].default_value = 1.0
    size = tree.nodes.new("ShaderNodeCombineXYZ")
    size.inputs["Z"].default_value = 1.0
    xf = tree.nodes.new("GeometryNodeTransform")

    tree.links.new(line.outputs["Mesh"], fin.inputs["Geometry"])
    tree.links.new(fin.outputs["Index"], mul.inputs[0])
    tree.links.new(fin.outputs["Index"], taper.inputs[0])
    tree.links.new(mul.outputs["Value"], comb.inputs["Z"])
    for axis in "XY":
        tree.links.new(taper.outputs["Value"], size.inputs[axis])
    tree.links.new(add_toy_input(tree, toy), xf.inputs["Geometry"])
    tree.links.new(comb.outputs["Vector"], xf.inputs["Translation"])
    tree.links.new(size.outputs["Vector"], xf.inputs["Scale"])

    if pair:
        tree.links.new(xf.outputs["Geometry"], sock(fout, "inputs", "Generation_0"))
        out = sock(fout, "outputs", "Generation_0") if use_generation else fout.outputs["Geometry"]
        tree.links.new(out, go.inputs["Geometry"])
    return tree


def principled(name, color, metallic, roughness):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def carrier(name):
    me = bpy.data.meshes.new(name)
    me.vertices.add(1)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def attach(obj, tree):
    mod = obj.modifiers.new("GN", "NODES")
    mod.node_group = tree
    return mod


def lacquer(name, axis, step, palette):
    """Painted beech whose colour steps once per iteration along ``axis``."""
    mat = principled(name, (*palette[0], 1.0), 0.0, 0.30)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Coat Weight"].default_value = 0.6
    b.inputs["Coat Roughness"].default_value = 0.12
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord.outputs["Object"], sep.inputs["Vector"])
    norm = nt.nodes.new("ShaderNodeMapRange")
    norm.inputs["From Min"].default_value = -step / 2
    norm.inputs["From Max"].default_value = (len(palette) - 0.5) * step
    nt.links.new(sep.outputs[axis], norm.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    el = ramp.color_ramp.elements
    while len(el) < len(palette):
        el.new(1.0)
    for i, c in enumerate(palette):
        el[i].position = i / len(palette)
        el[i].color = (*c, 1.0)
    nt.links.new(norm.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return mat


def beech():
    """Oiled beech: pale, with short flecks along the block."""
    mat = principled("Beech", (0.62, 0.38, 0.19, 1.0), 0.0, 0.42)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    m = nt.nodes.new("ShaderNodeMapping")
    m.inputs["Scale"].default_value = (1.2, 14.0, 14.0)
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 2.6
    n.inputs["Detail"].default_value = 6.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.32, 0.66
    ramp.color_ramp.elements[0].color = (0.40, 0.205, 0.085, 1.0)
    ramp.color_ramp.elements[1].color = (0.68, 0.43, 0.22, 1.0)
    nt.links.new(coord.outputs["Object"], m.inputs["Vector"])
    nt.links.new(m.outputs["Vector"], n.inputs["Vector"])
    nt.links.new(n.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return mat


RED, ORANGE, YELLOW = (0.62, 0.035, 0.028), (0.80, 0.20, 0.02), (0.80, 0.46, 0.03)
GREEN, BLUE, VIOLET = (0.055, 0.33, 0.10), (0.025, 0.16, 0.50), (0.20, 0.055, 0.36)


def source(name, me):
    """A hidden toy the zones read through Object Info."""
    ob = bpy.data.objects.new(name, me)
    ob.hide_render = True
    bpy.context.collection.objects.link(ob)
    return ob


def build(repeat_n, foreach_p, pair_repeat, pair_foreach, offset_repeat, foreach_generation):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    wood = beech()
    dark = principled("WheelLacquer", (0.028, 0.030, 0.036, 1.0), 0.0, 0.28)
    steel = principled("PegSteel", (0.72, 0.70, 0.66, 1.0), 1.0, 0.28)
    wagon = source("WagonSource", wagon_mesh(
        [lacquer("WagonPaint", "X", REPEAT_STEP, (ORANGE, YELLOW, GREEN, BLUE)), wood, dark, steel]))
    ring = source("RingSource", ring_mesh(
        [lacquer("RingPaint", "Z", FOREACH_STEP, (VIOLET, BLUE, GREEN, YELLOW, ORANGE, RED))]))
    rpt = carrier("RepeatTrain")
    fee = carrier("ForEachRings")
    attach(rpt, build_repeat_tree(repeat_n, wagon, pair=pair_repeat, offset=offset_repeat))
    attach(fee, build_foreach_tree(foreach_p, ring, pair=pair_foreach,
                                   use_generation=foreach_generation))
    bpy.context.view_layer.update()
    return rpt, fee, wagon, ring


def check(rpt, fee, wagon, ring, expect_n, expect_p):
    if len(rpt.data.vertices) != 1 or len(fee.data.vertices) != 1:
        print("ERROR: carrier mesh was rewritten; zones must not apply in-place", file=sys.stderr)
        return 7

    r_coords, r_faces = eval_mesh(rpt)
    f_coords, f_faces = eval_mesh(fee)
    w_v, w_f = len(wagon.data.vertices), len(wagon.data.polygons)
    g_v, g_f = len(ring.data.vertices), len(ring.data.polygons)
    r_exp_v, r_exp_f = w_v * (1 + expect_n), w_f * (1 + expect_n)
    f_exp_v, f_exp_f = g_v * expect_p, g_f * expect_p
    r_centers = [k * REPEAT_STEP for k in range(expect_n + 1)]
    f_centers = [i * FOREACH_STEP for i in range(expect_p)]

    print(
        f"repeat verts={len(r_coords)} faces={r_faces} "
        f"foreach verts={len(f_coords)} faces={f_faces} "
        f"expect repeat={r_exp_v}/{r_exp_f} foreach={f_exp_v}/{f_exp_f}"
    )

    if len(r_coords) != r_exp_v or r_faces != r_exp_f:
        print(
            f"ERROR: Repeat evaluated {len(r_coords)}/{r_faces}, "
            f"closed form W*(1+N)={r_exp_v}/{r_exp_f} with N={expect_n}",
            file=sys.stderr,
        )
        return 3
    ok, counts, worst = centers_ok(r_coords, r_centers, WAGON_HALF, 0, w_v)
    if not ok:
        print(
            f"ERROR: Repeat X-centers {counts} worst={worst:.4f} "
            f"expected {w_v} verts at {r_centers}",
            file=sys.stderr,
        )
        return 4

    if len(f_coords) != f_exp_v or f_faces != f_exp_f:
        print(
            f"ERROR: For Each evaluated {len(f_coords)}/{f_faces}, "
            f"closed form R*P={f_exp_v}/{f_exp_f} with P={expect_p}",
            file=sys.stderr,
        )
        return 5
    ok, counts, worst = centers_ok(f_coords, f_centers, RING_HALF, 2, g_v)
    if not ok:
        print(
            f"ERROR: For Each Z-centers {counts} worst={worst:.4f} "
            f"expected {g_v} verts at {f_centers}",
            file=sys.stderr,
        )
        return 6
    # third witness: ring i carries its own per-element scale
    radii = [0.0] * expect_p
    for x, y, z in f_coords:
        i = min(expect_p - 1, max(0, round(z / FOREACH_STEP)))
        radii[i] = max(radii[i], math.hypot(x, y))
    want = [RING_R * (1.0 - i * FOREACH_TAPER) for i in range(expect_p)]
    r_err = max(abs(a - b) for a, b in zip(radii, want))
    if r_err > 1e-4:
        print(f"ERROR: For Each ring radii {[round(r, 4) for r in radii]} off the taper "
              f"{[round(r, 4) for r in want]} by {r_err:.4f}", file=sys.stderr)
        return 6

    print(
        f"repeat_N={expect_n} foreach_P={expect_p} "
        f"x_centers={r_centers} z_centers={f_centers} "
        f"radius_err={r_err:.2e} pairing=ok"
    )
    return 0


def eevee_engine_id():
    return "BLENDER_EEVEE" if bpy.app.version >= (5, 0, 0) else "BLENDER_EEVEE_NEXT"


def render_still(rpt, fee, path, engine):
    scene = bpy.context.scene

    floor_me = bpy.data.meshes.new("Floor")
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=30.0)
        bm.to_mesh(floor_me)
    finally:
        bm.free()
    studio = principled("Studio", (0.03, 0.032, 0.037, 1.0), 0.0, 0.7)
    floor_me.materials.append(studio)
    floor = bpy.data.objects.new("Floor", floor_me)
    scene.collection.objects.link(floor)
    wall = bpy.data.objects.new("Wall", floor_me.copy())
    wall.data.materials.clear()
    wall.data.materials.append(principled("Wall", (0.03, 0.032, 0.037, 1.0), 0.0, 0.7))
    wall.location = (0.0, 9.0, 0.0)
    wall.rotation_euler = (math.pi / 2, 0.0, 0.0)
    scene.collection.objects.link(wall)

    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.021, 0.025, 1.0)
    scene.world = world

    def light(name, loc, energy, size, col, rot):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.size = size
        ld.color = col
        ob = bpy.data.objects.new(name, ld)
        ob.location = loc
        ob.rotation_euler = tuple(math.radians(a) for a in rot)
        scene.collection.objects.link(ob)

    light("Key", (-4.0, -5.5, 6.0), 560.0, 4.5, (1.0, 0.96, 0.9), (46, 0, -35))
    light("Fill", (5.0, -4.5, 3.0), 130.0, 8.0, (0.75, 0.85, 1.0), (62, 0, 50))
    light("Wedge", (2.5, 5.5, 4.0), 420.0, 6.0, (1.0, 0.76, 0.5), (-68, 0, 190))
    light("Rim", (-1.0, 4.5, 4.5), 300.0, 4.0, (0.70, 0.82, 1.0), (-50, 0, 180))

    # Presentation only: everything below runs after check() has passed on the
    # raw evaluated zones. The train runs on a grooved beech track behind an
    # engine; the rings sit on a turned base with a peg and a ball.
    wood, dark, steel = (bpy.data.materials[n] for n in ("Beech", "WheelLacquer", "PegSteel"))
    red = principled("EngineRed", (*RED, 1.0), 0.0, 0.28)
    red.node_tree.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = 0.6
    track_h = 0.11
    rpt.location = (-1.95, -0.75, track_h)
    fee.location = (1.55, 1.05, 0.16 + RING_HALF)

    def prop(name, me, loc):
        ob = bpy.data.objects.new(name, me)
        ob.location = loc
        scene.collection.objects.link(ob)
        return ob

    props = [prop("Engine", engine_mesh([red, wood, dark, steel]),
                  (rpt.location.x - REPEAT_STEP - 0.04, rpt.location.y, track_h))]
    t = Toy()
    x0, x1 = rpt.location.x - 2.15, rpt.location.x + REPEAT_N * REPEAT_STEP + 0.85
    for k in range(4):   # four track lengths, a sanded joint between each
        w = (x1 - x0) / 4
        cx = x0 + (k + 0.5) * w
        t.box(cx, 0, .0275, w - .012, .96, .055, BEECH, .012)
        for y, wy in ((0.0, .40), (-.43, .10), (.43, .10)):   # three lands leave two wheel grooves
            t.box(cx, y, .075, w - .012, wy, .07, BEECH, .012)
    props.append(prop("Track", t.mesh("Track", [wood, wood]), (0.0, rpt.location.y, 0.0)))
    t = Toy()
    t.lathe((0, 0, 0), (0, 0, 1), [(0, 0), (.80, 0), (.86, .03), (.86, .10), (.80, .145), (.72, .16), (0, .16)], BEECH, 72)
    top = FOREACH_P * FOREACH_STEP + .16
    t.lathe((0, 0, .15), (0, 0, 1), [(0, 0), (.075, 0), (.075, top), (0, top)], BEECH)
    t.lathe((0, 0, top + .08), (0, 0, 1), [(0, 0)] + [(.19 * math.sin(a), .19 - .19 * math.cos(a))
            for a in (math.radians(d) for d in range(8, 180, 8))] + [(0, .38)], BODY, 48)
    props.append(prop("RingStand", t.mesh("RingStand", [red, wood]), (fee.location.x, fee.location.y, 0.0)))

    aim = bpy.data.objects.new("Aim", None)
    aim.location = (-0.72, 0.0, 1.02)
    aim.hide_render = True
    scene.collection.objects.link(aim)
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 56.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (-3.95, -11.9, 4.75)
    scene.collection.objects.link(cam)
    scene.camera = cam
    track = cam.constraints.new("TRACK_TO")
    track.target = aim
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    scene.render.engine = "CYCLES" if engine == "cycles" else eevee_engine_id()
    if engine == "cycles":
        scene.cycles.samples = 32
    else:
        scene.eevee.taa_render_samples = 64
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = path
    scene.view_settings.view_transform = "Standard"

    hero = [rpt, fee] + props
    bpy.context.view_layer.update()
    fcode = gallery_framing.check_framing(
        scene, cam, hero=hero, elements=hero, stage=[floor, wall],
    )
    if fcode:
        return fcode
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        print("ERROR: render produced no file", file=sys.stderr)
        return 12
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None)
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--unpair-repeat", action="store_true")
    p.add_argument("--unpair-foreach", action="store_true")
    p.add_argument("--repeat-iterations", type=int, default=REPEAT_N)
    p.add_argument("--foreach-count", type=int, default=FOREACH_P)
    p.add_argument("--foreach-main", action="store_true",
                   help="falsification: Group Output reads For Each main Geometry")
    p.add_argument("--no-offset", action="store_true",
                   help="falsification: Repeat Join without Iteration translation")
    args = p.parse_args(argv)

    rpt, fee, wagon, ring = build(
        args.repeat_iterations, args.foreach_count,
        pair_repeat=not args.unpair_repeat,
        pair_foreach=not args.unpair_foreach,
        offset_repeat=not args.no_offset,
        foreach_generation=not args.foreach_main,
    )
    code = check(rpt, fee, wagon, ring, REPEAT_N, FOREACH_P)
    if code:
        return code

    if args.output:
        rcode = render_still(rpt, fee, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")

    print("gn-zone-iterate OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
