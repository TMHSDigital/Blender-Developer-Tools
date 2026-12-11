"""Run the two gallery gate helpers every render path calls, headless (#559).

Run: blender --background --python tests/smoke/check_gallery_gates.py [-- FLAG]

The render paths that call examples/gallery_framing.check_framing (exit 10)
and examples/gallery_asset_quality.check_asset_quality (exit 11) run in no
CI job, so a Blender API change or a helper edit could break or loosen both
gates unseen. This stages a two-part bevelled hero with two materials and a
camera, then calls both helpers on it, without rendering:

- framing uses the "projection" strategy (world-bbox union), not the
  silhouette matte, which needs an EEVEE render that GPU-less runners lack;
- the asset-quality compactness metric is informational only and needs the
  same kind of render, so it is stubbed here. The gated floors (default
  names, material count, right-angle edge fraction) are measured for real.

Exit codes:

  0  both gates pass on the staged hero
  3  the staged scene is not what this check expects (a measurement to read)
 10  check_framing failed (falsifier `--too-close`: the camera moves in until
     the hero crosses the frame edges)
 11  check_asset_quality failed (falsifier `--bare-cube`: the hero is one raw,
     default-named cube, every edge a right angle)
"""
import os
import sys

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "examples"))
import gallery_asset_quality  # noqa: E402
import gallery_framing  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
TOO_CLOSE = "--too-close" in ARGS
BARE_CUBE = "--bare-cube" in ARGS
CAMERA_DISTANCE = 1.8 if TOO_CLOSE else 3.1


def fail(msg, code=3):
    print(f"FAIL[{code}]: {msg}", file=sys.stderr)
    return code


def material(name, rgba):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    return mat


def part(name, size, location, mat):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    ob = bpy.context.active_object
    ob.name = ob.data.name = name
    ob.scale = size
    bpy.ops.object.transform_apply(scale=True)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.04
    bev.segments = 3
    ob.data.materials.append(mat)
    return ob


def stage():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    if BARE_CUBE:
        # framed like the crate (so only the asset-quality floors can fail):
        # "Cube", no bevel, no material
        bpy.ops.mesh.primitive_cube_add(size=0.8)
        hero = [bpy.context.active_object]
    else:
        oak = material("Oak", (0.45, 0.30, 0.18, 1.0))
        iron = material("Iron", (0.20, 0.20, 0.22, 1.0))
        hero = [part("CrateBody", (1.2, 0.8, 0.8), (0.0, 0.0, 0.0), oak),
                part("CrateBand", (1.24, 0.84, 0.12), (0.0, 0.0, 0.2), iron)]
    cam = bpy.data.objects.new("GateCam", bpy.data.cameras.new("GateCam"))
    scene.collection.objects.link(cam)
    cam.location = (0.0, -CAMERA_DISTANCE, 0.0)
    cam.rotation_euler = (1.5707963, 0.0, 0.0)  # look along +Y
    scene.camera = cam
    bpy.context.view_layer.update()
    return scene, cam, hero


def main():
    scene, cam, hero = stage()
    res = gallery_framing.measure_framing(scene, cam, hero, hero, strategy="projection")
    print(f"measured framing fill=({res.fill_x:.3f}, {res.fill_y:.3f}) ok={res.ok}")
    code = gallery_framing.check_framing(scene, cam, hero, hero, strategy="projection")
    if code:
        return code
    # compactness needs an EEVEE matte render and is never gated: stub it so
    # the gated floors run on a GPU-less runner
    gallery_asset_quality.measure_compactness = lambda *a, **k: (0.0, 0, 0)
    code = gallery_asset_quality.check_asset_quality(scene, cam, hero)
    if code:
        return code
    if len(hero) != 2:
        return fail(f"expected the two-part hero, got {len(hero)} parts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
