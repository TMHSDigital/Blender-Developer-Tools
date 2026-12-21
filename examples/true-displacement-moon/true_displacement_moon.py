"""Bump shades, displacement moves the surface — a runnable example.

Witnesses ``Material.displacement_method``, and what the default leaves out. A
node tree wired into the Material Output's Displacement socket is only a bump
map until the material says otherwise: ``'BUMP'`` is the default, it raises no
warning, and the surface under the shading stays a perfect sphere. Craters
that should break the outline of a moon do not.

One height field, a sum of craters and noise built from shader nodes, is
rendered in Cycles on the same sphere under each method, seen from the side
against a black sky with an emission-only silhouette. The outline is then
measured in pixels and compared with a circle:

- 3: with ``'BUMP'`` the outline is the undisplaced circle, to FLAT_MAX of the
  radius;
- 4: with ``'DISPLACEMENT'`` the outline is rough: its deviation from the
  circle is at least ROUGH_MIN of the radius;
- 5: the height is the one asked for: a constant height field of h grows the
  silhouette radius by h (Midlevel 0, Scale 1), within GROW_TOL.

``--default-method`` leaves the property alone and fails 4. ``--midlevel``
leaves the Displacement node's default Midlevel of 0.5 in place, which shrinks
the constant-height sphere, and fails 5.

By default it runs only the correctness check — the CI smoke check. Pass
--output to also render a still:

    blender --background --python true_displacement_moon.py --
    blender --background --python true_displacement_moon.py -- --default-method   # must fail
    blender --background --python true_displacement_moon.py -- --output m.png     # + render
"""
import argparse
import math
import os
import random
import sys
import tempfile

import bmesh
import bpy
import numpy as np
from mathutils import Vector

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

RADIUS = 1.0
PROBE = 256                 # silhouette probe, pixels square
FRAME = 2.6                 # orthographic probe width in units of the scene
FLAT_MAX = 0.0025           # a third of a probe pixel, in radii
ROUGH_MIN = 0.006
CONST_H, GROW_TOL = 0.10, 0.004
SEED = 11


def craters():
    """(direction, angular radius, depth) for every crater, big ones first."""
    rng = random.Random(SEED)
    out = []
    for count, lo, hi in ((5, .30, .42), (13, .15, .26), (34, .065, .13)):
        for _ in range(count):
            for _try in range(200):
                d = Vector([rng.gauss(0, 1) for _ in range(3)]).normalized()
                r = rng.uniform(lo, hi)
                if all((d - o).length > .82 * (r + q) for o, q, _h in out):
                    out.append((d, r, r * rng.uniform(.24, .33)))
                    break
    return out


class Nodes:
    """Math-node shorthand over one node tree."""

    def __init__(self, tree):
        self.nodes, self.links = tree.nodes, tree.links

    def m(self, op, a, b=None, c=None):
        n = self.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, x in enumerate((a, b, c)):
            if isinstance(x, (int, float)):
                n.inputs[i].default_value = x
            elif x is not None:
                self.links.new(x, n.inputs[i])
        return n.outputs["Value"]


def crater_height(t):
    """The height field: rim, bowl and ejecta apron per crater, plus rock."""
    coord = t.nodes.new("ShaderNodeTexCoord").outputs["Object"]
    warp = t.nodes.new("ShaderNodeTexNoise")
    warp.inputs["Scale"].default_value, warp.inputs["Detail"].default_value = 3.2, 5.0
    t.links.new(coord, warp.inputs["Vector"])
    wob = t.nodes.new("ShaderNodeVectorMath")     # wander the rims off perfect circles
    wob.operation = "MULTIPLY_ADD"
    t.links.new(warp.outputs["Color"], wob.inputs[0])
    wob.inputs[1].default_value = (.10, .10, .10)
    t.links.new(coord, wob.inputs[2])
    shift = t.nodes.new("ShaderNodeVectorMath")
    shift.operation = "SUBTRACT"
    t.links.new(wob.outputs["Vector"], shift.inputs[0])
    shift.inputs[1].default_value = (.05, .05, .05)
    total = 0.0
    for d, r, depth in craters():
        dist = t.nodes.new("ShaderNodeVectorMath")
        dist.operation = "DISTANCE"
        t.links.new(shift.outputs["Vector"], dist.inputs[0])
        dist.inputs[1].default_value = d
        x = t.m("DIVIDE", dist.outputs["Value"], r)                       # 1 at the rim
        bowl = t.m("SUBTRACT", t.m("MULTIPLY", t.m("MULTIPLY", x, x), 1.30), 1.0)
        rim = t.m("MULTIPLY", t.m("EXPONENT", t.m("MULTIPLY", t.m("SUBTRACT", x, 1.0), -3.6)), .30)
        prof = t.m("MAXIMUM", t.m("SMOOTH_MIN", bowl, rim, .16), -.62)    # -.62: a lava-filled floor
        total = t.m("MULTIPLY_ADD", prof, depth, total)
    rock = None
    for scale, amp in ((5.0, .050), (22.0, .014)):
        n = t.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = scale, 8.0
        t.links.new(coord, n.inputs["Vector"])
        total = t.m("MULTIPLY_ADD", t.m("SUBTRACT", n.outputs["Fac"], .5), amp, total)
        rock = rock or n.outputs["Fac"]
    return total, rock


def moon_material(name, method, height=None, midlevel=0.0, emit=False):
    """``method`` None leaves displacement_method at its default. ``height``
    None builds the crater field; a number is a constant height."""
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    if method:
        mat.displacement_method = method
    t = Nodes(mat.node_tree)
    bsdf, out = t.nodes["Principled BSDF"], t.nodes["Material Output"]
    disp = t.nodes.new("ShaderNodeDisplacement")
    disp.inputs["Scale"].default_value = 1.0
    if midlevel is not None:
        disp.inputs["Midlevel"].default_value = midlevel
    if height is None:
        h, rock = crater_height(t)
        t.links.new(h, disp.inputs["Height"])
        ramp = t.nodes.new("ShaderNodeValToRGB")          # dark floors, pale rims
        el = ramp.color_ramp.elements
        el[0].position, el[0].color = 0.0, (.085, .080, .076, 1)
        el[1].position, el[1].color = 1.0, (.56, .53, .48, 1)
        el.new(.52).color = (.25, .235, .215, 1)
        tone = t.m("ADD", t.m("MULTIPLY_ADD", h, 3.4, .38), t.m("MULTIPLY", t.m("SUBTRACT", rock, .5), 1.1))
        t.links.new(tone, ramp.inputs["Fac"])
        t.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.95
        bsdf.inputs["Specular IOR Level"].default_value = 0.15
    else:
        disp.inputs["Height"].default_value = height
    t.links.new(disp.outputs["Displacement"], out.inputs["Displacement"])
    if emit:                                              # a white cut-out for the probe
        glow = t.nodes.new("ShaderNodeEmission")
        t.links.new(glow.outputs["Emission"], out.inputs["Surface"])
    return mat


def sphere(name, subdivisions, mat):
    bm = bmesh.new()
    try:
        bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=RADIUS)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
    finally:
        bm.free()
    me.shade_smooth()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


# --------------------------------------------------------------------------
# The probe: outline radius against angle, from an orthographic cut-out
# --------------------------------------------------------------------------
def outline(mat):
    """Radius of the rendered silhouette in 120 sectors, in units of RADIUS."""
    scene = bpy.context.scene
    ob = sphere("Probe", 6, mat)
    cam_data = bpy.data.cameras.new("ProbeCam")
    cam_data.type, cam_data.ortho_scale = "ORTHO", FRAME
    cam = bpy.data.objects.new("ProbeCam", cam_data)
    cam.location, cam.rotation_euler = (0, -6, 0), (math.pi / 2, 0, 0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "CYCLES"
    scene.cycles.device, scene.cycles.samples = "CPU", 16
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = PROBE
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Raw"
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(path)
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(PROBE * PROBE * 4, dtype=np.float32)
        img.pixels.foreach_get(px)
        bpy.data.images.remove(img)
    finally:
        os.remove(path)
    bpy.data.objects.remove(ob)
    bpy.data.objects.remove(cam)
    cover = np.clip(px.reshape(PROBE, PROBE, 4)[..., 0], 0, 1)
    axis = (np.arange(PROBE) + .5) / PROBE * FRAME - FRAME / 2
    x, y = np.meshgrid(axis, axis)
    sector = ((np.arctan2(y, x) + math.pi) / math.tau * 120).astype(int) % 120
    lit = np.bincount(sector.ravel(), weights=cover.ravel(), minlength=120)
    cells = np.bincount(sector.ravel(), minlength=120)     # pixels do not split evenly by angle
    # covered share of the sector's square-frame area -> radius, calibrated on the pixel grid
    r = np.hypot(x, y)
    order = np.argsort(r, axis=None)
    radii = np.empty(120)
    for k in range(120):
        idx = order[sector.ravel()[order] == k]
        radii[k] = np.interp(lit[k], np.arange(1, cells[k] + 1) - .5, r.ravel()[idx])
    return radii / RADIUS


def check(default_method, midlevel):
    """The check. Returns 0 or an exit code."""
    disc = outline(moon_material("Flat", "BUMP", 0.0, emit=True))   # the instrument's own error
    bump = outline(moon_material("Bump", "BUMP", emit=True)) - disc
    if np.abs(bump).max() > FLAT_MAX:
        print(f"ERROR: BUMP moved the outline by {np.abs(bump).max():.4f} R, limit {FLAT_MAX}", file=sys.stderr)
        return 3
    true = outline(moon_material("True", None if default_method else "DISPLACEMENT", emit=True)) - disc
    if true.std() < ROUGH_MIN:
        print(f"ERROR: the outline is still a circle: deviation {true.std():.5f} R, need {ROUGH_MIN} "
              f"(displacement_method is {bpy.data.materials['True'].displacement_method!r})", file=sys.stderr)
        return 4
    grown = outline(moon_material("Const", "DISPLACEMENT", CONST_H, None if midlevel else 0.0, True)) - disc
    err = float(grown.mean()) - CONST_H
    if abs(err) > GROW_TOL:
        print(f"ERROR: a constant height of {CONST_H} grew the radius by {grown.mean():.4f} "
              f"(error {err:+.4f}, tol {GROW_TOL})", file=sys.stderr)
        return 5
    print(f"outline deviation: bump max={np.abs(bump).max():.5f} R, displacement std={true.std():.5f} "
          f"range={true.min():+.4f}..{true.max():+.4f} R, constant {CONST_H} grew {grown.mean():.4f}")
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
def turned(name, profile, mat, loc, segs=96):
    n = segs
    verts = [(r * math.cos(a), r * math.sin(a), z) for r, z in profile for a in (i * math.tau / n for i in range(n))]
    faces = [(k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n, (k + 1) * n + i)
             for k in range(len(profile) - 1) for i in range(n)]
    faces += [tuple(range(n))[::-1], tuple((len(profile) - 1) * n + i for i in range(n))]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(35))
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    bpy.context.scene.collection.objects.link(ob)
    return ob


def label(text, loc, mat):
    cu = bpy.data.curves.new("Label", "FONT")
    cu.body, cu.size, cu.extrude = text, 0.17, 0.004
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.space_character = 1.12
    cu.materials.append(mat)
    ob = bpy.data.objects.new("Label", cu)
    ob.location, ob.rotation_euler = loc, (math.radians(62), 0, 0)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def render_still(path, engine):
    scene = bpy.context.scene
    stage = studio(scene)
    brass = principled("Brass", (0.80, 0.55, 0.25), 1.0, 0.30)
    ebony = principled("Ebony", (0.020, 0.017, 0.015), 0.0, 0.35)
    ink = principled("LabelInk", (0.80, 0.76, 0.68), 0.0, 0.6)
    hero = []
    for x, method in ((-1.32, "BUMP"), (1.32, "DISPLACEMENT")):
        moon = sphere(method.title() + "Moon", 8, moon_material(method.title(), method))
        moon.location = (x, 0, 1.50)
        moon.rotation_euler = (math.radians(-12), 0, math.radians(200))
        hero += [moon,
                 turned("Foot", ((.60, 0), (.62, .02), (.62, .08), (.58, .11), (.46, .13), (.20, .16), (.12, .20),
                                 (.10, .26), (.01, .26)), ebony, (x, 0, 0)),
                 turned("Cup", ((.085, .25), (.10, .27), (.085, .30), (.09, .35), (.20, .40), (.34, .47), (.42, .545),
                                (.40, .55), (.30, .50), (.01, .42)), brass, (x, 0, 0)),
                 label(method, (x, -.92, .085), ink)]
    # one hard sun, low from the left: relief only reads near the terminator
    area_light(scene, "Key", (-6.6, -3.6, 3.7), (0, 0, 1.5), 1150, 0.9, (1.0, 0.95, 0.88))
    area_light(scene, "Fill", (4.5, -6.5, 2.4), (0, 0, 1.2), 34, 5.0, (0.70, 0.82, 1.0))
    area_light(scene, "Rim", (3.6, 4.4, 4.0), (0.6, 0, 1.5), 170, 1.8, (0.80, 0.89, 1.0))
    area_light(scene, "Wedge", (2.0, 5.2, 2.0), (2.6, 9.0, 2.2), 240, 3.0, (1.0, 0.63, 0.34))
    return shoot(scene, path, engine, (0.0, -10.6, 2.6), (0.0, 0.0, 1.22), 66, hero, stage, 7)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--default-method", action="store_true",
                   help="falsification: leave Material.displacement_method alone")
    p.add_argument("--midlevel", action="store_true",
                   help="falsification: leave the Displacement node's Midlevel at 0.5")
    args = p.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    code = check(args.default_method, args.midlevel)
    if code:
        return code
    if args.output:
        code = render_still(os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("true-displacement-moon OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
