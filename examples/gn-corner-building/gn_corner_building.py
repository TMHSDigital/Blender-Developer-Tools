"""One Geometry Nodes tree assembles a Paris corner building from a kit of parts.

A runnable example. Fourteen parts (shop, carriage door, balcony floor, dormer,
corner dome, chimney ...) sit in a collection. The tree lays out a grid of bays
on two wings and the cut-off corner between them, and Instance on Points picks
a part for each place by its index. "Bays per Wing" and "Plain Floors" are
modifier inputs, so the same tree builds a small block or a large one. Checks,
on the evaluated instances, for three sizes:

- 4: neighbouring bays meet edge to edge all the way round, corner included;
- 3: every place holds the part an independently written plan asks for;
- 5: the number of instances follows the two inputs.

The trap: Collection Info does not hand over its children in the order they were
linked. It sorts them by name, and reads numbers inside a name as numbers, so
"Part 10" follows "Part 9" and not "Part 1". Code that takes the index from
``collection.objects`` (``--link-order``) or from Python's ``sorted``
(``--plain-sort``) puts the wrong parts on the facade and fails 3. Without Reset
Children each part also keeps the place it had in the kit: ``--keep-offsets``
fails 4, and so does ``--no-turn``, which forgets to turn the bays round the
corner.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python gn_corner_building.py --
    blender --background --python gn_corner_building.py -- --link-order   # must fail
    blender --background --python gn_corner_building.py -- --output b.png --engine cycles
"""
import argparse
import math
import os
import re
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True
import gallery_framing  # noqa: E402

# Metres, at real size. With two plain floors the cornice is at 19.6 m, under the
# 20 m that Paris allowed on a 20 m street from 1859.
BAY = 2.6
STOREY = {"ground": 4.1, "mezzanine": 2.7, "noble": 3.5, "plain": 3.2, "top": 2.9}
CUT = BAY / math.sqrt(2.0)          # the corner bay is cut across at 45 degrees
ROOF_H = 3.7
DEPTH = 9.0
DOOR_COLUMN = 1                     # counted from the far end of the left wing

# Numbered the way a person would number them: no leading zeros.
KIT = ("Part 1 Shop", "Part 2 Carriage Door", "Part 3 Cafe Corner",
       "Part 4 Mezzanine", "Part 5 Mezzanine Corner",
       "Part 6 Balcony Floor", "Part 7 Balcony Floor Corner",
       "Part 8 Plain Floor", "Part 9 Plain Floor Corner",
       "Part 10 Top Floor", "Part 11 Top Floor Corner",
       "Part 12 Dormer", "Part 13 Corner Dome", "Part 14 Chimney")
SHOP, DOOR, CAFE, MEZZ, NOBLE, PLAIN, TOP, DORMER, CHIMNEY = 0, 1, 2, 3, 5, 7, 9, 11, 13
# The order they were modelled and linked in: windows first, ground floor last.
LINKED = (7, 8, 5, 6, 9, 10, 3, 4, 11, 13, 12, 0, 2, 1)

SIZES = ((6, 1), (3, 2), (5, 4))    # (bays per wing, plain floors)
STONE, TRIM, IRON, GLASS, FRAME, ZINC, SLATE, AWNING, GOLD, PAINT, ROOM, CLOTH = range(12)
TOL = 1e-3


# --------------------------------------------------------------------------
# The kit: every part faces -Y, stands on Z = 0 and is one bay wide
# --------------------------------------------------------------------------

class Part:
    """Closed solids collected in one bmesh, bevelled as they are added."""

    def __init__(self, corner=False):
        self.bm = bmesh.new()
        self.corner = corner

    def _finish(self, faces, mat, bevel):
        if bevel:
            bmesh.ops.recalc_face_normals(self.bm, faces=faces)
            edges = {e for f in faces for e in f.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > .5}
            out = bmesh.ops.bevel(self.bm, geom=sorted(edges, key=lambda e: e.index), offset=bevel, segments=1,
                                  profile=.5, affect="EDGES", clamp_overlap=True)
            faces = {f for f in faces if f.is_valid} | set(out["faces"])
            faces |= {g for f in list(faces) for e in f.edges for g in e.link_faces}
        for f in faces:
            f.material_index = mat
            f.smooth = True

    def prism(self, poly, lo, hi, mat, bevel=.012, frame=None):
        """Extrude an (a, b) polygon from lo to hi; by default XZ along Y."""
        frame = frame or (lambda a, b, c: (a, c, b))
        rings = [[self.bm.verts.new(frame(a, b, c)) for a, b in poly] for c in (lo, hi)]
        n = len(poly)
        faces = [self.bm.faces.new(rings[0]), self.bm.faces.new(rings[1][::-1])]
        faces += [self.bm.faces.new((rings[0][i], rings[1][i], rings[1][(i + 1) % n], rings[0][(i + 1) % n]))
                  for i in range(n)]
        self._finish(faces, mat, bevel)

    def box(self, x0, x1, y0, y1, z0, z1, mat, bevel=.012):
        self.prism([(x0, z0), (x1, z0), (x1, z1), (x0, z1)], y0, y1, mat, bevel)

    def side(self, poly, x0, x1, mat, bevel=.012):
        """Extrude a (y, z) profile along X: brackets, awnings, roof slopes."""
        self.prism(poly, x0, x1, mat, bevel, lambda a, b, c: (c, a, b))

    def turn(self, c, profile, mat, segs=24, axis="Z"):
        q = {"Z": Matrix.Identity(3), "Y": Matrix.Rotation(math.pi / 2, 3, "X")}[axis]
        rings = [[self.bm.verts.new(Vector(c) + q @ Vector((r * math.cos(a), r * math.sin(a), h)))
                  for a in (i * math.tau / segs for i in range(segs))] for r, h in profile]
        faces = [self.bm.faces.new(rings[0][::-1]), self.bm.faces.new(rings[-1])]
        for a, b in zip(rings, rings[1:]):
            faces += [self.bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i])) for i in range(segs)]
        self._finish(faces, mat, 0)

    def stations(self, p):
        """Plan points at projection ``p`` in front of the wall. On the corner
        bay the outline runs on round both 22.5 degree mitres to meet the wings."""
        h = BAY / 2
        if not self.corner:
            return [(-h, -p), (h, -p)]
        s, t = math.sqrt(.5), math.tan(math.pi / 8)
        return [(-h - s * p, -s * p), (-h - t * p, -p), (h + t * p, -p), (h + s * p, -s * p)]

    def sweep(self, profile, mat):
        """Run a closed (projection, z) moulding profile across the bay."""
        rows = [self.stations(p) for p, _ in profile]
        rings = [[self.bm.verts.new((*rows[j][k], z)) for j, (_, z) in enumerate(profile)]
                 for k in range(len(rows[0]))]
        n = len(profile)
        faces = [self.bm.faces.new(rings[0]), self.bm.faces.new(rings[-1][::-1])]
        for a, b in zip(rings, rings[1:]):
            faces += [self.bm.faces.new((a[i], b[i], b[(i + 1) % n], a[(i + 1) % n])) for i in range(n)]
        self._finish(faces, mat, 0)

    def words(self, body, size, matrix, mat):
        cu = bpy.data.curves.new("Sign", "FONT")
        cu.body, cu.size, cu.extrude, cu.align_x, cu.align_y = body, size, .015, "CENTER", "CENTER"
        cu.resolution_u = 4
        ob = bpy.data.objects.new("Sign", cu)
        me = bpy.data.meshes.new_from_object(ob)
        n = len(self.bm.faces)
        me.transform(matrix)
        self.bm.from_mesh(me)
        self.bm.faces.ensure_lookup_table()
        for f in self.bm.faces[n:]:
            f.material_index = mat
        bpy.data.objects.remove(ob)
        bpy.data.curves.remove(cu)
        bpy.data.meshes.remove(me)

    def mesh(self, name):
        me = bpy.data.meshes.new(name)
        try:
            bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
            self.bm.to_mesh(me)
        finally:
            self.bm.free()
        me.set_sharp_from_angle(angle=math.radians(35))
        return me


def cornice(z, out, h):
    """A classical moulding: fillet, cove, corona, cap."""
    return [(-.05, z), (.05, z), (.08, z + .12 * h), (.45 * out, z + .42 * h), (.52 * out, z + .50 * h),
            (.90 * out, z + .52 * h), (.90 * out, z + .76 * h), (out, z + .84 * h), (out, z + h), (-.05, z + h)]


def string_course(z, out=.09, h=.16):
    return [(-.05, z), (.35 * out, z), (out, z + .4 * h), (out, z + .8 * h), (.5 * out, z + h), (-.05, z + h)]


def wall(p, z1, ox, oz0, oz1, z0=0.0):
    """Flush wall round one opening. The outer faces meet the next bay flat."""
    h, t = BAY / 2, .42
    for a, b, c, d in ((-h, -ox, z0, z1), (ox, h, z0, z1), (-ox, ox, z0, oz0), (-ox, ox, oz1, z1)):
        if d - c > 1e-4:
            p.box(a, b, 0, t, c, d, STONE, 0)


def blocks(p, z0, z1, ox, oz0, oz1, course):
    """Rusticated courses: chamfered blocks in front of the wall."""
    n = round((z1 - z0) / course)
    dz = (z1 - z0) / n
    h = BAY / 2
    for k in range(n):
        a, b = z0 + k * dz, z0 + (k + 1) * dz
        if b <= oz0 + 1e-3 or a >= oz1 - 1e-3:
            cuts = [(-h, 0), (0, h)] if k % 2 else [(-h, -h / 2), (-h / 2, h / 2), (h / 2, h)]
        else:
            cuts = [(-h, -ox), (ox, h)]
        for x0, x1 in cuts:
            p.box(x0, x1, -.07, .1, a, b, STONE, .022)


def casement(p, ox, z0, z1, rows=3, depth=.20, drapes=True):
    """French window: frame, two leaves, bars, glass, drapes and the room behind."""
    y = depth
    for a, b, c, d in ((-ox, -ox + .07, z0, z1), (ox - .07, ox, z0, z1), (-ox, ox, z1 - .07, z1), (-ox, ox, z0, z0 + .10)):
        p.box(a, b, y, y + .09, c, d, FRAME, .01)
    p.box(-.045, .045, y - .02, y + .08, z0, z1, FRAME, .012)
    for k in range(1, rows):
        z = z0 + .10 + (z1 - z0 - .17) * k / rows
        p.box(-ox + .05, ox - .05, y + .02, y + .07, z - .017, z + .017, FRAME, .005)
    p.box(-ox, ox, y + .04, y + .05, z0, z1, GLASS, 0)
    p.box(-ox - .1, ox + .1, 1.0, 1.02, z0 - .1, z1 + .1, ROOM, 0)
    if drapes:
        for s in (-1, 1):
            outer, n = [], 18
            for k in range(n + 1):              # tied-back curtain: folds that gather at mid height
                outer.append(k / n)
            rows_z = [z0 + .02 + (z1 - z0 - .06) * j / 8 for j in range(9)]
            grid = []
            for j, z in enumerate(rows_z):
                w = ox * (.62 - .30 * math.exp(-((j / 8 - .42) / .2) ** 2))
                grid.append([p.bm.verts.new((s * (ox - w * u), y + .20 + .025 * math.sin(u * 26), z)) for u in outer])
            faces = [p.bm.faces.new((grid[j][k], grid[j][k + 1], grid[j + 1][k + 1], grid[j + 1][k]))
                     for j in range(8) for k in range(n)]
            p._finish(faces, CLOTH, 0)


def surround(p, ox, z0, z1, w=.17, out=.07, key=True):
    """Moulded stone architrave with a keystone."""
    p.box(-ox - w, -ox, -out, .1, z0, z1 + w, TRIM, .022)
    p.box(ox, ox + w, -out, .1, z0, z1 + w, TRIM, .022)
    p.box(-ox, ox, -out, .1, z1, z1 + w, TRIM, .022)
    if key:
        p.prism([(-.11, z1 - .05), (.11, z1 - .05), (.16, z1 + w + .10), (-.16, z1 + w + .10)], -out - .07, .1, TRIM, .02)


def bracket(p, x, z, reach, h, w=.17):
    """An S-shaped console with a leaf rolled over its face."""
    poly = [(.05, z), (-reach, z), (-reach, z - .16 * h), (-reach * .86, z - .30 * h), (-reach * .55, z - .44 * h),
            (-reach * .42, z - .62 * h), (-reach * .38, z - .84 * h), (-reach * .20, z - h), (.05, z - h)]
    p.side(poly, x - w / 2, x + w / 2, TRIM, .018)
    p.side([(a - .025, b) for a, b in poly[1:-1]] + [(.0, z - .9 * h), (0, z)], x - w / 5, x + w / 5, TRIM, .010)


def railing(p, out, z, h, half=None):
    """Wrought iron: rails, bars and a row of rings under the handrail."""
    if half is None:
        pts = [Vector((x, y, 0)) for x, y in p.stations(out)]
        for a, b, w in ((z + h - .045, z + h, .035), (z + h - .20, z + h - .175, .014), (z + .07, z + .10, .018),
                        (z + .23, z + .25, .012)):
            p.sweep([(out - w, a), (out + w, a), (out + w, b), (out - w, b)], IRON)
    else:
        pts = [Vector((-half, .02, 0)), Vector((-half, -out, 0)), Vector((half, -out, 0)), Vector((half, .02, 0))]
        for u, v in zip(pts, pts[1:]):
            for a, b, w in ((z + h - .045, z + h, .03), (z + h - .20, z + h - .175, .012), (z + .07, z + .10, .016)):
                p.box(min(u.x, v.x) - w, max(u.x, v.x) + w, min(u.y, v.y) - w, max(u.y, v.y) + w, a, b, IRON, 0)
    for u, v in zip(pts, pts[1:]):
        run = (v - u).length
        n = max(2, round(run / .13)) if run > .05 else 0
        d = (v - u).normalized() if run > .05 else Vector()
        for k in range(n):
            c = u + d * run * (k + .5) / n
            r = .010
            p.box(c.x - r, c.x + r, c.y - r, c.y + r, z + .08, z + h - .19, IRON, 0)
            for zz, rr in ((z + h - .11, .056), (z + .165, .052)):   # rings, in the rail's own plane
                seg, side = 12, Vector((d.y, -d.x, 0))
                rows = [[p.bm.verts.new(c + Vector((0, 0, zz)) + (d * math.cos(t) + Vector((0, 0, math.sin(t)))) * q + side * o)
                         for q, o in ((rr, -.008), (rr, .008), (rr - .016, .008), (rr - .016, -.008))]
                        for t in (math.tau * i / seg for i in range(seg))]
                faces = [p.bm.faces.new((rows[i][j], rows[(i + 1) % seg][j], rows[(i + 1) % seg][(j + 1) % 4], rows[i][(j + 1) % 4]))
                         for i in range(seg) for j in range(4)]
                p._finish(faces, IRON, 0)


def shopfront(p, height):
    """Painted timber shopfront under a striped awning."""
    h = BAY / 2
    wall(p, height, h - .24, 0, 3.45)
    for s in (-1, 1):
        x = s * (h - .12)
        p.box(x - .12, x + .12, -.13, .1, 0, 3.05, PAINT, .015)
        p.box(x - .075, x + .075, -.15, 0, .75, 2.75, PAINT, .02)
        p.box(x - .14, x + .14, -.17, .1, 0, .45, TRIM, .02)
        p.box(x - .14, x + .14, -.19, .1, 2.86, 3.05, PAINT, .02)
    ox = h - .24
    p.box(-ox, ox, -.08, .1, 0, .22, TRIM, .02)
    p.box(-ox, ox, -.06, .08, .22, .78, PAINT, .015)
    for a, b in ((-ox + .1, -.05), (.05, ox - .1)):
        p.box(a, b, -.085, 0, .30, .70, PAINT, .025)
    for x in (-ox + .03, -ox / 3, ox / 3, ox - .03):
        p.box(x - .03, x + .03, -.03, .06, .78, 3.05, PAINT, .01)
    p.box(-ox, ox, -.03, .06, 2.38, 2.45, PAINT, .01)
    p.box(-ox, ox, .01, .02, .78, 3.05, GLASS, 0)
    p.box(-ox, ox, .95, .97, .2, 3.05, ROOM, 0)
    p.box(-ox, ox, .12, .55, .70, .80, FRAME, .01)                  # goods in the window
    for k, (r, t, m) in enumerate(((.10, .34, AWNING), (.07, .46, GOLD), (.13, .22, CLOTH), (.08, .40, PAINT), (.11, .28, GOLD), (.07, .36, AWNING))):
        p.turn((-ox + .2 + k * (2 * ox - .4) / 5, .32, .80), [(r * .7, 0), (r, .05), (r, t * .7), (r * .45, t * .9), (r * .5, t)], m, 14)
    p.sweep(cornice(3.52, .22, .20), PAINT)
    p.sweep([(-.02, 3.05), (.10, 3.05), (.10, 3.54), (-.02, 3.54)], PAINT)
    p.sweep([(.09, 3.13), (.108, 3.13), (.108, 3.15), (.09, 3.15)], GOLD)
    p.sweep([(.09, 3.44), (.108, 3.44), (.108, 3.46), (.09, 3.46)], GOLD)


def awning(p, width, z, reach, drop):
    """Canvas on a frame, a scalloped valance along the front edge."""
    n, t = 16, .012
    for k in range(n):
        x0, x1 = -width + 2 * width * k / n, -width + 2 * width * (k + 1) / n
        mat = AWNING if k % 2 == 0 else CLOTH
        p.side([(-.12, z), (-.12, z - t), (-reach, z - drop - t), (-reach, z - drop)], x0, x1, mat, 0)
        arc = [(x0 + (x1 - x0) * i / 6, z - drop - .19 - .05 * math.sin(math.pi * i / 6)) for i in range(7)]
        p.prism([(x1, z - drop), (x0, z - drop)] + arc, -reach - .004, -reach + .004, mat, 0)
    for s in (-1, 1):
        p.side([(-.1, z - drop - .04), (-reach, z - drop - .02), (-reach, z - drop), (-.1, z - drop - .01)],
               s * width - .012, s * width + .012, IRON, 0)


def make_shop():
    p = Part()
    shopfront(p, STOREY["ground"])
    awning(p, BAY / 2 - .10, 3.10, 1.15, .62)
    p.sweep(string_course(STOREY["ground"] - .22, .16, .22), TRIM)
    return p


def make_cafe():
    p = Part(corner=True)
    height, h = STOREY["ground"], BAY / 2
    wall(p, height, .86, 0, 3.0)
    for s in (-1, 1):
        x = s * (h - .20)
        p.box(x - .20, x + .20, -.13, .1, 0, 3.05, PAINT, .015)
        p.box(x - .13, x + .13, -.155, 0, .55, 2.75, PAINT, .02)
        p.box(x - .22, x + .22, -.17, .1, 0, .40, TRIM, .02)
        p.box(s * .43 - .37, s * .43 + .37, .05, .11, .0, .75, PAINT, .015)
        p.box(s * .43 - .27, s * .43 + .27, .02, .06, .12, .62, PAINT, .02)
        for a, b in ((s * .43 - .37, s * .43 - .29), (s * .43 + .29, s * .43 + .37)):
            p.box(a, b, .05, .11, .7, 2.35, PAINT, .012)
        p.turn((s * .09, -.02, 1.05), [(.018, 0), (.022, .01), (.022, .45), (.018, .46)], GOLD, 10)
    p.box(-.86, .86, .04, .12, 2.35, 2.47, PAINT, .012)
    p.box(-.03, .03, .05, .11, 2.4, 3.0, PAINT, .01)
    p.box(-.86, .86, .075, .085, .7, 3.0, GLASS, 0)
    p.box(-.95, .95, .95, .97, 0, 3.05, ROOM, 0)
    p.box(-1.0, 1.0, -.42, .1, -.0, .14, TRIM, .02)
    p.sweep([(-.02, 3.0), (.12, 3.0), (.12, 3.62), (-.02, 3.62)], PAINT)
    p.sweep(cornice(3.60, .26, .22), PAINT)
    p.words("CAFÉ", .62, Matrix.Translation((0, -.125, 3.29)) @ Matrix.Rotation(math.pi / 2, 4, "X"), GOLD)
    for s in (-1, 1):                                               # carriage lamps by the door
        x = s * (h - .20)
        p.box(x - .02, x + .02, -.32, -.12, 2.42, 2.46, IRON, 0)
        p.turn((x, -.30, 1.98), [(.03, 0), (.06, .04), (.085, .30), (.10, .32), (.03, .44)], CLOTH, 6)
        p.turn((x, -.30, 2.28), [(.11, 0), (.11, .03), (.03, .16), (.012, .22)], IRON, 6)
    p.sweep(string_course(height - .22, .16, .22), TRIM)
    return p


def make_door():
    p = Part()
    height, r = STOREY["ground"], .92
    spring = 2.35
    arc = [(r * math.cos(t), spring + r * math.sin(t)) for t in (math.pi * i / 20 for i in range(21))]
    h = BAY / 2
    p.box(-h, -r, 0, .42, 0, height, STONE, 0)
    p.box(r, h, 0, .42, 0, height, STONE, 0)
    for (x0, z0), (x1, z1) in zip(arc, arc[1:]):                   # wall over the arch
        p.prism([(x1, z1), (x0, z0), (x0, height), (x1, height)], 0, .42, STONE, 0)
    n = 9                                                          # blocks beside, voussoirs above
    for k in range(6):
        a, b = spring * k / 6, spring * (k + 1) / 6
        for s in (-1, 1):
            p.box(min(s * h, s * r), max(s * h, s * r), -.09, .1, a, b, STONE, .022)
    for k in range(n):
        t0, t1 = math.pi * k / n, math.pi * (k + 1) / n
        ro = r + (.62 if k == n // 2 else .40)
        p.prism([(r * math.cos(t0), spring + r * math.sin(t0)), (ro * math.cos(t0), spring + ro * math.sin(t0)),
                 (ro * math.cos(t1), spring + ro * math.sin(t1)), (r * math.cos(t1), spring + r * math.sin(t1))],
                -.09 - (.07 if k == n // 2 else 0), .1, TRIM, .022)
    for s in (-1, 1):                                              # two panelled leaves
        lo, hi = (.02, r - .01) if s > 0 else (-r + .01, -.02)
        p.box(lo, hi, .20, .28, .02, spring, PAINT, .012)
        for a, b in ((.20, .72), (.86, 1.42), (1.56, 2.18)):
            p.box(lo + .12, hi - .12, .165, .22, a, b, PAINT, .035)
        p.turn((s * .16, .18, 1.14), [(.02, 0), (.035, .02), (.05, .05), (.03, .08)], GOLD, 14, "Y")
    p.box(-r, r, .16, .30, spring - .07, spring + .07, PAINT, .02)
    fan = [(q * .97, spring + (z - spring) * .97) for q, z in arc]
    p.prism(fan, .24, .25, GLASS, 0)
    p.prism([(q * 1.02, z) for q, z in arc], .9, .92, ROOM, 0)
    for k in range(1, 6):
        t = math.pi * k / 6
        c, d = math.cos(t), math.sin(t)
        p.prism([(.2 * c - .018 * d, spring + .2 * d + .018 * c), (.2 * c + .018 * d, spring + .2 * d - .018 * c),
                 (r * c + .018 * d, spring + r * d - .018 * c), (r * c - .018 * d, spring + r * d + .018 * c)], .20, .25, IRON, 0)
    p.box(-h + .1, h - .1, -.30, .2, 0, .09, TRIM, .02)
    p.sweep(string_course(height - .22, .16, .22), TRIM)
    return p


def make_mezzanine(corner):
    p, z = Part(corner), STOREY["mezzanine"]
    wall(p, z, .58, .55, 2.05)
    blocks(p, 0, z - .24, .58, .55, 2.05, .41)
    for k in range(5):                                             # a flat arch of five wedges
        x = lambda q, up: (q - 2.5) * (.232 + .06 * up)  # noqa: E731
        p.prism([(x(k, 0), 2.05), (x(k + 1, 0), 2.05), (x(k + 1, 1), 2.44), (x(k, 1), 2.44)],
                -.10 - (.05 if k == 2 else 0), .1, TRIM, .02)
    p.box(-.68, .68, -.14, .1, .45, .55, TRIM, .02)
    casement(p, .58, .55, 2.05, 2)
    p.sweep(string_course(z - .24, .12, .24), TRIM)
    return p


def pediment(p, z, half, rise, out):
    arc = [(half * math.cos(t), z + rise * math.sin(t)) for t in (math.pi * i / 14 for i in range(15))]
    p.prism(arc, -out, .1, TRIM, .02)
    p.prism([(q * .80, z + .05 + (w - z) * .66) for q, w in arc], -out - .03, 0, STONE, .02)


def make_noble(corner):
    """The best floor: tall windows, a stone hood, one balcony along the street."""
    p, z = Part(corner), STOREY["noble"]
    ox, top = .60, 2.62
    wall(p, z, ox, .16, top)
    casement(p, ox, .16, top, 4)
    surround(p, ox, .16, top, .18, .08, key=False)
    p.sweep([(-.05, -.02), (.62, -.02), (.70, .05), (.74, .06), (.74, .16), (-.05, .16)], TRIM)
    for x in (-.86, 0, .86) if not corner else (-1.0, 0, 1.0):
        bracket(p, x, -.02, .60, .58)
    railing(p, .66, .16, .98)
    for s in (-1, 1):
        bracket(p, s * (ox + .10), top + .34, .20, .34, .15)
    p.box(-ox - .26, ox + .26, -.26, .1, top + .34, top + .43, TRIM, .02)
    pediment(p, top + .43, ox + .24, .30, .24)
    for s in (-1, 1):                                              # flat pilaster strips between bays
        p.box(min(s * BAY / 2, s * 1.13), max(s * BAY / 2, s * 1.13), -.05, .1, .16, z - .02, TRIM, 0)
    return p


def make_plain(corner):
    p, z = Part(corner), STOREY["plain"]
    ox, z0, top = .57, .22, 2.40
    wall(p, z, ox, z0, top)
    casement(p, ox, z0, top, 3)
    surround(p, ox, z0, top)
    p.box(-ox - .26, ox + .26, -.20, .1, top + .27, top + .36, TRIM, .02)
    p.box(-ox - .30, ox + .30, -.25, .1, .08, .22, TRIM, .025)
    for s in (-1, 1):
        bracket(p, s * (ox + .05), .08, .18, .26, .13)
        p.box(min(s * BAY / 2, s * 1.13), max(s * BAY / 2, s * 1.13), -.05, .1, 0, z, TRIM, 0)
    railing(p, .20, .20, .92, ox + .06)
    p.sweep(string_course(z - .16), TRIM)
    return p


def make_top(corner):
    """Fifth floor: a second long balcony, then the main cornice and gutter."""
    p, z = Part(corner), STOREY["top"]
    ox, top = .55, 2.10
    wall(p, z, ox, .14, top)
    casement(p, ox, .14, top, 3)
    surround(p, ox, .14, top, .15, .06)
    p.sweep([(-.05, -.02), (.50, -.02), (.58, .05), (.62, .06), (.62, .14), (-.05, .14)], TRIM)
    for x in (-1.0, -.35, .35, 1.0):
        bracket(p, x, -.02, .48, .34, .14)
    railing(p, .55, .14, .92)
    p.sweep(cornice(z - .42, .62, .42), TRIM)
    k = 9
    for i in range(k):                                             # dentils under the corona
        x = -BAY / 2 + BAY * (i + .5) / k
        p.box(x - .075, x + .075, -.26, 0, z - .52, z - .36, TRIM, .012)
    return p


SLOPE = ((.12, 0.0), (1.05, 2.75), (3.05, ROOF_H))                  # (y, z) of the two roof pitches


def make_dormer():
    p, h = Part(), BAY / 2
    (y0, z0), (y1, z1), (y2, z2) = SLOPE
    p.side([(y0, z0), (y1, z1), (y1 + .2, z1), (y0 + .4, z0)], -h, h, SLATE, 0)
    p.side([(y1, z1), (y2, z2), (y2, z2 - .1), (y1 + .1, z1 - .1)], -h, h, ZINC, 0)
    p.side([(y1 - .10, z1 - .07), (y1 - .10, z1 + .05), (y1 + .10, z1 + .13), (y1 + .10, z1)], -h, h, ZINC, 0)
    p.side([(-.52, -.0), (-.52, .10), (-.44, .13), (y0 + .1, .10), (y0 + .1, 0)], -h, h, ZINC, 0)
    for x in (-h, -h / 3, h / 3):                                  # standing seams on the upper pitch
        p.side([(y1, z1), (y1, z1 + .06), (y2, z2 + .06), (y2, z2)], x - .015, x + .015, ZINC, 0)
    ox, zs, top = .46, .42, 1.95
    for s in (-1, 1):
        p.box(min(s * ox, s * (ox + .16)), max(s * ox, s * (ox + .16)), .02, 1.2, .1, top + .1, ZINC, .02)
        p.box(min(s * ox, s * (ox + .20)), max(s * ox, s * (ox + .20)), -.05, .14, .1, top, TRIM, .025)
        bracket(p, s * (ox + .10), top, .14, .34, .14)
    p.box(-ox, ox, -.05, .3, .1, zs, TRIM, .02)
    p.box(-ox - .28, ox + .28, -.20, .25, top, top + .12, TRIM, .025)
    pediment(p, top + .12, ox + .26, .34, .17)
    n = 10                                                         # curved zinc roof over the dormer
    arc = [((ox + .26) * math.cos(math.pi * i / n), top + .12 + .36 * math.sin(math.pi * i / n)) for i in range(n + 1)]
    p.prism(arc, .05, 1.6, ZINC, 0)
    casement(p, ox, zs, top, 2, .10, drapes=False)
    return p


def make_dome():
    """The corner tower: a stone drum, a ribbed slate dome and a gilt finial."""
    p = Part(corner=True)
    c, r = (0, 1.42, 0), 1.72
    p.turn(c, [(r + .16, 0), (r + .16, .22), (r + .05, .30), (r, .32), (r, 1.95), (r + .06, 2.0), (r + .10, 2.10),
               (r + .30, 2.18), (r + .32, 2.32), (r + .12, 2.38)], STONE, 48)
    prof = [(r + .08, 2.36), (r + .10, 2.62), (r + .02, 3.10), (r - .16, 3.62), (r - .48, 4.12), (r - .90, 4.52), (.52, 4.78), (.40, 4.90)]
    p.turn(c, prof, SLATE, 48)
    p.turn(c, [(.52, 4.84), (.56, 4.90), (.56, 5.0), (.36, 5.04), (.33, 5.6), (.46, 5.66), (.46, 5.74), (.28, 5.92), (.08, 6.1), (.05, 6.2)], ZINC, 24)
    p.turn(c, [(.03, 6.1), (.13, 6.22), (.15, 6.32), (.10, 6.44), (.04, 6.5), (.05, 6.6), (.03, 6.7), (.01, 7.35)], GOLD, 16)
    for k in range(12):                                            # ribs over the slates
        a = math.tau * (k + .5) / 12
        u, v = Vector((math.cos(a), math.sin(a), 0)), Vector((-math.sin(a), math.cos(a), 0))
        inner = [(q - .05, z) for q, z in prof]
        poly = [(q + .045, z) for q, z in prof] + inner[::-1]
        p.prism(poly, -.045, .045, ZINC, 0, lambda x, z, w, u=u, v=v: Vector(c) + u * x + v * w + Vector((0, 0, z)))
    for a in (-math.pi / 2, -math.pi / 2 - .98, -math.pi / 2 + .98):  # three round windows
        u, v = Vector((math.cos(a), math.sin(a), 0)), Vector((-math.sin(a), math.cos(a), 0))
        for ro, ri, d0, d1, m in ((.56, .40, -.2, .10, TRIM), (.42, .35, -.2, .05, FRAME)):
            seg = 28
            rows = [[p.bm.verts.new(Vector(c) + Vector((0, 0, 1.13)) + u * (r + o) + (v * math.cos(t) + Vector((0, 0, 1.15 * math.sin(t)))) * q)
                     for q, o in ((ro, d0), (ro, d1 - .03), (ro - .03, d1), (ri + .03, d1), (ri, d1 - .03), (ri, d0))]
                    for t in (math.tau * i / seg for i in range(seg))]
            p._finish([p.bm.faces.new((rows[i][j], rows[(i + 1) % seg][j], rows[(i + 1) % seg][(j + 1) % 6], rows[i][(j + 1) % 6]))
                       for i in range(seg) for j in range(6)], m, 0)
        fr = lambda x, z, w, u=u, v=v: Vector(c) + u * (r + w) + v * x + Vector((0, 0, z + 1.13))  # noqa: E731
        disc = [(.40 * math.cos(math.tau * i / 28), .46 * math.sin(math.tau * i / 28)) for i in range(28)]
        p.prism(disc, .004, .010, ROOM, 0, fr)
        p.prism(disc, .018, .022, GLASS, 0, fr)
        for w, hh in ((.02, .44), (.38, .02)):
            p.prism([(-w, -hh), (w, -hh), (w, hh), (-w, hh)], .01, .045, FRAME, 0, fr)
        p.prism([(-.10, .42), (.10, .42), (.15, .74), (-.15, .74)], -.1, .16, TRIM, .02, fr)
    # lead flat between the drum and the cornice below it
    p.sweep([(-2.4, 0), (.50, 0), (.50, .10), (-2.4, .16)], ZINC)
    return p


def make_chimney():
    p = Part()
    p.box(-.32, .32, -1.0, 1.0, -.6, 1.75, STONE, .02)
    p.box(-.40, .40, -1.08, 1.08, 1.75, 1.90, TRIM, .03)
    p.box(-.36, .36, -1.04, 1.04, .0, .10, ZINC, .02)
    for k in range(5):
        p.turn((0, -.78 + .39 * k, 1.90), [(.14, 0), (.13, .06), (.11, .10), (.095, .46), (.125, .48), (.125, .54), (.10, .55)], AWNING, 14)
    return p


BUILDERS = (make_shop, make_door, make_cafe, lambda: make_mezzanine(False), lambda: make_mezzanine(True),
            lambda: make_noble(False), lambda: make_noble(True), lambda: make_plain(False), lambda: make_plain(True),
            lambda: make_top(False), lambda: make_top(True), make_dormer, make_dome, make_chimney)


def build_kit(mats):
    """Model the parts and set them out in a row, as one would in a kit file."""
    kit = bpy.data.collections.new("Building Kit")
    for slot, k in enumerate(LINKED):
        me = BUILDERS[k]().mesh(KIT[k])
        for m in mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(KIT[k], me)
        ob.location = (slot * 4.0, -30.0, 0.0)
        kit.objects.link(ob)
    return kit


# --------------------------------------------------------------------------
# The order Collection Info uses
# --------------------------------------------------------------------------

def natural(name):
    """Case-insensitive, with runs of digits compared as numbers."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name.lower())]


def child_order(kit, how):
    names = [o.name for o in kit.objects]
    return {"natural": sorted(names, key=natural), "plain": sorted(names), "link": names}[how]


# --------------------------------------------------------------------------
# The tree
# --------------------------------------------------------------------------

class Nodes:
    """Just enough sugar to write the layout as formulas."""

    def __init__(self, tree):
        self.t = tree

    def add(self, kind, inputs=(), **props):
        n = self.t.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        for key, v in dict(inputs).items():
            self.put(n.inputs[key], v)
        return n

    def put(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, sock)
        else:
            sock.default_value = v

    def m(self, op, a, b=0):
        kind = "ShaderNodeMath"
        n = self.t.nodes.new(kind)
        n.operation = op
        self.put(n.inputs[0], a)
        self.put(n.inputs[1], b)
        return n.outputs[0]

    def xyz(self, x, y, z):
        return self.add("ShaderNodeCombineXYZ", {"X": x, "Y": y, "Z": z}).outputs[0]

    def pick(self, index, values, kind):
        n = self.t.nodes.new("GeometryNodeIndexSwitch")
        n.data_type = kind
        while len(n.index_switch_items) < len(values):
            n.index_switch_items.new()
        self.put(n.inputs["Index"], index)
        for k, v in enumerate(values):
            self.put(n.inputs[k + 1], v)
        return n.outputs[0]


def build_tree(kit, mats, order="natural", reset=True, turn=True):
    tree = bpy.data.node_groups.new("CornerBuilding", "GeometryNodeTree")
    face = tree.interface.new_socket
    face("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    for name, value in (("Bays per Wing", SIZES[0][0]), ("Plain Floors", SIZES[0][1])):
        s = face(name, in_out="INPUT", socket_type="NodeSocketInt")
        s.default_value, s.min_value, s.max_value = value, 1, 12
    face("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    g = Nodes(tree)
    inp, out = tree.nodes.new("NodeGroupInput"), tree.nodes.new("NodeGroupOutput")
    bays, plain = inp.outputs["Bays per Wing"], inp.outputs["Plain Floors"]

    parts = g.add("GeometryNodeCollectionInfo", {"Separate Children": True, "Reset Children": reset})
    parts.inputs["Collection"].default_value = kit
    names = child_order(kit, order)
    slot = [names.index(n) for n in KIT]                           # part number -> child index

    # One point per place: columns run along the left wing, the corner, the right wing.
    columns = g.m("ADD", g.m("MULTIPLY", bays, 2), 1)
    rows = g.m("ADD", plain, 5)
    line = g.add("GeometryNodeMeshLine", {"Count": g.m("MULTIPLY", columns, rows), "Offset": (0, 0, 0)})
    index = tree.nodes.new("GeometryNodeInputIndex").outputs[0]
    col = g.m("FLOORED_MODULO", index, columns)
    row = g.m("FLOOR", g.m("DIVIDE", index, columns))
    from_corner = g.m("SUBTRACT", col, bays)                        # negative: left wing, 0: corner, positive: right

    # Rows: three fixed floors, any number of plain ones, the top floor, the roof.
    repeat = g.m("MAXIMUM", g.m("MINIMUM", g.m("SUBTRACT", row, 3), g.m("SUBTRACT", plain, 1)), 0)
    kind = g.m("SUBTRACT", row, repeat)
    base, z = [0.0], 0.0
    for s in ("ground", "mezzanine", "noble", "plain", "top"):
        z += STOREY[s]
        base.append(z)
    height = g.m("ADD", g.pick(kind, base, "FLOAT"), g.m("MULTIPLY", repeat, STOREY["plain"]))

    side = g.m("ADD", g.m("SIGN", from_corner), 1)                  # 0 left wing, 1 corner, 2 right wing
    left = g.xyz(g.m("MULTIPLY", g.m("ADD", from_corner, .5), BAY), 0.0, height)
    mid = g.xyz(CUT / 2, CUT / 2, height)
    right = g.xyz(CUT, g.m("ADD", g.m("MULTIPLY", g.m("SUBTRACT", from_corner, .5), BAY), CUT), height)
    place = g.add("GeometryNodeSetPosition", {"Geometry": line.outputs[0], "Position": g.pick(side, [left, mid, right], "VECTOR")})
    angle = g.m("MULTIPLY", side, math.pi / 4 if turn else 0.0)

    is_corner = g.m("COMPARE", from_corner, 0)
    g_door = g.m("COMPARE", col, DOOR_COLUMN)
    for n in (is_corner, g_door):
        n.node.inputs[2].default_value = .1
    ground = g.m("ADD", g_door, g.m("MULTIPLY", is_corner, CAFE))   # shop 0, door 1, cafe 2
    upper = [g.m("ADD", is_corner, first) for first in (MEZZ, NOBLE, PLAIN, TOP, DORMER)]
    part = g.pick(kind, [ground] + upper, "INT")
    build = g.add("GeometryNodeInstanceOnPoints", {
        "Points": place.outputs[0], "Instance": parts.outputs[0], "Pick Instance": True,
        "Instance Index": g.pick(part, slot, "INT"),
        "Rotation": g.add("FunctionNodeEulerToRotation", {"Euler": g.xyz(0.0, 0.0, angle)}).outputs[0]})

    # Chimney stacks on every second party wall, along both wings.
    per_wing = g.m("FLOOR", g.m("DIVIDE", bays, 2))
    cline = g.add("GeometryNodeMeshLine", {"Count": g.m("MULTIPLY", per_wing, 2), "Offset": (0, 0, 0)})
    wing = g.m("FLOOR", g.m("DIVIDE", index, per_wing))
    along = g.m("MULTIPLY", g.m("ADD", g.m("FLOORED_MODULO", index, per_wing), 1), 2 * BAY)
    roof = g.m("ADD", g.m("ADD", base[4], g.m("MULTIPLY", g.m("SUBTRACT", plain, 1), STOREY["plain"])), STOREY["top"] + ROOF_H)
    stacks = g.add("GeometryNodeSetPosition", {"Geometry": cline.outputs[0], "Position": g.pick(wing, [
        g.xyz(g.m("MULTIPLY", along, -1), 4.4, roof), g.xyz(CUT - 4.4, g.m("ADD", along, CUT), roof)], "VECTOR")})
    # An unlinked Instance Index means "each point's own index", whatever its value says: link it.
    stack = g.add("FunctionNodeInputInt", integer=slot[CHIMNEY]).outputs[0]
    chimneys = g.add("GeometryNodeInstanceOnPoints", {
        "Points": stacks.outputs[0], "Instance": parts.outputs[0], "Pick Instance": True, "Instance Index": stack,
        "Rotation": g.add("FunctionNodeEulerToRotation", {"Euler": g.xyz(0.0, 0.0, g.m("MULTIPLY", wing, math.pi / 2))}).outputs[0]})

    # Plain blocks fill the wings behind the facade and under the roof.
    length = g.m("MULTIPLY", bays, BAY)
    eaves = g.m("SUBTRACT", roof, ROOF_H)
    join = tree.nodes.new("GeometryNodeJoinGeometry")
    for front, lo, hi, mat in ((1.05, 0.0, eaves, STONE), (SLOPE[2][0] - .05, eaves, roof, ZINC)):
        zc, zs = g.m("MULTIPLY", g.m("ADD", lo, hi), .5), g.m("SUBTRACT", hi, lo)
        depth = DEPTH - front
        for size, at in (((length, depth, zs), (g.m("MULTIPLY", length, -.5), front + depth / 2, zc)),
                         ((depth, length, zs), (CUT - front - depth / 2, g.m("ADD", g.m("MULTIPLY", length, .5), CUT), zc))):
            cube = g.add("GeometryNodeMeshCube", {"Size": g.xyz(*size)})
            move = g.add("GeometryNodeTransform", {"Geometry": cube.outputs[0], "Translation": g.xyz(*at)})
            paint = g.add("GeometryNodeSetMaterial", {"Geometry": move.outputs[0]})
            paint.inputs["Material"].default_value = mats[mat]
            tree.links.new(paint.outputs[0], join.inputs[0])

    # A light in some of the rooms: read by the shader through the instancer.
    lit = g.add("GeometryNodeStoreNamedAttribute", {"Geometry": build.outputs[0], "Name": "Lit"}, data_type="FLOAT", domain="INSTANCE")
    seed = tree.nodes.new("ShaderNodeTexWhiteNoise")
    seed.noise_dimensions = "1D"
    g.put(seed.inputs["W"], g.m("ADD", index, .37))
    ground_lit = g.m("LESS_THAN", row, .5)
    g.put(next(s for s in lit.inputs if s.name == "Value" and s.enabled),
          g.m("MAXIMUM", g.m("MULTIPLY", g.m("GREATER_THAN", seed.outputs["Value"], .58), g.m("ADD", seed.outputs["Value"], .1)), ground_lit))
    for geo in (lit.outputs[0], chimneys.outputs[0]):
        tree.links.new(geo, join.inputs[0])
    tree.links.new(join.outputs[0], out.inputs[0])
    return tree


def set_input(mod, name, value):
    """Write a modifier input: RNA on 5.2+, ID property before it."""
    ident = next(i.identifier for i in mod.node_group.interface.items_tree
                 if i.item_type == "SOCKET" and i.in_out == "INPUT" and i.name == name)
    if bpy.app.version >= (5, 2, 0):
        getattr(mod.properties.inputs, ident).value = value
    else:
        mod[ident] = value


# --------------------------------------------------------------------------
# Checks: the plan, written without the tree's formulas
# --------------------------------------------------------------------------

def plan(bays, plain):
    """[(storey, column, part name, midpoint)] walked bay by bay round the street."""
    floors = [(SHOP, "ground"), (MEZZ, "mezzanine"), (NOBLE, "noble")] + [(PLAIN, "plain")] * plain + [(TOP, "top"), (DORMER, None)]
    out, z = [], 0.0
    for storey, (first, name) in enumerate(floors):
        at, heading = Vector((-bays * BAY, 0.0, z)), 0.0
        for c in range(2 * bays + 1):
            corner = c == bays
            if corner or c == bays + 1:
                heading += math.pi / 4
            step = Vector((math.cos(heading), math.sin(heading), 0.0)) * BAY
            part = first + corner if storey else (CAFE if corner else DOOR if c == DOOR_COLUMN else SHOP)
            out.append((storey, c, KIT[part], at + step / 2))
            at = at + step
        z += STOREY.get(name, 0.0)
    return out


def read_back(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    return [(i.object.original.name, i.matrix_world.copy()) for i in dg.object_instances
            if i.is_instance and i.parent and i.parent.original == ob and i.object.original.name in KIT]


def check(ob, bays, plain):
    mod = ob.modifiers[0]
    set_input(mod, "Bays per Wing", bays)
    set_input(mod, "Plain Floors", plain)
    ob.update_tag()
    bpy.context.view_layer.update()
    got = read_back(ob)
    want = plan(bays, plain)
    stacks = 2 * (bays // 2)
    if len(got) != len(want) + stacks:
        print(f"ERROR: {bays} bays, {plain} plain floors: {len(got)} parts, not {len(want) + stacks}", file=sys.stderr)
        return 5
    # Joined geometry keeps no promise about order: give each planned place the nearest part.
    placed, rest = [], list(got)
    for *_, mid in want:
        k = min(range(len(rest)), key=lambda i: (rest[i][1].translation - mid).length)
        placed.append(rest.pop(k))
    # Joints: walk each storey; every bay must start where the last one ended.
    columns, worst = 2 * bays + 1, 0.0
    for start in range(0, len(want), columns):
        ends = [(m @ Vector((-BAY / 2, 0, 0)), m @ Vector((BAY / 2, 0, 0))) for _, m in placed[start:start + columns]]
        worst = max([worst] + [(a[1] - b[0]).length for a, b in zip(ends, ends[1:])])
    if worst > TOL:
        print(f"ERROR: {bays} bays, {plain} plain floors: neighbouring bays are {worst:.3f} m apart", file=sys.stderr)
        return 4
    wrong, off = [], 0.0
    for (storey, col, name, mid), (seen, m) in zip(want, placed):
        off = max(off, (m.translation - mid).length)
        if seen != name:
            wrong.append(f"storey {storey} bay {col} holds {seen!r}, not {name!r}")
    wrong += [f"a chimney stack is {n!r}" for n, _ in rest if n != KIT[CHIMNEY]]
    if wrong or off > TOL:
        print(f"ERROR: {bays} bays, {plain} plain floors: {len(wrong)} of {len(got)} parts wrong, "
              f"places off by up to {off:.4f} m; first: {wrong[0] if wrong else 'position'}", file=sys.stderr)
        return 3
    print(f"{bays} bays a wing, {plain} plain floors: {len(got)} parts, all in place; "
          f"widest joint {worst * 1000:.4f} mm")
    return 0


# --------------------------------------------------------------------------
# Materials and still
# --------------------------------------------------------------------------

def principled(name, color, metallic=0.0, roughness=.6):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1.0)
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = roughness
    return mat


def masonry(name, a, b, width, height, joint, rough, dark=.55):
    """Coursed blocks or slates: a brick pattern in the part's own XZ, plus grime."""
    mat = principled(name, a, 0.0, rough)
    nt = mat.node_tree
    g = Nodes(nt)
    co = g.add("ShaderNodeTexCoord").outputs["Object"]
    sep = g.add("ShaderNodeSeparateXYZ", {0: co})
    flat = g.xyz(sep.outputs["X"], sep.outputs["Z"], 0.0)
    brick = g.add("ShaderNodeTexBrick", {"Vector": flat, "Scale": 1.0, "Mortar Size": joint, "Mortar Smooth": .3, "Bias": 0.0,
                                         "Brick Width": width, "Row Height": height, "Color1": (*a, 1), "Color2": (*b, 1),
                                         "Mortar": (*(c * dark for c in a), 1)})
    noise = g.add("ShaderNodeTexNoise", {"Vector": co, "Scale": 2.2, "Detail": 8.0, "Roughness": .65})
    tone = g.add("ShaderNodeMapRange", {"Value": noise.outputs["Fac"], "From Min": .3, "From Max": .7, "To Min": .78, "To Max": 1.06})
    mul = g.add("ShaderNodeVectorMath", {0: brick.outputs["Color"]}, operation="SCALE")
    g.put(mul.inputs["Scale"], tone.outputs[0])
    nt.links.new(mul.outputs[0], nt.nodes["Principled BSDF"].inputs["Base Color"])
    return mat


def window_glass():
    """A clear pane: see through it straight on, a reflection at a slant."""
    mat = principled("WindowGlass", (1, 1, 1))
    g = Nodes(mat.node_tree)
    # Facing, not Fresnel: the back of a thin pane would total-reflect beyond 39 degrees.
    facing = g.add("ShaderNodeLayerWeight", {"Blend": .5}).outputs["Facing"]
    mix = g.add("ShaderNodeMixShader", {0: g.m("ADD", g.m("MULTIPLY", g.m("POWER", facing, 4.0), .6), .05)})
    g.put(mix.inputs[1], g.add("ShaderNodeBsdfTransparent", {"Color": (.80, .86, .84, 1)}).outputs[0])
    g.put(mix.inputs[2], g.add("ShaderNodeBsdfGlossy", {"Roughness": .04}).outputs[0])
    out = next(n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL")
    mat.node_tree.links.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def room_light(name, cloth=False):
    """The room behind the glass, or its drapes: lit or dark as the tree decided."""
    mat = principled(name, (.55, .47, .36) if cloth else (.05, .045, .04), 0.0, .9)
    g = Nodes(mat.node_tree)
    lit = g.add("ShaderNodeAttribute", attribute_name="Lit", attribute_type="INSTANCER")
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Emission Color"].default_value = (1.0, .46, .13, 1.0)
    g.put(b.inputs["Emission Strength"], g.m("MULTIPLY", lit.outputs["Fac"], .24 if cloth else 1.7))
    return mat


def materials():
    return [masonry("Limestone", (.62, .52, .37), (.55, .455, .32), 1.05, .40, .006, .82),
            masonry("DressedStone", (.68, .58, .43), (.66, .56, .41), 9.0, 9.0, 0.0, .75),
            principled("Ironwork", (.012, .014, .016), .4, .42), window_glass(),
            principled("WindowPaint", (.50, .49, .44), 0.0, .45),
            principled("Zinc", (.23, .27, .32), .55, .42),
            masonry("Slate", (.050, .065, .092), (.080, .098, .130), .24, .17, .006, .45, .35),
            principled("RedCanvas", (.42, .030, .022), 0.0, .8), principled("GiltLetters", (.95, .62, .16), .55, .35),
            principled("ShopPaint", (.012, .060, .048), 0.0, .32), room_light("Rooms"), room_light("Linen", True)]


def add_object(name, me, mats, loc=(0, 0, 0), rot=0.0, scene=None):
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    ob.location, ob.rotation_euler = loc, (0, 0, rot)
    scene.collection.objects.link(ob)
    return ob


def street(scene, mats, reach):
    """Pavement, kerb, lamp posts and cafe tables: render only."""
    extra = []
    paving = masonry("Paving", (.17, .165, .155), (.13, .127, .12), .9, .9, .012, .8, .4)
    sep = next(n for n in paving.node_tree.nodes if n.type == "SEPXYZ")
    comb = next(n for n in paving.node_tree.nodes if n.type == "COMBXYZ")
    paving.node_tree.links.new(sep.outputs["Y"], comb.inputs["Y"])
    w, t = 3.4, math.tan(math.pi / 8)
    for name, w, z0, z1 in (("Pavement", 3.4, -.16, 0.0), ("Kerb", 3.66, -.34, -.03)):
        p = Part()
        outline = [(-reach, -w), (t * w, -w), (CUT + w, CUT - t * w), (CUT + w, CUT + reach), (CUT - DEPTH, CUT + reach), (CUT - DEPTH, DEPTH), (-reach, DEPTH)]
        p.prism(outline, z0, z1, 0, .04, lambda a, b, c: (a, b, c))
        extra.append(add_object(name, p.mesh(name), [paving if name == "Pavement" else mats[TRIM]], scene=scene))
    p = Part()
    p.turn((0, 0, 0), [(.24, 0), (.24, .10), (.17, .16), (.15, .62), (.18, .66), (.18, .72), (.085, .86), (.07, 1.5), (.05, 3.0), (.09, 3.04),
                       (.09, 3.10), (.05, 3.16), (.05, 3.34)], IRON, 20)
    p.box(-.34, .34, -.02, .02, 2.92, 2.96, IRON, .01)
    p.turn((0, 0, 3.32), [(.11, 0), (.13, .03), (.22, .52), (.22, .54)], CLOTH, 6)
    p.turn((0, 0, 3.86), [(.27, 0), (.27, .03), (.10, .20), (.10, .26), (.04, .30), (.02, .46)], IRON, 6)
    lamp = p.mesh("LampPost")
    glow = principled("LampGlow", (.9, .7, .4))
    glow.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (1, .66, .30, 1)
    glow.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 3.0
    lamp_mats = [glow if k == CLOTH else m for k, m in enumerate(mats)]
    for i, at in enumerate(((-9.4, -2.75), (-1.9, -2.75), (CUT + 2.75, CUT + 1.9), (CUT + 2.75, CUT + 9.4))):
        ob = add_object(f"Lamp{i}", lamp if i == 0 else lamp.copy(), lamp_mats if i == 0 else [], (*at, 0), 0, scene)
        extra.append(ob)
        ld = bpy.data.lights.new(f"LampLight{i}", "POINT")
        ld.energy, ld.color, ld.shadow_soft_size = 60, (1, .62, .28), .15
        lo = bpy.data.objects.new(ld.name, ld)
        lo.location = (*at, 4.6)
        lo.visible_glossy = False                                   # the lantern is what the windows reflect
        scene.collection.objects.link(lo)
    p = Part()                                                      # a round table and two bistro chairs
    p.turn((0, 0, .70), [(.30, 0), (.32, .01), (.32, .03), (.30, .04)], TRIM, 24)
    p.turn((0, 0, 0), [(.20, 0), (.20, .02), (.03, .06), (.025, .70)], IRON, 16)
    for s in (-1, 1):
        x = s * .62
        p.turn((x, 0, .44), [(.19, 0), (.20, .01), (.20, .03), (.19, .04)], AWNING, 20)
        for a in range(4):
            q = math.pi / 4 + a * math.pi / 2
            p.turn((x + .15 * math.cos(q), .15 * math.sin(q), 0), [(.014, 0), (.014, .44)], IRON, 8)
        p.box(min(x + s * .16, x + s * .19), max(x + s * .16, x + s * .19), -.17, .17, .72, .90, AWNING, .01)
        for y in (-.15, .15):
            p.box(x + s * .175 - .012, x + s * .175 + .012, y - .012, y + .012, .44, .88, IRON, 0)
    table = p.mesh("CafeTable")
    spots = [(-1.0 - 1.75 * k, -1.75, .1 * (-1) ** k) for k in range(3)] + [(CUT + 1.75, CUT + 1.0 + 1.75 * k, math.pi / 2 + .1 * (-1) ** k) for k in range(3)]
    for i, (x, y, r) in enumerate(spots):
        extra.append(add_object(f"Table{i}", table if i == 0 else table.copy(), mats if i == 0 else [], (x, y, 0), r, scene))
    return extra


def area_light(scene, name, loc, aim, energy, size, color):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy, ld.size, ld.color = energy, size, color
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(ob)


def render_still(ob, mats, path, engine):
    scene = bpy.context.scene
    bays = SIZES[0][0]
    hero = [ob] + street(scene, mats, bays * BAY + .5)
    me = bpy.data.meshes.new("Studio")
    s = 400.0
    me.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(principled("Studio", (.03, .032, .037), 0.0, .7))
    view = Vector((1.0, -1.0, 0.0)).normalized()                   # straight at the corner
    floor = bpy.data.objects.new("Floor", me)
    floor.location.z = -.34
    wall_ob = bpy.data.objects.new("Wall", me)
    wall_ob.location = -view * 62.0
    wall_ob.rotation_euler = (math.pi / 2, 0.0, math.pi / 4)
    for o in (floor, wall_ob):
        scene.collection.objects.link(o)
    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (.02, .021, .025, 1.0)
    scene.world = world

    along = Vector((1.0, 1.0, 0.0)).normalized()                   # to the right as seen
    up = Vector((0, 0, 1))
    mid = Vector((CUT / 2, CUT / 2, 0)) - view * 3
    at = lambda right, back, z: mid + along * right - view * back + up * z  # noqa: E731
    area_light(scene, "Key", at(-34, -40, 36), at(0, 0, 10), 21000, 10, (1.0, .91, .78))
    area_light(scene, "Fill", at(40, -30, 14), at(0, 0, 10), 3400, 24, (.52, .72, 1.0))
    area_light(scene, "Rim", at(18, 34, 44), at(0, 0, 16), 16000, 14, (.72, .85, 1.0))
    area_light(scene, "Wedge", at(16, 36, 12), at(20, 60, 12), 11000, 14, (1.0, .63, .34))

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens, cam_data.clip_end = 52.0, 1000.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = at(-9.0, -72.0, 13.5)
    cam.rotation_euler = (at(0, 0, 10.6) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    gallery_framing.configure_still(scene, path, engine, cycles_samples=128)
    bpy.context.view_layer.update()
    rc = gallery_framing.check_framing(scene, cam, hero=hero, elements=hero, stage=[floor, wall_ob])
    if rc:
        return rc
    bpy.ops.render.render(write_still=True)
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        print("ERROR: render produced no file", file=sys.stderr)
        return 7
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="also render a still to this path")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"))
    p.add_argument("--link-order", action="store_true", help="falsification: take part indices from collection.objects")
    p.add_argument("--plain-sort", action="store_true", help="falsification: take part indices from sorted(names)")
    p.add_argument("--keep-offsets", action="store_true", help="falsification: leave Reset Children off")
    p.add_argument("--no-turn", action="store_true", help="falsification: do not turn the bays round the corner")
    args = p.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = materials()
    kit = build_kit(mats)
    order = "link" if args.link_order else "plain" if args.plain_sort else "natural"
    ob = bpy.data.objects.new("Building", bpy.data.meshes.new("Building"))
    bpy.context.scene.collection.objects.link(ob)
    mod = ob.modifiers.new("Corner Building", "NODES")
    mod.node_group = build_tree(kit, mats, order, not args.keep_offsets, not args.no_turn)
    for size in SIZES[::-1]:                                       # ends on the size the still shows
        code = check(ob, *size)
        if code:
            return code
    if args.output:
        code = render_still(ob, mats, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("gn-corner-building OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
