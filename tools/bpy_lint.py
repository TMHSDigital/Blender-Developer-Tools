#!/usr/bin/env python3
"""bpy_lint: flag the Blender Python anti-patterns this pack's rules describe.

    python bpy_lint.py PATH [PATH ...] [--json | --format github] [--rule NAME ...] [--fix | --diff]

Scans .py files, and the ```python blocks of .md / .mdc files (directories
recursively), and prints one line per finding:

    path:line: rule-name: what is wrong [skill: owning-skill]

Every rule in rules/*.mdc has a detector here (tests/test_bpy_lint.py keeps the
two in step). Detectors are static and deliberately narrow: each flags the
pattern its rule's "What this rule flags" section names, so a hit is worth
reading, and a clean run is not proof the code is right. Run the code on
Blender 4.5 LTS and 5.2 LTS for that.

A finding whose fix is a known rename names the replacement. --fix applies
the renames that are exact and identical on 4.5 LTS and 5.x (`.sequences` ->
`.strips` on a sequence editor, and the 1:1 Principled BSDF socket renames
whose type did not change); --diff prints them as a unified diff instead.
Everything else stays a finding for a person (#621).

Silence one finding with a comment on the flagged line or the line above:

    # bpy-lint: ignore[rule-name] <why>

Exit codes: 0 no findings, 1 findings, 2 usage error. Stdlib only (#534).
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
import tokenize
import difflib
from dataclasses import asdict, dataclass, field

SKILL = {
    "always-free-bmesh": "mesh-editing-and-bmesh",
    "branch-compositor-node-tree": "compositor-nodes",
    "branch-new-effect-length": "vse-python",
    "branch-use-nodes": "procedural-materials-and-shaders",
    "no-blf-size-dpi": "gpu-drawing-and-overlays",
    "no-node-group-socket-new": "geometry-nodes-python",
    "no-prefixed-gpu-builtin-shaders": "gpu-drawing-and-overlays",
    "branch-eevee-engine-id": "procedural-materials-and-shaders",
    "branch-grease-pencil-datablocks": "grease-pencil-v3",
    "no-idprop-access-for-registered-props": "custom-properties",
    "no-name-test-for-evaluated-mesh": "depsgraph-and-evaluated-data",
    "no-version-string-checks": "porting-to-blender-5",
    "no-bgl": "gpu-drawing-and-overlays",
    "no-legacy-action-fcurves": "slotted-actions-animation",
    "no-legacy-vse-sequences": "vse-python",
    "no-nodes-modifier-idprop-inputs": "geometry-nodes-python",
    "no-removed-normals-api": "mesh-editing-and-bmesh",
    "no-unapplied-modifiers-on-export": "engine-export-presets",
    "prefer-data-over-ops-in-loops": "mesh-editing-and-bmesh",
    "prefer-temp-override-over-context-copy": "headless-batch-scripting",
    "principled-v2-socket-names": "procedural-materials-and-shaders",
    "target-extensions-platform-format": "bl-info-migration",
    "type-annotate-props-and-defend-context": "custom-properties",
    "use-correct-axis-rna-per-exporter": "engine-export-presets",
    "use-foreach-set-for-bulk-data": "mesh-editing-and-bmesh",
    "validate-imported-mesh-scale": "ai-mesh-cleanup",
}
IGNORE = re.compile(r"#\s*bpy-lint:\s*ignore(?:\[([\w,\s-]+)\])?")
FOREACH_EXEMPT = "# foreach-exempt:"


@dataclass
class Finding:
    path: str
    line: int
    rule: str
    message: str
    skill: str
    replacement: str = ""
    fixable: bool = False
    # (line, start byte col, end byte col, new text) for --fix; not in the JSON
    edit: tuple = field(default=None, repr=False, compare=False)

    def text(self) -> str:
        fix = " (--fix)" if self.fixable else ""
        return f"{self.path}:{self.line}: {self.rule}: {self.message}{fix} [skill: {self.skill}]"

    def as_json(self) -> dict:
        d = asdict(self)
        del d["edit"]
        return d


class Fix:
    """A detector's suggested replacement; `edit` set only when --fix may apply it."""

    def __init__(self, replacement, edit=None):
        self.replacement, self.edit = replacement, edit


class File:
    def __init__(self, path: str, src: str, min_version=None):
        self.path, self.src = path, src
        # The oldest Blender the code supports, (major, minor), or None when
        # unknown: from --min-blender or the add-on's blender_manifest.toml.
        # A detector whose finding only matters below a version skips it at
        # or above (#571).
        self.min_version = min_version
        self.lines = src.split("\n")
        self.tree = ast.parse(src)
        # One walk per file, shared by every detector (#570: each used to walk
        # the tree itself, about 25 walks per file).
        self.nodes = list(ast.walk(self.tree))
        self.parents: dict[ast.AST, ast.AST] = {}
        for node in self.nodes:
            for child in ast.iter_child_nodes(node):
                self.parents[child] = node
        self._call_texts = None

    def calls(self):
        """(call node, its func as text) for every call, computed once."""
        if self._call_texts is None:
            self._call_texts = [(n, text(n.func)) for n in self.nodes if isinstance(n, ast.Call)]
        return self._call_texts

    def at_least(self, major, minor) -> bool:
        return self.min_version is not None and tuple(self.min_version) >= (major, minor)

    def ancestors(self, node):
        node = self.parents.get(node)
        while node is not None:
            yield node
            node = self.parents.get(node)

    def _version_names(self) -> set[str]:
        """Names bound to a bpy.app.version test (`IS_5X = bpy.app.version >= (5, 0, 0)`)."""
        if not hasattr(self, "_vnames"):
            # also names unpacked from it: `major, minor, _patch = bpy.app.version`
            self._vnames = {n.id for a in ast.walk(self.tree) if isinstance(a, ast.Assign)
                            and "app.version" in ast.unparse(a.value)
                            for t in a.targets for n in ast.walk(t) if isinstance(n, ast.Name)}
        return self._vnames

    def _tests_version(self, test) -> bool:
        if "app.version" in ast.unparse(test):
            return True
        names = self._version_names()
        return bool(names) and any(isinstance(n, ast.Name) and n.id in names for n in ast.walk(test))

    def _branches(self, fn) -> bool:
        """Whether a function has a version test anywhere, cached per function."""
        cache = self.__dict__.setdefault("_branch_cache", {})
        if fn not in cache:
            cache[fn] = any(isinstance(n, (ast.If, ast.IfExp)) and self._tests_version(n.test)
                            for n in ast.walk(fn))
        return cache[fn]

    def version_gated(self, node) -> bool:
        """Inside an if / conditional expression that tests bpy.app.version (or a
        name bound to such a test, like IS_5X), or in a function that branches on
        it (`if version >= ...: return A` then `return B`). A function with no
        version test of its own does not end the search: it may itself be
        defined under `if bpy.app.version >= ...:`."""
        for a in self.ancestors(node):
            if isinstance(a, (ast.If, ast.IfExp)) and self._tests_version(a.test):
                return True
            if isinstance(a, (ast.FunctionDef, ast.AsyncFunctionDef)) and self._branches(a):
                return True
        return False


def text(node) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001
        return ""


# --- detectors: each yields (line, message) -----------------------------------

def d_no_bgl(f: File):
    for n in f.nodes:
        if isinstance(n, ast.Import) and any(a.name.split(".")[0] == "bgl" for a in n.names):
            yield n.lineno, "imports bgl, which is gone in 5.x (the add-on fails to register); draw with gpu"
        elif isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "bgl":
            yield n.lineno, "imports from bgl, which is gone in 5.x; draw with gpu"
        elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "bgl":
            yield n.lineno, f"bgl.{n.attr} is gone in 5.x; use gpu.state / gpu_extras.batch"


def d_vse_sequences(f: File):
    for n in f.nodes:
        if isinstance(n, ast.Attribute) and n.attr in ("sequences", "sequences_all"):
            parent = f.parents.get(n)
            # `se.strips if hasattr(se, "strips") else se.sequences` never
            # reaches .sequences on a supported version.
            if (isinstance(parent, ast.IfExp) and parent.orelse is n
                    and "hasattr" in text(parent.test) and "strips" in text(parent.test)):
                continue
            new = "strips" if n.attr == "sequences" else "strips_all"
            edit = None
            if (_is_sequence_editor(f, n.value) and n.end_lineno == n.lineno
                    and not _deliberate(f, n, n.attr)):
                edit = (n.lineno, n.end_col_offset - len(n.attr), n.end_col_offset, new)
            yield n.lineno, (f".{n.attr} is removed in 5.x; use .{new} (exists on 4.5 too)",
                             Fix(f".{new}", edit))


def _deliberate(f: File, node, name: str) -> bool:
    """Old API used on purpose: under a bpy.app.version branch, or under a test
    that names it (`if hasattr(se, "sequences")`, `elif "Emission" in b.inputs`).
    --fix leaves those alone; renaming them would break the branch's intent."""
    if f.version_gated(node):
        return True
    # A file that tests for the old name anywhere handles both versions on
    # purpose (vse-cut-list checks the 4.5 bridge under `if IS_5X: ... else:`).
    for a in f.nodes:
        if isinstance(a, ast.Call) and text(a.func) == "hasattr" and len(a.args) == 2 \
                and isinstance(a.args[1], ast.Constant) and a.args[1].value == name:
            return True
        if isinstance(a, ast.Compare) and isinstance(a.left, ast.Constant) \
                and a.left.value == name and any(isinstance(o, (ast.In, ast.NotIn)) for o in a.ops):
            return True
    return False


def _is_sequence_editor(f: File, node) -> bool:
    """True when node is visibly a SequenceEditor: `....sequence_editor`, or a
    name assigned from one in this file. Only then is .sequences -> .strips exact."""
    owner = text(node)
    if owner.endswith("sequence_editor"):
        return True
    if isinstance(node, ast.Name):
        for a in f.nodes:
            if (isinstance(a, ast.Assign) and any(isinstance(t, ast.Name) and t.id == node.id
                                                  for t in a.targets)
                    and text(a.value).endswith("sequence_editor")):
                return True
    return False


NORMALS = {"use_auto_smooth", "auto_smooth_angle", "calc_normals_split",
           "free_normals_split", "create_normals_split"}


def d_normals(f: File):
    for n in f.nodes:
        if isinstance(n, ast.Attribute) and n.attr in NORMALS:
            yield n.lineno, (f".{n.attr} was removed in 4.1 (AttributeError on 4.5 and 5.x); "
                             "use set_sharp_from_angle / corner_normals")


def _dotted(node) -> str:
    """`a.b.c` for a Name/Attribute chain, "" otherwise. Cheaper than
    ast.unparse on every call in a large file."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return ""
    parts.append(node.id)
    return ".".join(reversed(parts))


def _is_context_dict(node) -> bool:
    """A dict literal, dict(...), or <...>context.copy(): what an old-style
    override passed to an operator looks like."""
    if isinstance(node, ast.Dict):
        return True
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id == "dict":
            return True
        if (isinstance(node.func, ast.Attribute) and node.func.attr == "copy"
                and text(node.func.value).endswith("context")):
            return True
    return False


def d_context_copy(f: File):
    # Names bound to a dict or a context copy anywhere in the file (#590).
    dict_names = {t.id for n in f.nodes if isinstance(n, ast.Assign)
                  and _is_context_dict(n.value) for t in n.targets if isinstance(t, ast.Name)}
    for n in f.nodes:
        if not (isinstance(n, ast.Call) and n.args and _dotted(n.func).startswith("bpy.ops.")):
            continue
        first = n.args[0]
        if _is_context_dict(first) or (isinstance(first, ast.Name) and first.id in dict_names):
            # A context dict passed positionally: removed in 4.0. A copy()
            # that only feeds temp_override(**copy) is the supported form
            # and is not flagged.
            yield n.lineno, ("a context dict passed to an operator was removed in 4.0 "
                             "(ValueError); use bpy.context.temp_override(...)")


def _guard_text(stmt) -> str:
    """The expression a statement would guard with: an `if` or `assert` test, or
    what a `return` hands back (`return obj is not None and obj.type == 'MESH'`
    is how a poll() guards)."""
    if isinstance(stmt, (ast.If, ast.Assert)):
        return text(stmt.test)
    if isinstance(stmt, (ast.Return, ast.Expr)) and stmt.value is not None:
        return text(stmt.value)
    return ""


def d_props_and_context(f: File):
    # `from bpy.props import FloatProperty [as FP]`: the bare names to match
    imported = {a.asname or a.name for n in f.nodes
                if isinstance(n, ast.ImportFrom) and n.module == "bpy.props" for a in n.names}
    for n in f.nodes:
        if isinstance(n, ast.ClassDef):
            for st in n.body:
                if (isinstance(st, ast.Assign) and isinstance(st.value, ast.Call)
                        and (re.match(r"(bpy\.)?props\.\w+Property$", text(st.value.func))
                             or (isinstance(st.value.func, ast.Name)
                                 and st.value.func.id in imported))):
                    yield st.lineno, (f"{text(st.targets[0])} = {text(st.value.func)}(...) "
                                      "is the assignment form; annotate it with ':'")
        for field in ("body", "orelse", "finalbody"):
            stmts = getattr(n, field, None)
            if not isinstance(stmts, list):
                continue
            for i, st in enumerate(stmts):
                if (isinstance(st, ast.Assign) and len(st.targets) == 1
                        and isinstance(st.targets[0], ast.Name)
                        and text(st.value) in ("bpy.context.active_object", "context.active_object")):
                    name = st.targets[0].id
                    nxt = stmts[i + 1] if i + 1 < len(stmts) else None
                    guard = _guard_text(nxt)
                    if not re.search(rf"\b{name} is (not )?None\b|\bnot {name}\b|^{name}$"
                                     rf"|^{name} (and|or) ", guard):
                        yield st.lineno, f"{name} = active_object is used without 'if {name} is None'"


def _writes(loop: ast.For, var: str) -> bool:
    for n in ast.walk(loop):
        targets = (n.targets if isinstance(n, ast.Assign)
                   else [n.target] if isinstance(n, ast.AugAssign) else [])
        for t in targets:
            while isinstance(t, (ast.Attribute, ast.Subscript)):
                t = t.value
            if isinstance(t, ast.Name) and t.id == var:
                return True
    return False


BULK_COLLECTIONS = ("vertices", "polygons", "edges")
# bmesh sequences (bm.edges, face.loops) have no foreach_set: a per-element
# loop there is the only way, so an owner named like a BMesh is not flagged.
BMESH_OWNER = re.compile(r"(^|\.)bm\w*$")


def _loop_element(loop: ast.For):
    """(collection node, element name) for `for v in X.vertices` and
    `for i, v in enumerate(X.vertices)`; (None, None) otherwise (#590)."""
    it, target = loop.iter, loop.target
    if (isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "enumerate"
            and it.args and isinstance(target, ast.Tuple) and len(target.elts) == 2):
        it, target = it.args[0], target.elts[1]
    if isinstance(it, ast.Attribute) and it.attr in BULK_COLLECTIONS and isinstance(target, ast.Name):
        if it.attr == "edges" and BMESH_OWNER.search(text(it.value)):
            return None, None
        return it, target.id
    return None, None


def d_foreach(f: File):
    for n in f.nodes:
        if not isinstance(n, ast.For):
            continue
        coll, var = _loop_element(n)
        if coll is not None and _writes(n, var):
            here = f.lines[n.lineno - 1]
            above = f.lines[n.lineno - 2] if n.lineno >= 2 else ""
            if FOREACH_EXEMPT in here or above.strip().startswith(FOREACH_EXEMPT):
                continue
            yield n.lineno, (f"per-element write in a loop over {text(coll)}; "
                             "use foreach_get / foreach_set")


def d_ops_in_loops(f: File):
    for n in f.nodes:
        # an operator call is bpy.ops.<module>.<op>(...), not .get_rna_type() and co.
        if isinstance(n, ast.Call) and re.fullmatch(r"bpy\.ops\.\w+\.\w+", text(n.func)):
            if any(isinstance(a, (ast.For, ast.While, ast.comprehension, ast.ListComp,
                                  ast.GeneratorExp, ast.SetComp, ast.DictComp))
                   for a in f.ancestors(n)):
                yield n.lineno, f"{text(n.func)}() inside a loop; act on bpy.data or bmesh in bulk"


def d_bmesh_free(f: File):
    for n in f.nodes:
        if isinstance(n, ast.Call) and text(n.func) == "bmesh.new":
            scope = next((a for a in f.ancestors(n)
                          if isinstance(a, (ast.FunctionDef, ast.AsyncFunctionDef))), f.tree)
            freed = any(isinstance(t, ast.Try) and any(
                isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "free"
                for st in t.finalbody for c in ast.walk(st)) for t in ast.walk(scope))
            if not freed:
                yield n.lineno, "bmesh.new() without bm.free() in a try/finally in the same function"


def d_bl_info_only(f: File):
    if os.path.basename(f.path) != "__init__.py":
        return
    has_bl_info = any(isinstance(st, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id == "bl_info" for t in st.targets) for st in f.tree.body)
    manifest = os.path.join(os.path.dirname(os.path.abspath(f.path)), "blender_manifest.toml")
    if has_bl_info and not os.path.isfile(manifest):
        line = next(st.lineno for st in f.tree.body if isinstance(st, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "bl_info" for t in st.targets))
        yield line, "bl_info with no blender_manifest.toml beside it; ship as an Extension"


def d_action_fcurves(f: File):
    for n in f.nodes:
        if (isinstance(n, ast.Attribute) and n.attr in ("fcurves", "groups", "id_root")
                and "action" in text(n.value).split(".")[-1].lower()):
            yield n.lineno, (f"Action.{n.attr} was removed in 5.0; reach F-curves through the "
                             "slot's channelbag")


# 3.x name -> (4.0+ name or None if removed, exact): exact renames keep the
# socket type and meaning, so --fix may apply them; the others need a person
# (procedural-materials-and-shaders, "Principled BSDF socket names").
OLD_PRINCIPLED = {
    "Emission": ("Emission Color", True),
    "Subsurface": ("Subsurface Weight", True),
    "Clearcoat": ("Coat Weight", True),
    "Clearcoat Roughness": ("Coat Roughness", True),
    "Clearcoat Normal": ("Coat Normal", True),
    "Sheen": ("Sheen Weight", True),
    "Transmission": ("Transmission Weight", True),
    "Specular": ("Specular IOR Level", False),  # same type, different response curve
    "Subsurface Color": (None, False),  # subsurface now takes Base Color
    "Transmission Roughness": (None, False),  # transmission now uses Roughness
}


def d_principled(f: File):
    for n in f.nodes:
        if not (isinstance(n, ast.Subscript) and isinstance(n.value, ast.Attribute)
                and n.value.attr == "inputs" and isinstance(n.slice, ast.Constant)):
            continue
        owner = text(n.value.value).lower()
        key = n.slice.value
        if isinstance(key, str) and key in OLD_PRINCIPLED:
            new, exact = OLD_PRINCIPLED[key]
            msg = f'inputs["{key}"] is a 3.x Principled BSDF name (KeyError on 4.5 and 5.x)'
            if new is None:
                yield n.lineno, msg + "; that input was removed (see the skill)"
                continue
            msg += f'; use "{new}"'
            if not exact:
                msg += " (not a drop-in: check the value)"
            edit = None
            lit = n.slice
            # `elif "Emission" in bsdf.inputs: ...["Emission"]` is a deliberate
            # fallback for an older Blender; renaming it would only duplicate
            # the branch above, so it stays a finding for a person.
            if exact and not _deliberate(f, n, key) and lit.lineno == lit.end_lineno:
                src = f.lines[lit.lineno - 1].encode("utf-8")[lit.col_offset:lit.end_col_offset]
                src = src.decode("utf-8")
                if src[:1] in "\"'" and src[1:-1] == key:  # a plain literal, no prefix or escapes
                    edit = (lit.lineno, lit.col_offset, lit.end_col_offset, src[0] + new + src[0])
            yield n.lineno, (msg, Fix(f'"{new}"', edit))
        elif isinstance(key, int) and ("bsdf" in owner or "principled" in owner):
            yield n.lineno, f"{text(n)}: Principled inputs moved between releases; look them up by name"


SOCKET_KEY = re.compile(r"^(Socket|Input)_\d+$")


def d_nodes_idprop(f: File):
    for n in f.nodes:
        if not isinstance(n, ast.Assign):
            continue
        for t in n.targets:
            if not isinstance(t, ast.Subscript):
                continue
            key = t.slice
            literal = isinstance(key, ast.Constant) and isinstance(key.value, str) and SOCKET_KEY.match(key.value)
            named = isinstance(key, ast.Name) and "mod" in text(t.value).lower() and "ident" in key.id.lower()
            if (literal or named) and not f.version_gated(n):
                yield n.lineno, (f"{text(t)} = ... writes a NodesModifier input as an ID property; "
                                 "5.2 removed it: branch on bpy.app.version >= (5, 2, 0)")


def d_eevee(f: File):
    for n in f.nodes:
        # bpy-lint: ignore[branch-eevee-engine-id] the detector's own table of the two ids
        if (isinstance(n, ast.Constant) and n.value in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT")  # engine-id-exempt: the linter's table of ids
                and not f.version_gated(n)):
            # bpy-lint: ignore[branch-eevee-engine-id] the 5.0+ id, compared, not assigned
            if n.value == "BLENDER_EEVEE" and f.at_least(5, 0):  # engine-id-exempt: compared, not assigned
                continue  # the only id on a 5.0+ add-on
            yield n.lineno, (f"'{n.value}' without a version branch; the id is 'BLENDER_EEVEE_NEXT' "
                             "on 4.2-4.5 and 'BLENDER_EEVEE' on 5.0+")


def _calls(f: File, prefix: str):
    return [n for n, t in f.calls() if t == prefix]


def _kw(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def d_import_scale(f: File):
    imports = _calls(f, "bpy.ops.import_scene.gltf") + _calls(f, "bpy.ops.import_scene.fbx")
    mesh_work = re.search(r"bmesh\.|modifiers\.new|from_pydata|foreach_set", f.src)
    unit = re.search(r"unit_settings|scale_length|global_scale", f.src)
    if imports and mesh_work and ("transform_apply" not in f.src or not unit):
        yield imports[0].lineno, ("glTF/FBX import then mesh work with no transform_apply and "
                                  "no unit-scale check")


def d_unapplied_export(f: File):
    if "modifiers.new" not in f.src or "modifier_apply" in f.src:
        return
    for c in _calls(f, "bpy.ops.export_scene.gltf"):
        v = _kw(c, "export_apply")
        if not (isinstance(v, ast.Constant) and v.value is True):
            yield c.lineno, "export_scene.gltf after modifiers.new without export_apply=True ships the cage"
    for c in _calls(f, "bpy.ops.export_scene.fbx"):
        v = _kw(c, "use_mesh_modifiers")
        if isinstance(v, ast.Constant) and v.value is False:
            yield c.lineno, "export_scene.fbx with use_mesh_modifiers=False ships the cage"


def d_axis_rna(f: File):
    for c in _calls(f, "bpy.ops.export_scene.gltf"):
        for k in ("axis_forward", "axis_up"):
            if _kw(c, k) is not None:
                yield c.lineno, f"export_scene.gltf takes export_yup, not the FBX {k}"
    for c in _calls(f, "bpy.ops.export_scene.fbx"):
        if _kw(c, "export_yup") is not None:
            yield c.lineno, "export_scene.fbx takes axis_forward/axis_up, not the glTF export_yup"


GP_NAMES = ("grease_pencils", "grease_pencils_v3")


def _probes(f: File, names) -> bool:
    """The file asks which name exists: hasattr/getattr(x, "name", ...) or
    `"name" in x` for any of names. Then it handles both versions on purpose."""
    for a in f.nodes:
        if isinstance(a, ast.Call) and text(a.func) in ("hasattr", "getattr") and len(a.args) >= 2 \
                and isinstance(a.args[1], ast.Constant) and a.args[1].value in names:
            return True
        if isinstance(a, ast.Compare) and isinstance(a.left, ast.Constant) \
                and a.left.value in names and any(isinstance(o, (ast.In, ast.NotIn)) for o in a.ops):
            return True
    return False


def d_grease_pencil(f: File):
    probed = None
    for n in f.nodes:
        if not (isinstance(n, ast.Attribute) and n.attr in GP_NAMES
                and text(n.value).split(".")[-1] == "data"):
            continue
        if probed is None:
            probed = _probes(f, GP_NAMES)
        if probed or f.version_gated(n):
            continue
        if n.attr == "grease_pencils" and f.at_least(5, 0):
            continue  # v3 is the only Grease Pencil on a 5.0+ add-on
        if n.attr == "grease_pencils_v3":
            yield n.lineno, ("bpy.data.grease_pencils_v3 is gone in 5.x (AttributeError); "
                             "branch on bpy.app.version: grease_pencils_v3 on 4.5, grease_pencils on 5.x")
        else:
            yield n.lineno, ("bpy.data.grease_pencils holds legacy GPencil on 4.5 and Grease Pencil v3 "
                             "on 5.x, silently; branch on bpy.app.version (grease_pencils_v3 on 4.5)")


def _is_prop_call(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    name = text(node.func)
    return name.split(".")[-1].endswith("Property") and (
        "props." in name or "." not in name)


def _registered_props(f: File) -> set[str]:
    """Names this file registers on a bpy.types class with bpy.props:
    `bpy.types.Scene.x = bpy.props.IntProperty()` or setattr(bpy.types.Scene, "x", ...)."""
    names = set()
    for a in f.nodes:
        if isinstance(a, ast.Assign) and _is_prop_call(a.value):
            for t in a.targets:
                if isinstance(t, ast.Attribute) and "types." in text(t.value) + ".":
                    names.add(t.attr)
        elif (isinstance(a, ast.Call) and text(a.func) == "setattr" and len(a.args) == 3
              and "types." in text(a.args[0]) + "." and isinstance(a.args[1], ast.Constant)
              and isinstance(a.args[1].value, str) and _is_prop_call(a.args[2])):
            names.add(a.args[1].value)
    return names


def d_registered_idprops(f: File):
    names = _registered_props(f)
    if not names:
        return
    why = ("is a registered bpy.props property: on 5.x it is no longer an ID property, so "
           "obj[...] raises KeyError and keys()/get() miss it; use attribute access, "
           "property_unset or is_property_set")
    for n in f.nodes:
        if f.version_gated(n):
            continue
        if (isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant)
                and n.slice.value in names):
            yield n.lineno, f'"{n.slice.value}" {why}'
        elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and n.func.attr in ("get", "pop") and n.args
              and isinstance(n.args[0], ast.Constant) and n.args[0].value in names):
            yield n.lineno, f'"{n.args[0].value}" {why}'
        elif (isinstance(n, ast.Compare) and isinstance(n.left, ast.Constant)
              and n.left.value in names and any(isinstance(o, (ast.In, ast.NotIn)) for o in n.ops)
              and any(isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                      and c.func.attr == "keys" for c in n.comparators)):
            yield n.lineno, f'"{n.left.value}" {why}'


EVAL_CALLS = ("evaluated_get", "to_mesh", "new_from_object")


def _evaluated_names(f: File) -> set[str]:
    """Names bound to an evaluated object or mesh: assigned from an expression
    that calls evaluated_get / to_mesh / new_from_object, or from one of those
    names (`me = ev.data`)."""
    names: set[str] = set()
    for _ in range(3):
        before = len(names)
        for a in f.nodes:
            if isinstance(a, ast.Assign) and _derives_from_eval(a.value, names):
                for t in a.targets:
                    if isinstance(t, ast.Name):
                        names.add(t.id)
        if len(names) == before:
            break
    return names


def _derives_from_eval(node, names) -> bool:
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in EVAL_CALLS:
            return True
        if isinstance(n, ast.Name) and n.id in names:
            return True
    return False


def d_eval_name_test(f: File):
    names = None
    for n in f.nodes:
        if not (isinstance(n, ast.Compare) and any(isinstance(o, (ast.Eq, ast.NotEq)) for o in n.ops)):
            continue
        sides = [n.left, *n.comparators]
        if not any(isinstance(s, ast.Attribute) and s.attr == "name" for s in sides):
            continue
        if names is None:
            names = _evaluated_names(f)
        if any(isinstance(s, ast.Attribute) and s.attr == "name" and _derives_from_eval(s.value, names)
               for s in sides):
            yield n.lineno, ("compares an evaluated object's or mesh's .name: on 5.2 the evaluated "
                             "mesh keeps the original's name, so the test cannot tell them apart; "
                             "track where the mesh came from instead")


VERSION_PARSERS = {"float", "int", "tuple", "map", "Version", "parse", "parse_version",
                   "LooseVersion", "StrictVersion"}


def _string_use(f: File, n) -> bool:
    """n (version_string, or a name bound to it) is compared, sliced, parsed or
    has a string method called on it, rather than shown."""
    p = f.parents.get(n)
    if isinstance(p, ast.Compare):
        return True
    if isinstance(p, ast.Subscript) and p.value is n:
        return True
    if isinstance(p, ast.Attribute) and p.value is n:
        return True
    if isinstance(p, ast.Call) and n in p.args and text(p.func).split(".")[-1] in VERSION_PARSERS:
        return True
    return False


def d_version_string(f: File):
    bound: set[str] = set()
    msg = ("bpy.app.version_string is display text (\"4.5.14 LTS\"), not a version to compare; "
           "branch on the bpy.app.version tuple")
    for n in f.nodes:
        if isinstance(n, ast.Assign) and text(n.value).endswith("app.version_string"):
            bound.update(t.id for t in n.targets if isinstance(t, ast.Name))
    for n in f.nodes:
        if isinstance(n, ast.Attribute) and n.attr == "version_string" \
                and text(n.value).endswith("app") and _string_use(f, n):
            yield n.lineno, msg
        elif isinstance(n, ast.Name) and n.id in bound and isinstance(n.ctx, ast.Load) \
                and _string_use(f, n):
            yield n.lineno, msg


def d_gpu_builtin_prefix(f: File):
    for n in f.nodes:
        if (isinstance(n, ast.Call) and text(n.func).split(".")[-1] == "from_builtin" and n.args
                and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)
                and n.args[0].value[:3] in ("2D_", "3D_")):
            new = n.args[0].value[3:]
            yield n.lineno, (f"'{n.args[0].value}' is not a builtin shader name on 5.x (ValueError); "
                             f"use '{new}'", Fix(f"'{new}'"))


def d_blf_size_dpi(f: File):
    for n in f.nodes:
        if isinstance(n, ast.Call) and text(n.func) == "blf.size" and len(n.args) + len(n.keywords) >= 3:
            yield n.lineno, ("blf.size takes (font_id, size) since 4.0; the dpi argument raises "
                             "TypeError on 4.5 and 5.x")


def _names_bound_to(f: File, pred) -> set[str]:
    out = set()
    for a in f.nodes:
        if isinstance(a, ast.Assign) and pred(text(a.value)):
            out.update(t.id for t in a.targets if isinstance(t, ast.Name))
        elif isinstance(a, (ast.For, ast.comprehension)) and isinstance(a.target, ast.Name) \
                and pred(text(a.iter)):
            out.add(a.target.id)
    return out


def _is_group_text(t: str) -> bool:
    return "node_groups" in t or t.endswith(".node_tree") or t.endswith("node_tree")


def d_node_group_sockets(f: File):
    groups = None
    for n in f.nodes:
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "new"
                and isinstance(n.func.value, ast.Attribute) and n.func.value.attr in ("inputs", "outputs")):
            continue
        owner = n.func.value.value
        if groups is None:
            groups = _names_bound_to(f, _is_group_text)
        if _is_group_text(text(owner)) or (isinstance(owner, ast.Name) and owner.id in groups):
            side = "INPUT" if n.func.value.attr == "inputs" else "OUTPUT"
            yield n.lineno, (f"a node group has no .{n.func.value.attr} since 4.0 (AttributeError); "
                             f"use group.interface.new_socket(name, in_out='{side}', socket_type=...)")


def d_use_nodes(f: File):
    for n in f.nodes:
        if (isinstance(n, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == "use_nodes"
                                               for t in n.targets)
                and isinstance(n.value, ast.Constant) and n.value.value is True
                and not f.version_gated(n)):
            yield n.lineno, ("use_nodes = True is deprecated on 5.x (DeprecationWarning, removal planned) but "
                             "still needed on 4.5; set it only under bpy.app.version < (5, 0, 0)")


def _is_scene_text(t: str) -> bool:
    last = t.split(".")[-1]
    return last == "scene" or last.startswith("scenes[") or t.endswith("scenes.new()") or "scenes.new(" in t


def d_compositor_node_tree(f: File):
    scenes = None
    probed = None
    for n in f.nodes:
        if not (isinstance(n, ast.Attribute) and n.attr == "node_tree"):
            continue
        if scenes is None:
            scenes = _names_bound_to(f, _is_scene_text) | {"scene", "scn", "sc"}
            probed = _probes(f, ("node_tree", "compositing_node_group"))
        owner = n.value
        is_scene = _is_scene_text(text(owner)) or (isinstance(owner, ast.Name) and owner.id in scenes)
        if is_scene and not probed and not f.version_gated(n):
            yield n.lineno, ("scene.node_tree (the compositor) is gone in 5.x (AttributeError); branch on "
                             "bpy.app.version: scene.compositing_node_group on 5.0+")


def d_new_effect_end(f: File):
    probed = None
    for n in f.nodes:
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "new_effect"):
            continue
        kw = next((k for k in ("frame_end", "length") if _kw(n, k) is not None), None)
        if kw is None:
            continue
        if probed is None:
            probed = _probes(f, ("frame_end", "length"))
        if kw == "length" and f.at_least(5, 0):
            continue  # the only keyword on a 5.0+ add-on
        if not probed and not f.version_gated(n):
            other = "length" if kw == "frame_end" else "frame_end"
            yield n.lineno, (f"new_effect({kw}=...) only exists on one side of 5.0 ({other}= on the other; "
                             "TypeError); branch on bpy.app.version")


DETECTORS = {
    "always-free-bmesh": d_bmesh_free,
    "branch-compositor-node-tree": d_compositor_node_tree,
    "branch-eevee-engine-id": d_eevee,
    "branch-grease-pencil-datablocks": d_grease_pencil,
    "branch-new-effect-length": d_new_effect_end,
    "branch-use-nodes": d_use_nodes,
    "no-bgl": d_no_bgl,
    "no-blf-size-dpi": d_blf_size_dpi,
    "no-idprop-access-for-registered-props": d_registered_idprops,
    "no-legacy-action-fcurves": d_action_fcurves,
    "no-legacy-vse-sequences": d_vse_sequences,
    "no-name-test-for-evaluated-mesh": d_eval_name_test,
    "no-node-group-socket-new": d_node_group_sockets,
    "no-nodes-modifier-idprop-inputs": d_nodes_idprop,
    "no-prefixed-gpu-builtin-shaders": d_gpu_builtin_prefix,
    "no-removed-normals-api": d_normals,
    "no-unapplied-modifiers-on-export": d_unapplied_export,
    "no-version-string-checks": d_version_string,
    "prefer-data-over-ops-in-loops": d_ops_in_loops,
    "prefer-temp-override-over-context-copy": d_context_copy,
    "principled-v2-socket-names": d_principled,
    "target-extensions-platform-format": d_bl_info_only,
    "type-annotate-props-and-defend-context": d_props_and_context,
    "use-correct-axis-rna-per-exporter": d_axis_rna,
    "use-foreach-set-for-bulk-data": d_foreach,
    "validate-imported-mesh-scale": d_import_scale,
}


def ignored(f: File, line: int, rule: str) -> bool:
    for ln in (line, line - 1):
        if 1 <= ln <= len(f.lines):
            m = IGNORE.search(f.lines[ln - 1])
            if m and (m.group(1) is None or rule in {r.strip() for r in m.group(1).split(",")}):
                return True
    return False


MANIFEST_MIN = re.compile(r'^\s*blender_version_min\s*=\s*"(\d+)\.(\d+)', re.M)


def manifest_min_version(path: str):
    """(major, minor) from blender_version_min in the nearest
    blender_manifest.toml at or above path's directory, else None (#571).
    A regex, not tomllib: the linter stays stdlib-only on Python 3.9+."""
    d = os.path.dirname(os.path.abspath(path))
    while True:
        m = os.path.join(d, "blender_manifest.toml")
        if os.path.isfile(m):
            with open(m, encoding="utf-8", errors="replace") as fh:
                found = MANIFEST_MIN.search(fh.read())
            return (int(found.group(1)), int(found.group(2))) if found else None
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def lint_source(path: str, src: str, rules=None, min_version=None) -> list[Finding]:
    src = src.removeprefix("\ufeff")  # a UTF-8 BOM is not part of the program
    try:
        f = File(path, src, min_version)
    except SyntaxError as exc:
        return [Finding(path, exc.lineno or 1, "syntax", f"could not parse: {exc.msg}", "-")]
    out = []
    for rule, detect in DETECTORS.items():
        if rules and rule not in rules:
            continue
        seen = set()
        for line, msg in detect(f):
            fix = None
            if isinstance(msg, tuple):
                msg, fix = msg
            if (line, msg) in seen or ignored(f, line, rule):
                continue
            seen.add((line, msg))
            out.append(Finding(path, line, rule, msg, SKILL[rule],
                               replacement=fix.replacement if fix else "",
                               fixable=bool(fix and fix.edit), edit=fix.edit if fix else None))
    return sorted(out, key=lambda x: (x.line, x.rule))


MD_SUFFIXES = (".md", ".mdc")
FENCE = re.compile(r"^(\s*)```(?:python|py)\s*$")
MD_SKIP = re.compile(r"<!--\s*bpy-lint:\s*(wrong|ignore)\b")
# A teaching block that shows the mistake beside the fix marks it "# WRONG".
WRONG_COMMENT = re.compile(r"^\s*#\s*WRONG\b")


def python_blocks(text: str):
    """(first code line number, code) for each ```python block in Markdown.

    A block is skipped when it shows the anti-pattern on purpose: under a
    heading that says "Wrong" (every rule's Wrong section), or with a
    `<!-- bpy-lint: wrong -->` (or `ignore`) comment in the three lines above
    its fence, or when it marks its own mistake with a `# WRONG` comment
    (#568)."""
    lines = text.split("\n")
    heading = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#"):
            heading = line
        m = FENCE.match(line)
        if not m:
            i += 1
            continue
        indent = len(m.group(1))
        start = i + 1
        j = start
        while j < len(lines) and lines[j].strip() != "```":
            j += 1
        skip = ("wrong" in heading.lower()
                or any(MD_SKIP.search(x) for x in lines[max(0, i - 3):i])
                or any(WRONG_COMMENT.match(x) for x in lines[start:j]))
        if not skip:
            body = "\n".join(x[indent:] if x[:indent].isspace() else x for x in lines[start:j])
            yield start + 1, body + "\n"
        i = j + 1


def lint_markdown(path: str, text: str, rules=None, min_version=None) -> list[Finding]:
    """Lint every ```python block of a Markdown file, line numbers in the file."""
    out = []
    for first, code in python_blocks(text.removeprefix("\ufeff")):
        for x in lint_source(path, code, rules, min_version):
            x.line += first - 1
            x.fixable, x.edit = False, None  # --fix edits .py files only
            out.append(x)
    return out


def apply_fixes(src: str, findings) -> str:
    """src with every fixable finding's edit applied (byte columns, per line)."""
    lines = src.splitlines(keepends=True)
    edits = sorted({x.edit for x in findings if x.fixable}, reverse=True)
    for line, start, end, new in edits:
        raw = lines[line - 1].encode("utf-8")
        lines[line - 1] = (raw[:start] + new.encode("utf-8") + raw[end:]).decode("utf-8")
    return "".join(lines)


def _read(path):
    """(text with its newlines kept, encoding) the way Python reads the file."""
    with open(path, "rb") as fh:
        encoding, _ = tokenize.detect_encoding(fh.readline)
    with open(path, encoding=encoding, newline="") as fh:
        return fh.read(), encoding


# Directories a walk never enters: environments, installed and built trees
# (#570). A path named on the command line is still linted.
SKIP_DIRS = {"venv", "env", "node_modules", "site-packages", "build", "dist"}


def iter_files(paths):
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs
                                 if not d.startswith((".", "__pycache__")) and d not in SKIP_DIRS)
                for name in sorted(files):
                    if name.endswith((".py",) + MD_SUFFIXES):
                        yield os.path.join(root, name)
        else:
            yield p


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


def main(argv=None) -> int:
    _safe_streams()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--json", action="store_true", help="print findings as a JSON list")
    ap.add_argument("--format", choices=("text", "json", "github"), default=None,
                    help="text (default), json (same as --json), or github: one "
                         "::error annotation per finding, for GitHub Actions")
    ap.add_argument("--rule", action="append", choices=sorted(DETECTORS), help="only these rules")
    ap.add_argument("--min-blender", metavar="X.Y", default=None,
                    help="oldest Blender the code supports; default: blender_version_min "
                         "from the nearest blender_manifest.toml, else unknown (every "
                         "version-branch finding is reported)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--fix", action="store_true",
                      help="apply the exact renames in place, then report what is left")
    mode.add_argument("--diff", action="store_true",
                      help="print the exact renames as a unified diff; change nothing")
    args = ap.parse_args(argv)
    flag_min = None
    if args.min_blender:
        m = re.fullmatch(r"(\d+)\.(\d+)", args.min_blender)
        if not m:
            ap.error(f"--min-blender takes X.Y, got {args.min_blender!r}")
        flag_min = (int(m.group(1)), int(m.group(2)))
    findings = []
    fixed = 0
    ranges = set()
    for path in iter_files(args.paths):
        if not os.path.isfile(path):
            ap.error(f"no such file: {path}")
        shown = path.replace("\\", "/")
        try:
            # tokenize.open reads a file the way Python does: BOM and coding cookie
            with tokenize.open(path) as fh:
                src = fh.read()
        except (UnicodeDecodeError, SyntaxError, LookupError, ValueError) as exc:
            # one unreadable file must not end the scan of the others
            findings.append(Finding(shown, 1, "syntax", f"could not read: {exc}", "-"))
            continue
        min_version = flag_min or manifest_min_version(path)
        ranges.add(min_version)
        if path.endswith(MD_SUFFIXES):
            findings += lint_markdown(shown, src, args.rule, min_version)
            continue
        found = lint_source(shown, src, args.rule, min_version)
        if (args.fix or args.diff) and any(x.fixable for x in found):
            raw, encoding = _read(path)
            new = apply_fixes(raw, found)
            if args.diff:
                sys.stdout.writelines(difflib.unified_diff(
                    raw.splitlines(keepends=True), new.splitlines(keepends=True),
                    f"a/{shown}", f"b/{shown}"))
            else:
                with open(path, "w", encoding=encoding, newline="") as fh:
                    fh.write(new)
                fixed += sum(x.fixable for x in found)
                found = lint_source(shown, new.removeprefix("\ufeff"), args.rule, min_version)
        findings += found
    if args.diff:
        return 0
    if args.fix:
        print(f"bpy_lint: applied {fixed} fix(es)", file=sys.stderr)
    known = sorted(f"{v[0]}.{v[1]}+" for v in ranges if v)
    if known:
        print(f"bpy_lint: minimum Blender {', '.join(known)}"
              + (" (and unknown for files with no manifest)" if None in ranges else ""),
              file=sys.stderr)
    fmt = args.format or ("json" if args.json else "text")
    if fmt == "json":
        print(json.dumps([x.as_json() for x in findings], indent=2))
    elif fmt == "github":
        for x in findings:
            msg = f"{x.message} [skill: {x.skill}]".replace("%", "%25").replace("\n", "%0A")
            print(f"::error file={x.path},line={x.line},title=bpy_lint {x.rule}::{msg}")
        print(f"bpy_lint: {len(findings)} finding(s)", file=sys.stderr)
    else:
        for x in findings:
            print(x.text())
        print(f"bpy_lint: {len(findings)} finding(s)", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
