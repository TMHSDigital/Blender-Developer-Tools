"""Fixtures for tools/bpy_lint.py (#534): every rule fires on its anti-pattern and
stays quiet on the fix. No Blender required.

    python tests/test_bpy_lint.py -v
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import bpy_lint as bl  # noqa: E402

# rule -> (bad source, good source). Each bad case is the rule's own "Wrong"
# pattern; each good case is its "Right" pattern.
CASES = {
    "no-bgl": ("import bgl\nbgl.glEnable(bgl.GL_BLEND)\n",
               "import gpu\ngpu.state.blend_set('ALPHA')\n"),
    "no-legacy-vse-sequences": ("se.sequences.new_effect(name='A')\n",
                                "coll = se.strips if hasattr(se, 'strips') else se.sequences\nse.strips_all\n"),
    "no-removed-normals-api": ("me.use_auto_smooth = True\nme.calc_normals_split()\n",
                               "me.set_sharp_from_angle(angle=0.5)\n"),
    "prefer-temp-override-over-context-copy": (
        "ctx = bpy.context.copy()\nbpy.ops.object.join(ctx)\n",
        "with bpy.context.temp_override(active_object=o):\n    bpy.ops.object.join()\n"),
    "type-annotate-props-and-defend-context": (
        "class P(bpy.types.PropertyGroup):\n    x = bpy.props.FloatProperty()\n"
        "obj = bpy.context.active_object\nobj.name = 'a'\n",
        "class P(bpy.types.PropertyGroup):\n    x: bpy.props.FloatProperty()\n"
        "obj = bpy.context.active_object\nif obj is None:\n    raise SystemExit(3)\n"),
    "use-foreach-set-for-bulk-data": ("for v in me.vertices:\n    v.co.z = 0.0\n",
                                      "me.vertices.foreach_set('co', flat)\n"),
    "prefer-data-over-ops-in-loops": (
        "for o in objs:\n    bpy.ops.object.shade_smooth()\n",
        "for o in objs:\n    o.data.shade_smooth()\nbpy.ops.export_scene.gltf.get_rna_type()\n"),
    "always-free-bmesh": ("def f(me):\n    bm = bmesh.new()\n    bm.from_mesh(me)\n",
                          "def f(me):\n    bm = bmesh.new()\n    try:\n        bm.from_mesh(me)\n"
                          "    finally:\n        bm.free()\n"),
    "no-legacy-action-fcurves": ("fc = obj.animation_data.action.fcurves.new('location', index=2)\n",
                                 "fc = cbag.fcurves.new('location', index=2)\n"),
    "principled-v2-socket-names": ('bsdf.inputs["Emission"].default_value = (1, 1, 1, 1)\nbsdf.inputs[17]\n',
                                   'bsdf.inputs["Emission Color"].default_value = (1, 1, 1, 1)\nmix.inputs[6]\n'),
    "no-nodes-modifier-idprop-inputs": (
        'mod["Socket_2"] = 2.5\n',
        'if bpy.app.version >= (5, 2, 0):\n    getattr(mod.properties.inputs, ident).value = 2.5\n'
        'else:\n    mod[ident] = 2.5\n'),
    "branch-eevee-engine-id": (
        "scene.render.engine = 'BLENDER_EEVEE_NEXT'\n",
        "def eevee():\n    if bpy.app.version >= (5, 0, 0):\n        return 'BLENDER_EEVEE'\n"
        "    return 'BLENDER_EEVEE_NEXT'\n"),
    "validate-imported-mesh-scale": (
        "bpy.ops.import_scene.gltf(filepath=p)\nbm = bmesh.new()\n",
        "bpy.ops.import_scene.gltf(filepath=p)\nscene.unit_settings.scale_length = 1.0\n"
        "bpy.ops.object.transform_apply(scale=True)\nbm = bmesh.new()\n"),
    "no-unapplied-modifiers-on-export": (
        "o.modifiers.new('S', 'SUBSURF')\nbpy.ops.export_scene.gltf(filepath=p)\n",
        "o.modifiers.new('S', 'SUBSURF')\nbpy.ops.export_scene.gltf(filepath=p, export_apply=True)\n"),
    "use-correct-axis-rna-per-exporter": (
        "bpy.ops.export_scene.gltf(filepath=p, axis_forward='-Z')\n",
        "bpy.ops.export_scene.gltf(filepath=p, export_yup=True)\n"
        "bpy.ops.export_scene.fbx(filepath=q, axis_forward='-Z', axis_up='Y')\n"),
    "branch-grease-pencil-datablocks": (
        "gp = bpy.data.grease_pencils.new('S')\nold = bpy.data.grease_pencils_v3\n",
        "if bpy.app.version >= (5, 0, 0):\n    d = bpy.data.grease_pencils\n"
        "else:\n    d = bpy.data.grease_pencils_v3\n"),
    "no-idprop-access-for-registered-props": (
        "bpy.types.Scene.n = bpy.props.IntProperty()\nx = scene['n']\n"
        "if 'n' in scene.keys():\n    scene.get('n')\n",
        "bpy.types.Scene.n = bpy.props.IntProperty()\nx = scene.n\n"
        "scene.is_property_set('n')\nscene['other'] = 1\nmod.get('other')\n"),
    "no-name-test-for-evaluated-mesh": (
        "ev = obj.evaluated_get(dg)\nif ev.data.name != obj.data.name:\n    pass\n",
        "ev = obj.evaluated_get(dg)\nif obj.data.name == 'Cube':\n    n = len(ev.data.vertices)\n"),
    "no-version-string-checks": (
        "if bpy.app.version_string >= '5.0':\n    pass\n"
        "v = bpy.app.version_string\nmajor = v.split('.')[0]\n",
        "if bpy.app.version >= (5, 0, 0):\n    pass\nprint(bpy.app.version_string)\n"
        "label = f'Blender {bpy.app.version_string}'\n"),
    "no-prefixed-gpu-builtin-shaders": ("s = gpu.shader.from_builtin('3D_UNIFORM_COLOR')\n",
                                        "s = gpu.shader.from_builtin('UNIFORM_COLOR')\n"),
    "no-blf-size-dpi": ("blf.size(0, 12, 72)\n", "blf.size(0, 12)\n"),
    "no-node-group-socket-new": (
        "g = bpy.data.node_groups.new('G', 'ShaderNodeTree')\ng.inputs.new('NodeSocketFloat', 'x')\n",
        "g = bpy.data.node_groups.new('G', 'ShaderNodeTree')\n"
        "g.interface.new_socket('x', in_out='INPUT', socket_type='NodeSocketFloat')\n"
        "node.inputs.new('NodeSocketFloat', 'y')\n"),
    "branch-use-nodes": ("mat.use_nodes = True\n",
                         "IS_5X = bpy.app.version >= (5, 0, 0)\nif not IS_5X:\n    mat.use_nodes = True\n"),
    "branch-compositor-node-tree": (
        "tree = bpy.context.scene.node_tree\n",
        "if bpy.app.version >= (5, 0, 0):\n    tree = scene.compositing_node_group\n"
        "else:\n    tree = scene.node_tree\nnt = mat.node_tree\n"),
    "branch-new-effect-length": (
        "se.strips.new_effect(name='a', type='COLOR', channel=1, frame_start=1, frame_end=9)\n",
        "if bpy.app.version >= (5, 0, 0):\n    se.strips.new_effect(name='a', type='COLOR', channel=1, "
        "frame_start=1, length=8)\n"),
}


def rules_hit(src: str, path: str = "x.py") -> set[str]:
    return {f.rule for f in bl.lint_source(path, src)}


class EveryRuleHasADetector(unittest.TestCase):
    def test_rules_dir_and_detectors_match(self):
        stems = {p.stem for p in (REPO / "rules").glob("*.mdc")}
        self.assertEqual(set(bl.DETECTORS), stems)
        self.assertEqual(set(bl.SKILL), stems)
        for rule, skill in bl.SKILL.items():
            self.assertTrue((REPO / "skills" / skill / "SKILL.md").is_file(), (rule, skill))

    def test_every_detector_has_a_fixture(self):
        self.assertEqual(set(CASES) | {"target-extensions-platform-format"}, set(bl.DETECTORS))


class Fixtures(unittest.TestCase):
    def test_bad_fires_and_good_is_quiet(self):
        for rule, (bad, good) in CASES.items():
            with self.subTest(rule=rule):
                self.assertIn(rule, rules_hit(bad), "bad case not flagged")
                self.assertNotIn(rule, rules_hit(good), "good case flagged")

    def test_bl_info_without_manifest(self):
        src = "bl_info = {'name': 'x', 'blender': (4, 5, 0)}\n"
        with tempfile.TemporaryDirectory() as td:
            init = os.path.join(td, "__init__.py")
            self.assertIn("target-extensions-platform-format", rules_hit(src, init))
            Path(td, "blender_manifest.toml").write_text("id = 'x'\n", encoding="utf-8")
            self.assertNotIn("target-extensions-platform-format", rules_hit(src, init))

    def test_ignore_comment(self):
        src = "import bgl  # bpy-lint: ignore[no-bgl] 4.5-only fallback\n"
        self.assertNotIn("no-bgl", rules_hit(src))
        self.assertIn("no-bgl", rules_hit("import bgl  # bpy-lint: ignore[always-free-bmesh]\n"))

    def test_syntax_error_is_reported_not_raised(self):
        self.assertEqual(rules_hit("def (:\n"), {"syntax"})

    def test_ignore_comment_forms(self):
        # on the line above, bare (every rule), and a comma list
        self.assertEqual(rules_hit("# bpy-lint: ignore[no-bgl]\nimport bgl\n"), set())
        self.assertEqual(rules_hit("import bgl  # bpy-lint: ignore\n"), set())
        src = "import bgl; me.use_auto_smooth = True  # bpy-lint: ignore[no-bgl, no-removed-normals-api]\n"
        self.assertEqual(rules_hit(src), set())
        # two lines above is out of reach
        self.assertIn("no-bgl", rules_hit("# bpy-lint: ignore[no-bgl]\n\nimport bgl\n"))


PROPS = "type-annotate-props-and-defend-context"
NODES = "no-nodes-modifier-idprop-inputs"


def rule_blocks(rule: str, heading: str) -> list[str]:
    """The ```python blocks under a rule's `## <heading>` section."""
    import re
    text = (REPO / "rules" / f"{rule}.mdc").read_text(encoding="utf-8")
    m = re.search(rf"^## {heading}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return re.findall(r"```python\n(.*?)```", m.group(1), re.S) if m else []


class RulesOwnExamples(unittest.TestCase):
    # #590: the detector missed its own rule's headline Wrong block.
    def test_every_wrong_block_is_flagged_by_its_rule(self):
        for rule in sorted(bl.DETECTORS):
            if rule == "target-extensions-platform-format":
                continue  # needs a package layout, covered by test_bl_info_without_manifest
            for i, block in enumerate(rule_blocks(rule, "Wrong")):
                with self.subTest(rule=rule, block=i):
                    self.assertIn(rule, rules_hit(block), block)

    def test_every_right_block_is_quiet_for_its_rule(self):
        for rule in sorted(bl.DETECTORS):
            for i, block in enumerate(rule_blocks(rule, "Right")):
                with self.subTest(rule=rule, block=i):
                    self.assertNotIn(rule, rules_hit(block), block)

    def test_the_two_590_cases(self):
        self.assertIn("use-foreach-set-for-bulk-data",
                      rules_hit("for e in mesh.edges:\n    e.use_seam = True\n"))
        self.assertIn("prefer-temp-override-over-context-copy",
                      rules_hit("bpy.ops.object.delete({'active_object': o})\n"))
        quiet = ("override = bpy.context.copy()\noverride['area'] = a\n"
                 "with bpy.context.temp_override(**override):\n    bpy.ops.view3d.view_all()\n")
        self.assertNotIn("prefer-temp-override-over-context-copy", rules_hit(quiet))


class Regressions549(unittest.TestCase):
    def test_bom_in_source_is_not_a_syntax_error(self):
        self.assertEqual(rules_hit("\ufeffimport bpy\n"), set())
        self.assertEqual(rules_hit("\ufeffimport bgl\n"), {"no-bgl"})

    def test_guarded_poll_and_truthiness_guards_are_quiet(self):
        poll = ("def poll(cls, context):\n    obj = context.active_object\n"
                "    return obj is not None and obj.type == 'MESH' and obj.mode == 'OBJECT'\n")
        self.assertNotIn(PROPS, rules_hit(poll))
        for guard in ("if obj and obj.type == 'MESH':\n        pass\n",
                      "assert obj is not None\n",
                      "if not obj:\n        return\n",
                      "return obj and obj.type == 'MESH'\n"):
            with self.subTest(guard=guard):
                src = f"def f(context):\n    obj = context.active_object\n    {guard}"
                self.assertNotIn(PROPS, rules_hit(src))
        # a return that does not test the name is still unguarded
        bad = "def f(context):\n    obj = context.active_object\n    return obj.type == 'MESH'\n"
        self.assertIn(PROPS, rules_hit(bad))

    def test_props_imported_by_name_are_matched(self):
        head = "import bpy\nfrom bpy.props import FloatProperty, IntProperty as IP\n"
        cls = "class P(bpy.types.PropertyGroup):\n"
        self.assertIn(PROPS, rules_hit(head + cls + "    x = FloatProperty(name='x')\n"))
        self.assertIn(PROPS, rules_hit(head + cls + "    n = IP(name='n')\n"))
        self.assertNotIn(PROPS, rules_hit(head + cls + "    x: FloatProperty(name='x')\n"))
        # a same-named callable that does not come from bpy.props is not a property
        self.assertNotIn(PROPS, rules_hit("class P:\n    x = FloatProperty(name='x')\n"))

    def test_version_gate_reaches_through_a_function(self):
        gated = ("import bpy\nif bpy.app.version >= (5, 2, 0):\n    def setv(mod):\n"
                 "        mod.properties.inputs['Socket_2'].value = 1.0\n"
                 "else:\n    def setv(mod):\n        mod['Socket_2'] = 1.0\n")
        self.assertNotIn(NODES, rules_hit(gated))
        self.assertIn(NODES, rules_hit("def setv(mod):\n    mod['Socket_2'] = 1.0\n"))

    def test_operators_in_every_comprehension_kind(self):
        rule = "prefer-data-over-ops-in-loops"
        for src in ("r = list(bpy.ops.object.delete() for o in objs)\n",
                    "r = {bpy.ops.object.delete() for o in objs}\n",
                    "r = {o: bpy.ops.object.delete() for o in objs}\n",
                    "r = [bpy.ops.object.delete() for o in objs]\n"):
            with self.subTest(src=src):
                self.assertIn(rule, rules_hit("import bpy\n" + src))


class Cli(unittest.TestCase):
    def run_cli(self, src, *extra):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td, "a.py")
            p.write_text(src, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = bl.main([str(p), *extra])
        return code, out.getvalue()

    def test_exit_codes(self):
        self.assertEqual(self.run_cli("x = 1\n")[0], 0)
        self.assertEqual(self.run_cli("import bgl\n")[0], 1)

    def test_json_output(self):
        code, out = self.run_cli("import bgl\n", "--json")
        rows = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(rows[0]["rule"], "no-bgl")
        self.assertEqual(rows[0]["skill"], "gpu-drawing-and-overlays")

    def test_rule_filter(self):
        code, out = self.run_cli("import bgl\nme.use_auto_smooth = True\n", "--rule", "no-bgl")
        self.assertIn("no-bgl", out)
        self.assertNotIn("no-removed-normals-api", out)

    def run_paths(self, files, *argv_tail):
        """files: {relative name: bytes}; lints the directory plus argv_tail."""
        with tempfile.TemporaryDirectory() as td:
            for name, data in files.items():
                p = Path(td, name)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            out, err = io.StringIO(), io.StringIO()
            code = None
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = bl.main([td, *argv_tail])
                except SystemExit as exc:  # argparse error
                    code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_bom_file_is_read_like_python_reads_it(self):
        code, out, _ = self.run_paths({"a.py": b"\xef\xbb\xbfimport bpy\n"})
        self.assertEqual((code, out), (0, ""))

    def test_coding_cookie_is_honoured(self):
        code, out, _ = self.run_paths({"a.py": b"# -*- coding: latin-1 -*-\nname = '\xe9'\nimport bgl\n"})
        self.assertEqual(code, 1)
        self.assertIn("no-bgl", out)
        self.assertNotIn("syntax", out)

    def test_undecodable_file_is_one_finding_and_the_scan_continues(self):
        code, out, _ = self.run_paths({"a.py": b"name = '\xe9'\n", "b.py": b"import bgl\n"})
        self.assertEqual(code, 1)
        self.assertEqual(out.count("could not read"), 1, out)
        self.assertIn("a.py:1: syntax", out)
        self.assertIn("b.py:1: no-bgl", out)

    def test_environment_and_build_directories_are_skipped(self):
        # #570: a `bpy_lint.py .` in an add-on project linted its venv.
        with tempfile.TemporaryDirectory() as td:
            for d in ("venv/lib", "node_modules/x", "dist", "addon"):
                Path(td, d).mkdir(parents=True)
                Path(td, d, "m.py").write_text("import bgl\n", encoding="utf-8")
            files = sorted(Path(f).parent.name for f in bl.iter_files([td]))
        self.assertEqual(files, ["addon"])

    def test_directories_are_walked_and_hidden_ones_skipped(self):
        code, out, _ = self.run_paths({
            "pkg/sub/deep.py": b"import bgl\n",
            ".venv/skip.py": b"import bgl\n",
            "__pycache__/skip.py": b"import bgl\n",
            "pkg/notes.txt": b"import bgl\n",
        })
        self.assertEqual(code, 1)
        self.assertEqual(out.count("no-bgl"), 1, out)
        self.assertIn("pkg/sub/deep.py", out)

    def test_missing_path_and_unknown_rule_are_usage_errors(self):
        code, _, err = self.run_paths({}, "no/such/file.py")
        self.assertEqual(code, 2)
        self.assertIn("no such file", err)
        code, _, err = self.run_paths({"a.py": b"x = 1\n"}, "--rule", "not-a-rule")
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)


class Markdown568(unittest.TestCase):
    DOC = ("# Skill\n\n```python\nimport bgl\n```\n\n"          # line 4: flagged
           "## Wrong\n\n```python\nimport bgl\n```\n\n"           # skipped: heading
           "## Notes\n\n<!-- bpy-lint: wrong -->\n```python\nimport bgl\n```\n\n"  # marker
           "```python\n# WRONG: shown on purpose\nimport bgl\n```\n\n"           # comment
           "1. item\n\n   ```python\n   x = 1\n   import bgl\n   ```\n")  # line 29: flagged

    def test_blocks_are_linted_at_their_file_lines(self):
        found = bl.lint_markdown("doc.md", self.DOC)
        self.assertEqual([(f.line, f.rule) for f in found if f.rule == "no-bgl"],
                         [(4, "no-bgl"), (29, "no-bgl")])
        self.assertTrue(all(not f.fixable for f in found))

    def test_directories_include_markdown_and_github_format(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "SKILL.md").write_text(self.DOC, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = bl.main([td, "--format", "github"])
        lines = [x for x in out.getvalue().splitlines() if x.startswith("::error")]
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 2, out.getvalue())
        self.assertRegex(lines[0], r"^::error file=.*SKILL\.md,line=4,title=bpy_lint no-bgl::")


class MinBlender571(unittest.TestCase):
    SRC = ("scene.render.engine = 'BLENDER_EEVEE'\nold = 'BLENDER_EEVEE_NEXT'\n"
           "gp = bpy.data.grease_pencils.new('S')\nv3 = bpy.data.grease_pencils_v3\n"
           "se.strips.new_effect(name='a', type='COLOR', channel=1, frame_start=1, length=8)\n")

    def hits(self, min_version):
        return sorted((f.line, f.rule) for f in bl.lint_source("x.py", self.SRC, min_version=min_version))

    def test_a_5x_floor_drops_only_what_is_right_on_5x(self):
        unknown, five = self.hits(None), self.hits((5, 0))
        self.assertEqual(len(unknown), 5, unknown)
        # kept: the 4.x id and grease_pencils_v3 are wrong on 5.x
        self.assertEqual(five, [(2, "branch-eevee-engine-id"), (4, "branch-grease-pencil-datablocks")])
        self.assertEqual(self.hits((4, 5)), unknown)

    def test_manifest_lookup_and_flag(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td, "addon", "sub")
            pkg.mkdir(parents=True)
            (pkg.parent / "blender_manifest.toml").write_text(
                'schema_version = "1.0.0"\nblender_version_min = "5.0.0"\n', encoding="utf-8")
            f = pkg / "m.py"
            f.write_text(self.SRC, encoding="utf-8")
            self.assertEqual(bl.manifest_min_version(str(f)), (5, 0))
            self.assertIsNone(bl.manifest_min_version(str(Path(td, "loose.py"))))

            def run(*args):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    bl.main([str(f), "--json", *args])
                return len(json.loads(out.getvalue())), err.getvalue()
            n, err = run()
            self.assertEqual(n, 2)
            self.assertIn("minimum Blender 5.0+", err)
            self.assertEqual(run("--min-blender", "4.5")[0], 5)


class Replacements621(unittest.TestCase):
    """Findings name the replacement; --fix applies only the exact renames (#621)."""

    SRC = ("import bpy\r\n"
           "se = bpy.context.scene.sequence_editor\r\n"
           "for s in se.sequences_all:\r\n"
           "    pass\r\n"
           "x = other.sequences\r\n"
           "b = node.inputs['Emission']\r\n"
           "d = node.inputs[\"Specular\"]\r\n"
           "e = node.inputs[\"Subsurface Color\"]\r\n")

    def lint(self, src=None):
        return bl.lint_source("t.py", src or self.SRC)

    def test_replacement_and_fixable(self):
        by_line = {x.line: x for x in self.lint()}
        self.assertEqual((by_line[3].replacement, by_line[3].fixable), (".strips_all", True))
        self.assertEqual((by_line[5].replacement, by_line[5].fixable), (".strips", False))
        self.assertIn('use "Emission Color"', by_line[6].message)
        self.assertTrue(by_line[6].fixable)
        self.assertIn("not a drop-in", by_line[7].message)
        self.assertFalse(by_line[7].fixable)
        self.assertIn("removed", by_line[8].message)
        self.assertEqual(by_line[8].replacement, "")
        self.assertNotIn("edit", by_line[6].as_json())

    def test_apply_fixes_is_exact_and_keeps_crlf(self):
        new = bl.apply_fixes(self.SRC, self.lint())
        self.assertIn("se.strips_all:\r\n", new)
        self.assertIn("node.inputs['Emission Color']\r\n", new)
        self.assertIn("other.sequences", new)
        self.assertIn('"Specular"', new)
        self.assertEqual(new.count("\r\n"), self.SRC.count("\r\n"))
        self.assertEqual([x.line for x in self.lint(new)], [5, 7, 8])

    def test_guarded_fallback_is_not_fixed(self):
        src = ('if "Emission Color" in b.inputs:\n    b.inputs["Emission Color"].default_value = c\n'
               'elif "Emission" in b.inputs:\n    b.inputs["Emission"].default_value = c\n')
        (finding,) = self.lint(src)
        self.assertFalse(finding.fixable)
        self.assertEqual(bl.apply_fixes(src, [finding]), src)

    def test_fix_and_diff_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.py")
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(self.SRC)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(bl.main([path, "--diff"]), 0)
            self.assertIn("+for s in se.strips_all:", out.getvalue())
            with open(path, encoding="utf-8", newline="") as fh:
                self.assertEqual(fh.read(), self.SRC)  # --diff changes nothing
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(bl.main([path, "--fix"]), 1)  # three findings left
            with open(path, encoding="utf-8", newline="") as fh:
                text = fh.read()
            self.assertIn("se.strips_all", text)
            self.assertIn("\r\n", text)


class Cp1252Stdout(unittest.TestCase):
    """#632: a redirected stdout on Windows is cp1252; output holding a
    character outside it must not crash the tool."""

    def run_tool(self, argv, cwd=None):
        import subprocess
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        env.pop("PYTHONUTF8", None)
        return subprocess.run([sys.executable, *argv], capture_output=True, env=env, cwd=cwd)

    def test_diff_and_text_output_with_an_arrow(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td, "dir\u2192x")
            d.mkdir()
            f = d / "m.py"
            f.write_text("se = scene.sequence_editor\nx = se.sequences  # \u2192\n", encoding="utf-8")
            tool = str(REPO / "tools" / "bpy_lint.py")
            r = self.run_tool([tool, str(f), "--diff"])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(b"+x = se.strips", r.stdout)
            r = self.run_tool([tool, str(d)])
            self.assertEqual(r.returncode, 1, r.stderr)  # findings, not a crash
            self.assertNotIn(b"Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
