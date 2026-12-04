#!/usr/bin/env python3
"""Fail when examples/showcase pieces and tests/smoke/catalog.json disagree.

Every examples/<name>/ and showcase/<name>/ directory must be the target of at
least one catalog row (the row's ``script`` path names the directory), and every
row that points into examples/ or showcase/ must name a directory that exists.
An empty catalog fails. Rows for harness code (tests/smoke/...) are allowed.

Schema: only the known row keys are accepted (a typo such as "falsifer" would
otherwise be ignored and the falsifier silently never run), and every row
carries at least one falsifier: {"args": [...], "expect_exit": N} with N not
0, 1, 2 (argparse usage) or 77, or {"args": [...], "expect_sidecar_fail": true} on a row that
declares expect_sidecar. An expect_exit falsifier may add "expect_output": a
substring of the targeted check's message, required when other checks in the
script exit the same code (#532).

    python tests/check_smoke_catalog.py [--root PATH]

No Blender needed; runs in Validate.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "smoke"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from protocol import FORBIDDEN_FALSIFIER_EXITS  # noqa: E402
from check_exit_code_readme import module_int_constants, passthrough_helpers  # noqa: E402

# Directories that intentionally have no smoke row. Keep empty unless justified.
EXCLUDED: set[str] = set()

ROW_KEYS = {"name", "script", "args", "min_version", "expect_file",
            "expect_sidecar", "sidecar_contains", "falsifiers", "timeout"}
FALSIFIER_KEYS = {"args", "expect_exit", "expect_sidecar_fail", "expect_output",
                  "min_version"}
# Defined once in tests/smoke/protocol.py, which explains each code.
FORBIDDEN_EXITS = set(FORBIDDEN_FALSIFIER_EXITS)


def check_schema(row: dict) -> list[str]:
    name = row.get("name", "?")
    errors = [f"catalog row {name!r}: unknown key {k!r}" for k in sorted(set(row) - ROW_KEYS)]
    for k in ("name", "script"):
        if not isinstance(row.get(k), str):
            errors.append(f"catalog row {name!r}: {k!r} missing or not a string")
    t = row.get("timeout")
    if t is not None and (isinstance(t, bool) or not isinstance(t, (int, float)) or t <= 0):
        errors.append(f"catalog row {name!r}: timeout {t!r} must be a positive number of seconds")
    fz = row.get("falsifiers")
    if not isinstance(fz, list) or not fz:
        errors.append(f"catalog row {name!r} has no falsifiers: nothing proves its "
                      f"checks can still fail")
        return errors
    for i, f in enumerate(fz):
        where = f"catalog row {name!r} falsifier {i}"
        if not isinstance(f, dict):
            errors.append(f"{where}: not an object")
            continue
        errors += [f"{where}: unknown key {k!r}" for k in sorted(set(f) - FALSIFIER_KEYS)]
        args = f.get("args")
        if not (isinstance(args, list) and args and all(isinstance(a, str) for a in args)):
            errors.append(f"{where}: 'args' must be a non-empty list of strings")
        has_exit = "expect_exit" in f
        if has_exit == bool(f.get("expect_sidecar_fail")):
            errors.append(f"{where}: give exactly one of expect_exit or expect_sidecar_fail")
        elif has_exit:
            code = f["expect_exit"]
            if not isinstance(code, int) or isinstance(code, bool) or code in FORBIDDEN_EXITS:
                errors.append(f"{where}: expect_exit {code!r} must be an int other than 0, 1, 2, 77")
        elif not row.get("expect_sidecar"):
            errors.append(f"{where}: expect_sidecar_fail on a row with no expect_sidecar")
        eo = f.get("expect_output")
        if eo is not None and not (isinstance(eo, str) and eo.strip() and has_exit):
            errors.append(f"{where}: expect_output must be a non-empty string on an "
                          f"expect_exit falsifier")
        mv = f.get("min_version")
        if mv is not None and not (isinstance(mv, str) and re.fullmatch(r"[0-9]+[.][0-9]+", mv)):
            errors.append(f"{where}: min_version {mv!r} must look like '5.2'")
    return errors


# "Smoke does not pass `--a` or `--b`." in an example README. CI runs every
# catalog falsifier, so naming one here contradicts the workflow (#359).
NOT_PASSED = re.compile(r"Smoke does\s+not\s+pass\s+(.*?)\.(?:\s|$)", re.S)


def check_readme_claims(root: Path, row: dict) -> list[str]:
    readme = root / Path(row["script"]).parent / "README.md"
    if not readme.is_file():
        return []
    m = NOT_PASSED.search(readme.read_text(encoding="utf-8"))
    if not m:
        return []
    named = set(re.findall(r"`(--[\w-]+)", m.group(1)))
    ran = {a for f in row.get("falsifiers", []) for a in f.get("args", []) if a.startswith("--")}
    return [f"{readme.relative_to(root).as_posix()}: says smoke does not pass {flag}, "
            f"but it is this row's catalog falsifier" for flag in sorted(named & ran)]


def exit_sites(script: Path) -> Counter:
    """How many places in the script return or exit with each integer code.

    A code counts whether it is written as a literal, as a module constant
    (``EXIT_SCALE = 4``), or handed to a pass-through helper
    (``return fail("msg", 4)`` where ``fail`` returns its ``code`` parameter):
    most examples report through such a helper, and a scan of literals alone
    saw none of their shared codes (#545).
    """
    tree = ast.parse(script.read_text(encoding="utf-8"))
    consts = module_int_constants(tree)
    helpers = passthrough_helpers(tree)

    def code_of(value):
        if isinstance(value, ast.Constant) and type(value.value) is int:
            return value.value
        if isinstance(value, ast.Name):
            return consts.get(value.id)
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) \
                and value.func.id in helpers:
            index, name = helpers[value.func.id]
            for kw in value.keywords:
                if kw.arg == name:
                    return code_of(kw.value)
            if index < len(value.args):
                return code_of(value.args[index])
        # `return fail("msg", 7), None`: a check that also hands back data.
        # Only a helper call counts here; a tuple of bare ints is data.
        if isinstance(value, ast.Tuple) and value.elts and isinstance(value.elts[0], ast.Call):
            return code_of(value.elts[0])
        return None

    sites: Counter = Counter()
    for node in ast.walk(tree):
        value = None
        if isinstance(node, ast.Return):
            value = node.value
        elif isinstance(node, ast.Call) and node.args and ast.unparse(node.func) in (
                "sys.exit", "SystemExit", "exit"):
            value = node.args[0]
        code = code_of(value)
        if code is not None:
            sites[code] += 1
    return sites


def check_shared_exits(root: Path, row: dict) -> list[str]:
    """An example falsifier whose code several checks return must name its own (#532).

    The harness passes a falsifier on its exit code; when two checks share it,
    the falsifier could trip the other one while the check it targets has lost
    the ability to fail. expect_output pins the targeted check's message.
    """
    script = root / row["script"]
    if Path(row["script"]).parts[0] != "examples" or not script.is_file():
        return []
    sites = exit_sites(script)
    return [f"catalog row {row['name']!r} falsifier {' '.join(f['args'])}: exit "
            f"{f['expect_exit']} is returned from {sites[f['expect_exit']]} places in "
            f"{row['script']}; add expect_output naming the targeted check's message"
            for f in row.get("falsifiers", [])
            if isinstance(f, dict) and isinstance(f.get("expect_exit"), int)
            and sites[f["expect_exit"]] > 1 and not f.get("expect_output")]


def check(root: Path) -> list[str]:
    catalog = json.loads((root / "tests/smoke/catalog.json").read_text(encoding="utf-8"))
    if not catalog:
        return ["tests/smoke/catalog.json is empty"]

    covered: set[str] = set()
    errors: list[str] = []
    for row in catalog:
        errors += check_schema(row)
        if not isinstance(row.get("script"), str):
            continue
        errors += check_readme_claims(root, row)
        if not (root / row["script"]).is_file():
            # otherwise only Blender, at runtime, notices a renamed script (#527)
            errors.append(f"catalog row {row.get('name')!r}: script {row['script']} does not exist")
        errors += check_shared_exits(root, row)
        parts = Path(row["script"]).parts
        if len(parts) >= 2 and parts[0] in ("examples", "showcase"):
            key = f"{parts[0]}/{parts[1]}"
            covered.add(key)
            if not (root / key).is_dir():
                errors.append(f"catalog row {row['name']!r} points at missing directory {key}")

    for top in ("examples", "showcase"):
        for d in sorted((root / top).iterdir()):
            if not d.is_dir() or d.name == "__pycache__":
                continue
            key = f"{top}/{d.name}"
            if key not in covered and key not in EXCLUDED:
                errors.append(f"{key} has no row in tests/smoke/catalog.json (it would never run)")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    root = Path(ap.parse_args().root)
    errors = check(root)
    for e in errors:
        print(f"::error::{e}", file=sys.stderr)
    if errors:
        return 1
    print("smoke catalog covers every example and showcase directory")
    return 0


if __name__ == "__main__":
    sys.exit(main())
