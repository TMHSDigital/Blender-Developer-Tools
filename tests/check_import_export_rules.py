"""Static checks for validate-imported-mesh-scale,
no-unapplied-modifiers-on-export, and use-correct-axis-rna-per-exporter.

Scans snippets/ and templates/**/*.py. examples/ is excluded because several
examples are intentional pathology witnesses (unapplied-scale-gltf).
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REQUIRED_RULES = (
    "rules/validate-imported-mesh-scale.mdc",
    "rules/no-unapplied-modifiers-on-export.mdc",
    "rules/use-correct-axis-rna-per-exporter.mdc",
)

IMPORT_RE = re.compile(r"bpy\.ops\.import_scene\.(gltf|fbx)\s*\(")
MESH_WORK_RE = re.compile(r"bmesh\.|modifiers\.new|from_pydata|foreach_set")
UNIT_SCALE_RE = re.compile(r"unit_settings|scale_length|global_scale")
# Per-exporter "ships the modifier result" test, applied to each call's own
# arguments (measured on 4.5.11 and 5.2.1):
#   glTF  export_apply defaults to False -> must pass export_apply=True
#   FBX   use_mesh_modifiers defaults to True -> only an explicit False drops them
#   USD   modifiers are evaluated by default (evaluation_mode defaults to
#         RENDER), but SUBSURF ships as the cage under the default
#         export_subdivision='BEST_MATCH' -> needs export_subdivision='TESSELLATE'
GLTF_APPLY_RE = re.compile(r"export_apply\s*=\s*True")
FBX_NO_MODS_RE = re.compile(r"use_mesh_modifiers\s*=\s*False")
USD_TESSELLATE_RE = re.compile(r"export_subdivision\s*=\s*[\"']TESSELLATE[\"']")
SUBSURF_NEW_RE = re.compile(r"modifiers\.new\([^)]*[\"']SUBSURF[\"']")
USD_CALL_RE = re.compile(r"bpy\.ops\.wm\.usd_export\s*\(")
MODIFIER_NEW_RE = re.compile(r"modifiers\.new")
MODIFIER_APPLY_RE = re.compile(r"modifier_apply")
GLTF_CALL_RE = re.compile(r"bpy\.ops\.export_scene\.gltf\s*\(")
FBX_CALL_RE = re.compile(r"bpy\.ops\.export_scene\.fbx\s*\(")
AXIS_FORWARD_RE = re.compile(r"\baxis_forward\b")
AXIS_UP_RE = re.compile(r"\baxis_up\b")
EXPORT_YUP_RE = re.compile(r"\bexport_yup\b")


def scan_paths(extra):
    paths = []
    paths.extend(glob.glob(os.path.join(ROOT, "snippets", "*.py")))
    paths.extend(
        glob.glob(os.path.join(ROOT, "templates", "**", "*.py"), recursive=True)
    )
    for item in extra:
        paths.append(item if os.path.isabs(item) else os.path.join(ROOT, item))
    return paths


def _call_bodies(text, opener_re):
    """Extract argument text of each matching call, paren-matched.

    Whole-file scans false-positive a file that correctly calls both
    exporters (Unreal glTF plus Unreal FBX). Per-call bodies keep those
    legal.
    """
    bodies = []
    for match in opener_re.finditer(text):
        i = match.end()
        depth = 1
        start = i
        while i < len(text) and depth:
            char = text[i]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            i += 1
        if depth != 0:
            continue
        bodies.append(text[start : i - 1])
    return bodies


def check_text(rel, text):
    errors = []
    if IMPORT_RE.search(text) and MESH_WORK_RE.search(text):
        if "transform_apply" not in text or not UNIT_SCALE_RE.search(text):
            errors.append(
                f"{rel}: import_scene gltf/fbx plus mesh work without "
                "transform_apply and a unit-scale check "
                "(unit_settings, scale_length, or global_scale)"
            )
    if MODIFIER_NEW_RE.search(text) and not MODIFIER_APPLY_RE.search(text):
        for body in _call_bodies(text, GLTF_CALL_RE):
            if not GLTF_APPLY_RE.search(body):
                errors.append(
                    f"{rel}: export_scene.gltf after modifiers.new without "
                    "export_apply=True (or modifier_apply) ships the cage"
                )
        for body in _call_bodies(text, FBX_CALL_RE):
            if FBX_NO_MODS_RE.search(body):
                errors.append(
                    f"{rel}: export_scene.fbx with use_mesh_modifiers=False "
                    "after modifiers.new ships the cage"
                )
        if SUBSURF_NEW_RE.search(text):
            for body in _call_bodies(text, USD_CALL_RE):
                if not USD_TESSELLATE_RE.search(body):
                    errors.append(
                        f"{rel}: wm.usd_export after a SUBSURF modifier without "
                        "export_subdivision='TESSELLATE' writes the cage "
                        "(default BEST_MATCH; evaluation_mode does not change it)"
                    )
    for body in _call_bodies(text, GLTF_CALL_RE):
        if AXIS_FORWARD_RE.search(body) or AXIS_UP_RE.search(body):
            errors.append(
                f"{rel}: export_scene.gltf call passes axis_forward or "
                "axis_up (FBX RNA; glTF uses export_yup)"
            )
    for body in _call_bodies(text, FBX_CALL_RE):
        if EXPORT_YUP_RE.search(body):
            errors.append(
                f"{rel}: export_scene.fbx call passes export_yup "
                "(glTF RNA; FBX uses axis_forward / axis_up)"
            )
    return errors


# The rule's "required pattern" inlines the apply sequence that skill
# ai-mesh-cleanup defines as helpers. The rule once kept an older, shorter
# version that raised on shared mesh data and skipped parented and
# rotation-only nodes (#551). Each skill helper must exist, and the marker of
# what it does must be in the rule's block.
APPLY_RULE = "rules/validate-imported-mesh-scale.mdc"
APPLY_SKILL = "skills/ai-mesh-cleanup/SKILL.md"
APPLY_STEPS = (
    ("isolate_mesh_data", r"\.data\.users\s*>\s*1", "copy shared mesh data (data.users > 1)"),
    ("clear_parent_keep_transform", r"\.parent\s*=\s*None", "unparent keeping matrix_world"),
    ("rot_scale_is_identity", r"matrix_world\.to_3x3\(\)", "gate on rotation and scale from matrix_world"),
)
REQUIRED_BLOCK_RE = re.compile(r"^## The required pattern\s+```python\n(.*?)^```", re.M | re.S)


def check_apply_pattern(rule_text, skill_text):
    match = REQUIRED_BLOCK_RE.search(rule_text.replace("\r\n", "\n"))
    if not match:
        return [f"{APPLY_RULE}: no python block under '## The required pattern'"]
    block = match.group(1)
    errors = []
    for helper, marker, what in APPLY_STEPS:
        if f"def {helper}(" not in skill_text:
            errors.append(
                f"{APPLY_SKILL}: helper {helper} is gone or renamed; "
                f"bring {APPLY_RULE} and tests/check_import_export_rules.py in step"
            )
        if not re.search(marker, block):
            errors.append(
                f"{APPLY_RULE}: the required pattern does not {what}, "
                f"which {APPLY_SKILL} does in {helper}"
            )
    if "transform_apply" not in block:
        errors.append(f"{APPLY_RULE}: the required pattern never calls transform_apply")
    return errors


def main(argv):
    errors = []
    for rule in REQUIRED_RULES:
        path = os.path.join(ROOT, rule)
        if not os.path.isfile(path):
            errors.append(f"missing rule file {rule}")

    rule_path, skill_path = os.path.join(ROOT, APPLY_RULE), os.path.join(ROOT, APPLY_SKILL)
    if os.path.isfile(rule_path) and os.path.isfile(skill_path):
        errors.extend(check_apply_pattern(
            open(rule_path, encoding="utf-8").read(), open(skill_path, encoding="utf-8").read()))
    else:
        errors.append(f"missing {APPLY_RULE} or {APPLY_SKILL}")

    extra = argv[1:]
    for path in scan_paths(extra):
        if not os.path.isfile(path):
            errors.append(f"missing scan path {path}")
            continue
        rel = os.path.relpath(path, ROOT).replace("\\", "/")
        text = open(path, encoding="utf-8").read()
        errors.extend(check_text(rel, text))

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("import/export anti-pattern checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
