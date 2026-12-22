"""Thirty-two chessmen share six meshes and still come in two woods.

A runnable example. Each kind of piece is modelled once; every piece on the
board is an object pointing at one of six meshes. The wood cannot live on the
mesh, because a white rook and a black rook use the same one, so it sits in a
material slot switched to ``link = 'OBJECT'``. The felt under the base is the
same for all, so its slot stays on the mesh. The position is the end of Paul
Morphy's "Opera Game" (Paris, 1858), replayed move by move. Checks, on the
evaluated objects:

- 3: thirty-two pieces use exactly six meshes;
- 4: every piece shows its own side's wood, and all share one felt;
- 5: the pieces stand on the squares the published final position gives, one to
  a square, and the captured ones stand off the board;
- 6: heights follow the FIDE table within its 10% and in its order, every base is
  40 to 50% of the height, and every piece rests on what is under it.

The trap: ``obj.material_slots[0].material = wood`` and ``obj.data.materials[0] =
wood`` both write to the mesh while the slot is on its default 'DATA' link. On a
shared mesh the last write wins and both armies turn the same color:
``--data-slots`` fails 4. Copying the mesh for each piece hides the mistake at
the price of 32 meshes: ``--copy-meshes`` fails 3. ``--no-capture`` leaves taken
pieces standing and fails 5; ``--tall-bishop`` fails 6.

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python linked_chess_set.py --
    blender --background --python linked_chess_set.py -- --data-slots   # must fail
    blender --background --python linked_chess_set.py -- --output c.png --engine cycles
"""
import argparse
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

# Shared Layer 1 framing measurement (render path only) — see gallery_framing.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
sys.dont_write_bytecode = True
import gallery_framing  # noqa: E402

# Centimetres. FIDE: king 9.5, queen 8.5, bishop 7, knight 6, rook 5.5, pawn 5, a square of 5 to 6.
SQUARE = 5.5
FIDE = {"King": 9.5, "Queen": 8.5, "Bishop": 7.0, "Knight": 6.0, "Rook": 5.5, "Pawn": 5.0}
BASE = {"King": 2.05, "Queen": 1.90, "Bishop": 1.62, "Knight": 1.46, "Rook": 1.34, "Pawn": 1.20}   # radius
LETTER = {"K": "King", "Q": "Queen", "R": "Rook", "B": "Bishop", "N": "Knight", "P": "Pawn"}
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"
FINAL = "1n1Rkb1r/p4ppp/4q3/4p1B1/4P3/8/PPP2PPP/2K5"          # as printed in the game collections
OPERA = ("e2e4 e7e5 g1f3 d7d6 d2d4 c8g4 d4e5 g4f3 d1f3 d6e5 f1c4 g8f6 f3b3 d8e7 b1c3 c7c6 c1g5 b7b5 "
         "c3b5 c6b5 c4b5 b8d7 e1c1 a8d8 d1d7 d8d7 h1d1 e7e6 b5d7 f6d7 b3b8 d7b8 d1d8").split()
CASTLES = {"e1c1": ("a1", "d1")}
SEGS = 64
WOOD, FELT = 0, 1


# --------------------------------------------------------------------------
# The six meshes
# --------------------------------------------------------------------------

def bead(r, z, h, n=7):
    """A half-round ring of height h standing out to radius r."""
    return [(r - h / 2 + h / 2 * math.sin(math.pi * i / n), z + h / 2 - h / 2 * math.cos(math.pi * i / n)) for i in range(n + 1)]


def curve(r0, z0, r1, z1, power, n=12):
    """A swept line from (r0, z0) to (r1, z1); power > 1 hugs r1, below 1 bulges."""
    return [(r1 + (r0 - r1) * (1 - i / n) ** power, z0 + (z1 - z0) * i / n) for i in range(n + 1)]


def foot(big):
    """The weighted base every piece shares: rounded foot, step and cushion."""
    r = big
    return ([(r - .07, 0), (r - .02, .02), (r, .07), (r, .36), (r - .03, .42), (r - .10, .45)]
            + [(r - .16, .47), (r - .17, .54)]
            + [(r - .17 - .34 * r * (1 - math.cos(t)), .54 + .42 * math.sin(t)) for t in (math.pi / 2 * i / 8 for i in range(1, 9))])


def lathe(bm, profile, segs=SEGS, felt=True, shape=None):
    """Revolve (radius, z) about Z and close both ends. The first cap is felt."""
    clean = [profile[0]]
    for p in profile[1:]:
        if (Vector(p) - Vector(clean[-1])).length > 1e-4:
            clean.append(p)
    rings = []
    for k, (r, z) in enumerate(clean):
        ring = []
        for i in range(segs):
            a = math.tau * i / segs
            rr, zz = shape(k, r, z, a) if shape else (r, z)
            ring.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), zz)))
        rings.append(ring)
    bottom = bm.faces.new(rings[0][::-1])
    bottom.material_index = FELT if felt else WOOD
    faces = [bm.faces.new(rings[-1])]
    for a, b in zip(rings, rings[1:]):
        faces += [bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i])) for i in range(segs)]
    for f in faces:
        f.material_index, f.smooth = WOOD, True


def ball(cz, r, n=14, start=0.0):
    """Profile of a ball; ``start`` trims the bottom so it sits in the part below."""
    a0 = -math.pi / 2 + start
    return [(max(r * math.cos(t), .012), cz + r * math.sin(t)) for t in (a0 + (math.pi / 2 - a0) * i / n for i in range(n + 1))]


def slab(bm, poly, half, bevel, frame):
    """A bevelled plate: polygon (a, b), thickness 2 * half."""
    rings = [[bm.verts.new(frame(a, b, c)) for a, b in poly] for c in (-half, half)]
    n = len(poly)
    faces = [bm.faces.new(rings[0]), bm.faces.new(rings[1][::-1])]
    faces += [bm.faces.new((rings[0][i], rings[1][i], rings[1][(i + 1) % n], rings[0][(i + 1) % n])) for i in range(n)]
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    edges = sorted({e for f in faces for e in f.edges if e.calc_face_angle(0) > .5}, key=lambda e: e.index)
    out = bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=3, profile=.5, affect="EDGES", clamp_overlap=True)
    for f in {f for f in faces if f.is_valid} | set(out["faces"]):
        f.material_index, f.smooth = WOOD, True


def king(bm):
    r = BASE["King"]
    lathe(bm, foot(r) + curve(r * .60, 1.0, .60, 5.15, 2.6) + bead(1.24, 5.15, .30) + bead(.98, 5.46, .20) + bead(.84, 5.67, .14)
          + curve(.66, 5.84, 1.16, 7.85, .72) + bead(1.30, 7.88, .20) + [(1.10, 8.10), (.98, 8.18), (.72, 8.36), (.42, 8.48), (.24, 8.54)]
          + bead(.34, 8.55, .14) + [(.16, 8.72), (.02, 8.73)])
    w, t, z0, z1 = .13, .40, 8.66, 9.5                               # cross with flared arms
    zc = z0 + .50
    poly = [(-.19, z0), (.19, z0), (w * .75, zc - w), (t, zc - .21), (t, zc + .21), (w * .75, zc + w), (.20, z1), (-.20, z1),
            (-w * .75, zc + w), (-t, zc + .21), (-t, zc - .21), (-w * .75, zc - w)]
    slab(bm, poly, .125, .045, lambda a, b, c: (c, a, b))


def queen(bm):
    r = BASE["Queen"]
    prof = (foot(r) + curve(r * .60, 1.0, .56, 4.70, 2.6) + bead(1.14, 4.70, .28) + bead(.90, 4.99, .18) + bead(.77, 5.18, .13)
            + curve(.60, 5.34, 1.06, 7.0, .85) + [(1.20, 7.30), (1.31, 7.56)])
    rim = len(prof) - 1
    prof += [(1.24, 7.62), (1.06, 7.42), (.86, 7.40), (.66, 7.62), (.36, 7.82), (.17, 7.90)] + ball(8.20, .30, start=.62)

    def shape(k, rr, z, a):                                         # nine points round the coronet
        lift = max(0.0, 1.0 - abs(k - rim - .5) / 1.6)
        return rr, z + .15 * lift * (abs(math.cos(4.5 * a)) ** .8 * 1.6 - 1.0)
    lathe(bm, prof, segs=90, shape=shape)


def bishop(bm):
    r = BASE["Bishop"]
    lathe(bm, foot(r) + curve(r * .60, 1.0, .46, 3.72, 2.4) + bead(1.00, 3.72, .25) + bead(.78, 3.98, .16) + bead(.66, 4.15, .12)
          + [(.50, 4.30), (.66, 4.48), (.82, 4.74), (.90, 5.02), (.90, 5.28), (.83, 5.56), (.69, 5.86), (.50, 6.14), (.31, 6.34), (.17, 6.44)]
          + ball(6.74, .26, start=.70))


def rook(bm):
    r = BASE["Rook"]
    lathe(bm, foot(r) + curve(r * .62, 1.0, .74, 3.30, 2.2) + bead(1.10, 3.30, .24) + bead(.94, 3.55, .15)
          + curve(.80, 3.72, 1.10, 4.42, 1.3, 6) + [(1.14, 4.46), (1.18, 4.50), (1.18, 4.92), (.80, 4.92), (.78, 4.74), (.02, 4.70)])
    for k in range(6):                                               # battlements
        mid, half = math.tau * k / 6, math.radians(21)
        arc = [mid - half + 2 * half * i / 8 for i in range(9)]
        poly = [(1.18 * math.cos(a), 1.18 * math.sin(a)) for a in arc] + [(.80 * math.cos(a), .80 * math.sin(a)) for a in reversed(arc)]
        slab(bm, poly, .38, .035, lambda a, b, c: (a, b, 5.12 + c))


def pawn(bm):
    r = BASE["Pawn"]
    lathe(bm, foot(r) + curve(r * .60, 1.0, .44, 3.08, 2.2) + bead(.88, 3.08, .22) + bead(.64, 3.31, .13) + ball(4.22, .78, 20, start=.60))


def carve_horse():
    """The knight's head as a distance field: rounded strokes blended together,
    then cut. Returns (points, quads). x forward, y across, z up, in cm."""
    import openvdb
    h = .034
    lo, hi = np.array((-1.75, -1.15, .75)), np.array((1.95, 1.15, 6.12))
    axes = [np.arange(a, b, h, dtype=np.float32) for a, b in zip(lo, hi)]
    x, y, z = np.meshgrid(*axes, indexing="ij")
    y = np.abs(y)                                                     # both sides the same

    def stroke(a, b, ra, rb, flat=1.0):
        """Tapered capsule from a to b, squashed across by ``flat``."""
        a, b = np.array(a, float), np.array(b, float)
        d = b - a
        px, py, pz = x - a[0], (y - a[1]) * flat, z - a[2]
        t = np.clip((px * d[0] + py * d[1] * flat + pz * d[2]) / max(d @ d, 1e-9), 0, 1)
        return np.sqrt((px - t * d[0]) ** 2 + (py - t * d[1] * flat) ** 2 + (pz - t * d[2]) ** 2) - (ra + (rb - ra) * t)

    def blend(a, b, k):
        q = np.clip(.5 + .5 * (b - a) / k, 0, 1)
        return b + (a - b) * q - k * q * (1 - q)

    def cut(a, b, k):
        return -blend(-a, b, k)

    body = stroke((-.02, 0, .95), (-.10, 0, 1.6), 1.02, .98, 1.05)
    body = blend(body, stroke((-.10, 0, 1.7), (-.52, 0, 3.0), .98, .84, 1.12), .30)
    body = blend(body, stroke((-.52, 0, 3.0), (-.26, 0, 4.35), .84, .66, 1.15), .30)
    body = blend(body, stroke((.36, 0, 1.75), (.18, 0, 2.7), .72, .52, 1.05), .35)      # breast
    head = stroke((.0, 0, 4.72), (.62, 0, 4.42), .62, .56, 1.22)                        # brow
    head = blend(head, stroke((.55, 0, 4.48), (1.32, 0, 3.72), .47, .33, 1.08), .16)    # nose
    head = blend(head, stroke((1.22, 0, 3.66), (1.38, 0, 3.52), .33, .29, 1.0), .10)    # muzzle
    head = blend(head, stroke((.62, 0, 3.82), (1.10, 0, 3.40), .24, .17, .85), .12)     # lower jaw
    head = blend(head, stroke((.18, .20, 3.98), (.24, .20, 3.92), .50, .50, 1.1), .10)  # cheek
    body = blend(body, head, .16)
    body = blend(body, stroke((.42, .36, 4.62), (.62, .38, 4.52), .13, .10), .07)       # brow ridge
    # ears, hollowed in front
    ear = stroke((-.16, .27, 5.10), (-.06, .31, 5.86), .21, .035)
    ear = cut(ear, stroke((.05, .33, 5.18), (.05, .34, 5.62), .11, .03), .03)
    body = blend(body, ear, .06)
    body = blend(body, stroke((.18, 0, 5.18), (.52, 0, 4.98), .14, .07, .8), .06)       # forelock
    # mane: overlapping locks that fall back from the crest
    crest = [(-.38, 5.36), (-.74, 5.06), (-1.02, 4.64), (-1.20, 4.16), (-1.32, 3.64), (-1.36, 3.10), (-1.32, 2.58), (-1.20, 2.12)]
    for i, (cx, cz) in enumerate(crest):
        ax, az = crest[min(i + 1, len(crest) - 1)][0] - crest[max(i - 1, 0)][0], crest[min(i + 1, len(crest) - 1)][1] - crest[max(i - 1, 0)][1]
        n = math.hypot(ax, az)
        tx, tz = ax / n, az / n                                       # down the crest; (-tz, tx) points into the neck
        lock = stroke((cx, .02, cz), (cx - tz * .62 + tx * .42, .52, cz + tx * .62 + tz * .42), .20, .12, 1.0)
        body = blend(body, lock, .035)
        body = blend(body, stroke((cx, 0, cz), (cx - tz * .4, 0, cz + tx * .4), .235, .24, 1.0), .05)
    # cuts: mouth, nostril, eye, cheek line, breast line
    body = cut(body, stroke((1.72, .0, 3.44), (.98, .0, 3.66), .045, .035, .12), .03)
    body = cut(body, stroke((1.44, .22, 3.76), (1.34, .30, 3.86), .075, .05), .04)
    body = cut(body, stroke((.50, .47, 4.44), (.70, .46, 4.36), .115, .075), .04)
    body = blend(body, stroke((.58, .385, 4.42), (.60, .385, 4.41), .098, .098), .015)  # eyeball
    arc = [(.20 + .60 * math.cos(t), 3.94 + .60 * math.sin(t)) for t in (math.radians(a) for a in range(120, 331, 21))]
    for (ax, az), (bx, bz) in zip(arc, arc[1:]):
        body = cut(body, stroke((ax, .66, az), (bx, .66, bz), .085, .085, 1.0), .05)
    body = np.maximum(body, .90 - z)                                  # flat where it meets the base
    grid = openvdb.FloatGrid()
    grid.background = 1.0
    grid.copyFromArray(body.astype(np.float32))
    pts, quads = grid.convertToQuads(isovalue=0.0)
    return np.asarray(pts, dtype=np.float32) * h + lo.astype(np.float32), np.asarray(quads)


def knight(bm):
    r = BASE["Knight"]
    lathe(bm, foot(r) + bead(1.16, .97, .16) + [(1.02, 1.14), (.02, 1.15)])
    pts, quads = carve_horse()
    pts[:, 2] += FIDE["Knight"] - pts[:, 2].max()                      # ear tips at the table height
    verts = [bm.verts.new(p) for p in pts.tolist()]
    for q in quads.tolist():
        f = bm.faces.new([verts[i] for i in q])
        f.material_index, f.smooth = WOOD, True


MODEL = {"King": king, "Queen": queen, "Bishop": bishop, "Knight": knight, "Rook": rook, "Pawn": pawn}


def make_mesh(kind, stretch=1.0):
    bm = bmesh.new()
    try:
        MODEL[kind](bm)
        if stretch != 1.0:
            bmesh.ops.scale(bm, vec=(1, 1, stretch), verts=bm.verts)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(kind)
        bm.to_mesh(me)
    finally:
        bm.free()
    if kind == "Bishop":                                              # the slanted cut in the mitre
        me = saw_mitre(me)
    if kind != "Knight":
        me.set_sharp_from_angle(angle=math.radians(38))
    return me


def saw_mitre(me):
    ob = bpy.data.objects.new("BishopRough", me)
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((.72, 0, 5.78)) @ Matrix.Rotation(math.radians(-52), 4, "Y")
                              @ Matrix.Diagonal((1.25, 3.0, .13, 1.0)))
        saw = bpy.data.meshes.new("Saw")
        bm.to_mesh(saw)
    finally:
        bm.free()
    blade = bpy.data.objects.new("Saw", saw)
    for o in (ob, blade):
        bpy.context.scene.collection.objects.link(o)
    mod = ob.modifiers.new("Mitre", "BOOLEAN")
    mod.object, mod.operation, mod.solver = blade, "DIFFERENCE", "EXACT"
    bpy.context.view_layer.update()
    out = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    out.name = "Bishop"
    for o in (ob, blade):
        bpy.data.objects.remove(o)
    bpy.data.meshes.remove(me)
    bpy.data.meshes.remove(saw)
    return out


# --------------------------------------------------------------------------
# The game
# --------------------------------------------------------------------------

def read_fen(fen):
    """{square: letter}, a8 first, as the notation is written."""
    board = {}
    for rank, line in zip("87654321", fen.split("/")):
        file = 0
        for ch in line:
            if ch.isdigit():
                file += int(ch)
            else:
                board["abcdefgh"[file] + rank] = ch
                file += 1
    return board


def play(no_capture=False):
    """Replay the game with numbered pieces. Returns (square -> ids, captured ids, id -> letter)."""
    letters, board = {}, {}
    for sq, ch in read_fen(START).items():
        letters[len(letters)] = ch
        board[sq] = [len(letters) - 1]
    taken = []
    for mv in OPERA:
        src, dst = mv[:2], mv[2:]
        mover = board[src].pop()
        there = board.setdefault(dst, [])
        if there and not no_capture:
            taken.append(there.pop())
        there.append(mover)
        if mv in CASTLES:
            a, b = CASTLES[mv]
            board.setdefault(b, []).append(board[a].pop())
    return {s: ids for s, ids in board.items() if ids}, taken, letters


def centre(sq):
    return Vector((("abcdefgh".index(sq[0]) - 3.5) * SQUARE, (int(sq[1]) - 4.5) * SQUARE, 0.0))


def jitter(i, amount):
    """Hand-placed: a small closed-form offset, different for every piece."""
    return Vector((math.sin(i * 2.399), math.cos(i * 1.713), 0.0)) * amount


TABLE_Z = -2.4                                                       # the board is 2.4 cm thick


def build(mats, data_slots=False, copy_meshes=False, no_capture=False, tall_bishop=False):
    meshes = {}
    for kind in FIDE:
        me = make_mesh(kind, 1.25 if tall_bishop and kind == "Bishop" else 1.0)
        me.materials.clear()
        me.materials.append(None)                                    # slot 0: filled in per object
        me.materials.append(mats["felt"])                            # slot 1: the same for everyone
        meshes[kind] = me
    board, taken, letters = play(no_capture)
    spots = {}
    for sq, ids in board.items():
        for i in ids:
            spots[i] = (centre(sq) + jitter(i, .16), False)
    count = {True: 0, False: 0}
    # each side's losses in two rows before the board: tall ones behind, knights in front
    for i in sorted(taken, key=lambda i: (letters[i] in "Nn", -FIDE[LETTER[letters[i].upper()]], i)):
        white = letters[i].isupper()
        k = count[white]
        count[white] += 1
        side = -1 if white else 1
        spots[i] = (Vector((side * (21.0 - (k % 3) * 5.4 - (k // 3) * 2.4), -4 * SQUARE - 7.2 - (k // 3) * 4.6, TABLE_Z)) + jitter(i, .3), True)
    pieces = []
    for i, ch in letters.items():
        kind, white = LETTER[ch.upper()], ch.isupper()
        me = meshes[kind].copy() if copy_meshes else meshes[kind]
        ob = bpy.data.objects.new(f"{'White' if white else 'Black'} {kind} {i}", me)
        at, off = spots[i]
        ob.location = at
        turn = math.pi / 2 if white else -math.pi / 2                # knights and mitres face the enemy
        if off:
            turn = .05 if white else math.pi + .65                  # and the captured ones face each other
        ob.rotation_euler.z = turn + .30 * math.sin(i * 1.9)
        wood = mats["white" if white else "black"]
        bpy.context.scene.collection.objects.link(ob)
        slot = ob.material_slots[WOOD]
        if not data_slots:
            slot.link = "OBJECT"                                     # must come before the assignment
        slot.material = wood
        pieces.append((ob, ch, i in taken))
    return pieces


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

def check(pieces, mats):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    used = {ob.data for ob, *_ in pieces}
    if len(pieces) != 32 or len(used) != 6:
        print(f"ERROR: {len(pieces)} pieces use {len(used)} meshes, not 32 and 6", file=sys.stderr)
        return 3
    wrong, felts = [], set()
    for ob, ch, _ in pieces:
        ev = ob.evaluated_get(dg)
        shown = ev.material_slots[WOOD].material
        felts.add(ev.material_slots[FELT].material.original)
        if shown is None or shown.original != mats["white" if ch.isupper() else "black"]:
            wrong.append(f"{ob.name} shows {shown.name if shown else None}")
    if wrong or felts != {mats["felt"]}:
        print(f"ERROR: {len(wrong)} of 32 pieces show the wrong wood ({', '.join(wrong[:3])}); {len(felts)} felts", file=sys.stderr)
        return 4
    seen, crowded, beside = {}, 0, 0
    for ob, ch, _ in pieces:                                         # read squares back from the scene, not from the game
        p = ob.evaluated_get(dg).matrix_world.translation
        f, r = p.x / SQUARE + 4, p.y / SQUARE + 4
        if 0 <= f < 8 and 0 <= r < 8:
            sq = "abcdefgh"[int(f)] + str(int(r) + 1)
            crowded += sq in seen
            slack = SQUARE / 2 - max(abs(f % 1 - .5), abs(r % 1 - .5)) * SQUARE - BASE[LETTER[ch.upper()]]
            crowded += slack < 0
            seen[sq] = ch
        else:
            beside += 1
    want = read_fen(FINAL)
    if seen != want or crowded or beside != 32 - len(want):
        bad = {s: (seen.get(s), want.get(s)) for s in set(seen) | set(want) if seen.get(s) != want.get(s)}
        print(f"ERROR: position differs from the published one at {len(bad)} squares {dict(sorted(bad.items())[:3])}, "
              f"{crowded} crowded, {beside} off the board", file=sys.stderr)
        return 5
    size, float_max = {}, 0.0
    for ob, ch, off in pieces:
        ev = ob.evaluated_get(dg)
        co = np.empty(len(ev.data.vertices) * 3, dtype=np.float32)
        ev.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        base = co[co[:, 2] < .5]
        size[LETTER[ch.upper()]] = (float(np.ptp(co[:, 2])), 2 * float(np.hypot(base[:, 0], base[:, 1]).max()))
        float_max = max(float_max, abs(ob.matrix_world.translation.z + float(co[:, 2].min()) - (TABLE_Z if off else 0.0)))
    off = {k: h / FIDE[k] - 1 for k, (h, _) in size.items()}
    heights = [size[k][0] for k in FIDE]
    ratio = {k: d / h for k, (h, d) in size.items()}
    if max(map(abs, off.values())) > .10 or heights != sorted(heights, reverse=True) \
            or min(ratio.values()) < .40 or max(ratio.values()) > .50 or float_max > 1e-3:
        print("ERROR: sizes " + ", ".join(f"{k} {h:.2f} cm base {ratio[k]:.0%}" for k, (h, _) in size.items())
              + f"; worst gap under a base {float_max:.4f} cm", file=sys.stderr)
        return 6
    print(f"32 pieces, {len(used)} meshes, {len(want)} on the board as published, {beside} beside it; heights within "
          f"{max(map(abs, off.values())):.1%} of the FIDE table, bases {min(ratio.values()):.0%} to {max(ratio.values()):.0%}")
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


def wood(name, dark, light, axis=2, scale=1.0, rough=.30, coat=.5, per_square=False):
    """Polished wood with the grain along ``axis`` of the object, shifted per object."""
    mat = principled(name, light, 0.0, rough)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = .12

    def add(kind, inputs=(), **props):
        n = nt.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in dict(inputs).items():
            if isinstance(v, bpy.types.NodeSocket):
                nt.links.new(v, n.inputs[k])
            else:
                n.inputs[k].default_value = v
        return n
    co = add("ShaderNodeTexCoord").outputs["Object"]
    if per_square:                                                   # every square is its own offcut
        cell = add("ShaderNodeVectorMath", {0: co, 1: (SQUARE, SQUARE, 99.0)}, operation="SNAP")
        rnd = add("ShaderNodeTexWhiteNoise", {"Vector": cell.outputs[0]}).outputs["Color"]
    else:
        info = add("ShaderNodeObjectInfo").outputs["Random"]
        rnd = add("ShaderNodeTexWhiteNoise", {"W": info}, noise_dimensions="1D").outputs["Color"]
    shift = add("ShaderNodeVectorMath", {0: rnd, 1: (40.0, 40.0, 40.0)}, operation="MULTIPLY").outputs[0]
    moved = add("ShaderNodeVectorMath", {0: co, 1: shift}, operation="ADD").outputs[0]
    stretch = [scale] * 3
    stretch[axis] = scale * .07
    grain = add("ShaderNodeVectorMath", {0: moved, 1: stretch}, operation="MULTIPLY").outputs[0]
    broad = add("ShaderNodeTexNoise", {"Vector": grain, "Scale": 1.1, "Detail": 5.0, "Roughness": .55, "Distortion": .8}).outputs["Fac"]
    fine = add("ShaderNodeTexNoise", {"Vector": grain, "Scale": 9.0, "Detail": 3.0, "Roughness": .7}).outputs["Fac"]
    both = add("ShaderNodeMath", {0: broad, 1: add("ShaderNodeMath", {0: fine, 1: .35}, operation="MULTIPLY").outputs[0]}, operation="ADD").outputs[0]
    ramp = add("ShaderNodeValToRGB", {"Fac": both})
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = .46, (*dark, 1)
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = .86, (*light, 1)
    nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    return mat


def materials():
    return {"white": wood("Boxwood", (.50, .27, .085), (.78, .52, .22), scale=1.3),
            "black": wood("Rosewood", (.040, .011, .006), (.230, .058, .026), scale=1.3, rough=.26),
            "felt": principled("GreenFelt", (.012, .085, .040), 0.0, .95)}


def add_object(name, bm, mats):
    me = bpy.data.meshes.new(name)
    try:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
    finally:
        bm.free()
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def make_board():
    """Sixty-four bevelled squares in a mitred frame with inlaid letters."""
    bm = bmesh.new()
    s = SQUARE / 2 - .012
    for f in range(8):
        for r in range(8):
            c = Vector(((f - 3.5) * SQUARE, (r - 4.5 + 1) * SQUARE, 0))
            low = [bm.verts.new(c + Vector((a * s, b * s, -.5))) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            mid = [bm.verts.new(c + Vector((a * s, b * s, -.035))) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            top = [bm.verts.new(c + Vector((a * (s - .035), b * (s - .035), 0))) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            faces = [bm.faces.new(top)]
            for lo, hi in ((low, mid), (mid, top)):
                faces += [bm.faces.new((lo[i], lo[(i + 1) % 4], hi[(i + 1) % 4], hi[i])) for i in range(4)]
            for q in faces:
                q.material_index = (f + r) % 2                       # a1 is dark
    squares = add_object("Squares", bm, [wood("Walnut", (.030, .012, .006), (.150, .060, .026), 1, .9, .28, .6, True),
                                         wood("Maple", (.46, .28, .125), (.70, .48, .26), 1, .9, .28, .6, True)])
    out = [squares]
    inner, outer = 4 * SQUARE, 4 * SQUARE + 3.6
    section = [(inner, -2.0), (inner, -.02), (inner + .05, .03), (inner + .30, .03), (inner + .36, -.03), (outer - .75, -.03), (outer - .62, -.10),
               (outer - .42, -.38), (outer - .20, -.55), (outer - .05, -.62), (outer, -.72), (outer, -1.85), (outer - .15, -2.0)]
    for k in range(4):                                               # each rail in its own length of wood
        rot = Matrix.Rotation(k * math.pi / 2, 4, "Z")
        bm = bmesh.new()
        ends = [[bm.verts.new((s * d, -d, z)) for d, z in section] for s in (-1, 1)]
        n = len(section)
        bm.faces.new(ends[0])
        bm.faces.new(ends[1][::-1])
        for i in range(n):
            f = bm.faces.new((ends[0][i], ends[0][(i + 1) % n], ends[1][(i + 1) % n], ends[1][i]))
            f.material_index = 1 if i == 2 else 0
        rail = add_object(f"Rail{k}", bm, [wood(f"RailWood{k}", (.055, .014, .007), (.200, .062, .026), 0, .8, .34, .25), principled(f"Stringing{k}", (.62, .42, .18), 0, .35)])
        rail.matrix_world = rot
        out.append(rail)
    for x in (-1, 1):
        for y in (-1, 1):
            bm = bmesh.new()
            bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=1.0, radius2=1.15, depth=.42,
                                  matrix=Matrix.Translation((x * (outer - 1.7), y * (outer - 1.7), TABLE_Z + .21)))
            out.append(add_object(f"Foot{x}{y}", bm, [principled(f"FootBrass{x}{y}", (.80, .55, .22), 1.0, .3)]))
    ink = principled("Inlay", (.74, .54, .27), 0.0, .4)
    for i in range(8):
        for body, at, rot in (("abcdefgh"[i], ((i - 3.5) * SQUARE, -inner - 1.55), 0), (str(i + 1), (-inner - 1.55, (i - 3.5) * SQUARE), 0),
                              ("abcdefgh"[i], ((i - 3.5) * SQUARE, inner + 1.55), math.pi), (str(i + 1), (inner + 1.55, (i - 3.5) * SQUARE), math.pi)):
            cu = bpy.data.curves.new("Letter", "FONT")
            cu.body, cu.size, cu.align_x, cu.align_y = body, 1.5, "CENTER", "CENTER"
            cu.materials.append(ink)
            ob = bpy.data.objects.new(f"Letter {body}", cu)
            ob.location, ob.rotation_euler.z = (*at, -.022), rot
            bpy.context.scene.collection.objects.link(ob)
            out.append(ob)
    return out


def area_light(scene, name, loc, aim, energy, size, color):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy, ld.size, ld.color = energy, size, color
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(ob)


def render_still(pieces, path, engine):
    scene = bpy.context.scene
    hero = [ob for ob, *_ in pieces] + make_board()
    me = bpy.data.meshes.new("Studio")
    s = 900.0
    me.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(principled("Studio", (.03, .032, .037), 0.0, .7))
    floor, wall = bpy.data.objects.new("Floor", me), bpy.data.objects.new("Wall", me)
    floor.location.z = TABLE_Z
    wall.location, wall.rotation_euler = (0, 150, 0), (math.pi / 2, 0, 0)
    for o in (floor, wall):
        scene.collection.objects.link(o)
    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (.02, .021, .025, 1.0)
    scene.world = world
    area_light(scene, "Key", (-62, -30, 72), (0, 0, 0), 84000, 26, (1.0, .94, .85))
    area_light(scene, "Fill", (80, -70, 40), (0, 0, 0), 24000, 60, (.72, .84, 1.0))
    area_light(scene, "Rim", (104, 58, 52), (0, 0, 2), 80000, 30, (.80, .90, 1.0))
    area_light(scene, "Wedge", (50, 100, 40), (70, 150, 30), 42000, 40, (1.0, .63, .34))
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens, cam_data.clip_end = 45.0, 3000.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (26, -92, 36)
    cam.rotation_euler = (Vector((-1.8, -13.0, .2)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    gallery_framing.configure_still(scene, path, engine, cycles_samples=128)
    bpy.context.view_layer.update()
    rc = gallery_framing.check_framing(scene, cam, hero=hero, elements=hero, stage=[floor, wall])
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
    p.add_argument("--data-slots", action="store_true", help="falsification: leave the wood's slot linked to the mesh")
    p.add_argument("--copy-meshes", action="store_true", help="falsification: a mesh copy for every piece")
    p.add_argument("--no-capture", action="store_true", help="falsification: captured pieces stay on their squares")
    p.add_argument("--tall-bishop", action="store_true", help="falsification: a bishop a quarter too tall")
    args = p.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = materials()
    pieces = build(mats, args.data_slots, args.copy_meshes, args.no_capture, args.tall_bishop)
    code = check(pieces, mats)
    if code:
        return code
    if args.output:
        code = render_still(pieces, os.path.abspath(args.output), args.engine)
        if code:
            return code
        print(f"rendered still {args.output}")
    print("linked-chess-set OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
