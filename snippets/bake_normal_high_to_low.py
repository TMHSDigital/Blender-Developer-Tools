# Cage-bake a high-poly source onto a low-poly target as a tangent-space
# normal map. Cycles CPU only. Only high (source) and low (active target) are
# left selected: any other selected object is cleared first, because
# use_selected_to_active treats every non-active selected object as a source.
# The prior render engine and Cycles settings are restored on exit.
# Operator RNA is `type`, not `bake_type`. cage_object is a string name.
# Identifiers match on 4.5 LTS, 5.1, and 5.2 LTS — no version shim.
# A missing UV layer raises, but a material with no Image Texture node
# returns {'CANCELLED'} without raising, so check the result.
#
# Reference:
#   https://docs.blender.org/api/current/bpy.ops.object.html#bpy.ops.object.bake

import bpy


def bake_normal_high_to_low(high, low, cage_extrusion=0.20, margin=16):
    scene = bpy.context.scene
    engine = scene.render.engine
    device = scene.cycles.device
    samples = scene.cycles.samples
    denoising = scene.cycles.use_denoising
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    try:
        # use_selected_to_active treats every selected non-active object as a
        # source, so drop any stray selection (collider, floor, another LOD)
        # and leave only high (source) and low (active target).
        for obj in list(bpy.context.selected_objects):
            obj.select_set(False)
        high.select_set(True)
        low.select_set(True)
        bpy.context.view_layer.objects.active = low
        result = bpy.ops.object.bake(
            type="NORMAL",
            use_selected_to_active=True,
            cage_extrusion=cage_extrusion,
            use_cage=False,
            normal_space="TANGENT",
            margin=margin,
            margin_type="ADJACENT_FACES",
            use_clear=True,
            target="IMAGE_TEXTURES",
        )
        if result != {"FINISHED"}:
            raise RuntimeError(f"bake did not finish: {result}")
    finally:
        scene.render.engine = engine
        scene.cycles.device = device
        scene.cycles.samples = samples
        scene.cycles.use_denoising = denoising
    return result
