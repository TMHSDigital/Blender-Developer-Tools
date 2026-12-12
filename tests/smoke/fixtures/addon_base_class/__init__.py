"""Fixture for tools/check_register.py (#633): a shared base class that is never registered must not fail the check."""
import bpy


class VIEW3D_PT_fixture_base(bpy.types.Panel):
    """Shared settings for the panels below; never registered itself."""
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Fixture"


class VIEW3D_PT_fixture_main(VIEW3D_PT_fixture_base):
    bl_label = "Main"

    def draw(self, context):
        self.layout.label(text="main")


class VIEW3D_PT_fixture_extra(VIEW3D_PT_fixture_base):
    bl_label = "Extra"

    def draw(self, context):
        self.layout.label(text="extra")


CLASSES = (VIEW3D_PT_fixture_main, VIEW3D_PT_fixture_extra)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
