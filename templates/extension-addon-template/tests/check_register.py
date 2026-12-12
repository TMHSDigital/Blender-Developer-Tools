"""Register/unregister round-trip for an add-on, headless. Copy it with the template.

    blender --background --factory-startup --python-exit-code 1 \
        --python tests/check_register.py [-- --skip-unregister | --leak-property]
    blender --background --factory-startup --python-exit-code 1 \
        --python check_register.py -- path/to/addon [--skip-unregister | --leak-property]

Loads the add-on package (the directory given after `--`, else the directory
above tests/) under the module name Blender gives an installed extension, then:

1. register(): every bpy.types class the package defines must be registered,
   and register() must add something (exit 3 otherwise);
2. unregister(): every one of those classes must be gone, and every property
   register() added to a Blender type (Scene.my_addon = PointerProperty(...))
   must be deleted again (exit 4 names what survived);
3. register() and unregister() a second time: a non-symmetric pair usually
   fails here, on the re-register (exit 3).

Generic: it finds the classes and properties by comparing before and after,
so it keeps working as you add operators, panels and property groups.

What it covers. Classes: every class in the package that Blender can register
(anything with is_registered: operators, panels, menus, property groups,
preferences, nodes, node trees, sockets, gizmos, render engines, ...).
Properties: every ID type (Scene, Object, Armature, Camera, Image, NodeTree,
Action, ...) plus the non-ID types in EXTRA_OWNERS (bones, view layers, nodes,
...). A property bound on a type outside both is not seen: add the type to
EXTRA_OWNERS.

Two falsifiers, both must exit 4: --skip-unregister skips step 2's unregister;
--leak-property binds one extra property on bpy.types.Armature after
register() and never deletes it, the way a forgotten `del` would. Exit 0 means
the lifecycle is symmetric on this Blender. Exit 5: the directory holds no
add-on package (__init__.py).
"""
import importlib.util
import inspect
import os
import sys
import tomllib

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
# tools/check_register.py in the plugin is this file: it takes the add-on
# directory as an argument, so it works on any add-on, not only a copy of the
# template (#611). Without one it checks the directory above tests/.
PATHS = [a for a in ARGS if not a.startswith("--")]
PKG_DIR = os.path.abspath(PATHS[0]) if PATHS else os.path.dirname(HERE)
SKIP_UNREGISTER = "--skip-unregister" in ARGS
LEAK_PROPERTY = "--leak-property" in ARGS
LEAK_NAME = "check_register_leak"
# Non-ID types add-ons bind properties on. ID types are found, not listed.
EXTRA_OWNERS = ("Bone", "PoseBone", "EditBone", "ViewLayer", "Node", "NodeSocket",
                "Strip", "Sequence", "Region", "Area", "Screen", "Window")


def fail(msg, code):
    print(f"FAIL: {msg}", file=sys.stderr)
    return code


def property_owners():
    """Every ID type this Blender has, plus EXTRA_OWNERS that exist on it."""
    owners = {}
    for name in dir(bpy.types):
        t = getattr(bpy.types, name, None)
        if isinstance(t, type) and hasattr(t, "bl_rna") and (
                issubclass(t, bpy.types.ID) or name in EXTRA_OWNERS):
            owners[name] = t
    return owners


def id_props():
    return {(name, p) for name, t in property_owners().items() for p in t.bl_rna.properties.keys()}


def package_classes(pkg_name):
    """Registrable bpy.types subclasses defined in the package or its submodules."""
    found = set()
    for name, m in list(sys.modules.items()):
        if name != pkg_name and not name.startswith(pkg_name + "."):
            continue
        for _attr, obj in inspect.getmembers(m, inspect.isclass):
            if issubclass(obj, bpy.types.bpy_struct) and hasattr(obj, "is_registered") and (
                    obj.__module__ == pkg_name or obj.__module__.startswith(pkg_name + ".")):
                found.add(obj)
    return found


def load_package():
    ident = "addon_under_test"
    manifest = os.path.join(PKG_DIR, "blender_manifest.toml")
    if os.path.isfile(manifest):
        with open(manifest, "rb") as fh:
            ident = tomllib.load(fh).get("id", ident)
    name = f"bl_ext.user_default.{ident}"  # what Blender names an installed extension
    for parent in ("bl_ext", "bl_ext.user_default"):
        sys.modules.setdefault(parent, type(sys)(parent))
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(PKG_DIR, "__init__.py"), submodule_search_locations=[PKG_DIR])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    if not os.path.isfile(os.path.join(PKG_DIR, "__init__.py")):
        return fail(f"no add-on package at {PKG_DIR} (no __init__.py)", 5)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    pkg = load_package()
    classes = package_classes(pkg.__name__)
    before = id_props()

    pkg.register()
    if LEAK_PROPERTY:
        # stands in for a register() that binds a property unregister() forgets
        setattr(bpy.types.Armature, LEAK_NAME, bpy.props.IntProperty())
    added = id_props() - before
    # A class another package class inherits from is a shared base (the usual
    # Panel base holding bl_space_type / bl_category) and is never registered
    # itself; only leaf classes must be (#633).
    bases = {b for c in classes for b in c.__mro__[1:] if b in classes}
    missing = sorted(c.__name__ for c in classes if not c.is_registered and c not in bases)
    if missing:
        return fail(f"classes not registered by register(): {missing}", 3)
    if not classes and not added:
        return fail("register() registered no class and added no property", 3)

    if not SKIP_UNREGISTER:
        pkg.unregister()
    left = sorted(c.__name__ for c in classes if c.is_registered)
    if left:
        return fail(f"classes still registered after unregister(): {left}", 4)
    stale = sorted(f"{t}.{p}" for t, p in (id_props() & added))
    if stale:
        return fail(f"properties still bound after unregister(): {stale}", 4)

    try:
        pkg.register()
        pkg.unregister()
    except Exception as exc:  # noqa: BLE001 -- any failure here is the asymmetry
        return fail(f"second register()/unregister() raised {type(exc).__name__}: {exc}", 3)

    print(f"OK: {len(classes)} classes and {len(added)} properties register and unregister "
          f"symmetrically on Blender {bpy.app.version_string}")
    return 0


sys.exit(main())
