"""Scaffold a Blender extension add-on from templates/extension-addon-template.

    python tools/new_addon.py --id my_tool --name "My Tool" --prefix MYT --dest ./my_tool
    python tools/new_addon.py --id my_tool --name "My Tool" --prefix MYT --dest ./my_tool \
        --maintainer "Ada Lovelace <ada@example.org>" --tagline "Nudges the active object"

Copies the template (its CI workflow and register round-trip included,
without __pycache__ or build output) and renames every identifier the
template hard-codes, with exact-token replacements:

    manifest id, name, tagline, maintainer, copyright
    EXAMPLE_ class prefix        -> PREFIX_
    example.nudge_active         -> <id>.nudge_active
    VIEW3D_PT_example_addon      -> VIEW3D_PT_<id>
    Scene.example_addon          -> Scene.<id>
    bl_info / panel names        -> --name

Then run the round-trip it prints. Stdlib only, Python 3.9+.

Exit codes: 0 scaffolded, 2 usage (bad --id, --prefix, or a --dest that
already holds files).
"""
from __future__ import annotations

import argparse
import datetime
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "templates", "extension-addon-template")
SKIP = shutil.ignore_patterns("__pycache__", "dist", "*.zip", "README.md")

ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
PREFIX_RE = re.compile(r"^[A-Z]{2,6}$")
TEMPLATE_MAINTAINER = "Your Name <you@your-domain.example>"
TEMPLATE_TAGLINE = "Minimal Extensions Platform starting point"


def _toml_str(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def rewrite_init(src, addon_id, name, prefix):
    src = src.replace("# Example Blender Extension add-on.", f"# {name}: a Blender extension add-on.")
    src = src.replace('"name": "Example Addon"', f'"name": {_toml_str(name)}')
    src = src.replace('bl_label = "Example Addon"', f"bl_label = {_toml_str(name)}")
    src = src.replace('bl_category = "Example"', f"bl_category = {_toml_str(name)}")
    src = src.replace('"example.nudge_active"', f'"{addon_id}.nudge_active"')
    src = src.replace("VIEW3D_PT_example_addon", f"VIEW3D_PT_{addon_id}")
    src = re.sub(r"\bexample_addon\b", addon_id, src)
    src = re.sub(r"\bEXAMPLE_", f"{prefix}_", src)
    return src


def rewrite_manifest(src, addon_id, name, tagline, maintainer, copyright_):
    def field(text, key, value):
        new, n = re.subn(rf"(?m)^{key} = .*$", lambda _m: f"{key} = {value}", text, count=1)
        if n != 1:
            raise ValueError(f"template manifest has no {key} line")
        return new

    src = field(src, "id", _toml_str(addon_id))
    src = field(src, "name", _toml_str(name))
    src = field(src, "tagline", _toml_str(tagline))
    src = field(src, "maintainer", _toml_str(maintainer))
    src = field(src, "copyright", "[" + _toml_str(copyright_) + "]")
    if maintainer != TEMPLATE_MAINTAINER:
        src = src.replace("# Replace the maintainer line with your own name and a real "
                          "contact address.\n", "")
    return src


README = """# {name}

Scaffolded from the Blender Developer Tools extension template with
`tools/new_addon.py`.

Check that it registers and unregisters cleanly (exit 0), then build it:

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/check_register.py
blender --command extension build --source-dir . --output-dir dist
```

`.github/workflows/blender.yml` runs both on Blender 4.5 LTS and 5.2 LTS.

The template this started from is MIT-licensed; its notice is in
`THIRD-PARTY-NOTICES.md`. Keep that file with the add-on (it ships inside the
built extension) whatever license you choose for your own code.
"""

NOTICES = """# Third-party notices

This add-on was scaffolded from the extension template in Blender Developer
Tools (https://github.com/TMHSDigital/Blender-Developer-Tools), used under
the MIT License below. Keep this notice with copies of the add-on.

```text
{license}
```
"""


def scaffold(addon_id, name, prefix, dest, maintainer=TEMPLATE_MAINTAINER,
             tagline=TEMPLATE_TAGLINE, copyright_=None, template=TEMPLATE):
    if copyright_ is None:
        holder = maintainer.split("<")[0].strip() or name
        copyright_ = f"{datetime.date.today().year} {holder}"
    shutil.copytree(template, dest, ignore=SKIP, dirs_exist_ok=True)
    init = os.path.join(dest, "__init__.py")
    manifest = os.path.join(dest, "blender_manifest.toml")
    for path, fn in ((init, lambda s: rewrite_init(s, addon_id, name, prefix)),
                     (manifest, lambda s: rewrite_manifest(s, addon_id, name, tagline,
                                                            maintainer, copyright_))):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(fn(text))
    with open(os.path.join(dest, "README.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(README.format(name=name))
    # MIT's one condition: the notice travels with substantial copies (#639).
    # templates/LICENSE sits beside the template, so copytree never takes it.
    with open(os.path.join(os.path.dirname(template), "LICENSE"), encoding="utf-8") as fh:
        license_text = fh.read().strip()
    with open(os.path.join(dest, "THIRD-PARTY-NOTICES.md"), "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write(NOTICES.format(license=license_text))


def _safe_streams():
    """Never crash on a character the console code page lacks (#632): on
    Windows a redirected stdout is cp1252 unless PYTHONUTF8 is set, and paths,
    source lines and Blender's output can hold anything."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="backslashreplace")
            except (ValueError, OSError):
                pass


def main(argv=None):
    _safe_streams()
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--id", required=True, dest="addon_id",
                   help="extension id: lowercase letters, digits and _ (e.g. my_tool)")
    p.add_argument("--name", required=True, help='display name (e.g. "My Tool")')
    p.add_argument("--prefix", required=True,
                   help="class prefix, 2-6 uppercase letters (e.g. MYT)")
    p.add_argument("--dest", required=True, help="new directory for the add-on")
    p.add_argument("--maintainer", default=TEMPLATE_MAINTAINER, help='"Name <email>"')
    p.add_argument("--tagline", default=TEMPLATE_TAGLINE)
    p.add_argument("--copyright", default=None,
                   help='copyright line (default: "<year> <maintainer name>")')
    args = p.parse_args(argv)

    if not ID_RE.match(args.addon_id):
        p.error(f"--id {args.addon_id!r}: use lowercase letters, digits and _, "
                "starting with a letter")
    if not PREFIX_RE.match(args.prefix):
        p.error(f"--prefix {args.prefix!r}: use 2 to 6 uppercase letters")
    # _toml_str escapes quotes and backslashes only: a control character would
    # make the manifest invalid TOML, and a newline in --name would also end
    # the `# <name>: ...` comment in __init__.py mid-line.
    for flag, value in (("--name", args.name), ("--tagline", args.tagline),
                        ("--maintainer", args.maintainer), ("--copyright", args.copyright)):
        if value is not None and any(ord(c) < 32 or ord(c) == 127 for c in value):
            p.error(f"{flag} {value!r}: control characters (newline, tab, ...) are not allowed")
    if os.path.exists(args.dest) and (not os.path.isdir(args.dest) or os.listdir(args.dest)):
        p.error(f"--dest {args.dest!r} already exists and is not an empty directory")

    scaffold(args.addon_id, args.name, args.prefix, args.dest, args.maintainer,
             args.tagline, args.copyright)
    print(f"scaffolded {args.name} ({args.addon_id}) in {args.dest}")
    print("next: check it registers and unregisters cleanly (exit 0):")
    print(f"  blender --background --factory-startup --python-exit-code 1 "
          f"--python {os.path.join(args.dest, 'tests', 'check_register.py')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
