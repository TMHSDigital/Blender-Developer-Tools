# Cage-bake a high-poly source onto a low-poly target as a tangent-space
# normal map. Cycles CPU only. High must be selected; low must be active,
# and NOTHING else selected: with use_selected_to_active every other
# selected object is a bake source too. The scene's render settings and the
# selection are restored afterwards.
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
    layer = bpy.context.view_layer
    cy = scene.cycles
    saved = (scene.render.engine, cy.device, cy.samples, cy.use_denoising)
    selected, active = list(bpy.context.selected_objects), layer.objects.active
    scene.render.engine = "CYCLES"
    cy.device, cy.samples, cy.use_denoising = "CPU", 1, False
    for o in selected:
        o.select_set(False)
    high.select_set(True)
    low.select_set(True)
    layer.objects.active = low
    try:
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
    finally:
        scene.render.engine = saved[0]
        cy.device, cy.samples, cy.use_denoising = saved[1:]
        for o in bpy.context.selected_objects:
            o.select_set(False)
        for o in selected:
            o.select_set(True)
        layer.objects.active = active
    if result != {"FINISHED"}:
        raise RuntimeError(f"bake did not finish: {result}")
    return result
