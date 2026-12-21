"""EXACT Boolean volumes are closed-form and manifold, even on coplanar faces — a runnable example.

Witnesses the Boolean modifier contract with ``solver = 'EXACT'``. Operand A
is a timber rail and operand B a cross rail with a flared tail, together a
half-lap dovetail joint. B's top face lies in A's top plane: the coplanar
case. Both operands
sit in object matrices that are translated and turned about Z, so the
modifier has to bring B into A's space. For each of UNION, DIFFERENCE and
INTERSECT the evaluated mesh (``evaluated_get`` + ``to_mesh`` /
``to_mesh_clear``) is measured in world space:

- 3: its signed volume, by the divergence theorem over its own triangles,
  matches the closed form (V(A) + V(B) - V(A n B) = 7.776, V(A) - V(A n B) =
  5.50128, V(A n B) = 1.02672 cubic metres) to 1e-6 relative; positive volume also means
  the normals point outward;
- 4: it is a closed 2-manifold: every edge borders exactly two faces, and
  there are no loose verts or edges;
- 5: it is not vacuous: each result's volume differs from V(A) by at least
  0.5 m^3, so the modifier really acted.

``--float-solver`` runs the same three operations on the floating-point
solver (``'FLOAT'`` on Blender 5.x, ``'FAST'`` on 4.5 LTS, the same solver
under its older name). On the coplanar top face it returns a wrong union
(6.528 m^3 against 7.776, measured identically on 4.5.14 and 5.2.1), so
check 3 fails with the measured error. That is the falsifier, and the documented failure case
the EXACT solver exists to handle.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python boolean_exact_volume.py --                     # check only
    blender --background --python boolean_exact_volume.py -- --float-solver      # must fail
    blender --background --python boolean_exact_volume.py -- --output b.png      # + render
"""
import bpy, bmesh, sys, os, math, argparse
from mathutils import Vector, Matrix

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

# Operands in their shared local frame (decimetres in the still's scale): a
# half-lap dovetail joint. A is a rail running along Y. B is a cross rail whose
# upper half ends in a flared tail let into A, so B's top face (z = TOP) is
# coplanar with A's: the case the floating-point solver gets wrong. Both are
# prisms, so every volume is a polygon area times a height.
TOP = 1.2
A_X, A_Y = (0.0, 1.6), (-1.7, 1.7)
LAP = 0.6                 # the tail's underside; B fills z LAP..TOP
TAIL_X = 0.22             # the tail's blind end inside the rail
TAIL_TIP, TAIL_NECK = 0.78, 0.46   # half-widths at the end and at A's face
B_HALF, B_END = 0.80, 2.9          # cross rail half-width and outer end
A_POLY = ((A_X[0], A_Y[0]), (A_X[1], A_Y[0]), (A_X[1], A_Y[1]), (A_X[0], A_Y[1]))
TAIL_POLY = ((TAIL_X, -TAIL_TIP), (A_X[1], -TAIL_NECK), (A_X[1], TAIL_NECK), (TAIL_X, TAIL_TIP))
B_POLY = (TAIL_POLY[0], TAIL_POLY[1], (A_X[1], -B_HALF), (B_END, -B_HALF),
          (B_END, B_HALF), (A_X[1], B_HALF), TAIL_POLY[2], TAIL_POLY[3])
OPS = ('UNION', 'DIFFERENCE', 'INTERSECT')
SPACING = 4.15           # world X between the three operation sets
TURN = math.radians(-34.0)  # every set's frame turns about Z


def poly_area(poly):
    """Shoelace area of a counter-clockwise polygon."""
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]))


V_A = poly_area(A_POLY) * TOP
V_B = poly_area(B_POLY) * (TOP - LAP)
V_AB = poly_area(TAIL_POLY) * (TOP - LAP)   # the tail is all of B that lies inside A
EXPECTED = {'UNION': V_A + V_B - V_AB, 'DIFFERENCE': V_A - V_AB, 'INTERSECT': V_AB}
REL_TOL = 1e-6
MIN_CHANGE = 0.5        # m^3; check 5's floor against V(A)


def fast_solver_id():
    """The floating-point solver: 'FAST' through 4.5 LTS, renamed 'FLOAT' in 5.0."""
    return 'FLOAT' if bpy.app.version >= (5, 0, 0) else 'FAST'


def prism_mesh(name, poly, z0, z1):
    """A closed prism over a counter-clockwise polygon."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        lo = [bm.verts.new((x, y, z0)) for x, y in poly]
        hi = [bm.verts.new((x, y, z1)) for x, y in poly]
        bm.faces.new(lo[::-1])
        bm.faces.new(hi)
        for i in range(len(poly)):
            j = (i + 1) % len(poly)
            bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
        bm.to_mesh(me)
    finally:
        bm.free()
    return me


def box_mesh(name, lo, hi):
    return prism_mesh(name, ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1])),
                      lo[2], hi[2])


def frame(i):
    """World matrix of operation set i: translated along X, turned about Z,
    with the operands' local frame centred on the joint."""
    centre = Matrix.Translation((-1.45, 0.0, 0.0))
    return (Matrix.Translation(((i - 1) * SPACING, 0.0, 0.0))
            @ Matrix.Rotation(TURN, 4, 'Z') @ centre)


def build_scene(float_solver=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    solver = fast_solver_id() if float_solver else 'EXACT'
    results = {}
    cutters = {}
    for i, op in enumerate(OPS):
        a = bpy.data.objects.new(f"{op.title()}Result", prism_mesh(f"{op.title()}Result", A_POLY, 0.0, TOP))
        b = bpy.data.objects.new(f"{op.title()}Cutter", prism_mesh(f"{op.title()}Cutter", B_POLY, LAP, TOP))
        a.matrix_world = frame(i)
        b.matrix_world = frame(i)
        b.hide_render = True
        b.display_type = 'WIRE'
        scene.collection.objects.link(a)
        scene.collection.objects.link(b)
        mod = a.modifiers.new("Boolean", 'BOOLEAN')
        mod.operation = op
        mod.solver = solver
        mod.object = b
        results[op] = a
        cutters[op] = b
    return results, cutters, solver


def measure(obj):
    """World-space signed volume (divergence theorem over fan triangles of
    each polygon) plus manifold counts, from the evaluated mesh."""
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    me = ev.to_mesh()
    try:
        mw = ev.matrix_world
        co = [mw @ v.co for v in me.vertices]
        vol = 0.0
        for p in me.polygons:
            idx = list(p.vertices)
            v0 = co[idx[0]]
            for j in range(1, len(idx) - 1):
                vol += v0.dot(co[idx[j]].cross(co[idx[j + 1]])) / 6.0
        bm = bmesh.new()
        try:
            bm.from_mesh(me)
            bad_edges = sum(1 for e in bm.edges if len(e.link_faces) != 2)
            loose_verts = sum(1 for v in bm.verts if not v.link_faces)
            loose_edges = sum(1 for e in bm.edges if not e.link_faces)
        finally:
            bm.free()
        return vol, bad_edges, loose_verts, loose_edges, len(me.polygons)
    finally:
        ev.to_mesh_clear()


def check(results, solver):
    bpy.context.view_layer.update()
    m = {op: measure(results[op]) for op in OPS}

    # 3: volumes on the closed forms (positive => outward normals)
    for op in OPS:
        vol, exp = m[op][0], EXPECTED[op]
        if abs(vol - exp) > REL_TOL * exp:
            print(f"ERROR: {op} on solver {solver!r}: volume {vol:.6f} m^3, closed form "
                  f"{exp:.6f} (error {vol - exp:+.6f})", file=sys.stderr)
            return 3

    # 4: closed 2-manifold, no loose geometry
    for op in OPS:
        _, bad, lv, le, _ = m[op]
        if bad or lv or le:
            print(f"ERROR: {op} on solver {solver!r} is not a closed manifold: {bad} edges "
                  f"without exactly two faces, {lv} loose verts, {le} loose edges",
                  file=sys.stderr)
            return 4

    # 5: every result really differs from operand A
    for op in OPS:
        if abs(m[op][0] - V_A) < MIN_CHANGE:
            print(f"ERROR: {op} volume {m[op][0]:.4f} within {MIN_CHANGE} of V(A) = {V_A}",
                  file=sys.stderr)
            return 5

    parts = ", ".join(f"{op} {m[op][0]:.6f} (closed form {EXPECTED[op]:g}, {m[op][4]} faces)"
                      for op in OPS)
    print(f"solver {solver!r}, coplanar top face: {parts}; all closed 2-manifold, "
          f"0 loose verts/edges")
    return 0


def eevee_engine_id():
    return 'BLENDER_EEVEE' if bpy.app.version >= (5, 0, 0) else 'BLENDER_EEVEE_NEXT'


# ---------------------------------------------------------------------------
# Render staging only (runs after the check; never part of it)
# ---------------------------------------------------------------------------

def principled(name, base, rough, metal=0.0, coat=0.0, coat_rough=0.1, rough_var=0.0):
    """A designed Principled material. *rough_var* adds a low-frequency
    roughness drift (no fine noise: on metal that reads as glitter)."""
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*base, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if coat:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = coat_rough
    if rough_var:
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 3.0
        tex.inputs["Detail"].default_value = 2.0
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value = max(rough - rough_var, 0.0)
        mr.inputs["To Max"].default_value = rough + rough_var
        nt.links.new(tex.outputs["Fac"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])
    return mat


def timber(name, dark, light, along, rough=0.42):
    """Planed hardwood: long stretched figure plus fine pores, running along
    local axis ``along``. A and B get different axes, so the still shows which
    operand every surviving face came from."""
    mat = principled(name, light, rough, coat=0.15, coat_rough=0.25)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")

    def noise(scale, squeeze, detail, dist=0.0):
        m = nt.nodes.new("ShaderNodeMapping")
        m.inputs["Scale"].default_value = tuple(squeeze if k == along else 1.0 for k in range(3))
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Distortion"].default_value = dist
        nt.links.new(coord.outputs["Object"], m.inputs["Vector"])
        nt.links.new(m.outputs["Vector"], n.inputs["Vector"])
        return n.outputs["Fac"]

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    e[0].position, e[0].color = 0.32, (*dark, 1.0)
    e[1].position, e[1].color = 0.68, (*light, 1.0)
    nt.links.new(noise(4.2, 0.10, 5.0, 0.5), ramp.inputs["Fac"])
    pores = noise(34.0, 0.035, 3.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.36, 0.58
    mr.inputs["To Min"].default_value = 0.66
    nt.links.new(pores, mr.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = 'SCALE'
    nt.links.new(ramp.outputs["Color"], mul.inputs[0])
    nt.links.new(mr.outputs["Result"], mul.inputs["Scale"])
    nt.links.new(mul.outputs["Vector"], b.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.01
    nt.links.new(pores, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return mat


def tube_mesh(name, segments, radius, sides=10):
    """Render-only rods along line segments (the operand outlines)."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        for a, b in segments:
            axis = b - a
            res = bmesh.ops.create_cone(bm, cap_ends=True, segments=sides,
                                        radius1=radius, radius2=radius, depth=axis.length)
            rot = Vector((0, 0, 1)).rotation_difference(axis.normalized()).to_matrix()
            mid = (a + b) / 2
            for vert in res["verts"]:
                vert.co = rot @ vert.co + mid
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
    finally:
        bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    return me


def prism_edges(poly, z0, z1, mw):
    lo = [mw @ Vector((x, y, z0)) for x, y in poly]
    hi = [mw @ Vector((x, y, z1)) for x, y in poly]
    n = len(poly)
    return [e for i in range(n) for e in ((lo[i], lo[(i + 1) % n]), (hi[i], hi[(i + 1) % n]),
                                          (lo[i], hi[i]))]


# Outline rods for the operand the result no longer contains, so the eye can
# see what the solver removed.
OUTLINES = {'UNION': ('TAIL',), 'DIFFERENCE': ('B',), 'INTERSECT': ('A',)}
LABELS = {'UNION': "UNION", 'DIFFERENCE': "DIFFERENCE", 'INTERSECT': "INTERSECT"}


def render_still(results, cutters, path, engine):
    scene = bpy.context.scene
    # A in walnut along Y, B in maple along X. The solver keeps each operand's
    # material on the faces it contributed (material_mode TRANSFER, below), so
    # the socket walls cut by B show B's maple.
    walnut = timber("RailWalnut", (0.060, 0.024, 0.011), (0.27, 0.118, 0.048), 1)
    maple = timber("CrossRailMaple", (0.44, 0.245, 0.105), (0.72, 0.47, 0.235), 0)
    amber = principled("OperandAmber", (0.95, 0.47, 0.10), 0.30, metal=0.6)
    brass = principled("PlaqueBrass", (0.80, 0.56, 0.27), 0.52, metal=1.0, rough_var=0.05)
    ink = principled("PlaqueInk", (0.012, 0.010, 0.008), 0.6)
    slate = principled("PlinthSlate", (0.030, 0.031, 0.034), 0.42, rough_var=0.08)

    parts = []

    def add(name, me, mat, mw=None):
        me.materials.append(mat)
        ob = bpy.data.objects.new(name, me)
        if mw is not None:
            ob.matrix_world = mw
        scene.collection.objects.link(ob)
        parts.append(ob)
        return ob

    # Display copies: the checked results, frozen, with a fine planed arris.
    # The modifier objects themselves (already measured) are hidden from the
    # render, so the chamfer never touches the volume check.
    for op in OPS:
        results[op].data.materials.append(walnut)
        cutters[op].data.materials.append(maple)
        # The default 'INDEX' maps every face onto A's slots; TRANSFER brings
        # the cutter's own material along with the faces it contributed.
        results[op].modifiers["Boolean"].material_mode = 'TRANSFER'
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    for i, op in enumerate(OPS):
        res = results[op]
        shown = bpy.data.meshes.new_from_object(res.evaluated_get(deps))
        ob = bpy.data.objects.new(f"{op.title()}Shown", shown)
        ob.matrix_world = res.matrix_world.copy()
        scene.collection.objects.link(ob)
        parts.append(ob)
        bev = ob.modifiers.new("PlanedArris", 'BEVEL')
        bev.width = 0.022
        bev.segments = 3
        bev.limit_method = 'ANGLE'
        bev.harden_normals = True
        res.hide_render = True
        mw = frame(i)
        for key in OUTLINES[op]:
            if key == 'TAIL':   # the union swallows the tail: scribe it on the coplanar top
                edges = [(mw @ Vector((*p, TOP)), mw @ Vector((*q, TOP)))
                         for p, q in zip(B_POLY, B_POLY[1:] + B_POLY[:1])]
            elif key == 'A':
                edges = prism_edges(A_POLY, 0.0, TOP, mw)
            else:
                edges = prism_edges(B_POLY, LAP, TOP, mw)
            add(f"{op.title()}Outline{key}", tube_mesh(f"{op.title()}Outline{key}", edges, 0.016), amber)

    half_x, half_y, top, depth = SPACING + 2.15, 2.75, -0.004, 0.22
    plinth = add("Plinth", box_mesh("Plinth", (-half_x, -half_y, top - depth),
                                    (half_x, half_y, top)), slate)
    bev = plinth.modifiers.new("Chamfer", 'BEVEL')
    bev.width = 0.035
    bev.segments = 3

    # Brass name plaques lying on the plinth in front of each set, tilted
    # back 32 degrees so they face the camera; raised dark lettering.
    tilt = math.radians(32.0)
    plate_w, plate_d, plate_t = 2.1, 0.46, 0.028
    for i, op in enumerate(OPS):
        base = Matrix.Translation(((i - 1) * SPACING, -half_y + 0.16, top)) \
            @ Matrix.Rotation(tilt, 4, 'X')
        plate = add(f"{op.title()}Plaque", box_mesh(f"{op.title()}Plaque",
                                                    (-plate_w / 2, 0.0, 0.0),
                                                    (plate_w / 2, plate_d, plate_t)), brass, base)
        pb = plate.modifiers.new("Chamfer", 'BEVEL')
        pb.width = 0.006
        pb.segments = 2
        cu = bpy.data.curves.new(f"{op.title()}Label", 'FONT')
        cu.body = LABELS[op]
        cu.size = 0.25
        cu.space_character = 1.12
        cu.extrude = 0.005
        cu.align_x = 'CENTER'
        cu.align_y = 'CENTER'
        cu.materials.append(ink)
        txt = bpy.data.objects.new(f"{op.title()}Label", cu)
        txt.matrix_world = base @ Matrix.Translation((0.0, plate_d / 2, plate_t + 0.0055))
        scene.collection.objects.link(txt)
        parts.append(txt)

    floor_me = bpy.data.meshes.new("Floor")
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=30.0)
        bm.to_mesh(floor_me)
    finally:
        bm.free()
    fmat = bpy.data.materials.new("Studio")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        fmat.use_nodes = True
    fb = fmat.node_tree.nodes["Principled BSDF"]
    fb.inputs["Base Color"].default_value = (0.03, 0.032, 0.037, 1.0)
    fb.inputs["Roughness"].default_value = 0.7
    floor_me.materials.append(fmat)
    floor = bpy.data.objects.new("Floor", floor_me)
    floor.location = (0.0, 0.0, top - depth)
    scene.collection.objects.link(floor)
    wall = bpy.data.objects.new("Wall", floor_me.copy())
    wall.location = (0.0, 8.0, 0.0)
    wall.rotation_euler = (math.radians(90), 0.0, 0.0)
    scene.collection.objects.link(wall)

    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.021, 0.025, 1.0)
    scene.world = world

    centre = Vector((0.0, -0.25, 0.35))

    def light(name, loc, energy, size, col, aim):
        ld = bpy.data.lights.new(name, 'AREA')
        ld.energy = energy; ld.size = size; ld.color = col
        ob = bpy.data.objects.new(name, ld)
        ob.location = loc
        ob.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        scene.collection.objects.link(ob)

    light("Key", (-5.0, -6.5, 7.5), 760.0, 5.0, (1.0, 0.96, 0.9), centre)
    light("Fill", (7.0, -5.5, 3.0), 260.0, 8.0, (0.75, 0.85, 1.0), centre)
    light("Rim", (2.0, 5.0, 7.0), 420.0, 4.0, (0.6, 0.78, 1.0), centre)
    light("Wedge", (3.0, 5.0, 3.0), 480.0, 6.0, (1.0, 0.76, 0.5), (5.0, 8.0, 1.0))
    # low softbox in front so the tilted brass plaques read (they mirror the
    # dark studio otherwise)
    light("PlaqueSoft", (1.0, -10.0, 3.2), 260.0, 12.0, (1.0, 0.97, 0.92), (0.0, -2.4, 0.0))

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (0.9, -18.6, 12.2)
    scene.collection.objects.link(cam)
    aim = bpy.data.objects.new("Aim", None)
    aim.location = centre
    scene.collection.objects.link(aim)
    tr = cam.constraints.new('TRACK_TO')
    tr.target = aim
    tr.track_axis = 'TRACK_NEGATIVE_Z'
    tr.up_axis = 'UP_Y'
    scene.camera = cam

    scene.render.engine = 'CYCLES' if engine == 'cycles' else eevee_engine_id()
    if engine == 'cycles':
        scene.cycles.samples = 64
        scene.cycles.transmission_bounces = 8
    else:
        scene.eevee.taa_render_samples = 64
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = path
    # AgX would wash the glazes and the amber cutter toward pastel (docs/VISUAL-STYLE.md)
    scene.view_settings.view_transform = 'Standard'
    bpy.context.view_layer.update()
    # Layer 1 framing gate (silhouette matte) — exit 10 on violation, before
    # the beauty render so a defective composition ships no artifact
    fcode = gallery_framing.check_framing(
        scene, cam,
        hero=parts,
        elements=parts,
        stage=[floor, wall],
    )
    if fcode:
        return fcode
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        print("ERROR: render produced no file", file=sys.stderr)
        return 6
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="optional: render a still PNG here")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"),
                   help="render engine for --output (cycles for GPU-less hosts)")
    p.add_argument("--float-solver", action="store_true",
                   help="use the floating-point solver (FLOAT / FAST) on the coplanar case (must fail)")
    args = p.parse_args(argv)

    results, cutters, solver = build_scene(float_solver=args.float_solver)
    code = check(results, solver)
    if code:
        return code

    if args.output:
        rcode = render_still(results, cutters, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")

    print("boolean-exact-volume OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback; traceback.print_exc(); print(f"FATAL: {e}", file=sys.stderr); sys.exit(1)
