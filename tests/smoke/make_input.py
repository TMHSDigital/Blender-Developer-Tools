import bpy, bmesh, sys
out = sys.argv[sys.argv.index("--")+1:][0]
bpy.ops.wm.read_factory_settings(use_empty=True)
for name, loc in [("Cube",(0,0,0)), ("Sphere",(3,0,0))]:
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    if name == "Cube": bmesh.ops.create_cube(bm, size=2.0)
    else: bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=1.0)
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me); o.location = loc
    bpy.context.collection.objects.link(o)
# camera + sun + emissive world so a render is non-black
cam_d = bpy.data.cameras.new("cam"); cam = bpy.data.objects.new("cam", cam_d)
bpy.context.collection.objects.link(cam); cam.location=(6,-6,6); cam.rotation_euler=(1.1,0,0.78)
bpy.context.scene.camera = cam
sd = bpy.data.lights.new("sun",'SUN'); s=bpy.data.objects.new("sun",sd); s.location=(0,0,8); bpy.context.collection.objects.link(s)
bpy.context.scene.world = bpy.data.worlds.new("W")
if bpy.app.version < (5, 0, 0):  # a new world has its node tree on 5.x
    bpy.context.scene.world.use_nodes = True
bpy.context.scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.3,0.4,0.6,1.0)
bpy.ops.wm.save_as_mainfile(filepath=out)
print(f"saved input {out} with 2 meshes")
# also an empty blend for the exit-code-2 path
empty = out.replace("input.blend","empty.blend")
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.save_as_mainfile(filepath=empty)
print(f"saved empty {empty}")
# a cube with a LIVE SUBSURF (levels 1) for the modifier-order path (#468):
# --apply-modifier TRIANGULATE must run after it (26 verts, 48 tris), not
# before it (38 verts, 36 quads -> 72 tris once glTF triangulates)
stack = out.replace("input.blend","stack.blend")
bpy.ops.wm.read_factory_settings(use_empty=True)
me = bpy.data.meshes.new("Cube"); bm = bmesh.new()
bmesh.ops.create_cube(bm, size=2.0); bm.to_mesh(me); bm.free()
o = bpy.data.objects.new("Cube", me); bpy.context.collection.objects.link(o)
o.modifiers.new("Subsurf", "SUBSURF").levels = 1
bpy.ops.wm.save_as_mainfile(filepath=stack)
print(f"saved stack {stack}")
