"""A procedural broadcast test card written with one foreach_set — a runnable example.

Witnesses the `bpy.types.Image` pixel-buffer contract. `Image.pixels` is a flat,
row-major, bottom-left-origin float buffer that is ALWAYS RGBA: `channels == 4`
and `len(pixels) == width * height * 4` even when the image is created with
`alpha=False`, so RGB-stride writes raise. A byte image (the default) stores
8 bits per channel — every float written round-trips through quantization with
max error exactly <= 0.5/255 and strictly > 0 — while `float_buffer=True` stores
float32 and round-trips to ~1e-7. `Image.scale()` reallocates the buffer, so a
`foreach_get` into a stale-size list raises TypeError instead of silently
shearing rows.

The save lifecycle is the trap (identical on 4.5 LTS and 5.1): `Image.save()`
on a GENERATED image silently flips `source` to 'FILE' and drops the in-memory
buffer (`has_data` becomes False). Every later `pixels` read silently re-loads
from whatever sits at that path — the check proves it by overwriting the file
with a different image and reading the imposter's pixels back through the
original datablock. `save_render()` writes the same PNG but leaves
`source` == 'GENERATED' and the buffer intact and exact.

Row order is witnessed outside Blender: the byte image is saved as a PNG
and its rows are decoded with zlib + struct alone. PNG stores the top row
first, so a bottom-left origin puts pixel (0, 0) — the origin marker — in
the file's LAST row. A foreach_set -> foreach_get round trip cannot see row
order; it reads back the order it wrote. ``--wrong-origin`` writes the card
top-down through Blender, so the saved PNG has the marker on top and the
row check exits 13. That is the falsifier (``--same-axis`` in
export-preset-axis).

By default it runs only the correctness check (no render) — the CI smoke
check. Pass --output to also render a still:

    blender --background --python image_pixels_testcard.py --                 # check only
    blender --background --python image_pixels_testcard.py -- --wrong-origin  # must fail
    blender --background --python image_pixels_testcard.py -- --output t.png  # + render
"""
import atexit
import shutil
import bpy, sys, os, math, argparse, tempfile, struct, zlib

# Shared Layer 1 framing measurement (render path only) — see
# gallery_framing.py for the __file__-relative import shim this relies on.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import gallery_framing  # noqa: E402

W, H = 512, 288
BYTE_TOL = 0.5 / 255.0 + 1e-6   # 8-bit quantization: round(v*255)/255, worst case half a step
FLOAT_TOL = 1e-6                # float32 storage of float64 Python values

# Saturated neon take on the classic seven SMPTE bars.
BARS = [
    (0.92, 0.92, 0.92), (0.95, 0.82, 0.10), (0.10, 0.90, 0.85),
    (0.15, 0.85, 0.25), (0.90, 0.15, 0.80), (0.95, 0.20, 0.15),
    (0.15, 0.30, 0.95),
]


def pattern(x, y):
    """Closed-form test-card color at pixel (x, y), origin bottom-left.

    Values are deliberately off the 1/255 grid so byte quantization is
    measurable: a byte image that round-trips these exactly is a failure.
    """
    u, v = x / (W - 1), y / (H - 1)
    if v < 0.14:
        # bottom row: castellated PLUGE-style blocks, plus a bright white
        # origin marker in the bottom-left cell — if a consumer assumes a
        # top-down origin, the marker visibly jumps to the top of the frame
        cell = int(u * 9)
        if cell == 0:
            r = g = b = 0.92
        else:
            r = g = b = (0.04, 0.10)[cell % 2]
    elif v < 0.30:
        # luminance ramp: black -> white, shows 8-bit banding
        r = g = b = u * 0.97
    else:
        r, g, b = BARS[min(int(u * len(BARS)), len(BARS) - 1)]
        # center circle outline, the test-card signature
        d = math.hypot((u - 0.5) * (W / H), v - 0.64)
        if abs(d - 0.31) < 0.012:
            r, g, b = 0.03, 0.03, 0.03
    return r, g, b, 1.0


def flat_pattern(flip_origin=False):
    """The whole card as one flat RGBA buffer in pixel-buffer order:
    row-major from the BOTTOM row up, 4 floats per pixel."""
    buf = [0.0] * (W * H * 4)
    i = 0
    for y in range(H):
        y_src = (H - 1 - y) if flip_origin else y
        for x in range(W):
            buf[i:i + 4] = pattern(x, y_src)
            i += 4
    return buf


def read_png_rows(path):
    """Decode an 8-bit RGB/RGBA PNG with zlib + struct alone — no bpy, so
    Blender cannot vouch for itself. Returns (width, height, rows); rows[0] is
    the file's first (TOP) row, each row a list of per-pixel float tuples."""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG")
    pos, idat, ihdr = 8, [], None
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
    w, h, depth, ctype, _, _, interlace = ihdr
    if depth != 8 or ctype not in (2, 6) or interlace:
        raise ValueError(f"unsupported PNG layout depth={depth} color={ctype} interlace={interlace}")
    ch = 3 if ctype == 2 else 4
    raw = zlib.decompress(b"".join(idat))
    stride = w * ch
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(h):
        f, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):  # undo the per-row filter (PNG spec section 9)
            a = line[x - ch] if x >= ch else 0
            b, c = prev[x], (prev[x - ch] if x >= ch else 0)
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + ((a + b) >> 1)) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        rows.append([tuple(v / 255.0 for v in line[x * ch:x * ch + ch]) for x in range(w)])
    return w, h, rows


def is_marker_row(row):
    """The PLUGE row: bright origin marker at x=0, dark block at x=100 (the
    top bar row is bright at x=0 too, but yellow at x=100)."""
    return row[0][0] > 0.85 and row[100][0] < 0.2


def fail(msg, code):
    print(f"ERROR: {msg}", file=sys.stderr)
    return code


def check(wrong_origin=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    expected = flat_pattern()
    written = flat_pattern(flip_origin=True) if wrong_origin else expected

    # -- buffer geometry: always RGBA, even with alpha=False ----------------
    img = bpy.data.images.new("TestCard", W, H, alpha=False)
    if img.channels != 4 or len(img.pixels) != W * H * 4:
        return fail(f"expected RGBA buffer ({W*H*4}), got channels={img.channels} "
                    f"len={len(img.pixels)}", 3)
    try:
        img.pixels.foreach_set([0.0] * (W * H * 3))  # RGB stride
        return fail("RGB-stride foreach_set was accepted — buffer is not always RGBA", 3)
    except TypeError:
        pass

    # -- byte image: one bulk write, quantized round-trip --------------------
    # A foreach_set -> foreach_get round trip is blind to row order (it reads
    # back the same flat order it wrote), so it witnesses quantization only.
    img.pixels.foreach_set(written)
    got = [0.0] * (W * H * 4)
    img.pixels.foreach_get(got)
    byte_err = max(abs(a - b) for a, b in zip(written, got))
    if byte_err > BYTE_TOL:
        return fail(f"byte round-trip error {byte_err:.7f} > {BYTE_TOL:.7f}", 4)
    if byte_err <= 0.0:
        return fail("byte image round-tripped exactly — storage is not 8-bit, "
                    "the quantization contract is broken", 4)

    # -- row order, through Blender's PNG encoder and an independent decoder --
    # PNG stores the TOP row first. If pixels[0] is the bottom-left pixel, the
    # file's last row is buffer row 0 and carries the origin marker.
    tmpdir = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, tmpdir, ignore_errors=True)  # #574
    img.filepath_raw = os.path.join(tmpdir, "orient.png")
    img.file_format = 'PNG'
    img.save()
    pw, ph, rows = read_png_rows(img.filepath_raw)
    if (pw, ph) != (W, H):
        return fail(f"saved PNG is {pw}x{ph}, expected {W}x{H}", 13)
    marker_rows = [k for k, row in enumerate(rows) if is_marker_row(row)]
    row_err = 0.0
    for k, row in enumerate(rows):
        base = (H - 1 - k) * W * 4  # PNG row k (top first) is buffer row H-1-k
        for x in range(W):
            for c in range(3):
                row_err = max(row_err, abs(row[x][c] - expected[base + x * 4 + c]))
    span = f"{marker_rows[0]}..{marker_rows[-1]}" if marker_rows else "none"
    if row_err > BYTE_TOL or not is_marker_row(rows[-1]):
        return fail(f"PNG rows do not put pixel (0, 0) at the bottom-left: max error "
                    f"{row_err:.4f} vs the bottom-up card (tol {BYTE_TOL:.5f}), origin "
                    f"marker in PNG rows {span} of 0..{H - 1}", 13)

    # -- float image: same write, float32-exact round-trip -------------------
    fimg = bpy.data.images.new("TestCardF", W, H, alpha=True, float_buffer=True)
    if not fimg.is_float:
        return fail("float_buffer=True did not produce a float image", 5)
    fimg.pixels.foreach_set(expected)
    fgot = [0.0] * (W * H * 4)
    fimg.pixels.foreach_get(fgot)
    float_err = max(abs(a - b) for a, b in zip(expected, fgot))
    if float_err > FLOAT_TOL:
        return fail(f"float round-trip error {float_err:.2e} > {FLOAT_TOL:.0e}", 5)

    # -- scale() reallocates: stale-size bulk reads must raise ---------------
    half = bpy.data.images.new("Half", W, H, alpha=True)
    half.pixels.foreach_set(expected)
    stale = [0.0] * (W * H * 4)
    half.scale(W // 2, H // 2)
    if len(half.pixels) != (W // 2) * (H // 2) * 4:
        return fail(f"scale() did not reallocate: len={len(half.pixels)}", 6)
    try:
        half.pixels.foreach_get(stale)
        return fail("foreach_get accepted a stale-size buffer after scale()", 6)
    except TypeError:
        pass

    # -- the save() trap: source flips to FILE and pixels re-source from disk --
    trap = bpy.data.images.new("Trap", W, H, alpha=True, float_buffer=True)
    trap.pixels.foreach_set(expected)
    trap.filepath_raw = os.path.join(tmpdir, "trap.png")
    trap.file_format = 'PNG'
    trap.save()
    if trap.source != 'FILE' or trap.has_data:
        return fail(f"save() contract changed: source={trap.source} "
                    f"has_data={trap.has_data} (expected FILE / False)", 7)
    # overwrite the file with a mid-gray card BEFORE touching trap.pixels;
    # if the buffer were still in memory the read below would return the card
    imposter = bpy.data.images.new("Imposter", W, H, alpha=True)
    gray = 154.0 / 255.0  # exactly representable in 8-bit, no quantization noise
    imposter.pixels.foreach_set([gray] * (W * H * 4))
    imposter.filepath_raw = trap.filepath_raw
    imposter.file_format = 'PNG'
    imposter.save()
    tgot = [0.0] * (W * H * 4)
    trap.pixels.foreach_get(tgot)  # silently re-loaded from the PNG on disk
    trap_err = max(abs(v - gray) for v in tgot)
    if trap_err > BYTE_TOL:
        return fail(f"pixels did not re-source from disk after save() "
                    f"(max dev from imposter gray {trap_err:.4f}) — the buffer-drop "
                    "trap this example documents has vanished", 7)

    # -- save_render() is the non-destructive path ----------------------------
    keep = bpy.data.images.new("Keep", W, H, alpha=True, float_buffer=True)
    keep.pixels.foreach_set(expected)
    keep.save_render(os.path.join(tmpdir, "keep.png"))
    if keep.source != 'GENERATED':
        return fail(f"save_render() flipped source to {keep.source}", 8)
    kgot = [0.0] * (W * H * 4)
    keep.pixels.foreach_get(kgot)
    keep_err = max(abs(a - b) for a, b in zip(expected, kgot))
    if keep_err > FLOAT_TOL:
        return fail(f"save_render() disturbed the buffer (err {keep_err:.2e})", 8)

    # -- byte sRGB image: PNG save/reload round-trips at quantization --------
    disk = bpy.data.images.new("Disk", W, H, alpha=True)
    disk.pixels.foreach_set(expected)
    disk.filepath_raw = os.path.join(tmpdir, "disk.png")
    disk.file_format = 'PNG'
    disk.save()
    reloaded = bpy.data.images.load(disk.filepath_raw)
    rgot = [0.0] * (W * H * 4)
    reloaded.pixels.foreach_get(rgot)
    disk_err = max(abs(a - b) for a, b in zip(expected, rgot))
    if disk_err > BYTE_TOL:
        return fail(f"byte PNG save/reload error {disk_err:.7f} > {BYTE_TOL:.7f}", 9)

    print(f"byte round-trip max err {byte_err:.7f} (tol {BYTE_TOL:.7f}, must be > 0), "
          f"PNG rows vs bottom-up card {row_err:.7f}, origin marker in PNG rows "
          f"{span} of 0..{H - 1}, float {float_err:.2e} (tol {FLOAT_TOL:.0e}), post-save() imposter read "
          f"max dev {trap_err:.7f} (buffer really dropped), save_render() "
          f"{keep_err:.2e}, byte PNG reload {disk_err:.7f}")
    return 0


def eevee_engine_id():
    return 'BLENDER_EEVEE' if bpy.app.version >= (5, 0, 0) else 'BLENDER_EEVEE_NEXT'


def render_still(path, engine):
    import bmesh
    from mathutils import Vector
    scene = bpy.context.scene
    # Standard view transform, always: AgX lifts the stage toward grey and
    # washes the bars pastel (docs/VISUAL-STYLE.md)
    scene.view_settings.view_transform = 'Standard'

    # the card itself: a byte sRGB image, written with the one bulk call
    card = bpy.data.images.new("TestCard", W, H, alpha=False)
    card.pixels.foreach_set(flat_pattern())

    def principled(name, base, rough, metallic=0.0, emit=None, estr=0.0):
        m = bpy.data.materials.new(name)
        if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
            m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*base, 1.0)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metallic
        if emit is not None:
            b.inputs["Emission Color"].default_value = (*emit, 1.0)
            b.inputs["Emission Strength"].default_value = estr
        return m

    def box(name, dims, mat, loc, bevel=0.0):
        """A world-dimensioned box; a small bevel catches a machined edge line."""
        me = bpy.data.meshes.new(name)
        bm = bmesh.new()
        try:
            bmesh.ops.create_cube(bm, size=1.0)
            bmesh.ops.scale(bm, vec=Vector(dims), verts=bm.verts)
            for f in bm.faces:
                f.smooth = bevel > 0.0
            bm.to_mesh(me)
        finally:
            bm.free()
        me.materials.append(mat)
        ob = bpy.data.objects.new(name, me)
        ob.location = loc
        scene.collection.objects.link(ob)
        if bevel > 0.0:
            mod = ob.modifiers.new("EdgeBevel", 'BEVEL')
            mod.width = bevel
            mod.segments = 3
            mod.limit_method = 'ANGLE'
        return ob

    # -- the monitor: a broadcast reference display on a walnut desk ---------
    # screen: emissive plane textured with the card (16:9, 3.2 wide), centered
    # at viewing height on its stand; everything stands on the desk top at dz
    sw, sh = 3.2, 1.8
    dz = 0.78
    scr_z = 1.61 + dz
    screen_me = bpy.data.meshes.new("Screen")
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        # a UV layer must exist explicitly — without UVs every fragment
        # samples texel (0,0) and the screen renders one flat color
        uv = bm.loops.layers.uv.new("UVMap")
        for face in bm.faces:
            for loop in face.loops:
                loop[uv].uv = (loop.vert.co.x + 0.5, loop.vert.co.y + 0.5)
        bm.to_mesh(screen_me)
    finally:
        bm.free()
    smat = bpy.data.materials.new("CardEmit")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        smat.use_nodes = True
    nodes, links = smat.node_tree.nodes, smat.node_tree.links
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = card
    tex.interpolation = 'Closest'   # keep the pixel grid honest up close
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.4
    # matte: specular off so the wall/floor horizon never reflects as a line
    # across the witness data; emission 1.0 so the card reads exactly
    bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 1.0
    screen_me.materials.append(smat)
    screen = bpy.data.objects.new("Screen", screen_me)
    screen.scale = (sw, sh, 1.0)
    screen.rotation_euler = (math.radians(90), 0.0, 0.0)
    screen.location = (0.0, 0.0, scr_z)
    scene.collection.objects.link(screen)

    # case: a slim beveled bezel frame over a stepped rear electronics housing
    case_mat = principled("CasePolymer", (0.030, 0.034, 0.042), 0.38)
    metal_mat = principled("StandMetal", (0.055, 0.060, 0.070), 0.36, metallic=0.7)
    hood_mat = principled("HoodMatte", (0.022, 0.023, 0.026), 0.7)
    box("Case", (sw + 0.18, 0.07, sh + 0.24), case_mat, (0.0, 0.037, scr_z - 0.03), bevel=0.025)
    box("Housing", (sw - 0.55, 0.26, sh - 0.40), case_mat, (0.0, 0.20, scr_z), bevel=0.05)
    box("HousingVent", (sw - 1.2, 0.03, 0.30), metal_mat, (0.0, 0.34, scr_z + 0.40), bevel=0.01)
    # broadcast sun hood: shallow top and side shades that frame the picture
    hood_d = 0.34
    top_z = scr_z + sh / 2 + 0.108
    box("HoodTop", (sw + 0.25, hood_d, 0.035), hood_mat, (0.0, -hood_d / 2 + 0.01, top_z), bevel=0.01)
    for sx in (-1.0, 1.0):
        box("HoodSide", (0.035, hood_d, sh + 0.30), hood_mat,
            (sx * (sw / 2 + 0.108), -hood_d / 2 + 0.01, scr_z - 0.02), bevel=0.01)
    # machined stand: neck + base plate on the desk
    box("Neck", (0.30, 0.14, 0.64), metal_mat, (0.0, 0.14, 0.37 + dz), bevel=0.025)
    box("Base", (1.45, 0.85, 0.07), metal_mat, (0.0, 0.12, 0.035 + dz), bevel=0.03)
    # bottom-bezel controls: a row of input keys and the power LED
    key_mat = principled("Keys", (0.10, 0.105, 0.115), 0.45, metallic=0.4)
    bez_z = scr_z - sh / 2 - 0.09
    for i in range(5):
        box("Key", (0.11, 0.02, 0.035), key_mat, (0.55 + 0.15 * i, -0.004, bez_z), bevel=0.006)
    glow_mat = principled("Glow", (0.0, 0.0, 0.0), 0.5, emit=(0.10, 0.85, 0.75), estr=6.0)
    box("LED", (0.05, 0.02, 0.02), glow_mat, (1.42, -0.006, bez_z))

    # the desk: walnut top on two dark drawer pedestals
    walnut = principled("Walnut", (0.13, 0.065, 0.03), 0.42)
    grain = walnut.node_tree
    wave = grain.nodes.new("ShaderNodeTexWave")
    wave.bands_direction = 'Y'      # grain runs along the desk's length
    wave.inputs["Scale"].default_value = 3.5
    wave.inputs["Distortion"].default_value = 7.0
    wave.inputs["Detail"].default_value = 4.0
    ramp = grain.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.085, 0.040, 0.018, 1.0)
    ramp.color_ramp.elements[1].color = (0.19, 0.10, 0.05, 1.0)
    grain.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
    grain.links.new(ramp.outputs["Color"], grain.nodes["Principled BSDF"].inputs["Base Color"])
    cab_mat = principled("Cabinet", (0.035, 0.037, 0.042), 0.55)
    desk = [box("DeskTop", (5.0, 1.7, 0.08), walnut, (0.0, 0.25, dz - 0.04), bevel=0.02)]
    for sx in (-1.0, 1.0):
        desk.append(box("DeskPedestal", (1.1, 1.5, dz - 0.08), cab_mat,
                        (sx * 1.85, 0.30, (dz - 0.08) / 2), bevel=0.015))
        for k in range(2):
            desk.append(box("DeskDrawer", (0.95, 0.02, 0.26), cab_mat,
                            (sx * 1.85, -0.455, 0.20 + 0.32 * k), bevel=0.01))
            desk.append(box("DeskPull", (0.30, 0.03, 0.025), metal_mat,
                            (sx * 1.85, -0.475, 0.26 + 0.32 * k), bevel=0.006))

    # -- stage: near-black floor + back wall, matte --------------------------
    stage_mat = principled("Studio", (0.03, 0.032, 0.037), 0.7)
    floor_me = bpy.data.meshes.new("Floor")
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=30.0)
        bm.to_mesh(floor_me)
    finally:
        bm.free()
    floor_me.materials.append(stage_mat)
    floor = bpy.data.objects.new("Floor", floor_me)
    scene.collection.objects.link(floor)
    wall = bpy.data.objects.new("Wall", floor_me.copy())
    wall.location = (0.0, 8.5, 0.0)
    wall.rotation_euler = (math.radians(90), 0.0, 0.0)
    scene.collection.objects.link(wall)

    world = bpy.data.worlds.new("World")
    if bpy.app.version < (5, 0, 0):  # use_nodes is deprecated on 5.x (removed in 6.0)
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.021, 0.025, 1.0)
    scene.world = world

    # -- lighting: shaped warm key, cool fill/rim, warm pool on the wall -----
    def light(name, loc, target, energy, size, col):
        ld = bpy.data.lights.new(name, 'AREA')
        ld.energy = energy
        ld.size = size
        ld.color = col
        ob = bpy.data.objects.new(name, ld)
        ob.location = loc
        # aim exactly at the target — a guessed euler is how stray bands happen
        d = Vector(target) - Vector(loc)
        ob.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
        scene.collection.objects.link(ob)

    light("Key", (-4.0, -5.0, 6.0 + dz), (0.0, 0.0, 1.3 + dz), 420.0, 5.0, (1.0, 0.96, 0.9))
    light("Fill", (4.2, -1.8, 2.4 + dz), (0.0, 0.0, 1.5 + dz), 55.0, 9.0, (0.75, 0.85, 1.0))
    light("Rim", (3.4, 2.8, 3.4 + dz), (0.3, 0.0, 1.6 + dz), 320.0, 3.0, (0.6, 0.78, 1.0))
    # the signature: a warm pool raking the back wall behind the subject;
    # aimed at the wall well above the floor seam so the seam stays in shadow
    light("Wedge", (3.2, 5.2, 6.2 + dz), (2.4, 8.5, 4.2 + dz), 500.0, 5.0, (1.0, 0.76, 0.5))

    # camera: 50 mm, slightly above the subject, tracking an empty on it
    target = bpy.data.objects.new("AimTarget", None)
    target.location = (0.0, 0.0, 1.12 + dz)
    scene.collection.objects.link(target)
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (-4.3, -8.0, 2.85 + dz)
    con = cam.constraints.new('TRACK_TO')
    con.target = target
    scene.collection.objects.link(cam)
    scene.camera = cam

    scene.render.engine = 'CYCLES' if engine == 'cycles' else eevee_engine_id()
    if engine == 'cycles':
        scene.cycles.samples = 32
    else:
        scene.eevee.taa_render_samples = 64
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = path
    bpy.context.view_layer.update()
    # Layer 1 framing gate before the beauty render (exit 10 on violation):
    # the hero is the monitor; the desk is its support and, like the floor,
    # may run out of frame (the bottom crop is the composition)
    monitor = [o for o in scene.objects if o.type == 'MESH'
               and not o.name.startswith(("Floor", "Wall", "Desk"))]
    desk_parts = [o for o in scene.objects if o.name.startswith("Desk")]
    fcode = gallery_framing.check_framing(scene, cam, hero=monitor,
                                          elements=monitor,
                                          stage=[floor, wall] + desk_parts)
    if fcode:
        return fcode
    bpy.ops.render.render(write_still=True)
    return 0 if os.path.exists(path) and os.path.getsize(path) > 0 else 12


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=None, help="optional: render a still PNG here")
    p.add_argument("--engine", default="eevee", choices=("eevee", "cycles"),
                   help="render engine for --output (cycles for GPU-less hosts)")
    p.add_argument("--wrong-origin", action="store_true",
                   help="write the card top-down (must fail)")
    args = p.parse_args(argv)

    code = check(wrong_origin=args.wrong_origin)
    if code:
        return code

    if args.output:
        rcode = render_still(os.path.abspath(args.output), args.engine)
        if rcode:
            if rcode == 12:
                print("ERROR: render produced no file", file=sys.stderr)
            return rcode
        print(f"rendered still {args.output}")

    print("image-pixels-testcard OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback; traceback.print_exc(); print(f"FATAL: {e}", file=sys.stderr); sys.exit(1)
