"""Gallery asset-quality measurement — the numeric form of the Layer 1
"modeled with intent" rule (docs/VISUAL-STYLE.md).

gallery_framing measures where the subject sits in the frame. This module
measures the subject itself: whether the model reads as designed rather
than placeholder. Same call pattern: render-path only (the check-only path
never imports it), printed measured values, non-zero exit on violation.

Floors (calibrated against the gallery's own best- and weakest-modeled
assets — the calibration table lives in docs/VISUAL-STYLE.md):

- **materials** — distinct materials across the hero's parts. A single
  flat Principled slot across an entire prop is the gallery's most
  reliable placeholder predictor.
- **parts** — named mesh or curve parts the hero is assembled from, excluding
  default datablock names (Cube, Sphere, Plane, ...). Designed assets are
  assembled, not dumped.
- **edge90** — fraction of manifold mesh edges whose dihedral angle is
  90° ± EDGE90_DEG. Unbroken right angles everywhere means no bevel, no
  chamfer, no shading break — manufactured props catch light on treated
  edges. (Fraction, not count: big props carry honest structural corners.)
- **compactness** — silhouette perimeter²/area from an alpha matte of the
  hero (the same EEVEE matte approach gallery_framing uses for fill).
  Scale-invariant: a rectangle scores ~16–20, a circle ~12.6, a prop with
  fixtures, cutouts, and protrusions scores higher.

The floors are a cheap filter, not the standard — see the Goodhart note in
docs/VISUAL-STYLE.md. Bolting meaningless greebles onto a box satisfies
every number here and still fails the asset sheet, which is the deciding
gate.

Sharing mechanism matches gallery_framing: consumers add the examples
directory to sys.path from their own __file__ and import this module. The
check-only path of every example stays free of it, so smoke runtimes are
unaffected.
"""
import json
import math
import os
import sys
import tempfile

import bpy
import bmesh

EXIT_ASSET_QUALITY = 11

# Calibrated against reference assets (collision-hull-proxy,
# custom-normals-shade, vertex-weight-limit, lod-decimate-chain) and the
# gallery's weakest; the measurement table lives in docs/VISUAL-STYLE.md.
MATERIALS_MIN = 2         # for heroes with >= 2 parts (see scope note below)
DOMINANT_MAT_MAX = None   # DROPPED as a gate floor (docs/VISUAL-STYLE.md § Asset quality);
                          # the dominant share is printed as information only.
EDGE90_DEG = 2.0          # window around a right angle, degrees
EDGE90_MAX_FRAC = 0.75    # gear teeth peak at 0.667; raw boxes score 1.0
COMPACTNESS_MIN = None    # DROPPED as a gate floor: soccer-ball 10.0,
                          # bmesh-gear 18.3, turntable 19.1 are genuinely
                          # good low-scorers. Printed as information only.
PARTS_MIN = None          # DROPPED: vertex-weight-limit's mech arm is a
                          # single skinned mesh and is reference-quality.
                          # Naming (no default names) is kept instead.

MATTE_WIDTH = 320
ALPHA_THRESHOLD = 0.5

DEFAULT_NAMES = {
    "cube", "sphere", "uvsphere", "plane", "cylinder", "cone", "torus",
    "grid", "monkey", "suzanne", "icosphere", "circle", "beziercurve",
}


def _eevee_id():
    return "BLENDER_EEVEE" if bpy.app.version >= (5, 0, 0) else "BLENDER_EEVEE_NEXT"


def _as_list(objs):
    if objs is None:
        return []
    if isinstance(objs, bpy.types.Object):
        return [objs]
    return [ob for ob in objs if ob is not None]


def _hero_meshes(hero):
    """(name, data, object) per hero part. A part is a mesh object or a
    curve object (a beveled Bezier tube is a renderable part authored on
    bpy.types.Curve — curve-bevel-arc). Both datablocks carry `.materials`;
    geometry is read through _part_mesh."""
    meshes = []
    for ob in hero:
        if ob.type in ("MESH", "CURVE") and ob.data is not None:
            meshes.append((ob.name, ob.data, ob))
    return meshes


def _edge90_counts(me):
    total = right = degenerate = 0
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        for e in bm.edges:
            if len(e.link_faces) != 2:
                continue
            n1 = e.link_faces[0].normal
            n2 = e.link_faces[1].normal
            # A zero-area face has a zero-length normal, and Vector.angle
            # RAISES on one. Reporting beats throwing: a degenerate face is
            # a real defect the caller should hear about, not a crash that
            # hides every other measurement on the asset.
            if n1.length_squared <= 0.0 or n2.length_squared <= 0.0:
                degenerate += 1
                continue
            total += 1
            if abs(math.degrees(n1.angle(n2)) - 90.0) <= EDGE90_DEG:
                right += 1
    finally:
        bm.free()
    return total, right, degenerate


def measure_parts(hero):
    """(part count, offending default-ish names)."""
    meshes = _hero_meshes(hero)
    bad = [name for name, _, _ in meshes
           if name.lower().split(".")[0] in DEFAULT_NAMES]
    return len(meshes), bad


def _used_slots(data):
    """Material slot indices that faces actually use. A mesh reads its
    polygons' material_index; a curve has no faces to read, so every
    filled slot counts (its splines index them)."""
    if isinstance(data, bpy.types.Mesh):
        n = len(data.polygons)
        if n == 0:
            return set()
        idx = [0] * n
        data.polygons.foreach_get("material_index", idx)
        return set(idx)
    return set(range(len(data.materials)))


def measure_materials(hero, used_only=True):
    """(distinct materials across the hero, names, dominant share, dominant
    name). With used_only (the gate, #472) a material counts only when faces
    use its slot, so an unused second slot cannot satisfy the floor;
    used_only=False counts every filled slot (the pre-#472 measure). The
    dominant share counts the first slot per part — the
    flat-single-material placeholder signal on assembled assets."""
    from collections import Counter
    distinct = set()
    primary = Counter()
    for _, me, _ in _hero_meshes(hero):
        used = _used_slots(me) if used_only else set(range(len(me.materials)))
        slots = [m for i, m in enumerate(me.materials) if m is not None and i in used]
        for slot in slots:
            distinct.add(slot.name)
        primary[slots[0].name if slots else "<none>"] += 1
    total = sum(primary.values()) or 1
    dominant_name, dominant_n = primary.most_common(1)[0]
    return len(distinct), sorted(distinct), dominant_n / total, dominant_name


def measure_edge90(hero, evaluated=True):
    """Fraction of two-face edges with dihedral angle in 90 ± EDGE90_DEG.

    Boundary edges (open kit ends, sheet rims) are excluded — they have no
    dihedral to treat. Angles are face-normal angles on manifold edges.
    Every part is measured on its depsgraph-evaluated mesh, the geometry
    the renderer draws, so modifiers count: a Bevel that rounds raw right
    angles helps, and Solidify or Array output is measured at all (#472).
    evaluated=False reads a MESH part's base data (the pre-#472 measure).
    Evaluated meshes are freed with to_mesh_clear(). Returns frac None when
    no manifold edge was measured: nothing was checked, which the gate
    treats as a failure, not a pass.
    """
    total = 0
    right = 0
    degenerate = 0
    depsgraph = None
    for _, data, ob in _hero_meshes(hero):
        if ob.type == "MESH" and not evaluated:
            t, r, d = _edge90_counts(data)
        else:
            if depsgraph is None:
                depsgraph = bpy.context.evaluated_depsgraph_get()
            ev = ob.evaluated_get(depsgraph)
            me = ev.to_mesh()
            try:
                t, r, d = _edge90_counts(me)
            finally:
                ev.to_mesh_clear()
        total += t
        right += r
        degenerate += d
    return (right / total) if total else None, right, total, degenerate


def _matte_render(scene, camera, hide, path, width, height):
    """One small EEVEE alpha-matte render; caller-hidden state restored.
    Mirrors gallery_framing._matte_render's approach (stage hidden,
    film_transparent, low samples)."""
    rd = scene.render
    saved = {
        "engine": rd.engine,
        "res": (rd.resolution_x, rd.resolution_y, rd.resolution_percentage),
        "film": rd.film_transparent,
        "filepath": rd.filepath,
        "fmt": rd.image_settings.file_format,
        "cmode": rd.image_settings.color_mode,
        "cam": scene.camera,
    }
    touched = []
    try:
        try:
            saved["samples"] = scene.eevee.taa_render_samples
        except AttributeError:
            saved["samples"] = None
        rd.engine = _eevee_id()
        rd.resolution_x, rd.resolution_y, rd.resolution_percentage = width, height, 100
        rd.film_transparent = True
        rd.image_settings.file_format = "PNG"
        rd.image_settings.color_mode = "RGBA"
        rd.filepath = path
        scene.camera = camera
        for ob in hide:
            if not ob.hide_render:
                touched.append(ob)
                ob.hide_render = True
        if saved["samples"] is not None:
            scene.eevee.taa_render_samples = 8
        bpy.ops.render.render(write_still=True, scene=scene.name)
    finally:
        for ob in touched:
            ob.hide_render = False
        rd.engine = saved["engine"]
        rd.resolution_x, rd.resolution_y, rd.resolution_percentage = saved["res"]
        rd.film_transparent = saved["film"]
        rd.image_settings.file_format = saved["fmt"]
        rd.image_settings.color_mode = saved["cmode"]
        rd.filepath = saved["filepath"]
        scene.camera = saved["cam"]
        if saved["samples"] is not None:
            scene.eevee.taa_render_samples = saved["samples"]


def measure_compactness(scene, camera, hero, stage=()):
    """Silhouette perimeter²/area from an alpha matte of the hero alone.

    Scale- and framing-invariant: the same shape scores the same fill or
    far. Rectangle ~16-20, circle ~12.6, fixtures/cutouts raise it.
    """
    render_types = {"MESH", "CURVE", "SURFACE", "FONT", "META", "VOLUME",
                    "GPENCIL", "GREASEPENCIL"}
    stage_set = set(_as_list(stage))
    hero_set = set(_as_list(hero))
    hide = [ob for ob in scene.objects
            if ob.type in render_types and ob not in hero_set] + [
            ob for ob in stage_set if ob.type in render_types]
    hide = list({id(ob): ob for ob in hide}.values())

    rd = scene.render
    aspect_h = max(1, round(MATTE_WIDTH * rd.resolution_y / max(1, rd.resolution_x)))
    fd, tmp = tempfile.mkstemp(suffix=".png", prefix="aq_matte_")
    os.close(fd)
    try:
        _matte_render(scene, camera, hide, tmp, MATTE_WIDTH, aspect_h)
        img = bpy.data.images.load(tmp, check_existing=False)
        try:
            w, h = img.size
            px = img.pixels[:]
        finally:
            bpy.data.images.remove(img)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)

    mask = [[px[(y * w + x) * 4 + 3] > ALPHA_THRESHOLD for x in range(w)]
            for y in range(h)]
    area = 0
    perim = 0
    for y in range(h):
        for x in range(w):
            if not mask[y][x]:
                continue
            area += 1
            if (x == 0 or not mask[y][x - 1]) or (x == w - 1 or not mask[y][x + 1]) \
               or (y == 0 or not mask[y - 1][x]) or (y == h - 1 or not mask[y + 1][x]):
                perim += 1
    if area == 0:
        return 0.0, 0, 0
    return perim * perim / area, perim, area


class AssetQualityResult:
    def __init__(self):
        self.parts = 0
        self.bad_names = []
        self.materials = 0
        self.mat_names = []
        self.dominant_share = 0.0
        self.dominant_name = ""
        self.edge90 = 0.0
        self.edge_right = 0
        self.edge_total = 0
        self.degenerate_faces = 0   # zero-area faces skipped by measure_edge90
        self.compactness = 0.0
        self.perimeter = 0
        self.area = 0

    def report(self, materials_min=MATERIALS_MIN, edge90_max=EDGE90_MAX_FRAC):
        """The measurements against the thresholds the gate applies (#559:
        it used to print the module defaults whatever the call passed)."""
        def mark(ok):
            return "ok" if ok else "FAIL"
        name_ok = not self.bad_names
        # Gated: the material count. The dominant share is a dropped floor
        # (docs/VISUAL-STYLE.md § Asset quality) printed as information, so
        # it must not print FAIL next to a gate that passes.
        mat_ok = self.parts < 2 or self.materials >= materials_min
        edge_ok = self.edge90 is not None and self.edge90 <= edge90_max
        frac = "none" if self.edge90 is None else f"{self.edge90:.3f}"
        return "\n".join([
            f"aq_naming default_names={self.bad_names or 'none'} {mark(name_ok)}",
            f"aq_materials n={self.materials} floor={materials_min} "
            f"(applies at parts>=2, n={self.parts}) {mark(mat_ok)}; "
            f"dominant={self.dominant_name}@{self.dominant_share:.2f} "
            f"informational-only",
            f"aq_edge90 frac={frac} ({self.edge_right}/{self.edge_total}) "
            f"degenerate_faces={self.degenerate_faces} "
            f"ceiling={edge90_max} {mark(edge_ok)}",
            f"aq_compactness {self.compactness:.1f} (perim={self.perimeter} "
            f"area={self.area}) informational-only",
        ])


def measure_asset_quality(scene, camera, hero, stage=()):
    """Measure the floors for one staged hero. Returns AssetQualityResult."""
    hero = _as_list(hero)
    res = AssetQualityResult()
    res.parts, res.bad_names = measure_parts(hero)
    (res.materials, res.mat_names,
     res.dominant_share, res.dominant_name) = measure_materials(hero)
    (res.edge90, res.edge_right, res.edge_total,
     res.degenerate_faces) = measure_edge90(hero)
    res.compactness, res.perimeter, res.area = measure_compactness(
        scene, camera, hero, stage=stage)
    return res


def check_asset_quality(scene, camera, hero, stage=(), *,
                        materials_min=MATERIALS_MIN, edge90_max=EDGE90_MAX_FRAC):
    """Measure, print, gate: 0 pass, EXIT_ASSET_QUALITY (11) on violation.

    Render path only — never call from an example's check-only path.
    Floors: no default datablock names; for assembled heroes (parts >= 2)
    at least two materials (the dominant share is printed, not gated);
    right-angle edge fraction under the ceiling. Compactness is measured
    and printed but never gated (dropped: fails genuinely good simple
    subjects — see module docstring and docs/VISUAL-STYLE.md). The
    dominant-material share is printed too; it is a dropped floor, so there
    is no threshold to pass for it (#559 removed an unused dominant_max).
    """
    if os.environ.get("BDT_AQ_SURVEY"):
        _survey(hero, os.environ["BDT_AQ_SURVEY"])  # exits; calibration only
    res = measure_asset_quality(scene, camera, hero, stage=stage)
    print(res.report(materials_min=materials_min, edge90_max=edge90_max))
    failures = []
    if res.bad_names:
        failures.append(f"default datablock names {res.bad_names}")
    if res.parts >= 2 and res.materials < materials_min:
        failures.append(f"materials {res.materials}<{materials_min} "
                        f"on a {res.parts}-part hero")
    if res.edge90 is None:
        failures.append("edge90 measured no manifold edge: nothing was checked")
    elif res.edge90 > edge90_max:
        failures.append(f"edge90 {res.edge90:.3f}>{edge90_max}")
    if failures:
        print("ERROR: asset-quality violation — " + "; ".join(failures),
              file=sys.stderr)
        return EXIT_ASSET_QUALITY
    print("aq_ok")
    return 0


def _survey(hero, path):
    """Calibration hook, never used by CI: with BDT_AQ_SURVEY=<file>, append
    the old (base mesh, every slot) and new (evaluated, used slots) floor
    measurements for this hero as one JSON line, then exit 0 before the
    gate and the render. Lets a floor change be measured across every
    gallery hero without rendering any (#472)."""
    hero = _as_list(hero)
    parts, _ = measure_parts(hero)
    row = {"script": os.path.relpath(sys.argv[sys.argv.index("--python") + 1])
           if "--python" in sys.argv else "?", "parts": parts}
    for tag, kw_m, kw_e in (("old", {"used_only": False}, {"evaluated": False}),
                            ("new", {"used_only": True}, {"evaluated": True})):
        n, _, _, _ = measure_materials(hero, **kw_m)
        frac, right, total, _ = measure_edge90(hero, **kw_e)
        row[tag] = {"materials": n, "edge90": frac, "edge_total": total}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
    print(f"aq_survey {json.dumps(row)}", flush=True)
    raise SystemExit(0)
