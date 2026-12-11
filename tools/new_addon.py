"""Scaffold a new Blender add-on from templates/extension-addon-template (#620).

    python tools/new_addon.py --id my_tool --name "My Tool" --prefix MYT \
        --dest DIR [--maintainer "Name <addr>"] [--tagline TEXT] [--copyright TEXT]

Copies the template (without dist/ or __pycache__/) into DIR/<id>/ and rewrites:

- blender_manifest.toml: id, name, tagline, maintainer, copyright
- the EXAMPLE_ class prefix (--prefix) in every class name
- the example_addon identifier (manifest id, scene property, panel bl_idname)
- the example.* operator bl_idname prefix
- the "Example Addon" display name in bl_info, the panel and the manifest

Stdlib only; no Blender needed. Prints the check_register command to run next.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEMPLATE = REPO / "templates" / "extension-addon-template"
TEMPLATE_ID = "example_addon"
TEMPLATE_PREFIX = "EXAMPLE_"
TEMPLATE_NAME = "Example Addon"
TEMPLATE_TAGLINE = "Minimal Extensions Platform starting point"
TEMPLATE_MAINTAINER = "Your Name <you@your-domain.example>"
TEMPLATE_COPYRIGHT = "2026 TMHSDigital"
SKIP_DIRS = {"dist", "__pycache__"}
TEXT_SUFFIXES = {".py", ".toml", ".md"}


def validate(args: argparse.Namespace) -> str | None:
    if not args.id.isidentifier() or not re.fullmatch(r"[a-z][a-z0-9_]*", args.id):
        return "--id must be a lowercase Python identifier (letters, digits, underscores; starts with a letter)"
    if not re.fullmatch(r"[A-Z]{2,6}", args.prefix):
        return "--prefix must be 2-6 uppercase letters"
    if not args.name.strip():
        return "--name must not be empty"
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in args.name):
        return "--name must not contain control characters"
    return None


def set_manifest_field(text: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^{key} = .*$", re.MULTILINE)
    if not pattern.search(text):
        raise SystemExit(f"manifest has no '{key} =' line; template changed?")
    return pattern.sub(lambda _m: f"{key} = {value}", text, count=1)


def toml_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def rewrite_text(text: str, args: argparse.Namespace) -> str:
    # The name sits inside double quotes in both TOML and Python, so escaped
    # content (without the surrounding quotes) is valid in either.
    name = toml_str(args.name)[1:-1]
    text = text.replace(TEMPLATE_PREFIX, f"{args.prefix}_")
    text = text.replace('"example.', f'"{args.id}.')
    text = text.replace(TEMPLATE_ID, args.id)
    text = text.replace(TEMPLATE_NAME, name)
    text = text.replace('bl_category = "Example"', f'bl_category = "{name}"')
    return text


def scaffold(args: argparse.Namespace) -> Path:
    dest = Path(args.dest) / args.id
    if dest.exists():
        raise SystemExit(f"{dest} already exists; choose another --dest or --id")
    dest.parent.mkdir(parents=True, exist_ok=True)

    def ignore(_dir: str, names: list[str]) -> set[str]:
        return {n for n in names if n in SKIP_DIRS}

    shutil.copytree(TEMPLATE, dest, ignore=ignore)

    for path in dest.rglob("*"):
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
            continue
        path.write_text(rewrite_text(path.read_text(encoding="utf-8"), args), encoding="utf-8")

    manifest = dest / "blender_manifest.toml"
    text = manifest.read_text(encoding="utf-8")
    text = set_manifest_field(text, "id", toml_str(args.id))
    if args.tagline is not None:
        text = set_manifest_field(text, "tagline", toml_str(args.tagline))
    if args.maintainer is not None:
        text = set_manifest_field(text, "maintainer", toml_str(args.maintainer))
    if args.copyright is not None:
        text = set_manifest_field(text, "copyright", f"[{toml_str(args.copyright)}]")
    manifest.write_text(text, encoding="utf-8")
    return dest


def leftovers(dest: Path) -> list[str]:
    found = []
    for path in dest.rglob("*"):
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            body = path.read_text(encoding="utf-8")
            for token in (TEMPLATE_PREFIX, TEMPLATE_ID):
                if token in body:
                    found.append(f"{path.relative_to(dest)}: {token}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--id", required=True, help="add-on id, e.g. my_tool")
    parser.add_argument("--name", required=True, help='display name, e.g. "My Tool"')
    parser.add_argument("--prefix", required=True, help="class prefix, 2-6 uppercase letters, e.g. MYT")
    parser.add_argument("--dest", required=True, help="parent directory; the add-on goes in DIR/<id>")
    parser.add_argument("--maintainer", default=None, help='manifest maintainer, e.g. "Name <addr>"')
    parser.add_argument("--tagline", default=None)
    parser.add_argument("--copyright", default=None)
    args = parser.parse_args(argv)

    error = validate(args)
    if error:
        parser.error(error)

    dest = scaffold(args)
    left = leftovers(dest)
    if left:
        shutil.rmtree(dest)
        print("error: template tokens left behind:", *left, sep="\n  ", file=sys.stderr)
        return 1

    print(f"Scaffolded {args.id} at {dest}")
    print("Next, run the register round-trip:")
    print(f"  blender --background --factory-startup --python-exit-code 1 "
          f"--python {dest / 'tests' / 'check_register.py'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
