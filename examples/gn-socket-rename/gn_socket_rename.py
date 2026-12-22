"""GN Compare / Random Value socket identifier rename — a runnable example.

Witnesses the 5.2 collapse of typed sockets onto reused identifiers.
``FunctionNodeRandomValue`` FLOAT used ``Min_001`` / ``Max_001`` / ``Value_001``
on 4.5 LTS and 5.1; those identifiers are gone on 5.2 (``Min`` / ``Max`` /
``Value``). ``FunctionNodeCompare`` INT used ``A_INT`` / ``B_INT``; 5.2 reuses
``A`` / ``B``. Identifier-agnostic lookup (the unique *enabled* socket of a
given name) wires on all three. Hard-coding the pre-5.2 identifiers fails
on 5.2.

The tree is a height gauge: a base plus a beam gated by Compare INT 7>2.
Random Value FLOAT (min=max=HEIGHT, so the value is a closed form, not an
RNG draw) is stored as POINT ``gauge_h`` on the beam. Vert count is the
Compare axis (16 vs 8). ``gauge_h == HEIGHT`` on exactly eight verts is the
Random axis — count-only is green with Random unwired (the Store default
is 0). Random Value is a field; wiring it as a constant Size source
evaluates to 0, which is why the Store is the witness.

    blender --background --python gn_socket_rename.py --
    blender --background --python gn_socket_rename.py -- --legacy-ids
    blender --background --python gn_socket_rename.py -- --output g.png
"""
import argparse
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
)
sys.dont_write_bytecode = True
import gallery_framing  # noqa: E402

RENAMED_AT = (5, 2, 0)
HEIGHT = 2.50                 # one unit is 10 cm
COLUMN_XY = (0.32, 0.13)
PLINTH_SIZE = (1.30, 0.86, 0.40)
CMP_A = 7
CMP_B = 2
ZMAX_OK = PLINTH_SIZE[2] + HEIGHT
VERTS_OK = 16
VERTS_NO_COLUMN = 8
ATTR_NAME = "gauge_h"
ATTR_EPS = 1e-5
EXTENT_EPS = 1e-4

LEGACY_RV_MIN = "Min_001"
LEGACY_RV_MAX = "Max_001"
LEGACY_RV_OUT = "Value_001"
LEGACY_CMP_A = "A_INT"
LEGACY_CMP_B = "B_INT"


def fail(msg, code):
    print(f"ERROR: {msg}", file=sys.stderr)
    return code


def ident_sock(node, collection, identifier):
    for s in getattr(node, collection):
        if s.identifier == identifier:
            return s
    raise LookupError(
        f"{node.bl_idname} has no {collection} identifier {identifier!r}"
    )


def enabled_sock(node, collection, name):
    found = [
        s for s in getattr(node, collection)
        if s.name == name and s.enabled
    ]
    if len(found) != 1:
        raise LookupError(
            f"{node.bl_idname} {collection} enabled name={name!r} "
            f"count={len(found)}"
        )
    return found[0]


def identifiers(node, collection):
    return {s.identifier for s in getattr(node, collection)}


def eval_mesh(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        coords = [(v.co.x, v.co.y, v.co.z) for v in me.vertices]
        nfaces = len(me.polygons)
        attr = me.attributes.get(ATTR_NAME)
        if attr is None:
            attr_vals = []
        else:
            attr_vals = [0.0] * len(me.vertices)
            attr.data.foreach_get("value", attr_vals)
    finally:
        ev.to_mesh_clear()
    return coords, nfaces, attr_vals


def sock_pair(node, collection, name, legacy_id, legacy):
    if legacy:
        return ident_sock(node, collection, legacy_id)
    return enabled_sock(node, collection, name)


def build_tree(material_plinth, material_column, legacy_ids):
    tree = bpy.data.node_groups.new("SocketRenameGauge", "GeometryNodeTree")
    tree.interface.new_socket(
        name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry",
    )
    go = tree.nodes.new("NodeGroupOutput")

    plinth = tree.nodes.new("GeometryNodeMeshCube")
    plinth.inputs["Size"].default_value = PLINTH_SIZE
    plinth_xf = tree.nodes.new("GeometryNodeTransform")
    plinth_xf.inputs["Translation"].default_value = (
        0.0, 0.0, PLINTH_SIZE[2] / 2.0,
    )
    tree.links.new(plinth.outputs["Mesh"], plinth_xf.inputs["Geometry"])
    sm_p = tree.nodes.new("GeometryNodeSetMaterial")
    sm_p.inputs["Material"].default_value = material_plinth
    tree.links.new(plinth_xf.outputs["Geometry"], sm_p.inputs["Geometry"])

    column = tree.nodes.new("GeometryNodeMeshCube")
    column.inputs["Size"].default_value = (*COLUMN_XY, HEIGHT)
    rv = tree.nodes.new("FunctionNodeRandomValue")
    rv.data_type = "FLOAT"
    cmp = tree.nodes.new("FunctionNodeCompare")
    cmp.data_type = "INT"
    cmp.operation = "GREATER_THAN"

    smin = sock_pair(rv, "inputs", "Min", LEGACY_RV_MIN, legacy_ids)
    smax = sock_pair(rv, "inputs", "Max", LEGACY_RV_MAX, legacy_ids)
    sout = sock_pair(rv, "outputs", "Value", LEGACY_RV_OUT, legacy_ids)
    smin.default_value = HEIGHT
    smax.default_value = HEIGHT

    sa = sock_pair(cmp, "inputs", "A", LEGACY_CMP_A, legacy_ids)
    sb = sock_pair(cmp, "inputs", "B", LEGACY_CMP_B, legacy_ids)
    sa.default_value = CMP_A
    sb.default_value = CMP_B
    cmp_out = enabled_sock(cmp, "outputs", "Result")

    col_xf = tree.nodes.new("GeometryNodeTransform")
    col_xf.inputs["Translation"].default_value = (
        0.0, 0.0, PLINTH_SIZE[2] + HEIGHT / 2.0,
    )
    tree.links.new(column.outputs["Mesh"], col_xf.inputs["Geometry"])
    store = tree.nodes.new("GeometryNodeStoreNamedAttribute")
    store.data_type = "FLOAT"
    store.domain = "POINT"
    store.inputs["Name"].default_value = ATTR_NAME
    tree.links.new(col_xf.outputs["Geometry"], store.inputs["Geometry"])
    tree.links.new(sout, store.inputs["Value"])
    sm_c = tree.nodes.new("GeometryNodeSetMaterial")
    sm_c.inputs["Material"].default_value = material_column
    tree.links.new(store.outputs["Geometry"], sm_c.inputs["Geometry"])

    sw = tree.nodes.new("GeometryNodeSwitch")
    sw.input_type = "GEOMETRY"
    tree.links.new(cmp_out, enabled_sock(sw, "inputs", "Switch"))
    tree.links.new(sm_c.outputs["Geometry"], enabled_sock(sw, "inputs", "True"))

    join = tree.nodes.new("GeometryNodeJoinGeometry")
    tree.links.new(sm_p.outputs["Geometry"], join.inputs[0])
    tree.links.new(enabled_sock(sw, "outputs", "Output"), join.inputs[0])

    shade = tree.nodes.new("GeometryNodeSetShadeSmooth")
    shade.inputs["Shade Smooth"].default_value = False
    tree.links.new(join.outputs["Geometry"], shade.inputs["Geometry"])
    tree.links.new(shade.outputs["Geometry"], go.inputs["Geometry"])
    return tree, rv, cmp


def check_inventory(rv, cmp):
    ver = bpy.app.version
    legacy = ver < RENAMED_AT
    rv_in = identifiers(rv, "inputs")
    rv_out = identifiers(rv, "outputs")
    cmp_in = identifiers(cmp, "inputs")
    print(
        f"blender={ver} legacy_ids_present_expected={legacy} "
        f"rv_in={sorted(rv_in)} rv_out={sorted(rv_out)} "
        f"cmp_in={sorted(cmp_in)}"
    )
    old_rv = {LEGACY_RV_MIN, LEGACY_RV_MAX} <= rv_in and LEGACY_RV_OUT in rv_out
    old_cmp = {LEGACY_CMP_A, LEGACY_CMP_B} <= cmp_in
    print(f"old_random_ids={old_rv} old_compare_ids={old_cmp}")
    if legacy:
        if not old_rv:
            return fail("pre-5.2 Random Value identifiers missing", 4)
        if not old_cmp:
            return fail("pre-5.2 Compare INT identifiers missing", 4)
    else:
        if old_rv:
            return fail("pre-5.2 Random Value identifiers still present on 5.2+", 4)
        if old_cmp:
            return fail("pre-5.2 Compare INT identifiers still present on 5.2+", 4)
    return 0


def check(obj, rv, cmp, legacy_ids):
    code = check_inventory(rv, cmp)
    if code:
        return code

    bpy.context.view_layer.update()
    coords, nfaces, attr_vals = eval_mesh(obj)
    nverts = len(coords)
    zmax = max(c[2] for c in coords) if coords else float("-inf")
    n_hi = sum(1 for v in attr_vals if abs(v - HEIGHT) <= ATTR_EPS)
    n_lo = sum(1 for v in attr_vals if abs(v) <= ATTR_EPS)
    print(
        f"legacy_ids={legacy_ids} verts={nverts} faces={nfaces} "
        f"zmax={zmax:.6f} zmax_ok={ZMAX_OK:.6f} "
        f"gauge_h_hi={n_hi} gauge_h_lo={n_lo} attr_n={len(attr_vals)}"
    )
    if nverts != VERTS_OK:
        return fail(
            f"evaluated verts {nverts} != {VERTS_OK} "
            f"(Compare did not switch the column in; no-column={VERTS_NO_COLUMN})",
            7,
        )
    if abs(zmax - ZMAX_OK) > EXTENT_EPS:
        return fail(
            f"evaluated zmax {zmax:.6f} != {ZMAX_OK:.6f}",
            8,
        )
    if n_hi != 8 or n_lo != 8:
        return fail(
            f"POINT {ATTR_NAME} hi={n_hi} lo={n_lo} (want 8/8 at {HEIGHT}); "
            "Random Value did not land on the column",
            9,
        )
    return 0


def build(legacy_ids):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    casting = principled("BaseEnamel", (0.020, 0.075, 0.085), 0.0, 0.34)
    chrome = principled("SatinChrome", (0.66, 0.67, 0.69), 1.0, 0.30)
    try:
        tree, rv, cmp = build_tree(casting, chrome, legacy_ids)
    except LookupError as exc:
        return None, None, None, fail(str(exc), 5 if legacy_ids else 6)
    me = bpy.data.meshes.new("Gauge")
    obj = bpy.data.objects.new("Gauge", me)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new("GN", "NODES")
    mod.node_group = tree
    return obj, rv, cmp, 0


# --------------------------------------------------------------------------
# Render staging only (runs after the check; never part of it): the gauge at
# work on a granite plate, scribing the bore's centre height on a bearing block.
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


TOP = PLINTH_SIZE[2]
SCRIBE = 1.02                      # bore centre height above the plate
FRONT = -COLUMN_XY[1] / 2


def math_node(nt, op, *values):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, v in enumerate(values):
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


def graduate(chrome):
    """Etch the beam's scale from the evaluated ``gauge_h`` attribute: with
    Random Value unwired the attribute is 0 and the beam renders blank."""
    nt = chrome.node_tree
    b = nt.nodes["Principled BSDF"]
    m = (lambda op, *v: math_node(nt, op, *v))
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = ATTR_NAME
    tc = nt.nodes.new("ShaderNodeTexCoord")
    pos, nrm = nt.nodes.new("ShaderNodeSeparateXYZ"), nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], pos.inputs[0])
    nt.links.new(tc.outputs["Normal"], nrm.inputs[0])
    height = m("SUBTRACT", pos.outputs["Z"], TOP)
    inset = m("ADD", pos.outputs["X"], COLUMN_XY[0] / 2)

    def ticks(step, half, length):
        frac = m("FRACT", m("DIVIDE", height, step))
        near = m("MULTIPLY", m("MINIMUM", frac, m("SUBTRACT", 1.0, frac)), step)
        return m("MULTIPLY", m("LESS_THAN", near, half), m("LESS_THAN", inset, length))
    lines = m("MAXIMUM", ticks(.02, .0022, .070), m("MAXIMUM", ticks(.10, .0032, .115), ticks(.20, .0040, .150)))
    lines = m("MULTIPLY", lines, m("LESS_THAN", nrm.outputs["Y"], -.5))
    stored = attr.outputs["Fac"]
    lines = m("MULTIPLY", lines, m("MULTIPLY", m("GREATER_THAN", height, .06), m("LESS_THAN", height, m("SUBTRACT", stored, .08))))
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(lines, mix.inputs[0])
    mix.inputs[6].default_value, mix.inputs[7].default_value = (.74, .75, .76, 1), (.012, .012, .014, 1)
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    nt.links.new(m("MULTIPLY", m("SUBTRACT", 1.0, lines), .62), b.inputs["Metallic"])
    return mat_noise(chrome, (90.0, 90.0, 3.0), .33, .40)


def mat_noise(mat, stretch, lo, hi, scale=4.0):
    """Vary roughness with stretched noise: brushing, casting skin, polish."""
    nt = mat.node_tree
    tc, mp, tex, mr = (nt.nodes.new(t) for t in ("ShaderNodeTexCoord", "ShaderNodeMapping", "ShaderNodeTexNoise", "ShaderNodeMapRange"))
    mp.inputs["Scale"].default_value = stretch
    tex.inputs["Scale"].default_value, tex.inputs["Detail"].default_value = scale, 7.0
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = .3, .7
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = lo, hi
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], nt.nodes["Principled BSDF"].inputs["Roughness"])
    return mat


def speckled(name, dark, light, scale, lo, hi, rough, bump=0.0):
    """Two-tone grain: granite, casting skin, brushed-on layout blue."""
    mat = principled(name, dark, 0.0, rough)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tc, tex, ramp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeTexNoise"), nt.nodes.new("ShaderNodeValToRGB")
    tex.inputs["Scale"].default_value, tex.inputs["Detail"].default_value = scale, 6.0
    nt.links.new(tc.outputs["Object"], tex.inputs["Vector"])
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = lo, hi
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*dark, 1), (*light, 1)
    nt.links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    if bump:
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = bump, .01
        nt.links.new(tex.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    return mat


def etched(body, size, loc, mat, align="CENTER"):
    cu = bpy.data.curves.new("Etched", "FONT")
    cu.body, cu.size, cu.align_x, cu.align_y = body, size, align, "CENTER"
    cu.materials.append(mat)
    ob = bpy.data.objects.new("Etched", cu)
    ob.location, ob.rotation_euler = loc, (math.pi / 2, 0, 0)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def thumbscrew(p, at, d, r, brass, steel):
    """Knurled head on a steel shank, pointing along d."""
    at, d = Vector(at), Vector(d)
    p.turn(at, at + d, [(r * .40, 0), (r * .40, r * .9)], steel, 20)
    q = d.to_track_quat("Z", "Y").to_matrix()
    n, flutes = 0, 28
    ring = [(r * (1.0 if k % 2 else .93) * math.cos(math.pi * k / flutes), r * (1.0 if k % 2 else .93) * math.sin(math.pi * k / flutes)) for k in range(2 * flutes)]
    p.prism(ring, r * .8, r * 1.75, brass, 0, lambda a, b, c: at + q @ Vector((a, b, c)))
    p.turn(at + d * r * 1.75, at + d * 9, [(r * .90, 0), (r * .82, r * .10), (r * .30, r * .14), (r * .28, r * .08)], brass, 40)


def slider(mats):
    """Vernier slider, fine-adjust clamp and scriber, set to SCRIBE."""
    CHROME, BRASS, STEEL, DARK, CARBIDE = range(5)
    p = Parts()
    hx, d0, d1 = COLUMN_XY[0] / 2, FRONT - .055, -FRONT + .075        # slider front and back
    ym, dy = (d0 + d1) / 2, d1 - d0
    z0, z1 = SCRIBE - .02, SCRIBE + .72
    for s in (-1, 1):                                                 # cheeks beside the beam
        p.box((s * (hx + .055), ym, (z0 + z1) / 2), (.105, dy, z1 - z0), CHROME, .010)
    for z, h in ((z0 + .05, .10), (z1 - .05, .10)):                   # bridges over and under the window
        p.box((0, d0 + .024, z), (2 * hx + .02, .048, h), CHROME, .004)
    p.box((0, d1 - .024, (z0 + z1) / 2), (2 * hx + .02, .048, z1 - z0), CHROME, .004)
    p.prism([(-hx - .002, z0 + .14), (-hx + .012, z0 + .14), (-hx + .012, z0 + .58), (-hx - .002, z0 + .58)], d0 - .001, FRONT - .001, STEEL, 0)
    for k in range(26):                                               # vernier lines on the left cheek
        z, long = z0 + .16 + k * .0156, k % 5 == 0
        w = .062 if long else .036
        p.bm.faces.new([p.bm.verts.new((x, d0 - .0012, zz)) for x, zz in
                        ((-hx - .004 - w, z - .0017), (-hx - .004, z - .0017), (-hx - .004, z + .0017), (-hx - .004 - w, z + .0017))]).material_index = DARK
    f0, f1 = z1 + .20, z1 + .40                                       # fine-adjust clamp above
    for s in (-1, 1):
        p.box((s * (hx + .055), ym, (f0 + f1) / 2), (.105, dy, f1 - f0), CHROME, .010)
    p.box((0, d0 + .024, (f0 + f1) / 2), (2 * hx + .02, .048, f1 - f0), CHROME, .004)
    p.box((0, d1 - .024, (f0 + f1) / 2), (2 * hx + .02, .048, f1 - f0), CHROME, .004)
    p.rod((-hx - .055, ym, z1 - .01), (-hx - .055, ym, f0 + .01), .020, STEEL, 20)
    flutes = 26
    ring = [((.068 if k % 2 else .062) * math.cos(math.pi * k / flutes), (.068 if k % 2 else .062) * math.sin(math.pi * k / flutes)) for k in range(2 * flutes)]
    p.prism(ring, z1 + .075, z1 + .135, BRASS, 0, lambda a, b, c: Vector((-hx - .055 + a, ym + b, c)))
    thumbscrew(p, (hx + .105, ym, SCRIBE + .47), (1, 0, 0), .070, BRASS, STEEL)
    thumbscrew(p, (hx + .105, ym, (f0 + f1) / 2), (1, 0, 0), .055, BRASS, STEEL)
    # jaw, scriber clamp and scriber; the point's underside is the scribing edge
    jaw = hx + .10
    p.prism([(jaw - .02, SCRIBE), (jaw + .42, SCRIBE), (jaw + .42, SCRIBE + .10), (jaw + .10, SCRIBE + .22), (jaw - .02, SCRIBE + .22)], -.055, .055, CHROME, .008)
    p.box((jaw + .30, 0, SCRIBE + .012), (.15, .20, .30), CHROME, .012)
    thumbscrew(p, (jaw + .30, 0, SCRIBE + .162), (0, 0, 1), .052, BRASS, STEEL)
    x0, x1 = jaw + .18, BLOCK_X - .665
    p.prism([(x0, SCRIBE - .072), (x1 - .16, SCRIBE - .072), (x1, SCRIBE - .008), (x1, SCRIBE), (x0, SCRIBE)], -.040, .040, CARBIDE, .002)
    return p.object("Slider", mats)


BLOCK_X = 2.02


def bearing_block(mats):
    """Pillow block coated in layout blue, its machined bore left bright."""
    BLUE, BRIGHT, SCRIBED = range(3)
    p = Parts()
    lo, hi, r, R = -.42, .42, .36, .66
    p.prism([(BLOCK_X - 1.02, .0), (BLOCK_X + 1.02, .0), (BLOCK_X + 1.02, .22), (BLOCK_X - 1.02, .22)], lo - .03, hi + .03, BLUE, .030, None, 4)
    n = 96
    def outline(a):                                                   # straight sides under a round top
        c, d = math.cos(a), math.sin(a)
        k = R if d >= 0 else min(R / max(abs(c), 1e-6), (SCRIBE - .12) / -d)
        return (k * c, k * d)
    ang = [math.tau * k / n for k in range(n)]
    loops = []
    for y, bore in ((lo, r + .030), (hi, r + .030)):
        loops.append([p.bm.verts.new((BLOCK_X + outline(a)[0], y, SCRIBE + outline(a)[1])) for a in ang])
        loops.append([p.bm.verts.new((BLOCK_X + (bore + .075) * math.cos(a), y, SCRIBE + (bore + .075) * math.sin(a))) for a in ang])
    faces = []
    for k in range(n):
        j = (k + 1) % n
        faces += [p.bm.faces.new((loops[0][k], loops[1][k], loops[1][j], loops[0][j])), p.bm.faces.new((loops[2][k], loops[2][j], loops[3][j], loops[3][k])),
                  p.bm.faces.new((loops[0][k], loops[0][j], loops[2][j], loops[2][k]))]
    for f in faces:
        f.material_index, f.smooth = BLUE, True
    hoop = [(r + .105, lo), (r + .105, lo - .035), (r + .025, lo - .035), (r, lo - .010), (r, hi + .010), (r + .025, hi + .035), (r + .105, hi + .035), (r + .105, hi)]
    rows = [[p.bm.verts.new((BLOCK_X + q * math.cos(a), y, SCRIBE + q * math.sin(a))) for q, y in hoop] for a in ang]
    for k in range(n):
        for i in range(len(hoop) - 1):
            f = p.bm.faces.new((rows[k][i], rows[k][i + 1], rows[(k + 1) % n][i + 1], rows[(k + 1) % n][i]))
            f.material_index, f.smooth = BRIGHT, True
    for s in (-1, 1):                                                 # bolts through the feet
        x = BLOCK_X + s * .86
        p.turn((x, 0, .215), (x, 0, 9), [(.115, 0), (.115, .016), (.105, .022)], BRIGHT, 40)
        p.turn((x, 0, .235), (x, 0, 9), [(.074, 0), (.080, .008), (.080, .050), (.070, .062)], BRIGHT, 6)
    p.turn((BLOCK_X, 0, SCRIBE + R - .02), (BLOCK_X, 0, 9), [(.055, 0), (.055, .05), (.032, .06), (.032, .085), (.045, .10), (.045, .125), (.022, .145)], BRIGHT, 24)
    w = .0055                                                         # scribed lines, bright through the blue
    face = lo - .0015
    for x0, x1 in ((BLOCK_X - R + .002, BLOCK_X - r - .108), (BLOCK_X + r + .108, BLOCK_X + R - .002)):
        p.bm.faces.new([p.bm.verts.new((x, face, z)) for x, z in ((x0, SCRIBE - w), (x1, SCRIBE - w), (x1, SCRIBE + w), (x0, SCRIBE + w))]).material_index = SCRIBED
    for z0, z1 in ((.24, SCRIBE - r - .108), (SCRIBE + r + .108, SCRIBE + R - .005)):
        p.bm.faces.new([p.bm.verts.new((x, face, z)) for x, z in ((BLOCK_X - w, z0), (BLOCK_X + w, z0), (BLOCK_X + w, z1), (BLOCK_X - w, z1))]).material_index = SCRIBED
    return p.object("BearingBlock", mats)


def render_still(obj, path, engine):
    scene = bpy.context.scene
    stage = studio(scene, wall_y=7.0)
    plate_top = .42
    graduate(bpy.data.materials["SatinChrome"])
    enamel = bpy.data.materials["BaseEnamel"]
    mat_noise(enamel, (1, 1, 1), .30, .42, 60.0)
    enamel.node_tree.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = .4
    bev = obj.modifiers.new("Edges", "BEVEL")
    bev.width, bev.segments, bev.limit_method = .022, 3, "ANGLE"
    satin = mat_noise(principled("SliderChrome", (.70, .71, .73), .72, .28), (60, 60, 4), .27, .34)
    brass = principled("Brass", (.84, .57, .23), 1.0, .24)
    steel, dark = principled("Steel", (.55, .56, .58), 1.0, .25), principled("Etch", (.012, .012, .014), 0.0, .6)
    carbide = principled("Scriber", (.34, .35, .38), 1.0, .20)
    ground = principled("GroundIron", (.66, .66, .67), .85, .28)

    p = Parts()                                                       # sole, boss and finger grooves on the base
    bx, by, _bz = PLINTH_SIZE
    p.box((0, 0, .022), (bx + .012, by + .012, .044), 1, .006)
    p.prism([(-.30, TOP - .005), (.30, TOP - .005), (.27, TOP + .13), (.25, TOP + .15), (-.25, TOP + .15), (-.27, TOP + .13)], FRONT - .10, -FRONT + .10, 0, .012)
    for s in (-1, 1):
        p.turn((s * .215, FRONT - .098, TOP + .072), (s * .215, -9, TOP + .072), [(.036, 0), (.036, .014), (.022, .018), (.018, .006)], 2, 24)
    for k in range(3):
        p.box((0, -by / 2 - .001, .135 + k * .068), (bx - .22, .010, .022), 3, .004)
    p.box((0, 0, TOP + HEIGHT + .016), (COLUMN_XY[0] + .05, COLUMN_XY[1] + .05, .075), 0, .012)
    base = p.object("BaseFittings", [enamel, ground, steel, dark])
    hero = [obj, base, slider([satin, brass, steel, dark, carbide])]
    for k in range(1, 12):
        if abs(TOP + .2 * k - (SCRIBE + .35)) > .47 and abs(TOP + .2 * k - (SCRIBE + 1.02)) > .16:
            hero.append(etched(str(2 * k), .072, (.075, FRONT - .0012, TOP + .2 * k), dark))
    blue = speckled("LayoutBlue", (.008, .024, .150), (.012, .036, .205), 34.0, .35, .7, .50, .35)
    scribed = principled("ScribedLine", (.95, .95, .92), .3, .4)
    scribed.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (1, .97, .9, 1)
    scribed.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = .35
    hero.append(bearing_block([blue, ground, scribed]))
    for ob in hero:
        ob.location.z += plate_top
    granite = speckled("Granite", (.010, .011, .013), (.16, .165, .175), 120.0, .50, .76, .16)
    p = Parts()
    p.box((1.12, .15, plate_top / 2 + .05), (4.55, 2.5, plate_top - .10), 0, .025, None, 3)
    p.box((1.12, .15, .035), (4.1, 2.1, .07), 1, .01)
    hero.append(p.object("SurfacePlate", [granite, dark]))

    c = Vector((1.0, 0, 1.4))
    area_light(scene, "Key", (-3.4, -5.6, 6.0), c, 560, 2.6, (1.0, .95, .87))
    area_light(scene, "Fill", (5.6, -5.0, 2.4), c, 170, 4.0, (.80, .88, 1.0))
    area_light(scene, "Rim", (2.6, 4.2, 5.0), c, 330, 2.2, (.78, .88, 1.0))
    area_light(scene, "Wedge", (4.6, 4.6, 2.0), (5.6, 7.0, 1.7), 210, 2.6, (1.0, .63, .34))
    return shoot(scene, path, engine, (-2.3, -12.6, 4.1), (1.08, 0, 1.50), 56, hero, stage, 12, cycles_samples=96)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None)
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument(
        "--legacy-ids",
        action="store_true",
        help="falsification: wire Compare/Random Value by pre-5.2 identifiers",
    )
    args = p.parse_args(argv)

    obj, rv, cmp, code = build(args.legacy_ids)
    if code:
        return code

    code = check(obj, rv, cmp, args.legacy_ids)
    if code:
        return code

    if args.output:
        rcode = render_still(obj, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")

    print("gn-socket-rename OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
