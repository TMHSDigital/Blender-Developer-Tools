"""Publish objects as an asset library, with catalogs — a runnable example.

A folder becomes an asset library when its .blend files hold marked datablocks,
and it gets a tidy tree in the Asset Browser when ``blender_assets.cats.txt``
sits at its root. ``publish()`` below does both headless, and is meant to be
copied: it marks each object, writes only those objects (and what they use)
to a file, and writes the catalog file. The library is then read back:

- 3: ``bpy.data.libraries.load(..., assets_only=True)`` lists exactly the
  published objects. The helper part one of them is parented to is in the file
  too, but it is not an asset;
- 4: every asset's ``catalog_id`` is a UUID the catalog file defines, on the
  path it was published to. An asset links to its catalog by UUID only;
- 5: the catalog file is one Blender accepts: a ``VERSION 1`` line, then
  ``UUID:path:simple name`` lines with every parent path present;
- 6: description, author and tags survive the round trip.

``--skip-mark`` forgets ``asset_mark()`` on one object: the write succeeds and
the object is in the file, but no browser lists it; exit 3. ``--stray-uuid``
gives one asset a UUID the file does not define, so it falls into Unassigned;
exit 4. ``--no-version`` leaves the version line out; exit 5. ``--mark-late``
sets the metadata after the write; exit 6.

Pathology: no gallery still. The witness is file metadata; a render of the
props would look the same whether or not any browser could find them.

    blender --background --python asset_library_publish.py --
    blender --background --python asset_library_publish.py -- --stray-uuid   # must fail
"""
import argparse
import os
import sys
import tempfile
import uuid

import bpy

CATALOG_FILE = "blender_assets.cats.txt"
NAMESPACE = uuid.UUID("6f1d2c1e-3a55-4b0c-9d4e-0c5f5a7f1b11")   # any fixed UUID: makes catalog ids repeatable
PROPS = {
    # name: (catalog path, description, tags)
    "Crate": ("Props/Storage", "Plank crate, 0.6 m", {"wood", "container"}),
    "Barrel": ("Props/Storage", "Cooper's barrel, 0.9 m", {"wood", "container"}),
    "Lantern": ("Props/Lighting", "Hanging lantern with a glass chimney", {"metal", "light"}),
}
AUTHOR = "Example Studio"


def fail(msg, code):
    print(f"ERROR: {msg}", file=sys.stderr)
    return code


# --------------------------------------------------------------------------
# The reusable part
# --------------------------------------------------------------------------
def catalog_id(path):
    """The same path always gets the same UUID, so republishing never
    orphans assets that were already placed in a catalog."""
    return str(uuid.uuid5(NAMESPACE, path))


def write_catalogs(root, paths, version_line=True):
    """Write the catalog file, adding every parent path."""
    full = set()
    for path in paths:
        parts = path.split("/")
        full |= {"/".join(parts[:i + 1]) for i in range(len(parts))}
    lines = ["# Asset catalog definitions, read by Blender's Asset Browser."]
    if version_line:
        lines += ["VERSION 1", ""]
    lines += [f"{catalog_id(p)}:{p}:{p.replace('/', '-')}" for p in sorted(full)]
    with open(os.path.join(root, CATALOG_FILE), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def mark(ob, path, description, tags, author):
    ob.asset_mark()
    data = ob.asset_data
    data.catalog_id = catalog_id(path)
    data.description, data.author = description, author
    for tag in sorted(tags):
        data.tags.new(tag, skip_if_exists=True)


def publish(root, blend_name, props, author):
    """Mark ``props`` ({object: (catalog path, description, tags)}) and write
    them, with everything they use, to ``root/blend_name``."""
    os.makedirs(root, exist_ok=True)
    for ob, (path, description, tags) in props.items():
        mark(ob, path, description, tags, author)
    blend = os.path.join(root, blend_name)
    bpy.data.libraries.write(blend, set(props), fake_user=True, compress=True)
    write_catalogs(root, {path for path, _d, _t in props.values()})
    return blend


# --------------------------------------------------------------------------
# The witness
# --------------------------------------------------------------------------
def build_props():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    out = {}
    for i, name in enumerate(PROPS):
        me = bpy.data.meshes.new(name)
        s = 0.3 + 0.1 * i
        me.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0), (0, 0, 2 * s)], [],
                       [(3, 2, 1, 0), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)])
        out[name] = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(out[name])
    hook = bpy.data.objects.new("LanternHook", None)     # travels with the lantern, is not an asset
    bpy.context.scene.collection.objects.link(hook)
    out["Lantern"].parent = hook
    return out


def read_catalogs(root):
    """Parse the file the way Blender does. Returns {uuid: path} or raises ValueError."""
    found, version = {}, False
    with open(os.path.join(root, CATALOG_FILE), encoding="utf-8") as fh:
        for line in (raw.strip() for raw in fh):
            if not line or line.startswith("#"):
                continue
            if not version:
                if line != "VERSION 1":
                    raise ValueError(f"first entry is {line!r}, not 'VERSION 1'")
                version = True
                continue
            ident, path, _simple = line.split(":", 2)
            found[str(uuid.UUID(ident))] = path
    missing = {p.rsplit("/", 1)[0] for p in found.values() if "/" in p} - set(found.values())
    if missing:
        raise ValueError(f"parent paths missing: {sorted(missing)}")
    return found


def check(root, blend):
    """The check. Returns 0 or an exit code."""
    bpy.ops.wm.read_factory_settings(use_empty=True)      # nothing left in memory to read back by mistake
    with bpy.data.libraries.load(blend) as (every, _into):
        everything = set(every.objects)
    with bpy.data.libraries.load(blend, assets_only=True) as (src, dst):
        listed = set(src.objects)
        dst.objects = sorted(src.objects)
    if listed != set(PROPS) or "LanternHook" not in everything:
        return fail(f"assets listed: {sorted(listed)}, expected {sorted(PROPS)} "
                    f"(objects in the file: {sorted(everything)})", 3)
    try:
        catalogs = read_catalogs(root)
    except ValueError as exc:
        return fail(f"{CATALOG_FILE}: {exc}", 5)
    for ob in dst.objects:
        path, description, tags = PROPS[ob.name]
        data = ob.asset_data
        if catalogs.get(data.catalog_id) != path:
            return fail(f"{ob.name}: catalog_id {data.catalog_id} is {catalogs.get(data.catalog_id)!r} in "
                        f"{CATALOG_FILE}, expected {path!r}", 4)
        got = (data.description, data.author, {t.name for t in data.tags})
        if got != (description, AUTHOR, tags):
            return fail(f"{ob.name}: metadata came back as {got}", 6)
    print(f"assets={sorted(listed)} in_file={len(everything)} catalogs={sorted(catalogs.values())}")
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--skip-mark", action="store_true", help="falsification: one object is never marked")
    p.add_argument("--stray-uuid", action="store_true", help="falsification: a catalog_id the file does not define")
    p.add_argument("--no-version", action="store_true", help="falsification: no VERSION line")
    p.add_argument("--mark-late", action="store_true", help="falsification: metadata set after the write")
    args = p.parse_args(argv)

    with tempfile.TemporaryDirectory(prefix="bdt-assets-") as root:
        obs = build_props()
        props = {obs[name]: PROPS[name] for name in PROPS}
        if args.mark_late:
            props = {ob: (path, "", set()) for ob, (path, _d, _t) in props.items()}
        blend = publish(root, "village_props.blend", props, AUTHOR)
        if args.skip_mark:
            obs["Barrel"].asset_clear()
        if args.stray_uuid:
            obs["Crate"].asset_data.catalog_id = str(uuid.uuid4())
        if args.skip_mark or args.stray_uuid:
            os.remove(blend)
            bpy.data.libraries.write(blend, set(props), fake_user=True)
        if args.no_version:
            write_catalogs(root, {v[0] for v in PROPS.values()}, version_line=False)
        code = check(root, blend)
    if code:
        return code
    print("asset-library-publish OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
