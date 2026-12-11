#!/usr/bin/env python3
"""Scaffold a check-only example and wire it into the repo (#572).

    python scripts/new_example.py NAME --skills skill-a,skill-b

Creates examples/NAME/ with a runnable skeleton: a script that parses its
flags after `--`, runs one check (exit 3) and carries one falsifier flag
(`--break-contract`) that makes that check fail, plus a README with the
exit-code table the gates read. It appends the tests/smoke/catalog.json row,
adds the examples/skills.json entry, regenerates examples/index.json and the
skills' Runnable examples sections, and prints the steps a person still owns.

The skeleton passes every gate as scaffolded; replace its cube check with
the contract the example witnesses, and keep the falsifier landing on it.
Rendered examples start here too: add the gallery entry, renders and
contact sheet once the check-only version works (CONTRIBUTING.md).

Exit codes: 0 scaffolded, 2 usage (bad name, unknown skill, name taken).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)+$")

SCRIPT = '''"""{title} — a runnable example.

TODO: one paragraph on the API contract this example witnesses, on Blender
4.5 LTS and 5.x, and what code gets wrong about it.

Pathology: no gallery still; TODO say why the witness is not visible in
pixels (or render one, see CONTRIBUTING.md).

    blender --background --python {module}.py --
    blender --background --python {module}.py -- --break-contract   # 3
"""
import argparse
import sys

import bpy


def fail(msg, code):
    print(f"ERROR: {{msg}}", file=sys.stderr)
    return code


def build(break_contract):
    """TODO: stage the smallest scene that shows the contract."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    me = bpy.context.active_object.data
    if break_contract:  # falsification: break what check() measures
        me.vertices.foreach_set("co", [0.0] * (len(me.vertices) * 3))
        me.update()
    return me


def check(me):
    """TODO: measure the contract; return a non-zero code naming what broke."""
    xs = [v.co.x for v in me.vertices]
    width = max(xs) - min(xs)
    print(f"measured width={{width:.4f}} verts={{len(me.vertices)}}")
    if abs(width - 2.0) > 1e-6:
        return fail(f"cube width {{width:.4f}}, expected 2.0", 3)
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--break-contract", action="store_true",
                   help="falsification: break the contract so check() fails with exit 3")
    args = p.parse_args(argv)
    code = check(build(args.break_contract))
    if code:
        return code
    print("{name} OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"FATAL: {{e}}", file=sys.stderr)
        sys.exit(1)
'''

README = '''# {title}

Check-only example. TODO: what it witnesses, in one paragraph, and why
there is no gallery still.

Follows {skill_links}.

**What it witnesses:**

- TODO: each fact the checks measure, with the measured value.

**What failure each check would catch:**

- exit 3 — TODO: the contract the check measures (`--break-contract` lands here)

## Re-verified

| Measurement | 4.5 LTS | 5.2 LTS |
| --- | --- | --- |
| TODO | | |
| default exit | | |
| falsifier exit (`--break-contract`) | 3 | 3 |

## Run

```bash
blender --background --python {module}.py --
blender --background --python {module}.py -- --break-contract
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | TODO: the contract broke (`--break-contract`) |
'''


def scaffold(root: Path, name: str, skills: list[str]) -> list[str]:
    """Create and wire the example. Returns the files it wrote or changed."""
    module = name.replace("-", "_")
    title = name.replace("-", " ").capitalize()
    d = root / "examples" / name
    d.mkdir(parents=True)
    links = ", ".join(f"[`{s}`](../../skills/{s}/SKILL.md)" for s in skills)
    (d / f"{module}.py").write_bytes(
        SCRIPT.format(title=title, module=module, name=name).encode("utf-8"))
    (d / "README.md").write_bytes(
        README.format(title=title, module=module, skill_links=links).encode("utf-8"))

    catalog = root / "tests" / "smoke" / "catalog.json"
    text = catalog.read_text(encoding="utf-8")
    row = json.dumps({"name": name, "script": f"examples/{name}/{module}.py",
                      "falsifiers": [{"args": ["--break-contract"], "expect_exit": 3}]})
    head, sep, tail = text.rstrip().rpartition("\n]")
    if not sep:
        raise SystemExit(f"error: {catalog} does not end with a JSON list")
    text = f"{head.rstrip().rstrip(',')},\n  {row}\n]\n"
    json.loads(text)
    catalog.write_bytes(text.encode("utf-8"))

    mapping_path = root / "examples" / "skills.json"
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    # keep the file's order; the new key goes before the first that sorts after it
    keys = list(mapping)
    at = next((i for i, k in enumerate(keys) if k != "_comment" and k > name), len(keys))
    keys.insert(at, name)
    mapping[name] = skills
    lines = [f"  {json.dumps(k)}: {json.dumps(mapping[k], ensure_ascii=False)}" for k in keys]
    mapping_path.write_bytes(("{\n" + ",\n".join(lines) + "\n}\n").encode("utf-8"))

    sys.path.insert(0, str(root / "scripts"))
    import build_examples_index as bei
    bei.ROOT = root
    if bei.main([]) != 0:
        raise SystemExit("error: build_examples_index.py failed; see above")
    return [str(d / f"{module}.py"), str(d / "README.md"), str(catalog), str(mapping_path),
            str(root / "examples" / "index.json")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("name", help="kebab-case example name, e.g. mesh-normals-after-41")
    ap.add_argument("--skills", required=True,
                    help="comma-separated skills the example proves (examples/skills.json)")
    ap.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = a.root
    if not NAME_RE.match(a.name):
        ap.error(f"name {a.name!r} must be kebab-case with at least two words")
    skills = [s.strip() for s in a.skills.split(",") if s.strip()]
    known = {p.parent.name for p in (root / "skills").glob("*/SKILL.md")}
    unknown = [s for s in skills if s not in known]
    if not skills or unknown:
        ap.error(f"unknown skill(s) {unknown or '(none given)'}; pick from {sorted(known)}")
    taken = (root / "examples" / a.name).exists() or (root / "showcase" / a.name).exists() \
        or f'"name": "{a.name}"' in (root / "tests/smoke/catalog.json").read_text(encoding="utf-8") \
        or a.name in json.loads((root / "examples/skills.json").read_text(encoding="utf-8"))
    if taken:
        ap.error(f"{a.name!r} already exists (examples/, showcase/, the catalog or skills.json)")
    scaffold(root, a.name, skills)
    module = a.name.replace("-", "_")
    print(f"""scaffolded examples/{a.name}/ and wired the catalog row, skills.json and the index.

Still yours:
  1. Replace the cube check in examples/{a.name}/{module}.py with the contract the
     example witnesses; keep --break-contract (or a better falsifier) landing on it,
     and fill every TODO in the script and README.
  2. Run it on Blender 4.5 LTS and 5.2 LTS (python tools/blender_matrix.py
     examples/{a.name}/{module}.py) and fill the README's Re-verified table.
  3. python tests/check_counts.py --fix (the example count), then
     uv run python tests/run_all.py.
  4. Rendered example? Add the gallery.json entry, heroes and contact sheet as
     CONTRIBUTING.md "Adding an Example" describes.""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
