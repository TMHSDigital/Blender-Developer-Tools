"""Game-ready hanging iron cauldron — a showcase piece, not an example.

Asserts budget conformance of a procedural cauldron (lathed pot with a
rolled rim, pipe bail through ear rings, timber tripod tenoned into a
turned crown, iron ferrule cups) after composing shipped pipeline pieces:
bmesh construction, UVs, two materials, high-to-low normal bake, LOD
chain, convex collider, Unity glTF export.

The old piece was an 8-sided cone tripod piercing a 10-gon cap, a bail
of 12 boxes, a torus rim overlapping the lathe, and ferrules floating
2 mm off the ground.

Budgets are declared below and recomputed from the generated result.
They are not API-contract witnesses. Each falsifier violates one named
budget: ``--skip-decimate`` the LOD-ratio band, ``--stray-vert`` mesh
hygiene, ``--lift-z`` grounded zmin, ``--short-legs`` named ferrule
supports, ``--float-hook`` hook-bail joint-fit, ``--pipe-ferrule``
ferrule-cup seat (pole starts above the well), ``--pointed-pot`` pot
form (the old quadratic profile that ran to a point), ``--edge-on-ears``
bail through the ears (the old rings stood in the bail's own plane).

Construction is closed-form; the only RNG is the seeded per-pole wood
tone. DECIMATE COLLAPSE triangle counts
are not byte-identical across Blender versions — the LOD gate is a
ratio band, not an exact count.

    blender --background --python iron_cauldron.py --
    blender --background --python iron_cauldron.py -- --skip-decimate
    blender --background --python iron_cauldron.py -- --output cauldron.png
"""
import argparse
import math
import os
import random
import sys
import tempfile
import traceback

import bmesh
import bpy
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

_REPO = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir)
)
sys.path.insert(0, os.path.join(_REPO, "examples"))
sys.dont_write_bytecode = True
import gallery_framing  # noqa: E402
import gallery_asset_quality  # noqa: E402

# Camp cauldron ~40 cm across, hanging from an ~85 cm timber tripod
# whose feet land on a ~1.0 m circle. The pot's own size is gated
# separately from the outer AABB (the AABB is the tripod).
POT_H = 0.320
POT_THICK = 0.012
N_AROUND = 32
N_RINGS = 12
R_BOT = 0.075
R_MID = 0.185
R_TOP = 0.128
# The pot is a round belly on a small flat base: a superellipse quadrant
# from the base (radius R_BOT) out to the belly (R_BELLY at BELLY_Z), then
# a circular shoulder in to the mouth (R_TOP). --pointed-pot restores the
# old quadratic profile, which ran from a 28 mm tip.
R_BELLY = 0.180
BELLY_Z = 0.42 * 0.320
BELLY_P = 2.4
N_LOWER = 7
POINTED_R_BOT = 0.028
POT_BASE_MIN = 0.05
POT_BELLY_MAX = 0.60
# Per-pole wood tone jitter and grain frequency, as in shipping-crate.
PLANK_TONE_JITTER = 0.28
TONE_SEED = 29
WOOD_GRAIN_SCALE = 40.0
POT_Z0 = 0.155
APEX_Z = 0.860
TRIPOD_R = 0.560
POLE_SEGS = 16
POLE_R_FOOT = 0.024
POLE_R_TOP = 0.016
FERRULE_H = 0.034
FERRULE_T = 0.006
FERRULE_SEGS = 16
FERRULE_FLOOR = 0.004
CROWN_H = 0.072
CROWN_R = 0.046
INSERT_R = 0.026
BAIL_SEGS = 24
BAIL_PIPE = 8
BAIL_R = 0.007
HOOK_R = 0.006
EAR_MAJOR = 0.018
EAR_MINOR = 0.0045
# Ear rings lie flat (hole along Z) so the bail, vertical where it passes,
# threads the hole. Each ring bites EAR_BITE into the rim's outer edge.
EAR_BITE = 0.002
RIM_OUT = 0.018
POLE_OFFSET = math.radians(18.0)
CHAIN_LINKS = 5          # round links from the hook ring to the iron head
CHAIN_R = 0.016          # link ring radius
CHAIN_r = 0.0035         # link wire radius
BAND_r = 0.004           # casting band at the belly
FOOT_RAD = 0.050         # stub feet under the base
FOOT_H = 0.034

BBOX_TOL = 0.015
OUTER_SIZE = (0.987, 0.961, 0.860)
BODY_DIA = 0.355
BODY_DIA_TOL = 0.04
BODY_H = 0.334
BODY_H_TOL = 0.04
POT_LEG_CLEARANCE_MIN = 0.04

BASE_TRIS_MIN = 2800
BASE_TRIS_MAX = 4200
COLLIDER_TRIS_MAX = 280
LOD1_RATIO_MIN = 0.32
LOD1_RATIO_MAX = 0.62
LOD2_RATIO_MIN = 0.10
LOD2_RATIO_MAX = 0.35
LOD1_TARGET = 0.50
LOD2_TARGET = 0.22
MATERIAL_COUNT = 2
UV_EPS = 1e-4
UV_OVERLAP_MAX = 1e-5
BAKE_RES = 256
CAGE_EXTRUSION = 0.08
METAL_FACES_MIN = 200
WOOD_FACES_MIN = 80
ZMIN_EPS = 1e-4
DOUBLES_EPS = 1e-5
AREA_EPS = 1e-10
COPLANAR_NORMAL_EPS = 1e-4
COPLANAR_PLANE_EPS = 1e-4
COPLANAR_CENTRE_MAX = 0.05
LIFT_Z = 0.05
FERRULE_Z_MAX = 1e-3
HOOK_JOIN = 0.010
FERRULE_BITE_MIN = -0.006
FERRULE_BITE_MAX = 0.000

WOOD_IDX = 0
METAL_IDX = 1


def eevee_engine_id():
    """EEVEE id: 'BLENDER_EEVEE' on 5.0+, 'BLENDER_EEVEE_NEXT' on 4.2-4.5.

    Mapping matches examples/swatch-grid.get_eevee_engine_id, which asserts it
    against the running build (copied, not imported). Inherited the inverted
    form from showcase/shipping-crate; it returned 'BLENDER_EEVEE_NEXT' on 5.x,
    where that id does not exist.
    """
    return "BLENDER_EEVEE" if bpy.app.version >= (5, 0, 0) else "BLENDER_EEVEE_NEXT"


def fail(msg, code):
    print(f"FAIL[{code}]: {msg}", file=sys.stderr)
    return code


def triangle_count(mesh):
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)


def evaluated_triangle_count(obj):
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    try:
        mesh.calc_loop_triangles()
        return len(mesh.loop_triangles)
    finally:
        ev.to_mesh_clear()


def _bridge_rings(bm, a, b, mat_idx):
    if len(a) == 1 and len(b) > 1:
        c = a[0]
        for k in range(len(b)):
            kn = (k + 1) % len(b)
            face = bm.faces.new((c, b[k], b[kn]))
            face.material_index = mat_idx
    elif len(b) == 1 and len(a) > 1:
        c = b[0]
        for k in range(len(a)):
            kn = (k + 1) % len(a)
            face = bm.faces.new((c, a[kn], a[k]))
            face.material_index = mat_idx
    else:
        segs = len(a)
        for k in range(segs):
            kn = (k + 1) % segs
            face = bm.faces.new((a[k], a[kn], b[kn], b[k]))
            face.material_index = mat_idx


def loft_rings(bm, rings, mat_idx, cap_start=True, cap_end=True, cyclic=False):
    verts = [v for ring in rings for v in ring]
    n = len(rings)
    for i in range(n - 1):
        _bridge_rings(bm, rings[i], rings[i + 1], mat_idx)
    if cyclic and n > 2:
        _bridge_rings(bm, rings[-1], rings[0], mat_idx)
    if cap_start and len(rings[0]) > 1:
        ring = rings[0]
        c = bm.verts.new(sum((v.co for v in ring), Vector((0, 0, 0))) / len(ring))
        verts.append(c)
        for k in range(len(ring)):
            kn = (k + 1) % len(ring)
            face = bm.faces.new((c, ring[kn], ring[k]))
            face.material_index = mat_idx
    if cap_end and len(rings[-1]) > 1:
        ring = rings[-1]
        c = bm.verts.new(sum((v.co for v in ring), Vector((0, 0, 0))) / len(ring))
        verts.append(c)
        for k in range(len(ring)):
            kn = (k + 1) % len(ring)
            face = bm.faces.new((c, ring[k], ring[kn]))
            face.material_index = mat_idx
    return verts


def lathe_z(bm, profile, segs, mat_idx, z0=0.0):
    rings = []
    for z, r in profile:
        if r <= 1e-8:
            rings.append([bm.verts.new((0.0, 0.0, z0 + z))])
            continue
        ring = []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z0 + z)))
        rings.append(ring)
    cap_start = len(rings[0]) > 1
    cap_end = len(rings[-1]) > 1
    return loft_rings(bm, rings, mat_idx, cap_start=cap_start, cap_end=cap_end)


def lathe_axis(bm, a, b, profile, segs, mat_idx, cap_start=True, cap_end=True):
    a = Vector(a)
    b = Vector(b)
    delta = b - a
    length = delta.length
    if length < 1e-8:
        return []
    tangent = delta.normalized()
    side = Vector((-tangent.y, tangent.x, 0.0))
    if side.length < 1e-6:
        side = Vector((1.0, 0.0, 0.0))
    else:
        side.normalize()
    up = tangent.cross(side).normalized()
    rings = []
    for t, radius in profile:
        p = a + tangent * (t * length)
        if radius <= 1e-8:
            rings.append([bm.verts.new(p)])
            continue
        ring = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            ring.append(
                bm.verts.new(
                    p
                    + side * (radius * math.cos(ang))
                    + up * (radius * math.sin(ang))
                )
            )
        rings.append(ring)
    return loft_rings(bm, rings, mat_idx, cap_start=cap_start, cap_end=cap_end)


def add_cup_along(bm, origin, tangent, r_in, r_out, height, segs, mat_idx, floor=FERRULE_FLOOR):
    """Closed iron shoe coaxial with the pole.

    `origin` is the intended ground station of the pole foot. The cup is
    shifted along `tangent` so the downhill outer rim sits at Z=0 —
    a world-Z bucket lets a leaning pole slice the lip. Returns the
    shifted origin (axis point of the outer floor).
    """
    t = Vector(tangent).normalized()
    o = Vector(origin)
    side = Vector((-t.y, t.x, 0.0))
    if side.length < 1e-6:
        side = Vector((1.0, 0.0, 0.0))
    else:
        side.normalize()
    up = t.cross(side).normalized()
    lean = math.sqrt(max(0.0, 1.0 - t.z * t.z))
    o = o + t * ((r_out * lean) / max(t.z, 0.25))
    specs = (
        (0.0, r_out),
        (height, r_out),
        (height, r_in),
        (floor, r_in),
    )
    rings = []
    for dist, r in specs:
        p = o + t * dist
        ring = []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ring.append(
                bm.verts.new(
                    p + side * (r * math.cos(a)) + up * (r * math.sin(a))
                )
            )
        rings.append(ring)
    loft_rings(bm, rings, mat_idx, cap_start=True, cap_end=True)
    return o, t


def add_torus(bm, loc, major, minor, n_major, n_minor, mat_idx, euler=(0.0, 0.0, 0.0)):
    rings = []
    for i in range(n_major):
        u = i * (2.0 * math.pi / n_major)
        ring = []
        for j in range(n_minor):
            v = j * (2.0 * math.pi / n_minor)
            x = (major + minor * math.cos(v)) * math.cos(u)
            y = (major + minor * math.cos(v)) * math.sin(u)
            z = minor * math.sin(v)
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)
    verts = [v for ring in rings for v in ring]
    for i in range(n_major):
        i2 = (i + 1) % n_major
        for j in range(n_minor):
            j2 = (j + 1) % n_minor
            face = bm.faces.new(
                (rings[i][j], rings[i2][j], rings[i2][j2], rings[i][j2])
            )
            face.material_index = mat_idx
    rot = Euler(euler).to_matrix()
    origin = Vector(loc)
    for v in verts:
        v.co = rot @ v.co + origin
    return verts


def add_pipe_curve(bm, points, radius, segs, mat_idx):
    rings = []
    n = len(points)
    for i, p in enumerate(points):
        p = Vector(p)
        if i < n - 1:
            tangent = (Vector(points[i + 1]) - p).normalized()
        else:
            tangent = (p - Vector(points[i - 1])).normalized()
        side = Vector((-tangent.y, tangent.x, 0.0))
        if side.length < 1e-6:
            side = Vector((1.0, 0.0, 0.0))
        else:
            side.normalize()
        up = tangent.cross(side).normalized()
        ring = []
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            ring.append(
                bm.verts.new(
                    p + side * (radius * math.cos(a)) + up * (radius * math.sin(a))
                )
            )
        rings.append(ring)
    return loft_rings(bm, rings, mat_idx, cap_start=True, cap_end=True)


def pack_uvs(bm, margin=0.08):
    uv = bm.loops.layers.uv.new("UVMap")
    faces = list(bm.faces)
    n = len(faces)
    cols = max(1, math.ceil(math.sqrt(n)))
    rows = max(1, math.ceil(n / cols))
    cell_w = 1.0 / cols
    cell_h = 1.0 / rows
    pad_u = margin * cell_w * 0.5
    pad_v = margin * cell_h * 0.5
    usable_w = cell_w - 2.0 * pad_u
    usable_h = cell_h - 2.0 * pad_v
    for i, face in enumerate(faces):
        col = i % cols
        row = i // cols
        nrm = face.normal
        ax, ay, az = abs(nrm.x), abs(nrm.y), abs(nrm.z)
        coords = []
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                coords.append((co.x, co.y))
            elif ax >= ay:
                coords.append((co.y, co.z))
            else:
                coords.append((co.x, co.z))
        xs = [c[0] for c in coords]
        ys = [c[1] for c in coords]
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        dx = max(maxx - minx, 1e-8)
        dy = max(maxy - miny, 1e-8)
        origin_u = col * cell_w + pad_u
        origin_v = row * cell_h + pad_v
        for loop, (x, y) in zip(face.loops, coords):
            loop[uv].uv = (
                origin_u + (x - minx) / dx * usable_w,
                origin_v + (y - miny) / dy * usable_h,
            )


def pointed_radius(z_local):
    """The old profile: a quadratic from a 28 mm tip (``--pointed-pot``)."""
    t = max(0.0, min(1.0, z_local / POT_H))
    return (
        (1.0 - t) ** 2 * POINTED_R_BOT
        + 2.0 * t * (1.0 - t) * (R_MID * 1.32)
        + t ** 2 * R_TOP
    )


def pot_profile(pointed=False):
    """Outer and inner (z_local, r) rings of the pot wall, base to mouth.

    The inner wall is the outer offset POT_THICK along the profile's
    inward normal, so the wall keeps its thickness where it runs nearly
    flat under the belly; a horizontal offset thins it to nothing there.
    """
    if pointed:
        zs = [POT_H * i / (N_RINGS - 1) for i in range(N_RINGS)]
        outer = [(z, pointed_radius(z)) for z in zs]
        return outer, [(z, max(r - POT_THICK, 0.014)) for z, r in outer]
    outer = []
    for k in range(N_LOWER):
        th = 0.5 * math.pi * k / (N_LOWER - 1)
        sn = max(0.0, math.sin(th)) ** (2.0 / BELLY_P)
        cs = max(0.0, math.cos(th)) ** (2.0 / BELLY_P)
        outer.append((BELLY_Z * (1.0 - cs), R_BOT + (R_BELLY - R_BOT) * sn))
    n_up = N_RINGS - N_LOWER + 1
    for k in range(1, n_up):
        th = 0.5 * math.pi * k / (n_up - 1)
        outer.append((
            BELLY_Z + (POT_H - BELLY_Z) * math.sin(th),
            R_TOP + (R_BELLY - R_TOP) * math.cos(th),
        ))
    inner = []
    for i, (z, r) in enumerate(outer):
        z0, r0 = outer[max(i - 1, 0)]
        z1, r1 = outer[min(i + 1, len(outer) - 1)]
        tr, tz = r1 - r0, z1 - z0
        ln = math.hypot(tr, tz)
        inner.append((z + POT_THICK * tr / ln, r - POT_THICK * tz / ln))
    return outer, inner


def pole_feet():
    feet = []
    for i in range(3):
        ang = i * (2.0 * math.pi / 3.0) + POLE_OFFSET
        feet.append(Vector((TRIPOD_R * math.cos(ang), TRIPOD_R * math.sin(ang), 0.0)))
    return feet


def build_cauldron_mesh(
    name,
    short_legs=False,
    float_hook=False,
    pipe_ferrule=False,
    pointed_pot=False,
    edge_on_ears=False,
):
    bm = bmesh.new()
    wood_verts = []
    try:
        # Dual-wall lathe plus a rolled rim. No overlapping torus, no
        # extra bottom cylinder — those left a hole in the floor and a
        # faceted lip sitting on the mouth.
        prof_out, prof_in = pot_profile(pointed_pot)
        rim = (
            (POT_H + 0.004, R_TOP + 0.012),
            (POT_H + 0.010, R_TOP + 0.018),
            (POT_H + 0.014, R_TOP + 0.014),
            (POT_H + 0.011, R_TOP + 0.006),
        )
        outers, inners = [], []
        for (z_local, r), (zi_local, ri) in zip(prof_out, prof_in):
            z = POT_Z0 + z_local
            zi = POT_Z0 + zi_local
            oring, iring = [], []
            for i in range(N_AROUND):
                a = 2.0 * math.pi * i / N_AROUND
                oring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
                iring.append(bm.verts.new((ri * math.cos(a), ri * math.sin(a), zi)))
            outers.append(oring)
            inners.append(iring)
        for z_off, r in rim:
            z = POT_Z0 + z_off
            ri = max(r - POT_THICK, 0.014)
            oring, iring = [], []
            for i in range(N_AROUND):
                a = 2.0 * math.pi * i / N_AROUND
                oring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
                iring.append(bm.verts.new((ri * math.cos(a), ri * math.sin(a), z)))
            outers.append(oring)
            inners.append(iring)
        for k in range(len(outers) - 1):
            for i in range(N_AROUND):
                j = (i + 1) % N_AROUND
                fo = bm.faces.new(
                    (outers[k][i], outers[k + 1][i], outers[k + 1][j], outers[k][j])
                )
                fo.material_index = METAL_IDX
                fi = bm.faces.new(
                    (inners[k][j], inners[k + 1][j], inners[k + 1][i], inners[k][i])
                )
                fi.material_index = METAL_IDX
        for i in range(N_AROUND):
            j = (i + 1) % N_AROUND
            lip = bm.faces.new(
                (outers[-1][i], outers[-1][j], inners[-1][j], inners[-1][i])
            )
            lip.material_index = METAL_IDX
        oc = bm.verts.new((0.0, 0.0, POT_Z0))
        ic = bm.verts.new((0.0, 0.0, POT_Z0 + POT_THICK))
        for i in range(N_AROUND):
            j = (i + 1) % N_AROUND
            bot = bm.faces.new((oc, outers[0][j], outers[0][i]))
            bot.material_index = METAL_IDX
            ibot = bm.faces.new((ic, inners[0][i], inners[0][j]))
            ibot.material_index = METAL_IDX

        mouth_z = POT_Z0 + POT_H
        # Flat rings (hole along Z): the bail is vertical where it passes
        # the ear, so it threads the hole. The old rings were stood up in
        # the bail's own XZ plane, so the bail ran through the ring's tube;
        # --edge-on-ears restores them at the old position.
        if edge_on_ears:
            ear_x = R_TOP + 0.008
            ear_euler = (math.pi / 2.0, 0.0, 0.0)
        else:
            ear_x = R_TOP + RIM_OUT + EAR_MAJOR + EAR_MINOR - EAR_BITE
            ear_euler = (0.0, 0.0, 0.0)
        ear_z = mouth_z + 0.002
        for sign in (-1.0, 1.0):
            add_torus(
                bm,
                (sign * ear_x, 0.0, ear_z),
                EAR_MAJOR,
                EAR_MINOR,
                14,
                6,
                METAL_IDX,
                euler=ear_euler,
            )
        # Semicircle through the ear holes. Past each ear the curve is
        # mirrored about the ear, so the ends hook outward and down instead
        # of hanging into the pot's mouth.
        t0 = -0.42
        t1 = math.pi + 0.42
        bail_pts = []
        for i in range(BAIL_SEGS + 1):
            t = t0 + (t1 - t0) * i / BAIL_SEGS
            x = ear_x * math.cos(t)
            if t < 0.0:
                x = 2.0 * ear_x - x
            elif t > math.pi:
                x = -2.0 * ear_x - x
            bail_pts.append((x, 0.0, ear_z + ear_x * math.sin(t)))
        add_pipe_curve(bm, bail_pts, BAIL_R, BAIL_PIPE, METAL_IDX)
        bail_peak = Vector(bail_pts[len(bail_pts) // 2])
        # Lifted 6 cm, not 8: a higher ring crowds the chain until links of
        # one orientation overlap in plane and hygiene (15) steals the fail.
        hook_z = bail_peak.z + (0.06 if float_hook else 0.0)
        add_torus(
            bm,
            (0.0, 0.0, hook_z),
            BAIL_R + HOOK_R * 0.85,
            HOOK_R,
            12,
            6,
            METAL_IDX,
            euler=(0.0, math.radians(90.0), 0.0),
        )
        crown_z0 = APEX_Z - CROWN_H
        # A short chain of round links from the hook ring up into the iron
        # head, each link turned 90 degrees from the last so they read as
        # interlocked; replaces the bare rod the pot used to hang from.
        hook_major = BAIL_R + HOOK_R * 0.85
        z_lo = hook_z + hook_major + CHAIN_R - 2.0 * CHAIN_r
        z_hi = crown_z0 + 0.006 - CHAIN_R
        pitch = (z_hi - z_lo) / (CHAIN_LINKS - 1)
        for k in range(CHAIN_LINKS):
            euler = (math.pi / 2.0, 0.0, 0.0) if k % 2 == 0 else (0.0, math.pi / 2.0, 0.0)
            add_torus(
                bm, (0.0, 0.0, z_lo + k * pitch), CHAIN_R, CHAIN_r,
                8, 4, METAL_IDX, euler=euler,
            )

        # Forged iron tripod head: a collar the three poles seat into, with
        # a flared skirt and a domed cap, instead of a turned wooden ball.
        lathe_z(
            bm,
            (
                (0.000, 0.034),
                (0.014, 0.045),
                (0.050, 0.040),
                (CROWN_H, 0.022),
            ),
            16,
            METAL_IDX,
            z0=crown_z0,
        )
        # Casting band: the raised seam a sand-cast pot carries at its belly.
        add_torus(
            bm, (0.0, 0.0, POT_Z0 + BELLY_Z), R_BELLY + 0.001, BAND_r,
            N_AROUND - 6, 3, METAL_IDX,
        )
        # Three stub feet under the base, splayed slightly outward.
        for i in range(3):
            ang = i * (2.0 * math.pi / 3.0) + POLE_OFFSET + math.pi / 3.0
            top = Vector((FOOT_RAD * math.cos(ang), FOOT_RAD * math.sin(ang), POT_Z0 + 0.006))
            bot = Vector((
                (FOOT_RAD + 0.008) * math.cos(ang),
                (FOOT_RAD + 0.008) * math.sin(ang),
                POT_Z0 - FOOT_H,
            ))
            lathe_axis(bm, top, bot, ((0.0, 0.013), (1.0, 0.008)), 6, METAL_IDX)
        feet = pole_feet()
        ferrule_z0 = 0.05 if short_legs else 0.0
        if short_legs:
            geo = bmesh.ops.create_cube(bm, size=1.0)
            for v in geo["verts"]:
                v.co.x *= 0.024
                v.co.y *= 0.024
                v.co.z *= 0.006
                v.co.z += 0.003
            for f in {f for v in geo["verts"] for f in v.link_faces}:
                f.material_index = METAL_IDX
        for foot in feet:
            ang = math.atan2(foot.y, foot.x)
            top = Vector((
                INSERT_R * math.cos(ang),
                INSERT_R * math.sin(ang),
                APEX_Z - 0.030,
            ))
            origin = Vector((foot.x, foot.y, ferrule_z0))
            tangent = (top - origin).normalized()
            r_in = POLE_R_FOOT + 0.002
            r_out = r_in + FERRULE_T
            lean = math.sqrt(max(0.0, 1.0 - tangent.z * tangent.z))
            shifted = origin + tangent * ((r_out * lean) / max(tangent.z, 0.25))
            add_cup_along(
                bm, origin, tangent, r_in, r_out, FERRULE_H,
                FERRULE_SEGS, METAL_IDX,
            )
            # Same shoe either way so AABB/zmin stay put. --pipe-ferrule
            # starts the pole above the well; ferrule_bite only samples
            # wood inside the cup's own axis span, so a hovering pole
            # cannot fake a seat.
            seat = FERRULE_H + 0.05 if pipe_ferrule else (FERRULE_FLOOR + 0.002)
            bot = shifted + tangent * seat
            lathe_axis(
                bm, bot, top,
                ((0.0, POLE_R_FOOT), (1.0, POLE_R_TOP)),
                POLE_SEGS, WOOD_IDX,
            )

        pack_uvs(bm)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        for face in bm.faces:
            face.smooth = True
        for edge in bm.edges:
            edge.smooth = True
            if edge.is_manifold and len(edge.link_faces) == 2:
                if edge.calc_face_angle() > math.radians(55.0):
                    edge.smooth = False
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        me.update()
    finally:
        bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj


def principled(name, color, metallic, roughness, noise_scale=0.0, wear=None):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if noise_scale > 0.0 and wear is not None:
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = noise_scale
        tex.inputs["Detail"].default_value = 8.0
        tex.inputs["Roughness"].default_value = 0.55
        # Contrast ramp: raw noise sits near 0.5 everywhere, which blends the
        # wear colour in as a uniform tint; the ramp breaks it into blotches.
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.46
        ramp.color_ramp.elements[1].position = 0.64
        nt.links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs["A"].default_value = color
        mix.inputs["B"].default_value = wear
        fac = mix.inputs.get("Factor") or mix.inputs.get("Fac")
        nt.links.new(ramp.outputs["Color"], fac)
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        rmix = nt.nodes.new("ShaderNodeMix")
        rmix.data_type = "FLOAT"
        rmix.inputs["A"].default_value = roughness
        rmix.inputs["B"].default_value = min(1.0, roughness + 0.25)
        rfac = rmix.inputs.get("Factor") or rmix.inputs.get("Fac")
        nt.links.new(ramp.outputs["Color"], rfac)
        nt.links.new(rmix.outputs["Result"], bsdf.inputs["Roughness"])
        # Fine pitting from a second, smaller noise: the sand-cast surface.
        pit = nt.nodes.new("ShaderNodeTexNoise")
        pit.inputs["Scale"].default_value = noise_scale * 9.0
        pit.inputs["Detail"].default_value = 4.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.18
        bump.inputs["Distance"].default_value = 0.002
        nt.links.new(pit.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _long_axis(pts):
    """Principal axis of a point set, by power iteration on its covariance."""
    c = sum(pts, Vector()) / len(pts)
    cov = [[0.0] * 3 for _ in range(3)]
    for p in pts:
        d = p - c
        for i in range(3):
            for j in range(3):
                cov[i][j] += d[i] * d[j]
    v = Vector((1.0, 0.3, 0.1))
    for _ in range(30):
        w = Vector([sum(cov[i][j] * v[j] for j in range(3)) for i in range(3)])
        if w.length < 1e-12:
            break
        v = w.normalized()
    return v


def paint_planks(me):
    """Per-shell ``PlankTone`` and ``GrainDir`` face attributes for the wood shader.

    Every pole and the crown is its own shell, so each gets one tone and
    grain running along its own long axis (along each pole).
    """
    tone = [0.5] * len(me.polygons)
    grain = [(0.0, 0.0, 1.0)] * len(me.polygons)
    owner = {}
    rng = random.Random(TONE_SEED)
    for g in shells(me):
        pts = [me.vertices[i].co.copy() for i in g]
        d = _long_axis(pts) if len(pts) > 2 else Vector((0.0, 0.0, 1.0))
        t = 0.5 + rng.uniform(-PLANK_TONE_JITTER, PLANK_TONE_JITTER)
        for i in g:
            owner[i] = (t, tuple(d))
    for poly in me.polygons:
        t, d = owner[poly.vertices[0]]
        tone[poly.index] = t
        grain[poly.index] = d
    a = me.attributes.new("PlankTone", "FLOAT", "FACE")
    a.data.foreach_set("value", tone)
    b = me.attributes.new("GrainDir", "FLOAT_VECTOR", "FACE")
    b.data.foreach_set("vector", [c for v in grain for c in v])


def _sock(sockets, identifier):
    """A Mix-node socket by identifier; its A/B/Result names repeat per type."""
    return next(sk for sk in sockets if sk.identifier == identifier)


def wood_material(name):
    """Grain along each pole (``GrainDir``), tone per pole (``PlankTone``)."""
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    gdir = nt.nodes.new("ShaderNodeAttribute")
    gdir.attribute_name = "GrainDir"
    tone = nt.nodes.new("ShaderNodeAttribute")
    tone.attribute_name = "PlankTone"
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(coord.outputs["Object"], dot.inputs[0])
    nt.links.new(gdir.outputs["Vector"], dot.inputs[1])
    squash = nt.nodes.new("ShaderNodeMath")
    squash.operation = "MULTIPLY"
    squash.inputs[1].default_value = 0.94
    nt.links.new(dot.outputs["Value"], squash.inputs[0])
    along = nt.nodes.new("ShaderNodeVectorMath")
    along.operation = "SCALE"
    nt.links.new(gdir.outputs["Vector"], along.inputs[0])
    nt.links.new(squash.outputs["Value"], along.inputs["Scale"])
    grain_co = nt.nodes.new("ShaderNodeVectorMath")
    grain_co.operation = "SUBTRACT"
    nt.links.new(coord.outputs["Object"], grain_co.inputs[0])
    nt.links.new(along.outputs["Vector"], grain_co.inputs[1])
    shift = nt.nodes.new("ShaderNodeVectorMath")
    shift.operation = "ADD"
    nt.links.new(grain_co.outputs["Vector"], shift.inputs[0])
    nt.links.new(tone.outputs["Fac"], shift.inputs[1])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = WOOD_GRAIN_SCALE
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(shift.outputs["Vector"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (0.12, 0.052, 0.018, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.38, 0.18, 0.065, 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    gain = nt.nodes.new("ShaderNodeMath")
    gain.operation = "MULTIPLY_ADD"
    gain.inputs[1].default_value = 1.1
    gain.inputs[2].default_value = 0.45
    nt.links.new(tone.outputs["Fac"], gain.inputs[0])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    _sock(mix.inputs, "Factor_Float").default_value = 1.0
    nt.links.new(ramp.outputs["Color"], _sock(mix.inputs, "A_Color"))
    nt.links.new(gain.outputs["Value"], _sock(mix.inputs, "B_Color"))
    nt.links.new(_sock(mix.outputs, "Result_Color"), bsdf.inputs["Base Color"])
    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.72
    rough.inputs["To Max"].default_value = 0.52
    nt.links.new(noise.outputs["Fac"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])
    return mat


def cauldron_materials():
    """(wood, iron): shared by the check, the render and inspection.

    Cast iron is near-black and rough, with rust in the pores, not the
    satin grey metal the pot first shipped with.
    """
    wood = wood_material("TripodWood")
    metal = principled(
        "CauldronIron", (0.105, 0.100, 0.095, 1.0), 0.75, 0.48,
        noise_scale=14.0, wear=(0.20, 0.085, 0.035, 1.0),
    )
    return wood, metal


def assign_slots(obj, wood, metal):
    mats = obj.data.materials
    wanted = (wood, metal)
    for i, mat in enumerate(wanted):
        if i < len(mats):
            mats[i] = mat
        else:
            mats.append(mat)


def world_bbox(obj):
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    zs = [c.z for c in corners]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def pot_tripod_clearance(mesh):
    feet = pole_feet()
    apex = Vector((0.0, 0.0, APEX_Z))
    z0 = POT_Z0 - 0.02
    z1 = POT_Z0 + POT_H + 0.03
    min_c = None
    for v in mesh.vertices:
        p = Vector(v.co)
        if p.z < z0 or p.z > z1:
            continue
        if math.hypot(p.x, p.y) < 0.06:
            continue
        nearest = None
        on_pole = False
        for foot in feet:
            ab = apex - foot
            denom = ab.length_squared
            if denom < 1e-12:
                continue
            t = max(0.0, min(1.0, (p - foot).dot(ab) / denom))
            axis = (p - (foot + t * ab)).length
            rad = POLE_R_FOOT * (1.0 - t) + POLE_R_TOP * t
            gap = axis - rad
            if axis < rad + 0.006:
                on_pole = True
                break
            if nearest is None or gap < nearest:
                nearest = gap
        if on_pole or nearest is None:
            continue
        if min_c is None or nearest < min_c:
            min_c = nearest
    return min_c if min_c is not None else -1.0


def uv_stats(mesh):
    uv = mesh.uv_layers.active
    if uv is None:
        return 0.0, 0.0, 1.0, 1.0, 0, 1.0
    data = uv.data
    us = [loop.uv[0] for loop in data]
    vs = [loop.uv[1] for loop in data]
    aabbs = []
    for poly in mesh.polygons:
        pu = [data[i].uv[0] for i in poly.loop_indices]
        pv = [data[i].uv[1] for i in poly.loop_indices]
        aabbs.append((min(pu), min(pv), max(pu), max(pv)))
    overlap = 0.0
    for i in range(len(aabbs)):
        a = aabbs[i]
        for j in range(i + 1, len(aabbs)):
            b = aabbs[j]
            x0 = max(a[0], b[0])
            y0 = max(a[1], b[1])
            x1 = min(a[2], b[2])
            y1 = min(a[3], b[3])
            overlap += max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return min(us), min(vs), max(us), max(vs), overlap, len(aabbs)


def face_area(me, poly):
    idxs = poly.vertices
    if len(idxs) < 3:
        return 0.0
    v0 = me.vertices[idxs[0]].co
    area = 0.0
    for i in range(1, len(idxs) - 1):
        vs = (me.vertices[idxs[i]].co, me.vertices[idxs[i + 1]].co)
        area += (vs[0] - v0).cross(vs[1] - v0).length * 0.5
    return area


def hygiene_audit(me):
    nv, ne, nf = len(me.vertices), len(me.edges), len(me.polygons)
    ngons = sum(1 for p in me.polygons if len(p.vertices) > 4)
    zero_area = sum(1 for p in me.polygons if face_area(me, p) <= AREA_EPS)
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        loose_v = sum(1 for v in bm.verts if len(v.link_edges) == 0)
        loose_e = sum(1 for e in bm.edges if len(e.link_faces) == 0)
        nonman = sum(1 for e in bm.edges if not e.is_manifold)
        ret = bmesh.ops.find_doubles(bm, verts=list(bm.verts), dist=DOUBLES_EPS)
        doubles = len(ret.get("targetmap") or {})
    finally:
        bm.free()
    return {
        "nv": nv, "ne": ne, "nf": nf, "ngons": ngons,
        "loose_v": loose_v, "loose_e": loose_e, "nonman": nonman,
        "zero_area": zero_area, "doubles": doubles, "euler": nv - ne + nf,
    }


def zfight_pairs(me):
    """Coplanar face pairs from *different shells* — the z-fighting budget.

    Cross-shell, not merely share-no-vertex: two quads on one flat face of
    a chamfered box share no vertex and are coplanar by construction.
    Z-fighting is two separate bodies landing on one plane. Combinatorics
    and constants copied from showcase/hay-bale (do not import across
    pieces); candidate pairs come from a KD-tree range query at
    COPLANAR_CENTRE_MAX.
    """
    owner = {}
    for si, g in enumerate(shells(me)):
        for vi in g:
            owner[vi] = si
    faces = [(p.normal.copy(), p.center.copy(), owner.get(p.vertices[0], -1))
             for p in me.polygons]
    kd = KDTree(len(faces))
    for i, (_n, c, _s) in enumerate(faces):
        kd.insert(c, i)
    kd.balance()
    hits = 0
    for i, (ni, ci, si) in enumerate(faces):
        for _co, j, _d in kd.find_range(ci, COPLANAR_CENTRE_MAX):
            if j <= i:
                continue
            nj, cj, sj = faces[j]
            if si == sj:
                continue
            if abs(abs(ni.dot(nj)) - 1.0) > COPLANAR_NORMAL_EPS:
                continue
            if abs(ni.dot(cj - ci)) > COPLANAR_PLANE_EPS:
                continue
            hits += 1
    return hits


def shells(me):
    neighbors = [[] for _ in range(len(me.vertices))]
    for edge in me.edges:
        a, b = edge.vertices
        neighbors[a].append(b)
        neighbors[b].append(a)
    seen = [False] * len(me.vertices)
    groups = []
    for start in range(len(me.vertices)):
        if seen[start]:
            continue
        seen[start] = True
        stack = [start]
        group = []
        while stack:
            current = stack.pop()
            group.append(current)
            for nxt in neighbors[current]:
                if not seen[nxt]:
                    seen[nxt] = True
                    stack.append(nxt)
        groups.append(group)
    return groups


def shell_aabb(me, group):
    pts = [me.vertices[i].co for i in group]
    return (
        min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts),
        max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts),
    )


def mat_of(me, group):
    member = set(group)
    for p in me.polygons:
        if all(i in member for i in p.vertices):
            return p.material_index
    return None


def support_audit(me):
    groups = shells(me)
    cups = []
    for g in groups:
        if mat_of(me, g) != METAL_IDX:
            continue
        a = shell_aabb(me, g)
        dx, dy, dz = a[3] - a[0], a[4] - a[1], a[5] - a[2]
        if a[5] < 0.14 and dx > 0.03 and dy > 0.03 and dz < 0.12:
            cups.append(a)
    cup_z = min((a[2] for a in cups), default=99.0)
    return {"cups": len(cups), "cup_z": cup_z}


def pot_form(me):
    """Base radius and belly height of the pot, from its outer wall.

    The pot is the tallest wide iron shell. Its base radius is the widest
    vertex on the lowest ring (the base centre excluded); the belly is
    where the wall is widest, as a fraction of the pot's height. A pot
    that runs to a point has a base of a few millimetres.
    """
    best, best_r = None, -1.0
    for g in shells(me):
        if mat_of(me, g) != METAL_IDX:
            continue
        a = shell_aabb(me, g)
        r = 0.25 * ((a[3] - a[0]) + (a[4] - a[1]))
        if a[5] - a[2] > 0.20 and r > best_r:
            best, best_r = (g, a), r
    if best is None:
        return 0.0, 1.0
    g, a = best
    z0 = a[2]
    base = max(
        (math.hypot(me.vertices[i].co.x, me.vertices[i].co.y) for i in g
         if me.vertices[i].co.z < z0 + 1e-4),
        default=0.0,
    )
    widest = max(g, key=lambda i: math.hypot(me.vertices[i].co.x, me.vertices[i].co.y))
    belly = (me.vertices[widest].co.z - z0) / max(POT_H, 1e-6)
    return base, belly


def ear_threading(me):
    """How the bail passes the two ear rings.

    The ear rings are the two small iron shells level with the mouth;
    the bail is the iron shell spanning the pot. A ring vertex inside
    the bail (by the nearest face's normal) is bail running through the
    ring's tube; the bail must also come within the ring's hole of its
    centre. Returns (rings, ring verts inside the bail, worst centre gap).
    """
    rings, bail = [], None
    mouth = POT_Z0 + POT_H
    for g in shells(me):
        if mat_of(me, g) != METAL_IDX:
            continue
        a = shell_aabb(me, g)
        dx, dy, dz = a[3] - a[0], a[4] - a[1], a[5] - a[2]
        if max(dx, dy, dz) < 0.06 and abs(0.5 * (a[2] + a[5]) - mouth) < 0.03:
            rings.append(g)
        elif dx > 0.25 and dy < 0.05 and a[2] > POT_Z0:
            bail = g
    if bail is None or len(rings) != 2:
        return len(rings), 99, 99.0
    bm_b = bmesh.new()
    try:
        bm_b.from_mesh(me)
        keep = set(bail)
        drop = [f for f in bm_b.faces if not all(v.index in keep for v in f.verts)]
        if drop:
            bmesh.ops.delete(bm_b, geom=drop, context="FACES")
        bm_b.normal_update()
        tree = BVHTree.FromBMesh(bm_b)
        inside, worst = 0, 0.0
        for g in rings:
            c = Vector()
            for i in g:
                c += me.vertices[i].co
            c /= len(g)
            for i in g:
                p = me.vertices[i].co
                loc, nrm, _idx, _d = tree.find_nearest(p)
                if loc is not None and nrm.dot(p - loc) < 0.0:
                    inside += 1
            loc, _n, _i, d = tree.find_nearest(c)
            worst = max(worst, d if loc is not None else 99.0)
        return len(rings), inside, worst
    finally:
        bm_b.free()


def pot_audit(me):
    groups = shells(me)
    best = None
    best_r = -1.0
    for g in groups:
        if mat_of(me, g) != METAL_IDX:
            continue
        a = shell_aabb(me, g)
        dx, dy, dz = a[3] - a[0], a[4] - a[1], a[5] - a[2]
        r = 0.5 * 0.5 * (dx + dy)
        if dz > 0.20 and r > best_r:
            best_r = r
            best = a
    if best is None:
        return {"dia": 0.0, "height": 0.0}
    return {
        "dia": 0.5 * ((best[3] - best[0]) + (best[4] - best[1])),
        "height": best[5] - best[2],
    }


def hook_bail_join(me):
    """Worst gap from the compact hook ring to the bail pipe."""
    groups = shells(me)
    hooks, bails = [], []
    for g in groups:
        if mat_of(me, g) != METAL_IDX:
            continue
        a = shell_aabb(me, g)
        dx, dy, dz = a[3] - a[0], a[4] - a[1], a[5] - a[2]
        cz = 0.5 * (a[2] + a[5])
        if cz > 0.55 and max(dx, dy, dz) < 0.08:
            hooks.append((a[2], g))
        elif dz > 0.12 and a[2] > 0.35 and max(dx, dy) > 0.20:
            bails.append(g)
    if not hooks or not bails:
        return 99.0
    # The chain above is small iron shells too; the hook is the lowest one,
    # the ring that carries the bail. Each chain link only meets its
    # neighbours, so testing them against the bail would measure nothing.
    hooks = [min(hooks, key=lambda t: t[0])[1]]
    bm_b = bmesh.new()
    try:
        bm_b.from_mesh(me)
        keep = set()
        for g in bails:
            keep.update(g)
        drop = [
            f for f in bm_b.faces
            if not all(v.index in keep for v in f.verts)
        ]
        if drop:
            bmesh.ops.delete(bm_b, geom=drop, context="FACES")
        if not bm_b.faces:
            return 99.0
        tree = BVHTree.FromBMesh(bm_b)
        worst = 0.0
        for g in hooks:
            bm_h = bmesh.new()
            try:
                bm_h.from_mesh(me)
                member = set(g)
                drop_h = [
                    f for f in bm_h.faces
                    if not all(v.index in member for v in f.verts)
                ]
                if drop_h:
                    bmesh.ops.delete(bm_h, geom=drop_h, context="FACES")
                if not bm_h.faces:
                    worst = max(worst, 99.0)
                    continue
                tree_h = BVHTree.FromBMesh(bm_h)
                if tree.overlap(tree_h):
                    continue
                best = 99.0
                for i in g:
                    hit = tree.find_nearest(me.vertices[i].co)
                    if hit[0] is None:
                        continue
                    best = min(best, hit[3])
                if best > worst:
                    worst = best
            finally:
                bm_h.free()
        return worst
    finally:
        bm_b.free()


def ferrule_bite(me):
    """Pole radius minus cup inner wall, in the pole's own frame.

    World-XY distance lies about a leaning pole that is coaxial with its
    shoe: the foot sits on the axis while the rim is offset in XY, so a
    vertical-bucket metric reports a false gap. Measure radial distance
    from the pole axis instead.
    """
    groups = shells(me)
    cups, woods = [], []
    for g in groups:
        a = shell_aabb(me, g)
        if mat_of(me, g) == METAL_IDX and a[5] < 0.12 and (a[5] - a[2]) < 0.10:
            cups.append(g)
        elif mat_of(me, g) == WOOD_IDX and a[2] < 0.12 and (a[5] - a[2]) > 0.15:
            woods.append(g)
    if not cups or not woods:
        return 0.0
    feet = pole_feet()
    apex = Vector((0.0, 0.0, APEX_Z))
    wood_pts = [me.vertices[i].co.copy() for g in woods for i in g]
    bites = []
    for g in cups:
        pts = [me.vertices[i].co.copy() for i in g]
        centroid = sum(pts, Vector((0.0, 0.0, 0.0))) / len(pts)
        foot = min(feet, key=lambda f: (f - centroid).length)
        axis = apex - foot
        if axis.length < 1e-8:
            continue
        axis.normalize()

        def rad(p):
            return (p - foot).cross(axis).length

        wall = [rad(p) for p in pts if rad(p) > 0.010]
        if not wall:
            continue
        r_in = min(wall)
        span = [(p - foot).dot(axis) for p in pts]
        t0, t1 = min(span), max(span)
        near = [
            p for p in wood_pts
            if rad(p) > 0.010
            and (p - centroid).length < 0.10
            and (t0 - 0.002) <= (p - foot).dot(axis) <= (t1 + 0.002)
        ]
        if not near:
            continue
        r_wood = min(rad(p) for p in near)
        bites.append(r_wood - r_in)
    if not bites:
        return 0.05
    return min(bites)


def add_stray_vert(me):
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        bm.verts.new((0.0, 0.0, APEX_Z))
        bm.to_mesh(me)
        me.update()
    finally:
        bm.free()


def make_lod(obj, name, ratio, skip_decimate):
    mesh = obj.data.copy()
    lod = bpy.data.objects.new(name, mesh)
    lod.matrix_world = obj.matrix_world.copy()
    bpy.context.scene.collection.objects.link(lod)
    if not skip_decimate and 0.0 < ratio < 1.0:
        mod = lod.modifiers.new("DecimateBudget", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
    return lod


def convex_hull_collider(obj, name):
    # bmesh.ops.convex_hull can list the same element in geom_interior and
    # geom_unused; once deleted it is invalid and a second delete raises
    # ReferenceError. Filter on is_valid before each delete.
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        # Hull the points, not the surface: convex_hull keeps source faces
        # lying on the hull, which made colliders non-manifold (#386).
        for edge in list(bm.edges):
            bm.edges.remove(edge)
        result = bmesh.ops.convex_hull(bm, input=list(bm.verts))
        interior = [g for g in result.get("geom_interior") or [] if g.is_valid]
        if interior:
            bmesh.ops.delete(bm, geom=interior, context="VERTS")
        unused = [g for g in result.get("geom_unused") or [] if g.is_valid]
        if unused:
            bmesh.ops.delete(bm, geom=unused, context="VERTS")
        loose = [v for v in bm.verts if v.is_valid and not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()
    collider = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(collider)
    collider.matrix_world = obj.matrix_world.copy()
    return collider


def setup_bake_image(obj, target_mat, size=BAKE_RES):
    if not obj.data.uv_layers:
        return None, None
    img = bpy.data.images.new("CauldronNrm", size, size, alpha=True, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    nodes = target_mat.node_tree.nodes
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = img
    nodes.active = tex
    tex.select = True
    obj.active_material_index = WOOD_IDX
    return img, tex


def bake_normal(high, low):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)
    high.select_set(True)
    low.select_set(True)
    bpy.context.view_layer.objects.active = low
    return bpy.ops.object.bake(
        type="NORMAL",
        use_selected_to_active=True,
        cage_extrusion=CAGE_EXTRUSION,
        use_cage=False,
        normal_space="TANGENT",
        margin=4,
        margin_type="ADJACENT_FACES",
        use_clear=True,
        target="IMAGE_TEXTURES",
    )


def export_unity(path, objects):
    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.export_scene.gltf(filepath=path, use_selection=True, export_yup=True,
                              export_apply=True, export_draco_mesh_compression_enable=False,
                              export_animations=False)


def check(
    skip_decimate,
    lift_z=False,
    stray_vert=False,
    short_legs=False,
    float_hook=False,
    pipe_ferrule=False,
    pointed_pot=False,
    edge_on_ears=False,
):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    flags = dict(
        short_legs=short_legs,
        float_hook=float_hook,
        pipe_ferrule=pipe_ferrule,
        pointed_pot=pointed_pot,
        edge_on_ears=edge_on_ears,
    )
    low = build_cauldron_mesh("CauldronLow", **flags)
    high = build_cauldron_mesh("CauldronHigh", **flags)
    wood, metal = cauldron_materials()
    paint_planks(low.data)
    paint_planks(high.data)
    assign_slots(low, wood, metal)
    assign_slots(high, wood, metal)
    if stray_vert:
        add_stray_vert(low.data)
    if lift_z:
        _co = [0.0] * (len(low.data.vertices) * 3)
        low.data.vertices.foreach_get("co", _co)
        _co[2::3] = [z + LIFT_Z for z in _co[2::3]]
        low.data.vertices.foreach_set("co", _co)
        low.data.update()
        bpy.context.view_layer.update()

    if low.data is None or len(low.data.polygons) < 6:
        return fail("cauldron mesh did not build", 3), None, None, None, None, None

    base_tris = triangle_count(low.data)
    mats = [s for s in low.data.materials if s is not None]
    nmat = len(mats)
    distinct_mats = len({id(s) for s in mats})
    idx_counts = {}
    for poly in low.data.polygons:
        idx_counts[poly.material_index] = idx_counts.get(poly.material_index, 0) + 1
    print(f"measured mat_index_counts={idx_counts}")
    u0, v0, u1, v1, overlap, nfaces = uv_stats(low.data)
    bb = world_bbox(low)
    size_x = bb[3] - bb[0]
    size_y = bb[4] - bb[1]
    size_z = bb[5] - bb[2]
    clearance = pot_tripod_clearance(low.data)
    print(f"measured pot_tripod_clearance={clearance:.4f}")
    if clearance < POT_LEG_CLEARANCE_MIN:
        return fail(
            f"pot clips tripod clearance {clearance:.4f} "
            f"< {POT_LEG_CLEARANCE_MIN}",
            3,
        ), None, None, None, None, None

    img, tex = setup_bake_image(low, wood)
    if img is None:
        return fail("cauldron has no UV layer", 3), None, None, None, None, None
    bake_result = bake_normal(high, low)

    lod1 = make_lod(low, "CauldronLOD1", LOD1_TARGET, skip_decimate)
    lod2 = make_lod(low, "CauldronLOD2", LOD2_TARGET, skip_decimate)
    bpy.context.view_layer.update()
    lod1_tris = evaluated_triangle_count(lod1)
    lod2_tris = evaluated_triangle_count(lod2)
    r1 = lod1_tris / base_tris if base_tris else 0.0
    r2 = lod2_tris / base_tris if base_tris else 0.0

    collider_src = build_cauldron_mesh("CauldronColSrc", **flags)
    collider = convex_hull_collider(collider_src, "CauldronCollider")
    bpy.data.objects.remove(collider_src, do_unlink=True)
    col_tris = triangle_count(collider.data)

    export_path = os.path.join(
        tempfile.gettempdir(),
        f"bdt_iron_cauldron_{os.getpid()}.glb",
    )
    if os.path.exists(export_path):
        os.remove(export_path)
    export_unity(export_path, [low, collider])
    export_size = os.path.getsize(export_path) if os.path.isfile(export_path) else 0
    # Blender points TMPDIR at the working directory, so the export must not
    # outlive the measurement.
    if os.path.exists(export_path):
        os.remove(export_path)

    hyg = hygiene_audit(low.data)
    zf = zfight_pairs(low.data)
    sup = support_audit(low.data)
    pot = pot_audit(low.data)
    hj = hook_bail_join(low.data)
    bite = ferrule_bite(low.data)
    base_r, belly = pot_form(low.data)
    n_ears, ear_in, ear_gap = ear_threading(low.data)

    print(f"blender={tuple(bpy.app.version)} skip_decimate={skip_decimate}")
    print(
        f"measured base_tris={base_tris} lod1_tris={lod1_tris} "
        f"lod2_tris={lod2_tris} r1={r1:.4f} r2={r2:.4f}"
    )
    print(
        f"measured nmat={nmat} uv=({u0:.4f},{v0:.4f})-({u1:.4f},{v1:.4f}) "
        f"overlap={overlap:.6f} nfaces={nfaces}"
    )
    print(
        f"measured bbox=({size_x:.4f},{size_y:.4f},{size_z:.4f}) "
        f"outer={OUTER_SIZE} zmin={bb[2]:.4f}"
    )
    print(
        f"measured collider_tris={col_tris} bake={bake_result} "
        f"bake_has_data={img.has_data} export_bytes={export_size}"
    )
    print(
        f"measured hygiene loose_v={hyg['loose_v']} loose_e={hyg['loose_e']} "
        f"nonman={hyg['nonman']} zero_area={hyg['zero_area']} "
        f"doubles={hyg['doubles']} ngons={hyg['ngons']} zfight={zf}"
    )
    print(
        f"measured supports cups={sup['cups']} cup_z={sup['cup_z']:.5f} "
        f"pot_dia={pot['dia']:.4f} pot_h={pot['height']:.4f} "
        f"hook_join={hj:.5f} ferrule_bite={bite:.5f}"
    )
    print(f"measured pot_base_r={base_r:.4f} belly_at={belly:.3f}")
    print(f"measured ears={n_ears} ring_verts_in_bail={ear_in} ear_centre_gap={ear_gap:.5f}")

    if not (BASE_TRIS_MIN <= base_tris <= BASE_TRIS_MAX):
        return fail(
            f"base tris {base_tris} not in [{BASE_TRIS_MIN}, {BASE_TRIS_MAX}]",
            4,
        ), None, None, None, None, None
    if nmat != MATERIAL_COUNT or distinct_mats != MATERIAL_COUNT:
        return fail(
            f"material slots {nmat} distinct {distinct_mats} != {MATERIAL_COUNT}",
            5,
        ), None, None, None, None, None
    if idx_counts.get(METAL_IDX, 0) < METAL_FACES_MIN:
        return fail(
            f"metal faces {idx_counts.get(METAL_IDX, 0)} < {METAL_FACES_MIN}",
            5,
        ), None, None, None, None, None
    if idx_counts.get(WOOD_IDX, 0) < WOOD_FACES_MIN:
        return fail(
            f"wood faces {idx_counts.get(WOOD_IDX, 0)} < {WOOD_FACES_MIN}",
            5,
        ), None, None, None, None, None
    if u0 < -UV_EPS or v0 < -UV_EPS or u1 > 1.0 + UV_EPS or v1 > 1.0 + UV_EPS:
        return fail(
            f"UVs outside 0..1: ({u0:.4f},{v0:.4f})-({u1:.4f},{v1:.4f})",
            6,
        ), None, None, None, None, None
    if overlap > UV_OVERLAP_MAX:
        return fail(
            f"UV AABB overlap {overlap:.6f} > {UV_OVERLAP_MAX}",
            7,
        ), None, None, None, None, None
    if (
        abs(size_x - OUTER_SIZE[0]) > BBOX_TOL
        or abs(size_y - OUTER_SIZE[1]) > BBOX_TOL
        or abs(size_z - OUTER_SIZE[2]) > BBOX_TOL
    ):
        return fail(
            f"bbox ({size_x:.4f},{size_y:.4f},{size_z:.4f}) "
            f"off outer {OUTER_SIZE}",
            8,
        ), None, None, None, None, None
    if not (LOD1_RATIO_MIN <= r1 <= LOD1_RATIO_MAX):
        return fail(
            f"LOD1 ratio {r1:.4f} not in [{LOD1_RATIO_MIN}, {LOD1_RATIO_MAX}] "
            "(--skip-decimate is the designed fail)",
            9,
        ), None, None, None, None, None
    if not (LOD2_RATIO_MIN <= r2 <= LOD2_RATIO_MAX):
        return fail(
            f"LOD2 ratio {r2:.4f} not in [{LOD2_RATIO_MIN}, {LOD2_RATIO_MAX}]",
            9,
        ), None, None, None, None, None
    if col_tris > COLLIDER_TRIS_MAX:
        return fail(
            f"collider tris {col_tris} > {COLLIDER_TRIS_MAX}",
            11,
        ), None, None, None, None, None
    if bake_result != {"FINISHED"} or not img.has_data:
        return fail(
            f"bake failed result={bake_result} has_data={img.has_data}",
            12,
        ), None, None, None, None, None
    if export_size <= 0:
        return fail("export file missing or empty", 13), None, None, None, None, None
    if (
        hyg["loose_v"] or hyg["loose_e"] or hyg["nonman"]
        or hyg["zero_area"] or hyg["doubles"] or hyg["ngons"] or zf
    ):
        return fail(
            f"hygiene loose_v={hyg['loose_v']} loose_e={hyg['loose_e']} "
            f"nonman={hyg['nonman']} zero_area={hyg['zero_area']} "
            f"doubles={hyg['doubles']} ngons={hyg['ngons']} zfight={zf}",
            15,
        ), None, None, None, None, None
    if abs(bb[2]) > ZMIN_EPS:
        return fail(
            f"zmin {bb[2]:.6f} not within {ZMIN_EPS} of 0 "
            "(--lift-z is the designed fail)",
            16,
        ), None, None, None, None, None
    if sup["cups"] < 3 or sup["cup_z"] > FERRULE_Z_MAX:
        return fail(
            f"ferrule supports {sup['cups']} cup_z={sup['cup_z']:.5f} "
            "(--short-legs is the designed fail)",
            16,
        ), None, None, None, None, None
    if hj > HOOK_JOIN:
        return fail(
            f"hook-bail gap {hj:.5f} > {HOOK_JOIN} "
            "(--float-hook is the designed fail)",
            17,
        ), None, None, None, None, None
    if n_ears != 2 or ear_in or ear_gap > EAR_MAJOR - EAR_MINOR:
        return fail(
            f"ears {n_ears}: {ear_in} ring vertices inside the bail, bail "
            f"{ear_gap:.5f} from a ring centre (hole {EAR_MAJOR - EAR_MINOR:.4f}) "
            "(--edge-on-ears is the designed fail)",
            17,
        ), None, None, None, None, None
    if not (FERRULE_BITE_MIN <= bite <= FERRULE_BITE_MAX):
        return fail(
            f"ferrule bite {bite:.5f} not in "
            f"[{FERRULE_BITE_MIN}, {FERRULE_BITE_MAX}] "
            "(--pipe-ferrule is the designed fail)",
            18,
        ), None, None, None, None, None
    if abs(pot["dia"] - BODY_DIA) > BODY_DIA_TOL:
        return fail(
            f"pot diameter {pot['dia']:.4f} off {BODY_DIA}",
            19,
        ), None, None, None, None, None
    if abs(pot["height"] - BODY_H) > BODY_H_TOL:
        return fail(
            f"pot height {pot['height']:.4f} off {BODY_H}",
            19,
        ), None, None, None, None, None
    if base_r < POT_BASE_MIN or belly > POT_BELLY_MAX:
        return fail(
            f"pot form: base radius {base_r:.4f} < {POT_BASE_MIN} or belly at "
            f"{belly:.3f} of the height > {POT_BELLY_MAX} "
            "(--pointed-pot is the designed fail)",
            19,
        ), None, None, None, None, None
    return 0, low, high, wood, tex, collider


def wire_normal(mat, tex):
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    nrm = nt.nodes.new("ShaderNodeNormalMap")
    nrm.inputs["Strength"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], nrm.inputs["Color"])
    nt.links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])


def render_still(low, wood, tex, path, engine):
    scene = bpy.context.scene
    wire_normal(wood, tex)
    for ob in list(scene.objects):
        if ob.type == "MESH" and ob != low:
            ob.hide_render = True
            ob.hide_viewport = True

    # One leg straight behind the pot and the other two wide of it: at -28 a
    # front leg crossed the rim and hid the bail's end.
    low.rotation_euler.z = math.radians(-12.0)
    low.rotation_euler.x = math.radians(4.0)

    floor_me = bpy.data.meshes.new("Floor")
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=14.0)
        bm.to_mesh(floor_me)
    finally:
        bm.free()
    fmat = bpy.data.materials.new("Floor")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        fmat.use_nodes = True
    fb = fmat.node_tree.nodes["Principled BSDF"]
    fb.inputs["Base Color"].default_value = (0.03, 0.032, 0.037, 1.0)
    fb.inputs["Roughness"].default_value = 0.7
    floor_me.materials.append(fmat)
    floor = bpy.data.objects.new("Floor", floor_me)
    scene.collection.objects.link(floor)
    wall = bpy.data.objects.new("Wall", floor_me.copy())
    wall.location = (0.0, 8.5, 0.0)
    wall.rotation_euler = (math.radians(90), 0.0, 0.0)
    scene.collection.objects.link(wall)

    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (
        0.02, 0.021, 0.025, 1.0,
    )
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

    light("Key", (-3.6, -5.0, 5.4), 1122.0, 4.0, (1.0, 0.94, 0.86), (50, 0, -36))
    light("Fill", (5.0, -3.4, 2.4), 110.0, 8.0, (0.72, 0.82, 1.0), (62, 0, 50))
    # cool rim from behind left, so the dark edges part from the backdrop
    light("Rim", (-2.6, 3.6, 3.2), 260.0, 2.0, (0.62, 0.78, 1.0), (62, 0, 216))
    light("Wedge", (2.2, 4.0, 3.8), 600.0, 5.5, (1.0, 0.70, 0.40), (-70, 0, 198))

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (1.82, -2.50, 1.40)
    scene.collection.objects.link(cam)
    aim = bpy.data.objects.new("Aim", None)
    aim.location = (0.0, 0.0, 0.40)
    scene.collection.objects.link(aim)
    con = cam.constraints.new("TRACK_TO")
    con.target = aim
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    scene.camera = cam

    scene.render.engine = "CYCLES" if engine == "cycles" else eevee_engine_id()
    if engine == "cycles":
        scene.cycles.samples = 32
        scene.cycles.device = "CPU"
    else:
        scene.eevee.taa_render_samples = 64
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = (
        "WEBP" if path.lower().endswith(".webp") else "PNG"
    )
    if path.lower().endswith(".webp"):
        scene.render.image_settings.quality = 90
    scene.render.filepath = path
    scene.view_settings.view_transform = "Standard"

    fcode = gallery_framing.check_framing(
        scene, cam, hero=[low], elements=[low], stage=[floor, wall],
    )
    if fcode:
        return fcode
    # asset-quality floors (examples/gallery_asset_quality.py) return 11,
    # which this piece's numbering already spends; remap at the call site
    if gallery_asset_quality.check_asset_quality(scene, cam, [low], stage=[floor, wall]):
        return 20
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        return fail("render produced no file", 14)
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None)
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--skip-decimate", action="store_true")
    p.add_argument("--lift-z", action="store_true")
    p.add_argument("--stray-vert", action="store_true")
    p.add_argument("--short-legs", action="store_true")
    p.add_argument("--float-hook", action="store_true")
    p.add_argument("--pipe-ferrule", action="store_true")
    p.add_argument("--pointed-pot", action="store_true")
    p.add_argument("--edge-on-ears", action="store_true")
    args = p.parse_args(argv)

    code, low, _high, wood, tex, _col = check(
        args.skip_decimate,
        lift_z=args.lift_z,
        stray_vert=args.stray_vert,
        short_legs=args.short_legs,
        float_hook=args.float_hook,
        pipe_ferrule=args.pipe_ferrule,
        pointed_pot=args.pointed_pot,
        edge_on_ears=args.edge_on_ears,
    )
    if code:
        return code
    if args.output:
        rcode = render_still(low, wood, tex, os.path.abspath(args.output), args.engine)
        if rcode:
            return rcode
        print(f"rendered still {args.output}")
    print("iron-cauldron OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        traceback.print_exc()
        print(f"FATAL: {e}", file=sys.stderr)
        sys.exit(1)
