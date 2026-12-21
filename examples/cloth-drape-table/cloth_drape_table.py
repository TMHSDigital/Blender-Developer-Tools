"""A tablecloth simulated headless, frame by frame — a runnable example.

Witnesses what a Cloth simulation needs when no one is pressing Play. The
solver advances one step from the last frame it computed, so a script has to
visit every frame in order. Jumping straight to the end frame raises nothing:
it takes one enormous step, no collision is seen, and the cloth ends up nearly
five metres under the table. "It fell" is not a check. A square cloth falls on
a round table, and the evaluated mesh is measured in world space:

- 3: it is held up: the middle rests on the top within the collision distance
  and no vertex is inside the table;
- 4: it drapes: the corners hang at least DROP_MIN below the top;
- 5: it is still cloth: the mean edge strain stays under STRAIN_MAX, so the
  drape comes from bending, not from stretching;
- 6: it has settled: over the last frame no vertex moves more than REST_MAX.

``--jump`` sets only the last frame and fails 3, as does ``--no-collision``,
which leaves the Collision modifier off the table. ``--short-cache`` ends the
point cache's frame range early: the later frames replay its last state, so
the cloth hangs frozen in mid-fall, perfectly still, and fails 4. ``--rubber`` drops the tension stiffness and
fails 5. ``--short`` stops the simulation mid-swing and fails 6.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python cloth_drape_table.py --
    blender --background --python cloth_drape_table.py -- --jump          # must fail
    blender --background --python cloth_drape_table.py -- --output c.png  # + render
"""
import argparse
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True  # keep examples/__pycache__ out of the repo tree
import gallery_framing

TABLE_R, TABLE_H, TOP_T = 0.40, 0.74, 0.032   # a two-seat bistro table, metres
CLOTH = 1.24                  # side of the square cloth
CELLS, STILL_CELLS = 48, 72    # grid of the check, and of the finer run behind the still
GAP = 0.004                   # collision distance, cloth to table
FRAMES = 90
DROP_MIN = 0.30               # the corners must end at least this far below the top
STRAIN_MAX = 0.02
REST_MAX = 0.004              # metres moved by any vertex over the last frame
INSIDE_TOL = 0.002
OVER_MAX = 0.02


def lathe(name, profile, mats, segs=96, sharp=35.0, offset=(0.0, 0.0, 0.0)):
    """Turn (radius, z[, material]) pairs about Z into a closed mesh."""
    verts, faces, slots = [], [], []
    for p in profile:
        verts += [(offset[0] + p[0] * math.cos(a), offset[1] + p[0] * math.sin(a), offset[2] + p[1])
                  for a in (i * math.tau / segs for i in range(segs))]
    for k in range(len(profile) - 1):
        for i in range(segs):
            j = (i + 1) % segs
            faces.append((k * segs + i, k * segs + j, (k + 1) * segs + j, (k + 1) * segs + i))
            slots.append(profile[k][2] if len(profile[k]) > 2 else 0)
    last = (len(profile) - 1) * segs
    faces += [tuple(range(segs))[::-1], tuple(last + i for i in range(segs))]
    slots += [0, 0]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.polygons.foreach_set("material_index", slots)
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(sharp))
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def build(cells, collide, rubber, cache_end):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    h, t, r = TABLE_H, TOP_T, TABLE_R
    top = lathe("TableTop", [(0.001, h - t), (r - .012, h - t), (r - .003, h - t + .004), (r, h - t + .012),
                             (r, h - .012), (r - .003, h - .004), (r - .012, h), (0.001, h)], [])
    if collide:
        top.modifiers.new("Collision", "COLLISION")
        top.collision.thickness_outer = GAP
        top.collision.cloth_friction = 12.0

    n = cells + 1
    verts = []
    for j in range(n):
        for i in range(n):
            x, y = (i / cells - .5) * CLOTH, (j / cells - .5) * CLOTH
            # a hint of unevenness, or a perfect square buckles perfectly
            verts.append((x, y, .004 * noise.noise(Vector((x * 4.0, y * 4.0, 0.3)))))
    faces = [(j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i)
             for j in range(cells) for i in range(cells)]
    me = bpy.data.meshes.new("Cloth")
    me.from_pydata(verts, [], faces)
    me.shade_smooth()
    uv = me.uv_layers.new(name="UVMap")
    co = np.array(verts, dtype=np.float32)
    idx = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", idx)
    uv.data.foreach_set("uv", (co[idx, :2] / CLOTH + 0.5).ravel())
    cloth = bpy.data.objects.new("Cloth", me)
    cloth.matrix_world = Matrix.Translation((0.012, -0.008, TABLE_H + 0.03)) @ Matrix.Rotation(math.radians(31), 4, "Z")
    bpy.context.scene.collection.objects.link(cloth)
    mod = cloth.modifiers.new("Cloth", "CLOTH")
    st = mod.settings
    st.quality = 8
    st.mass = 0.18
    st.tension_stiffness = st.compression_stiffness = 0.15 if rubber else 18.0
    st.shear_stiffness = 0.05 if rubber else 4.0
    st.bending_stiffness = 0.12
    st.tension_damping = st.compression_damping = 12.0
    st.air_damping = 3.0
    mod.collision_settings.distance_min = GAP
    mod.collision_settings.collision_quality = 4
    mod.collision_settings.use_self_collision = True
    mod.collision_settings.self_distance_min = GAP
    mod.point_cache.frame_start, mod.point_cache.frame_end = 1, cache_end
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, FRAMES
    return top, cloth


def world_coords(cloth):
    ev = cloth.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    ev.to_mesh_clear()
    mw = np.array(cloth.matrix_world)
    return co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3]


def simulate(cloth, jump, last):
    """Returns world coordinates at the last frame and the one before."""
    scene = bpy.context.scene
    if jump:         # falsification: one step the length of the whole simulation
        scene.frame_set(last)
        co = world_coords(cloth)
        return co, co
    prev = None
    for f in range(1, last + 1):
        scene.frame_set(f)
        if f == last - 1:
            prev = world_coords(cloth)
    return world_coords(cloth), prev


def check(cloth, co, prev):
    """The check. Returns 0 or an exit code."""
    radius = np.hypot(co[:, 0], co[:, 1])
    inside = (radius < TABLE_R - INSIDE_TOL) & (co[:, 2] < TABLE_H - INSIDE_TOL) & (co[:, 2] > TABLE_H - TOP_T)
    over = co[radius < TABLE_R * 0.6, 2] - TABLE_H
    if inside.any() or not len(over) or over.min() < -INSIDE_TOL or over.max() > OVER_MAX:
        span = f"{over.min():.4f}..{over.max():.4f}" if len(over) else "nothing"
        print(f"ERROR: the table does not hold the cloth: {int(inside.sum())} verts inside it, "
              f"cloth at {span} m from the top", file=sys.stderr)
        return 3
    n = int(round(math.sqrt(len(co))))
    corners = co[[0, n - 1, n * n - n, n * n - 1], 2]
    drop = TABLE_H - float(corners.max())
    if drop < DROP_MIN:
        print(f"ERROR: the cloth does not drape: its highest corner is {drop:.3f} m below the top, "
              f"need {DROP_MIN}", file=sys.stderr)
        return 4
    edges = np.empty(len(cloth.data.edges) * 2, dtype=np.int32)
    cloth.data.edges.foreach_get("vertices", edges)
    a, b = edges.reshape(-1, 2).T
    rest = np.empty(len(cloth.data.vertices) * 3, dtype=np.float32)
    cloth.data.vertices.foreach_get("co", rest)
    rest = rest.reshape(-1, 3)
    strain = np.linalg.norm(co[a] - co[b], axis=1) / np.linalg.norm(rest[a] - rest[b], axis=1) - 1.0
    mean = float(np.abs(strain).mean())
    if mean > STRAIN_MAX:
        print(f"ERROR: the cloth stretched: mean edge strain {mean:.4f}, limit {STRAIN_MAX}", file=sys.stderr)
        return 5
    speed = float(np.linalg.norm(co - prev, axis=1).max())
    if speed > REST_MAX:
        print(f"ERROR: still moving: {speed * 1000:.1f} mm in the last frame, limit {REST_MAX * 1000:.0f}", file=sys.stderr)
        return 6
    print(f"drop={drop:.3f}m over_top={over.min():.4f}..{over.max():.4f}m strain={mean:.4f} "
          f"last_step={speed * 1000:.2f}mm")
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
def linen():
    """Woven linen: cream, with an indigo border band and a fine weave bump."""
    mat = principled("Linen", (0.72, 0.68, 0.58), 0.0, 0.85)
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Sheen Weight"].default_value = 0.25
    uv = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])

    def m(op, a, b=None, c=None):
        node = nt.nodes.new("ShaderNodeMath")
        node.operation = op
        for i, x in enumerate((a, b, c)):
            if isinstance(x, (int, float)):
                node.inputs[i].default_value = x
            elif x is not None:
                nt.links.new(x, node.inputs[i])
        return node.outputs["Value"]

    # distance in from the hem, 0..0.5 of the cloth's side
    edge = [m("SUBTRACT", 0.5, m("ABSOLUTE", m("SUBTRACT", sep.outputs[a], 0.5))) for a in "XY"]
    d = m("MINIMUM", edge[0], edge[1])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    cream, indigo = (0.70, 0.655, 0.555, 1), (0.030, 0.060, 0.155, 1)
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, cream
    el[1].position, el[1].color = 0.055, indigo
    for pos, col in ((0.063, cream), (0.078, indigo), (0.135, cream), (0.150, indigo), (0.158, cream)):
        el.new(pos).color = col
    nt.links.new(d, ramp.inputs["Fac"])
    # slubs: uneven threads along both directions
    tone = None
    for k, scale in enumerate(((420.0, 9.0, 1.0), (9.0, 420.0, 1.0))):
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = scale
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 1.0
        nt.links.new(uv.outputs["UV"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
        tone = nz.outputs["Fac"] if tone is None else m("ADD", tone, nz.outputs["Fac"])
    shade = nt.nodes.new("ShaderNodeVectorMath")
    shade.operation = "SCALE"
    nt.links.new(ramp.outputs["Color"], shade.inputs[0])
    nt.links.new(m("MULTIPLY_ADD", tone, 0.55, 0.45), shade.inputs["Scale"])
    nt.links.new(shade.outputs["Vector"], bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.001
    nt.links.new(tone, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def still_life(z):
    """Render only: a stoneware bowl of lemons and a jug on the laid table."""
    glaze = principled("Stoneware", (0.10, 0.22, 0.24), 0.0, 0.22)
    clay = principled("BareClay", (0.42, 0.24, 0.13), 0.0, 0.8)
    zest = principled("LemonZest", (0.86, 0.60, 0.03), 0.0, 0.38)
    nt = zest.node_tree
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 260.0
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.001
    nt.links.new(vor.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
    out = [lathe("Bowl", [(.040, 0, 1), (.045, .004, 1), (.045, .012), (.075, .026), (.105, .050), (.118, .075),
                          (.121, .078), (.117, .080), (.110, .074), (.098, .052), (.070, .032), (.001, .022)],
                 [glaze, clay], offset=(.13, -.10, z)),
           lathe("Jug", [(.048, 0, 1), (.054, .004, 1), (.058, .014), (.074, .050), (.080, .085), (.074, .120),
                         (.056, .155), (.046, .180), (.047, .200), (.056, .216), (.053, .219), (.042, .200),
                         (.040, .180), (.050, .155), (.066, .115), (.001, .030)], [glaze, clay], offset=(-.13, .08, z))]
    cu = bpy.data.curves.new("JugHandle", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", .0085, 6
    sp = cu.splines.new("NURBS")
    pts = ((-.045, .185), (-.090, .200), (-.128, .165), (-.120, .105), (-.072, .070))
    sp.points.add(len(pts) - 1)
    for p, (x, h) in zip(sp.points, pts):
        p.co = (-.13 + x * .9, .08 + x * .45, z + h, 1)
    sp.order_u, sp.use_endpoint_u = 4, True
    cu.materials.append(glaze)
    handle = bpy.data.objects.new("JugHandle", cu)
    bpy.context.scene.collection.objects.link(handle)
    out.append(handle)
    rim = [(.0015, -.052), (.005, -.050), (.008, -.044), (.018, -.036), (.027, -.022), (.031, 0), (.027, .022),
           (.017, .036), (.007, .043), (.005, .047), (.0015, .048)]
    for k, (x, y, h, rx, rz) in enumerate(((.085, -.105, .062, 80, 20), (.150, -.060, .064, 84, 100),
                                           (.165, -.135, .063, 95, 200), (.128, -.100, .108, 70, 310))):
        lemon = lathe(f"Lemon{k}", rim, [zest], 40, 80)
        lemon.location = (x, y, z + h)
        lemon.rotation_euler = (math.radians(rx), 0, math.radians(rz))
        out.append(lemon)
    return out


def render_still(top, cloth, path, engine):
    scene = bpy.context.scene
    stage = studio(scene, wall_y=3.6)
    wood = principled("TableWood", (0.10, 0.045, 0.02), 0.0, 0.4)
    iron = principled("TableIron", (0.018, 0.019, 0.021), 0.6, 0.42)
    top.data.materials.append(wood)
    leg = lathe("Pedestal", [(.225, 0), (.235, .006), (.235, .016), (.205, .028), (.110, .046), (.052, .075),
                             (.034, .12), (.030, .18), (.040, .20), (.040, .215), (.028, .235), (.026, .56),
                             (.036, .585), (.036, .60), (.028, .62), (.050, .68), (.120, .706), (.121, TABLE_H - TOP_T)],
                [iron])
    cloth.data.materials.append(linen())
    sub = cloth.modifiers.new("Smooth", "SUBSURF")
    sub.levels = sub.render_levels = 2
    thick = cloth.modifiers.new("Hem", "SOLIDIFY")
    thick.thickness, thick.offset = 0.0016, 1.0
    hero = [top, leg, cloth] + still_life(TABLE_H + GAP + .003)
    area_light(scene, "Key", (-1.9, -1.7, 2.3), (0, 0, .6), 72, 0.9, (1.0, 0.94, 0.85))
    area_light(scene, "Fill", (2.2, -2.0, 1.1), (0, 0, .5), 13, 2.4, (0.72, 0.84, 1.0))
    area_light(scene, "Rim", (1.1, 1.7, 1.9), (0, 0, .7), 34, 0.8, (0.85, 0.92, 1.0))
    area_light(scene, "Wedge", (1.3, 2.3, 0.9), (1.5, 3.6, 0.9), 26, 1.2, (1.0, 0.63, 0.34))
    return shoot(scene, path, engine, (0.55, -3.55, 1.62), (0.0, 0.0, 0.47), 62, hero, stage, 7)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--jump", action="store_true", help="falsification: set only the last frame")
    p.add_argument("--no-collision", action="store_true", help="falsification: the table does not collide")
    p.add_argument("--short-cache", action="store_true", help="falsification: cache range ends mid-fall")
    p.add_argument("--rubber", action="store_true", help="falsification: near-zero tension stiffness")
    p.add_argument("--short", action="store_true", help="falsification: stop mid-swing")
    args = p.parse_args(argv)

    top, cloth = build(STILL_CELLS if args.output else CELLS,
                       not args.no_collision, args.rubber, 10 if args.short_cache else FRAMES)
    co, prev = simulate(cloth, args.jump, 14 if args.short else FRAMES)
    code = check(cloth, co, prev)
    if code:
        return code
    if args.output:
        code = render_still(top, cloth, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("cloth-drape-table OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
