"""Nested splines cut holes in a filled 2D curve — a runnable example.

A gothic window's stone tracery is one Curve datablock: the outer arch is one
spline and every opening is another spline inside it. With ``dimensions =
'2D'`` the fill treats inner splines as holes, and ``extrude`` gives it depth.
The design is geometric tracery with a closed form. In an equilateral arch of
span W over two half-width lights, the circle touching both lights and the
arch has radius W/4 and its centre sqrt(5)/4 W above the springing line. All
openings are then drawn half a bar inside those circles, so every bar is BAR
wide where the circles touch.

The evaluated mesh (``evaluated_get`` + ``to_mesh``) is welded and measured:

- 3: it is a closed solid: every edge borders exactly two faces;
- 4: every opening goes through: V - E + F = 2 - 2 * holes;
- 5: its volume is (arch area - opening areas) * DEPTH, the areas summed
  exactly over their arcs by Green's theorem, to VOL_TOL;
- 6: the bars between touching openings are BAR wide, to BAR_TOL.

``--three-d`` sets ``dimensions = '3D'``: no fill, just open ribbons, exit 3.
``--drop-dagger`` leaves out one small opening, exit 4. ``--full-extrude``
sets ``extrude`` to the full depth, but it is a half depth applied both ways,
so the stone is twice as thick: exit 5. ``--small-rose`` shrinks the rose off
its tangent circle, exit 6.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python curve_tracery_window.py --
    blender --background --python curve_tracery_window.py -- --full-extrude   # must fail
    blender --background --python curve_tracery_window.py -- --output w.png --engine cycles
"""
import argparse
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

W = 1.60                    # span of the arch, metres
SPRING = 1.75               # springing line above the sill
BAR, FRAME, DEPTH = 0.085, 0.10, 0.15
ROSE_R, ROSE_Y = W / 4, math.sqrt(5) / 4 * W
FOIL_R, FOIL_D = 0.1300, 0.2130   # render only: six cusped foils inside the rose
RESOLUTION = 24
VOL_TOL, BAR_TOL = 2e-4, 5e-4     # relative; metres


# --------------------------------------------------------------------------
# Outlines as arcs and lines, so their areas are exact. y = 0 is the springing
# line. arc = (cx, cy, radius, start, end) in radians; line = (p, q).
# --------------------------------------------------------------------------
def meet(c0, r0, c1, r1, pick):
    """The intersection of two circles that ``pick`` scores highest."""
    dx, dy = c1[0] - c0[0], c1[1] - c0[1]
    d = math.hypot(dx, dy)
    a = (r0 * r0 - r1 * r1 + d * d) / (2 * d)
    h = math.sqrt(r0 * r0 - a * a)
    x, y = c0[0] + a * dx / d, c0[1] + a * dy / d
    return max(((x + s * h * dy / d, y - s * h * dx / d) for s in (-1, 1)), key=pick)


def arc_between(c, r, p, q):
    """The short arc about c from p to q."""
    a0, a1 = math.atan2(p[1] - c[1], p[0] - c[0]), math.atan2(q[1] - c[1], q[0] - c[0])
    return (c[0], c[1], r, a0, a0 + math.remainder(a1 - a0, math.tau))


def light(x0, x1, grow, foot):
    """An equilateral lancet over [x0, x1], its outline moved out by ``grow``."""
    r = (x1 - x0) + grow
    apex = meet((x0, 0), r, (x1, 0), r, lambda p: p[1])
    return [((x0 - grow, foot), (x1 + grow, foot)), ((x1 + grow, foot), (x1 + grow, 0)),
            arc_between((x0, 0), r, (x1 + grow, 0), apex), arc_between((x1, 0), r, apex, (x0 - grow, 0)),
            ((x0 - grow, 0), (x0 - grow, foot))]


def rose(shrink=1.0):
    r = (ROSE_R - BAR / 2) * shrink
    return [(0.0, ROSE_Y, r, k * math.pi, (k + 1) * math.pi) for k in range(2)]


def foils():
    """Six cusped foils inside the rose: the still's second order of stone."""
    c, out = (0.0, ROSE_Y), []
    far = (lambda p: math.hypot(p[0] - c[0], p[1] - c[1]))
    for k in range(6):
        a = math.radians(30 + 60 * k)
        f = [(c[0] + FOIL_D * math.cos(a + s), c[1] + FOIL_D * math.sin(a + s)) for s in (-math.pi / 3, 0, math.pi / 3)]
        p, q = meet(f[0], FOIL_R, f[1], FOIL_R, far), meet(f[1], FOIL_R, f[2], FOIL_R, far)
        a0, a1 = math.atan2(p[1] - f[1][1], p[0] - f[1][0]), math.atan2(q[1] - f[1][1], q[0] - f[1][0])
        out.append((*f[1], FOIL_R, a0, a0 + (a1 - a0) % math.tau))
    return out


def daggers():
    """The three leftover triangles, each bounded by three circles."""
    h, c = BAR / 2, (0.0, ROSE_Y)
    out = []
    for s in (1, -1):         # between the arch, the rose and one light
        arch, lit = ((-s * W / 2, 0), W - h), ((0, 0), W / 2 + h)
        ring = (c, ROSE_R + h)
        p = meet(*arch, *ring, lambda q: s * q[0])
        q = meet(*ring, *lit, lambda q: s * q[0])
        r = meet(*lit, *arch, lambda q: q[1])
        out.append([arc_between(*arch, r, p), arc_between(*ring, p, q), arc_between(*lit, q, r)])
    left, right, ring = ((-W / 2, 0), W / 2 + h), ((W / 2, 0), W / 2 + h), (c, ROSE_R + h)
    p = meet(*left, *right, lambda q: q[1])
    q = meet(*left, *ring, lambda q: -abs(q[0]))
    r = meet(*right, *ring, lambda q: -abs(q[0]))
    if p[1] < q[1]:           # under the rose, between the two lights
        out.append([arc_between(*left, p, q), arc_between(*ring, q, r), arc_between(*right, r, p)])
    return out


def openings(shrink=1.0):
    h = BAR / 2
    return [light(-W / 2, 0, -h, -SPRING + h), light(0, W / 2, -h, -SPRING + h), rose(shrink)] + daggers()


def area(shape):
    """Green's theorem over lines and arcs."""
    total = 0.0
    for e in shape:
        if len(e) == 2:
            (x0, y0), (x1, y1) = e
            total += x0 * y1 - x1 * y0
        else:
            cx, cy, r, a, b = e
            total += r * r * (b - a) + cx * r * (math.sin(b) - math.sin(a)) - cy * r * (math.cos(b) - math.cos(a))
    return abs(total) / 2


def add_spline(cu, shape):
    """One cyclic Bezier spline; arcs become cubic pieces of 30 degrees or less."""
    pieces = []
    for e in shape:
        if len(e) == 2:
            p, q = Vector((*e[0], 0)), Vector((*e[1], 0))
            pieces.append((p, p.lerp(q, 1 / 3), p.lerp(q, 2 / 3), q))
            continue
        cx, cy, r, a, b = e
        n = max(1, math.ceil(abs(b - a) / math.radians(30)))
        for i in range(n):
            t0, t1 = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
            k = 4 / 3 * math.tan((t1 - t0) / 4) * r
            p = Vector((cx + r * math.cos(t0), cy + r * math.sin(t0), 0))
            q = Vector((cx + r * math.cos(t1), cy + r * math.sin(t1), 0))
            pieces.append((p, p + k * Vector((-math.sin(t0), math.cos(t0), 0)), q - k * Vector((-math.sin(t1), math.cos(t1), 0)), q))
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(pieces) - 1)
    sp.use_cyclic_u = True
    for i, bp in enumerate(sp.bezier_points):
        bp.handle_left_type = bp.handle_right_type = "FREE"
        bp.co, bp.handle_right, bp.handle_left = pieces[i][0], pieces[i][1], pieces[i - 1][2]


def tracery_curve(name, holes, dimensions="2D", extrude=DEPTH / 2, outer=None):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = dimensions
    if dimensions == "2D":
        cu.fill_mode = "BOTH"
    cu.resolution_u = RESOLUTION
    cu.extrude = extrude            # a half depth: applied both ways along local Z
    for shape in [outer or light(-W / 2, W / 2, FRAME, -SPRING - FRAME)] + holes:
        add_spline(cu, shape)
    ob = bpy.data.objects.new(name, cu)
    ob.location, ob.rotation_euler = (0, 0, SPRING + FRAME), (math.pi / 2, 0, 0)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def check(ob, holes, bars):
    """The check. Returns 0 or an exit code."""
    bpy.context.view_layer.update()
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    bm = bmesh.new()
    try:
        bm.from_mesh(ev.to_mesh())
        ev.to_mesh_clear()
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)   # caps and sides are separate strips
        open_edges = sum(len(e.link_faces) != 2 for e in bm.edges)
        if open_edges or not bm.faces:
            print(f"ERROR: not a closed solid: {open_edges} edges without exactly two faces "
                  f"(dimensions {ob.data.dimensions!r})", file=sys.stderr)
            return 3
        euler = len(bm.verts) - len(bm.edges) + len(bm.faces)
        through = (2 - euler) // 2
        if through != HOLES:
            print(f"ERROR: {through} openings go through the stone, expected {HOLES}", file=sys.stderr)
            return 4
        want = (area(light(-W / 2, W / 2, FRAME, -SPRING - FRAME)) - sum(map(area, holes))) * DEPTH
        volume = abs(bm.calc_volume())
        if abs(volume - want) > VOL_TOL * want:
            print(f"ERROR: volume {volume:.6f} m^3, closed form {want:.6f} (ratio {volume / want:.4f})", file=sys.stderr)
            return 5
        rows = [[], [], []]                  # front-face verts on the edge of each main opening
        front = max(v.co.z for v in bm.verts)
        limits = [lambda x, y: -W / 2 < x < 0 and y < W * .45 and math.hypot(x, y) < W / 2 and math.hypot(x + W / 2, y) < W / 2 and x < -BAR / 4,
                  lambda x, y: 0 < x < W / 2 and y < W * .45 and math.hypot(x, y) < W / 2 and math.hypot(x - W / 2, y) < W / 2 and x > BAR / 4,
                  lambda x, y: math.hypot(x, y - ROSE_Y) < ROSE_R]
        for v in bm.verts:
            if v.co.z > front - 1e-6:
                for row, inside in zip(rows, limits):
                    if inside(v.co.x, v.co.y):
                        row.append(v.co.copy())
    finally:
        bm.free()
    measured = []
    for a, b in bars:
        tree = KDTree(len(rows[b]))
        for i, co in enumerate(rows[b]):
            tree.insert(co, i)
        tree.balance()
        measured.append(min(tree.find(co)[2] for co in rows[a]))
    worst = max(abs(m - BAR) for m in measured)
    if worst > BAR_TOL:
        print(f"ERROR: bars measure {[round(m, 4) for m in measured]} m where the circles touch, expected {BAR}", file=sys.stderr)
        return 6
    print(f"openings={through} volume={volume:.6f} closed_form={want:.6f} bars={[round(m, 5) for m in measured]}")
    return 0


HOLES = len(openings())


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
def jewel_glass(name, pattern):
    """Leaded stained glass. Coloured Transparent BSDFs tint the sunlight that
    passes (Cycles), so the window paints the floor. ``pattern``: 'quarry'
    (diamond panes with medallions), 'rose' (polar), or 'plain'."""
    mat = principled(name, (0, 0, 0), 0.0, 0.5)
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links

    def m(op, a, b=None, c=None):
        n = nodes.new("ShaderNodeMath")
        n.operation = op
        for i, x in enumerate((a, b, c)):
            if isinstance(x, (int, float)):
                n.inputs[i].default_value = x
            elif x is not None:
                links.new(x, n.inputs[i])
        return n.outputs["Value"]

    def lead(x, width):          # 1 on the came either side of each whole number
        f = m("ABSOLUTE", m("SUBTRACT", m("FRACT", m("ADD", x, 0.5)), 0.5))
        return m("LESS_THAN", f, width)

    def tone(a, b, seed):
        v = nodes.new("ShaderNodeCombineXYZ")
        links.new(m("FLOOR", a), v.inputs[0])
        links.new(m("FLOOR", b), v.inputs[1])
        v.inputs[2].default_value = seed
        w = nodes.new("ShaderNodeTexWhiteNoise")
        links.new(v.outputs[0], w.inputs["Vector"])
        return w.outputs["Value"]

    def palette(value, cols):
        r = nodes.new("ShaderNodeValToRGB")
        r.color_ramp.interpolation = "CONSTANT"
        el = r.color_ramp.elements
        while len(el) < len(cols):
            el.new(1.0)
        for i, c in enumerate(cols):
            el[i].position, el[i].color = i / len(cols), (*c, 1)
        links.new(value, r.inputs["Fac"])
        return r.outputs["Color"]

    def mix(fac, a, b):
        n = nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        links.new(fac, n.inputs[0])
        links.new(a, n.inputs[6])
        links.new(b, n.inputs[7])
        return n.outputs[2]

    ruby, cobalt, amber = (.50, .006, .012), (.006, .030, .40), (.86, .33, .015)
    green, violet, pale = (.012, .20, .075), (.15, .012, .24), (.42, .52, .60)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(nodes.new("ShaderNodeTexCoord").outputs["Object"], sep.inputs[0])
    x, y = sep.outputs["X"], sep.outputs["Y"]
    if pattern == "rose":
        dy = m("SUBTRACT", y, ROSE_Y)
        rad = m("SQRT", m("ADD", m("MULTIPLY", x, x), m("MULTIPLY", dy, dy)))
        turn = m("MULTIPLY", m("ARCTAN2", dy, x), 12 / math.tau)
        ring = m("MULTIPLY", rad, 1 / .078)
        petals = palette(m("DIVIDE", m("MODULO", m("ADD", m("MULTIPLY", m("FLOOR", ring), 2.0), m("MODULO", m("ADD", m("FLOOR", turn), 12.0), 2.0)), 10.0), 10.0),
                         (amber, amber, ruby, cobalt, cobalt, amber, ruby, violet, cobalt, ruby))
        leads = m("MAXIMUM", lead(ring, .055), m("MULTIPLY", m("LESS_THAN", m("MULTIPLY", m("ABSOLUTE", m("SUBTRACT", m("FRACT", m("ADD", turn, .5)), .5)), rad), .0085), m("GREATER_THAN", ring, 1.0)))
        color = petals
    elif pattern == "plain":
        color = palette(tone(m("MULTIPLY", x, 9.0), m("MULTIPLY", y, 9.0), 4.0), (cobalt, ruby, cobalt))
        leads = m("MAXIMUM", lead(m("MULTIPLY", x, 9.0), .05), lead(m("MULTIPLY", y, 9.0), .05))
    else:
        cx = m("SUBTRACT", m("ABSOLUTE", x), W / 4)              # both lights mirror about the mullion
        u, v = m("ADD", m("DIVIDE", cx, .150), m("DIVIDE", y, .235)), m("SUBTRACT", m("DIVIDE", cx, .150), m("DIVIDE", y, .235))
        panes = palette(tone(u, v, 1.0), (cobalt, (.015, .10, .46), cobalt, green, pale, (.010, .055, .30), violet, cobalt))
        leads = m("MAXIMUM", lead(u, .040), lead(v, .040))
        side = m("SUBTRACT", W / 4 - BAR / 2, m("ABSOLUTE", cx))   # ruby and amber border strips
        rung = m("MULTIPLY", y, 1 / .165)
        strip = palette(m("MULTIPLY", m("MODULO", m("ADD", m("FLOOR", rung), 40.0), 2.0), .5), (ruby, amber))
        on = m("LESS_THAN", side, .058)
        color = mix(on, panes, strip)
        leads = m("ADD", m("MULTIPLY", leads, m("SUBTRACT", 1.0, on)), m("MULTIPLY", on, lead(rung, .04)))
        leads = m("MAXIMUM", leads, m("LESS_THAN", m("ABSOLUTE", m("SUBTRACT", side, .058)), .006))
        for h, core, ringc in ((-.42, ruby, amber), (-.98, green, ruby), (-1.49, cobalt, amber)):  # medallions
            dy = m("SUBTRACT", y, h)
            r = m("SQRT", m("ADD", m("MULTIPLY", cx, cx), m("MULTIPLY", dy, dy)))
            quarter = m("MULTIPLY", m("ARCTAN2", dy, cx), 8 / math.tau)
            petal = m("COSINE", m("MULTIPLY", m("ARCTAN2", dy, cx), 8.0))       # an eight-petalled flower
            shape = m("DIVIDE", r, m("MULTIPLY_ADD", petal, .030, .170))
            disc = palette(shape, (amber, core, core, core, pale, ringc, ringc, ringc))
            inside = m("LESS_THAN", r, .205)
            color = mix(inside, color, disc)
            own = m("MAXIMUM", m("MAXIMUM", lead(m("MULTIPLY", shape, 8 / 4.02), .035), m("GREATER_THAN", r, .197)), m("MULTIPLY", m("GREATER_THAN", shape, .125), m("LESS_THAN", m("MULTIPLY", m("ABSOLUTE", m("SUBTRACT", m("FRACT", quarter), .5)), r), .006)))
            leads = m("ADD", m("MULTIPLY", leads, m("SUBTRACT", 1.0, inside)), m("MULTIPLY", own, inside))
    # hand-made glass: uneven density
    streak = nodes.new("ShaderNodeTexNoise")
    streak.inputs["Scale"].default_value, streak.inputs["Detail"].default_value = 9.0, 4.0
    dens = nodes.new("ShaderNodeVectorMath")
    dens.operation = "SCALE"
    links.new(color, dens.inputs[0])
    links.new(m("MULTIPLY_ADD", streak.outputs["Fac"], .9, .50), dens.inputs["Scale"])
    clear = nodes.new("ShaderNodeBsdfTransparent")
    links.new(dens.outputs["Vector"], clear.inputs["Color"])
    gloss = nodes.new("ShaderNodeBsdfGlossy")
    gloss.inputs["Roughness"].default_value = .12
    pane = nodes.new("ShaderNodeMixShader")
    pane.inputs[0].default_value = .05
    links.new(clear.outputs[0], pane.inputs[1])
    links.new(gloss.outputs[0], pane.inputs[2])
    came = nodes["Principled BSDF"]
    came.inputs["Base Color"].default_value = (.035, .036, .040, 1)
    came.inputs["Metallic"].default_value = .4
    out = nodes.new("ShaderNodeMixShader")
    links.new(leads, out.inputs[0])
    links.new(pane.outputs[0], out.inputs[1])
    links.new(came.outputs[0], out.inputs[2])
    links.new(out.outputs[0], nodes["Material Output"].inputs["Surface"])
    return mat


def limestone(name, base, courses):
    """Tooled limestone; ``courses`` draws ashlar joints in the wall's plane."""
    mat = principled(name, base, 0.0, 0.88)
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    coord = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 5.0, 10.0
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = .32, .70
    ramp.color_ramp.elements[0].color = (*(c * .62 for c in base), 1)
    ramp.color_ramp.elements[1].color = (*(c * 1.18 for c in base), 1)
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    color, height = ramp.outputs["Color"], noise.outputs["Fac"]
    if courses:
        brick = nodes.new("ShaderNodeTexBrick")
        for key, v in (("Scale", 1.0), ("Brick Width", .62), ("Row Height", .30), ("Mortar Size", .007), ("Mortar Smooth", .3)):
            brick.inputs[key].default_value = v
        brick.inputs["Color1"].default_value = (.80, .80, .80, 1)
        brick.inputs["Color2"].default_value = (1.08, 1.05, 1.0, 1)
        brick.inputs["Mortar"].default_value = (.42, .40, .38, 1)
        links.new(coord.outputs["Object"], brick.inputs["Vector"])
        mul = nodes.new("ShaderNodeMix")
        mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
        mul.inputs[0].default_value = 1.0
        links.new(color, mul.inputs[6])
        links.new(brick.outputs["Color"], mul.inputs[7])
        color = mul.outputs[2]
        sub = nodes.new("ShaderNodeMath")
        sub.operation = "MULTIPLY_ADD"
        links.new(brick.outputs["Fac"], sub.inputs[0])
        sub.inputs[1].default_value = -1.2
        links.new(height, sub.inputs[2])
        height = sub.outputs["Value"]
    links.new(color, nodes["Principled BSDF"].inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .5, .012
    links.new(height, bump.inputs["Height"])
    links.new(bump.outputs["Normal"], nodes["Principled BSDF"].inputs["Normal"])
    return mat


def render_still(ob, holes, path, engine):
    """Render only. The stage deviates: the window needs its own wall and a sun behind it."""
    scene = bpy.context.scene
    floor, wall = studio(scene)
    bpy.data.objects.remove(wall)
    floor.data.materials[0] = limestone("Flagstones", (.115, .110, .105), True)
    stone, ashlar = limestone("TraceryStone", (.50, .44, .35), False), limestone("Ashlar", (.17, .150, .125), True)
    ob.data.materials.append(stone)
    ob.data.bevel_depth, ob.data.bevel_resolution, ob.data.offset = .024, 4, -.024   # moulded edges
    ob.data.extrude -= .024
    room = [((-20, -SPRING - FRAME), (6, -SPRING - FRAME)), ((6, -SPRING - FRAME), (6, 5)), ((6, 5), (-20, 5)), ((-20, 5), (-20, -SPRING - FRAME))]
    hole = light(-W / 2, W / 2, FRAME - .004, -SPRING - FRAME + .004)
    ob.location.z += .06                                # a sill above the floor
    wall = tracery_curve("ChurchWall", [hole], extrude=.26, outer=[((a[0], a[1] - (.6 if a[1] < 0 else 0)), (b[0], b[1] - (.6 if b[1] < 0 else 0))) for a, b in room])
    wall.location = ob.location
    wall.location.y += .10
    wall.data.materials.append(ashlar)
    sill = bpy.data.meshes.new("Sill")
    zs, d = ob.location.z - SPRING - FRAME, -.24
    prof = [(d, zs - .02), (d, zs + .01), (.0, zs + .09), (.0, zs - .02)]
    sill.from_pydata([(x, y, z) for x in (-W / 2 - FRAME, W / 2 + FRAME) for y, z in prof], [],
                     [(0, 1, 2, 3), (7, 6, 5, 4)] + [(i, i + 4, (i + 1) % 4 + 4, (i + 1) % 4) for i in range(4)])
    sill.materials.append(stone)
    sill_ob = bpy.data.objects.new("Sill", sill)
    scene.collection.objects.link(sill_ob)
    cusps = tracery_curve("RoseCusps", [foils()], extrude=.022, outer=rose(1.02))
    cusps.location = ob.location
    cusps.data.bevel_depth, cusps.data.bevel_resolution, cusps.data.offset = .012, 3, -.012
    cusps.data.materials.append(stone)
    hero = [ob, cusps]
    kinds = ["quarry", "quarry", "rose"] + ["plain"] * (len(holes) - 3)
    mats = {k: jewel_glass("Glass" + k.title(), k) for k in set(kinds)}
    for shape, kind in zip(holes, kinds):
        pane = tracery_curve("Glass", [], extrude=0.0, outer=shape)
        pane.location = ob.location
        pane.location.y += .02
        pane.data.offset = .02                          # seated in the stone's groove
        pane.data.materials.append(mats[kind])
    # daylight outside: a panel the camera sees through the glass, and a sun
    sky = bpy.data.meshes.new("SkyPanel")
    sky.from_pydata([(-9, 6, -3), (9, 6, -3), (9, 6, 9), (-9, 6, 9)], [], [(0, 1, 2, 3)])
    glow = principled("Daylight", (0, 0, 0), 0, 1)
    glow.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (.86, .93, 1.0, 1)
    glow.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 1.7
    sky.materials.append(glow)
    sky_ob = bpy.data.objects.new("SkyPanel", sky)
    sky_ob.visible_shadow = sky_ob.visible_diffuse = False
    scene.collection.objects.link(sky_ob)
    sun_data = bpy.data.lights.new("Sun", "SUN")
    sun_data.energy, sun_data.angle, sun_data.color = 42.0, math.radians(.5), (1.0, .95, .86)
    sun = bpy.data.objects.new("Sun", sun_data)
    sun.rotation_euler = Vector((-.30, -.74, -.80)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(sun)
    area_light(scene, "Room", (3.8, -2.6, 4.4), (-.4, 0, 1.6), 95, 1.4, (1.0, 0.86, 0.70))
    area_light(scene, "Vault", (-3.5, -5.0, 4.6), (0, -1, .5), 40, 4.0, (0.62, 0.75, 1.0))
    if engine == "cycles":
        scene.cycles.transparent_max_bounces = 16
        scene.cycles.use_denoising = True
    return shoot(scene, path, engine, (2.9, -8.2, 3.55), (-.22, 0, 1.36), 38, hero,
                 [floor, wall, sky_ob, sill_ob] + [o for o in scene.objects if o.name.startswith("Glass")], 7, 96)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--three-d", action="store_true", help="falsification: dimensions '3D' does not fill")
    p.add_argument("--drop-dagger", action="store_true", help="falsification: one opening missing")
    p.add_argument("--full-extrude", action="store_true", help="falsification: extrude set to the full depth")
    p.add_argument("--small-rose", action="store_true", help="falsification: the rose off its tangent circle")
    args = p.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    holes = openings(0.93 if args.small_rose else 1.0)
    if args.drop_dagger:
        holes.pop()
    ob = tracery_curve("Tracery", holes, "3D" if args.three_d else "2D", DEPTH if args.full_extrude else DEPTH / 2)
    code = check(ob, holes, ((0, 1), (0, 2), (1, 2)))
    if code:
        return code
    if args.output:
        code = render_still(ob, holes, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("curve-tracery-window OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
