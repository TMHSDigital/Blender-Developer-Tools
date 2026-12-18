"""Self-tests for the Validate gate scripts (#527). No Blender required.

A gate with a bug passes everything, and nothing would notice: Validate only
ever runs the gates against a repo that is (supposed to be) clean. Each test
here builds a small fixture that a gate must reject, so an inverted condition
or a typo in a key set turns this file red instead.

    python tests/test_gates.py -v
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS / "smoke"))

import check_content_catalog as ccc  # noqa: E402
import check_counts  # noqa: E402
import check_engine_id as cei  # noqa: E402
import check_example_rules as cer  # noqa: E402
import check_falsifier_targets as cft  # noqa: E402
import check_helper_drift as chd  # noqa: E402
import check_smoke_catalog as csc  # noqa: E402


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


GOOD_FALSIFIER = {"args": ["--break"], "expect_exit": 3}


class SmokeCatalogSchema(unittest.TestCase):
    def errs(self, **row):
        base = {"name": "x", "script": "examples/x/x.py", "falsifiers": [GOOD_FALSIFIER]}
        base.update(row)
        return csc.check_schema({k: v for k, v in base.items() if v is not None})

    def test_good_row_passes(self):
        self.assertEqual(self.errs(), [])

    def test_unknown_row_key(self):
        self.assertTrue(any("unknown key 'falsifer'" in e for e in self.errs(falsifer=[])))

    def test_forbidden_exits(self):
        for bad in (0, 1, 2, 77, True):
            with self.subTest(bad=bad):
                e = self.errs(falsifiers=[{"args": ["--x"], "expect_exit": bad}])
                self.assertTrue(any("expect_exit" in m for m in e), e)

    def test_exactly_one_expectation(self):
        e = self.errs(expect_sidecar="o", falsifiers=[
            {"args": ["--x"], "expect_exit": 3, "expect_sidecar_fail": True}])
        self.assertTrue(any("exactly one" in m for m in e), e)

    def test_sidecar_fail_needs_a_sidecar(self):
        e = self.errs(falsifiers=[{"args": ["--x"], "expect_sidecar_fail": True}])
        self.assertTrue(any("no expect_sidecar" in m for m in e), e)

    def test_no_falsifiers(self):
        for fz in ([], None):
            with self.subTest(fz=fz):
                self.assertTrue(any("no falsifiers" in m for m in self.errs(falsifiers=fz)))

    def test_expect_output_needs_an_exit_and_text(self):
        ok = self.errs(falsifiers=[{"args": ["--x"], "expect_exit": 3, "expect_output": "ERROR: a"}])
        self.assertEqual(ok, [])
        for bad in ({"args": ["--x"], "expect_exit": 3, "expect_output": ""},
                    {"args": ["--x"], "expect_sidecar_fail": True, "expect_output": "x"}):
            with self.subTest(bad=bad):
                e = self.errs(expect_sidecar="o", falsifiers=[bad])
                self.assertTrue(any("expect_output" in m for m in e), e)

    def test_bad_falsifier_args(self):
        e = self.errs(falsifiers=[{"args": [], "expect_exit": 3}])
        self.assertTrue(any("'args'" in m for m in e), e)


class SmokeCatalogTree(unittest.TestCase):
    def run_check(self, rows, dirs=("examples/x",), scripts=("examples/x/x.py",)):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "showcase").mkdir()
            for d in dirs:
                (root / d).mkdir(parents=True)
            for s in scripts:
                write(root, s, "")
            write(root, "tests/smoke/catalog.json", json.dumps(rows))
            return csc.check(root)

    def row(self, **kw):
        r = {"name": "x", "script": "examples/x/x.py", "falsifiers": [GOOD_FALSIFIER]}
        r.update(kw)
        return r

    def test_clean_tree_passes(self):
        self.assertEqual(self.run_check([self.row()]), [])

    def test_empty_catalog(self):
        self.assertEqual(self.run_check([]), ["tests/smoke/catalog.json is empty"])

    def test_example_without_row(self):
        e = self.run_check([self.row()], dirs=("examples/x", "examples/y"))
        self.assertTrue(any("examples/y has no row" in m for m in e), e)

    def test_row_for_missing_directory(self):
        e = self.run_check([self.row(), self.row(name="z", script="examples/z/z.py")])
        self.assertTrue(any("missing directory examples/z" in m for m in e), e)

    def test_shared_exit_needs_expect_output(self):
        # #532: two checks return 4; the falsifier must name which one it breaks
        src = "def a():\n    return 4\n\ndef b():\n    return 4\n"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root, "examples/x/x.py", src)
            bare = csc.check_shared_exits(root, self.row(falsifiers=[{"args": ["--b"], "expect_exit": 4}]))
            pinned = csc.check_shared_exits(root, self.row(falsifiers=[
                {"args": ["--b"], "expect_exit": 4, "expect_output": "ERROR: b"}]))
        self.assertTrue(any("returned from 2 places" in m for m in bare), bare)
        self.assertEqual(pinned, [])

    def test_shared_exit_through_a_fail_helper_or_constant(self):
        # #545: most examples return fail("msg", N); a literal-only scan saw
        # no shared code in them. Module constants and keyword codes count too.
        src = (
            "import sys\n"
            "EXIT_B = 4\n\n"
            "def fail(msg, code):\n    print(msg)\n    return code\n\n"
            "def a():\n    return fail('ERROR: a', 4)\n\n"
            "def b():\n    return fail('ERROR: b', code=EXIT_B)\n\n"
            "def c():\n    sys.exit(fail('ERROR: c', 5))\n"
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root, "examples/x/x.py", src)
            sites = csc.exit_sites(root / "examples/x/x.py")
            bare = csc.check_shared_exits(root, self.row(falsifiers=[{"args": ["--b"], "expect_exit": 4}]))
            pinned = csc.check_shared_exits(root, self.row(falsifiers=[
                {"args": ["--b"], "expect_exit": 4, "expect_output": "ERROR: b"}]))
            single = csc.check_shared_exits(root, self.row(falsifiers=[{"args": ["--c"], "expect_exit": 5}]))
        self.assertEqual((sites[4], sites[5]), (2, 1), sites)
        self.assertTrue(any("returned from 2 places" in m for m in bare), bare)
        self.assertEqual(pinned, [])
        self.assertEqual(single, [])

    def test_showcase_check_shapes_count_and_showcase_rows_are_checked(self):
        # #603: showcase checks return `(fail(msg, N),) + none2` or
        # `fail(msg, N), None`; the old resolver saw neither, and it skipped
        # showcase rows altogether.
        src = (
            "def fail(msg, code):\n    print(msg)\n    return code\n\n"
            "def check(a, b, c):\n"
            "    none2 = (None, None)\n"
            "    if a:\n        return (fail('grounded zmin', 16),) + none2\n"
            "    if b:\n        return fail('feet: 3 of 4', 16), None\n"
            "    code = fail('bound', 17)\n"
            "    if c:\n        return code\n"
            "    return 0, None, None\n"
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root, "showcase/x/x.py", src)
            sites = csc.exit_sites(root / "showcase/x/x.py")
            row = self.row(script="showcase/x/x.py", falsifiers=[{"args": ["--b"], "expect_exit": 16}])
            bare = csc.check_shared_exits(root, row)
            row["falsifiers"][0]["expect_output"] = "feet: "
            pinned = csc.check_shared_exits(root, row)
        self.assertEqual(sites[16], 2, sites)
        self.assertEqual(sites[0], 1, sites)
        self.assertTrue(any("returned from 2 places" in m for m in bare), bare)
        self.assertEqual(pinned, [])

    def test_row_for_missing_script(self):
        e = self.run_check([self.row(script="examples/x/renamed.py")])
        self.assertTrue(any("renamed.py does not exist" in m for m in e), e)


class EngineId(unittest.TestCase):
    """#560: check_engine_id judged two shapes and passed four others unjudged."""

    NEW, OLD = "'BLENDER_EEVEE'", "'BLENDER_EEVEE_NEXT'"

    def judge(self, src):
        with tempfile.TemporaryDirectory() as td:
            p = write(Path(td), "examples/x/x.py", "import bpy\n" + src)
            with mock.patch.object(cei, "ROOT", td), contextlib.redirect_stdout(io.StringIO()):
                return cei.check_file(str(p))

    def shapes(self, new, old):
        return {
            "ternary": f"e = {new} if bpy.app.version >= (5, 0, 0) else {old}\n",
            "resolver": (f"def eid():\n    if bpy.app.version >= (5, 0, 0):\n        return {new}\n"
                         f"    return {old}\n"),
            "statement": (f"if bpy.app.version >= (5, 0, 0):\n    e = {new}\n"
                          f"else:\n    e = {old}\n"),
            "bound-name resolver": (f"def eid():\n    v = bpy.app.version\n"
                                    f"    return {new} if v >= (5, 0, 0) else {old}\n"),
            "resolver with a parameter": (f"def eid(version):\n"
                                          f"    return {new} if version >= (5, 0, 0) else {old}\n"),
        }

    def test_each_shape_is_judged_and_the_inversion_fails(self):
        right, wrong = self.shapes(self.NEW, self.OLD), self.shapes(self.OLD, self.NEW)
        for name in right:
            with self.subTest(shape=name):
                checked, _ex, fails = self.judge(right[name])
                self.assertEqual((checked, fails), (1, []), fails)
                checked, _ex, fails = self.judge(wrong[name])
                self.assertTrue(fails, f"inverted {name} passed")

    def test_an_unbranched_id_fails_unless_exempt(self):
        _c, _e, fails = self.judge(f"bpy.context.scene.render.engine = {self.OLD}\n")
        self.assertTrue(any("outside a version branch" in m for _p, _l, m in fails), fails)
        _c, ex, fails = self.judge(
            f"bad = {self.OLD}  # engine-id-exempt: asserts the wrong-era id is rejected\n")
        self.assertEqual((ex, fails), (1, []))

    def test_docstrings_and_comments_are_not_ids(self):
        _c, _e, fails = self.judge('"""BLENDER_EEVEE_NEXT"""\n# \'BLENDER_EEVEE\'\n')
        self.assertEqual(fails, [])


class GateRejects(unittest.TestCase):
    """#560: a gate with a bug passes everything; each Validate gate below must
    reject at least one fixture. (Others have their own classes in this file.)"""

    def tree(self, files):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        for rel, text in files.items():
            write(root, rel, text)
        return root

    def test_import_export_rules_rejects_fbx_axis_on_gltf(self):
        import check_import_export_rules as g
        e = g.check_text("x.py", "bpy.ops.export_scene.gltf(filepath=p, axis_forward='-Z')\n")
        self.assertTrue(any("axis_forward or axis_up" in m for m in e), e)

    def test_render_gates_rejects_an_ungated_still(self):
        import check_render_gates as g
        root = self.tree({"examples/gallery.json": json.dumps({"examples": [{"dir": "examples/a"}]}),
                          "showcase/gallery.json": json.dumps({"pieces": []}),
                          "examples/a/a.py": "import bpy\n"})
        with mock.patch.object(g, "ROOT", root):
            e = g.check()
        self.assertTrue(any("not gated by gallery_framing" in m for m in e), e)

    def test_witnesses_rejects_a_stale_triangle_count(self):
        import check_witnesses as g
        root = self.tree({
            "showcase/gallery.json": json.dumps({"pieces": [
                {"name": "p", "witnessesFix": "Recomputed: 1,200 tris"}]}),
            "showcase/p/README.md": "| Base triangles | 1000-1500 | 1,100 |\n"})
        with mock.patch.object(g, "ROOT", root):
            e = g.check()
        self.assertTrue(any("witness says 1200 tris" in m for m in e), e)

    def test_frontmatter_rejects_a_skill_without_name(self):
        import check_frontmatter as g
        root = self.tree({"skills/a/SKILL.md": "---\ndescription: x. Use when y.\n"
                                               "standards-version: 1.0.0\n---\nbody\n"})
        e = g.check(root)
        self.assertTrue(any("'name' must be a non-empty string" in m for m in e), e)

    def test_reference_sets_rejects_a_drifted_bullet(self):
        import check_reference_sets as g
        root = self.tree({"CLAUDE.md": "- **Contact-sheet gate:** currently `a`, `b`. More.\n"
                                       "- **Asset-sheet gate:** currently `c`. More.\n"})
        e = g.check(root)
        self.assertTrue(any("'Contact-sheet gate' names" in m for m in e), e)

    def test_asset_sheet_select_rejects_a_bad_regex(self):
        import check_asset_sheet_select as g
        e = g.select_errors("p", {"assetSelect": {"include": "(unclosed"}})
        self.assertTrue(any("is not a regex" in m for m in e), e)
        self.assertTrue(g.select_errors("p", None))

    def test_skill_refs_rejects_an_unlinked_template(self):
        import check_skill_refs as g
        root = self.tree({"skills/a/SKILL.md": "no links\n", "templates/t/README.md": "x\n"})
        self.assertEqual(g.unlinked_templates(root),
                         ["templates/t is linked from no skill (link templates/t in its owning skill)"])

    def test_skill_refs_rejects_a_bare_repo_path(self):
        import check_skill_refs as g
        root = self.tree({"skills/a/SKILL.md": "see `tools/bpy_lint.py`\n"})
        with mock.patch.object(g, "ROOT", root), \
                mock.patch.object(g, "files", lambda: [root / "skills/a/SKILL.md"]):
            e = g.check()
        self.assertTrue(any("bare repo path" in m for m in e), e)

    def test_manifest_meta_rejects_a_diverged_description(self):
        import check_manifest_meta as g
        real = g.load

        def load(rel):
            data = real(rel)
            if rel == ".claude-plugin/plugin.json":
                data = dict(data, description="something else")
            return data
        with mock.patch.object(g, "load", load):
            e = g.check()
        self.assertTrue(any("differs from .cursor-plugin/plugin.json description" in m for m in e), e)

    def test_site_links_rejects_a_missing_target_and_a_bare_img(self):
        import check_site_links as g
        root = self.tree({"index.html": '<a href="nope.html">x</a><img src="index.html">',
                          "404.html": "<p>404</p>"})
        saved = g.DOCS
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = g.main(["--root", str(root)])
        finally:
            g.DOCS = saved
        self.assertEqual(code, 1)
        self.assertIn("nope.html", out.getvalue())
        self.assertIn("<img> without alt", out.getvalue())

    def test_gallery_images_rejects_a_wrong_size_and_a_non_webp(self):
        import check_gallery_images as g
        import struct as st
        # a lossy VP8 header for 640x360
        vp8 = (b"RIFF" + st.pack("<I", 30) + b"WEBP" + b"VP8 " + st.pack("<I", 10)
               + b"\x00\x00\x00" + b"\x9d\x01\x2a" + st.pack("<HH", 640, 360))
        root = self.tree({"examples/gallery.json": json.dumps({"examples": [
            {"name": "a", "hero": "h.webp", "preview": "p.webp"}]}),
            "showcase/gallery.json": json.dumps({"pieces": []}), "p.webp": "not an image"})
        (root / "h.webp").write_bytes(vp8)
        with mock.patch.object(g, "ROOT", str(root)), contextlib.redirect_stdout(io.StringIO()) as out:
            code = g.main()
        self.assertEqual(code, 1)
        self.assertIn("is 640x360, expected 1280x720", out.getvalue())
        self.assertIn("not a RIFF/WEBP file", out.getvalue())

    def test_contact_sheets_reject_a_missing_sheet(self):
        # #579: the check walked existing sheets, so a missing one passed.
        try:
            import check_contact_sheets as g
        except ImportError as exc:
            self.skipTest(str(exc))
        root = self.tree({"h/a.webp": "x", "h/b.webp": "x", "sheets/a-contact-sheet.webp": "x",
                          "assets/p.webp": "x"})
        heroes = {"a": root / "h/a.webp", "b": root / "h/b.webp", "gone": root / "h/gone.webp"}
        e = g.missing_sheets(heroes, root / "sheets", root / "assets", ["p", "q"])
        self.assertEqual([m.split(":")[0] for m in e], ["b", "q"], e)

    def test_contact_sheets_reject_a_tile_that_is_not_the_hero(self):
        try:
            from PIL import Image
            import check_contact_sheets as g
        except ImportError as exc:  # Pillow/numpy live in the uv environment
            self.skipTest(str(exc))
        root = self.tree({})
        tw, th = g.TILE
        sheet = Image.new("RGB", (tw + 2 * g.GAP, th + 2 * g.GAP), (0, 0, 0))
        sheet.save(root / "s.webp")
        Image.new("RGB", (64, 36), (255, 255, 255)).save(root / "h.webp")
        same = Image.new("RGB", (64, 36), (0, 0, 0))
        same.save(root / "same.webp")
        self.assertGreater(g.tile_diff(root / "s.webp", root / "h.webp"), g.THRESHOLD)
        self.assertLess(g.tile_diff(root / "s.webp", root / "same.webp"), g.THRESHOLD)


class HelperDrift(unittest.TestCase):
    """check_helper_drift --strict is a gate: a tracked helper may not gain a
    body, and a widely copied helper may not go untracked (#564)."""

    def run_check(self, pieces):
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name, src in pieces.items():
                write(root, f"showcase/{name}/{name}.py", src)
            with mock.patch.object(chd, "ROOT", root), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = chd.main(["--strict"])
        return code, out.getvalue() + err.getvalue()

    def test_one_body_everywhere_passes(self):
        body = "def export_unity(path):\n    return path\n"
        code, out = self.run_check({"a": body, "b": body})
        self.assertEqual(code, 0, out)

    def test_a_second_body_of_a_one_variant_helper_fails(self):
        code, out = self.run_check({
            "a": "def export_unity(path):\n    return path\n",
            "b": "def export_unity(path):\n    return path + '.glb'\n",
        })
        self.assertEqual(code, 1, out)
        self.assertIn("DRIFT export_unity: 2 variant(s), allowed 1", out)

    def test_docstrings_and_comments_are_not_a_new_body(self):
        code, out = self.run_check({
            "a": "def export_unity(path):\n    return path\n",
            "b": 'def export_unity(path):\n    """Unity preset."""\n    # same body\n    return path\n',
        })
        self.assertEqual(code, 0, out)

    def test_the_old_zfight_algorithm_fails(self):
        # #553: a centre-distance z-fight test never fires on two bodies
        # sharing a plane; every copy must test the plane distance.
        plane = ("def zfight_pairs(me):\n    return sum(1 for d in me if abs(d) <= COPLANAR_PLANE_EPS)\n")
        centre = ("def zfight_pairs(me):\n    return sum(1 for d in me if d * d <= ZFIGHT_EPS)\n")
        self.assertEqual(self.run_check({"a": plane})[0], 0)
        code, out = self.run_check({"a": plane, "b": centre})
        self.assertEqual(code, 1, out)
        self.assertIn("b:zfight_pairs (no COPLANAR_PLANE_EPS)", out)

    def test_a_widely_copied_untracked_helper_fails(self):
        src = "def brand_new_helper(x):\n    return x\n"
        wide = {f"p{i}": src for i in range(chd.WIDE)}
        code, out = self.run_check(wide)
        self.assertEqual(code, 1, out)
        self.assertIn(f"brand_new_helper is defined in {chd.WIDE} pieces", out)
        wide.popitem()  # one piece fewer is below the threshold
        self.assertEqual(self.run_check(wide)[0], 0)

    def test_the_three_sets_do_not_overlap(self):
        self.assertFalse(set(chd.CANONICAL) & set(chd.RATCHET))
        self.assertFalse(set(chd.TRACKED) & chd.PER_PIECE)


class ContentCatalog(unittest.TestCase):
    def run_check(self, cases, snippet="x = 1\n", skill=None):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root, "snippets/s.py", snippet)
            if skill is not None:
                write(root, "skills/k/SKILL.md", skill)
            return ccc.check(str(root), cases)[0]

    def test_clean_passes(self):
        self.assertEqual(self.run_check({"s.py": {"check": "pass", "falsify": ("x = 1", "x = 2")}}), [])

    def test_snippet_without_case(self):
        self.assertTrue(any("no entry" in e for e in self.run_check({})))

    def test_falsify_old_not_in_source(self):
        e = self.run_check({"s.py": {"check": "pass", "falsify": ("y = 1", "y = 2")}})
        self.assertTrue(any("not in the snippet" in m for m in e), e)

    def test_falsify_that_changes_nothing(self):
        e = self.run_check({"s.py": {"check": "pass", "falsify": ("x = 1", "x = 1")}})
        self.assertTrue(any("changes something" in m for m in e), e)

    def test_ratchet_needs_a_run_block_or_a_reason(self):
        # #525: a skill with no executed block must say why, and the tagged count cannot drop
        case = {"s.py": {"check": "pass", "falsify": ("x = 1", "x = 2")}}
        tagged = "# K\n\n<!-- smoke: run -->\n```python\nx = 1\n```\n"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root, "snippets/s.py", "x = 1\n")
            write(root, "skills/k/SKILL.md", "# K\n\n```python\nx = 1\n```\n")
            write(root, "tests/smoke/skill_blocks.json", json.dumps({"floor": 1, "compile_only": {}}))
            errs = ccc.check(str(root), case)[0]
            self.assertTrue(any("below the floor" in e for e in errs), errs)
            self.assertTrue(any("no compile_only reason" in e for e in errs), errs)
            write(root, "skills/k/SKILL.md", tagged)
            self.assertEqual(ccc.check(str(root), case)[0], [])

    def test_skill_block_that_does_not_compile_reports_its_line(self):
        skill = "# K\n\ntext\n\n```python\nok = 1\nif True\n    pass\n```\n"
        e = self.run_check({"s.py": {"check": "pass", "falsify": ("x = 1", "x = 2")}}, skill=skill)
        self.assertTrue(any("skills/k/SKILL.md:7" in m for m in e), e)


class Counts(unittest.TestCase):
    def tree(self, readme: str) -> list[str]:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root, "skills/a/SKILL.md", "x")
            write(root, "skills/b/SKILL.md", "x")
            write(root, "rules/r.mdc", "x")
            (root / "templates" / "t").mkdir(parents=True)
            write(root, "snippets/s.py", "a\nb\nc\nd\ne\n")
            write(root, "examples/e/README.md", "x")
            write(root, "examples/gallery.json", json.dumps({"examples": []}))
            (root / "showcase").mkdir()
            write(root, "README.md", readme)
            return check_counts.check(root)

    GOOD = ("2 skills, 1 rule, 1 template, 1 snippet, 1 example, 0 showcase pieces. "
            "Rules: `r`.\n")

    def test_good_readme_passes(self):
        self.assertEqual(self.tree(self.GOOD), [])

    def test_stale_count_fails(self):
        e = self.tree(self.GOOD + "The pack has 3 skills.\n")
        self.assertTrue(any('"3 skills"' in m for m in e), e)

    def test_count_wrapped_onto_the_next_line_fails(self):
        # #606: "3\nskills" was invisible to the per-line scan.
        e = self.tree(self.GOOD + "The pack has 1 rule and 3\nskills.\n")
        self.assertTrue(any('"3 skills"' in m for m in e), e)

    def test_numbers_and_nouns_on_separate_lines_are_not_a_count(self):
        e = self.tree(self.GOOD + "rejects a literal 11 at an\nexample's exit site; 5 to 75 lines each\nexamples follow.\n")
        self.assertEqual(e, [])

    def test_unnamed_rule_fails(self):
        e = self.tree(self.GOOD.replace("Rules: `r`.", ""))
        self.assertTrue(any("never names rule `r`" in m for m in e), e)

    def test_snippet_over_the_cap_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for rel, text in (("skills/a/SKILL.md", "x"), ("skills/b/SKILL.md", "x"),
                              ("rules/r.mdc", "x"), ("snippets/s.py", "x\n" * 76),
                              ("examples/e/README.md", "x"),
                              ("examples/gallery.json", json.dumps({"examples": []})),
                              ("README.md", self.GOOD)):
                write(root, rel, text)
            (root / "templates" / "t").mkdir(parents=True)
            (root / "showcase").mkdir()
            e = check_counts.check(root)
        self.assertTrue(any("snippets/s.py is 76 lines" in m for m in e), e)

    def test_fix_rewrites_counts_and_syncs_the_cursor_manifest(self):
        # #606: adding a skill or rule should not mean hand-editing every count.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for rel, text in (("skills/a/SKILL.md", "x"), ("skills/b/SKILL.md", "x"),
                              ("skills/c/SKILL.md", "x"), ("rules/r.mdc", "x"),
                              ("snippets/s.py", "a\nb\nc\nd\ne\n"), ("examples/e/README.md", "x"),
                              ("examples/gallery.json", json.dumps({"examples": []})),
                              (".cursor-plugin/plugin.json", json.dumps(
                                  {"skills": ["skills/b/SKILL.md", "skills/gone/SKILL.md",
                                              "skills/a/SKILL.md"], "rules": []}, indent=2) + "\n"),
                              ("README.md", self.GOOD)):
                write(root, rel, text)
            (root / "CLAUDE.md").write_bytes(b"## Skills (2)\n\nAll 2 skills, CRLF kept.\r\n")
            (root / "templates" / "t").mkdir(parents=True)
            (root / "showcase").mkdir()
            self.assertNotEqual(check_counts.check(root), [])
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                rc = check_counts.main(["--root", str(root), "--fix"])
            self.assertEqual(rc, 0, check_counts.check(root))
            self.assertIn("3 skills, 1 rule", (root / "README.md").read_text(encoding="utf-8"))
            self.assertEqual((root / "CLAUDE.md").read_bytes(),
                             b"## Skills (3)\n\nAll 3 skills, CRLF kept.\r\n")
            manifest = json.loads((root / ".cursor-plugin/plugin.json").read_text(encoding="utf-8"))
            # existing order kept, the missing skill dropped, the new one appended
            self.assertEqual(manifest["skills"], ["skills/b/SKILL.md", "skills/a/SKILL.md",
                                                  "skills/c/SKILL.md"])
            self.assertEqual(manifest["rules"], ["rules/r.mdc"])


class ExampleRules(unittest.TestCase):
    def file_errors(self, src: str) -> list[str]:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p = write(root, "examples/x/x.py", src)
            return cer.check_file(p, root) + cer.check_use_nodes_gated(p, root)

    def test_mkdtemp_without_cleanup_is_flagged(self):
        # #574: eleven examples left their temp directories behind.
        def errs(body):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                p = write(root, "examples/x/x.py", "import tempfile, shutil, atexit\n" + body)
                return cer.check_temp_cleanup(p, root)
        leak = errs("def f():\n    tmp = tempfile.mkdtemp()\n    return tmp\n")
        self.assertTrue(any("tmp = tempfile.mkdtemp() is never removed" in m for m in leak), leak)
        self.assertEqual(errs("def f():\n    tmp = tempfile.mkdtemp()\n"
                              "    atexit.register(shutil.rmtree, tmp, ignore_errors=True)\n"), [])
        self.assertEqual(errs("def f():\n    tmp = tempfile.mkdtemp()\n    try:\n        pass\n"
                              "    finally:\n        shutil.rmtree(tmp, ignore_errors=True)\n"), [])

    def test_per_vertex_loop_is_flagged(self):
        e = self.file_errors("for v in me.vertices:\n    v.co = (0, 0, 0)\n")
        self.assertTrue(any("foreach_set" in m for m in e), e)

    def test_exempt_marker_passes(self):
        src = f"for v in me.vertices:  {cer.MARKER} twelve verts\n    v.co = (0, 0, 0)\n"
        self.assertEqual(self.file_errors(src), [])

    def test_unguarded_active_object_is_flagged(self):
        e = self.file_errors("import bpy\nobj = bpy.context.active_object\nobj.name = 'x'\n")
        self.assertTrue(any("is None" in m for m in e), e)

    def test_guarded_active_object_passes(self):
        src = ("import bpy\nobj = bpy.context.active_object\n"
               "if obj is None:\n    raise SystemExit(3)\n")
        self.assertEqual(self.file_errors(src), [])

    def test_ungated_use_nodes_is_flagged(self):
        e = self.file_errors("mat.use_nodes = True\n")
        self.assertTrue(any("not gated" in m for m in e), e)

    def test_gated_use_nodes_passes(self):
        src = "import bpy\nif bpy.app.version < (5, 0, 0):\n    mat.use_nodes = True\n"
        self.assertEqual(self.file_errors(src), [])


class FalsifierTargets(unittest.TestCase):
    SCRIPT = ("import argparse\np = argparse.ArgumentParser()\n"
              "p.add_argument('--skip-decimate', action='store_true')\n")
    EXITS = "| Code | Meaning |\n| --- | --- |\n| 0 | ok |\n| 9 | LOD ratio |\n\n"

    def static(self, falsifier_table: str, script: str | None = None):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            readme = write(root, "p/README.md", self.EXITS + falsifier_table)
            py = write(root, "p/p.py", self.SCRIPT if script is None else script)
            with mock.patch.object(cft, "piece_paths",
                                   lambda: iter([("p", str(readme), str(py))])):
                return cft.check_static()[0]

    TABLE = "| Flag | Budget violated | Exit |\n| --- | --- | --- |\n| `--skip-decimate` | {t} | {c} |\n"

    def test_good_table_passes(self):
        self.assertEqual(self.static(self.TABLE.format(t="LOD1 ratio band", c=9)), [])

    def test_misnamed_piece_is_reported_not_skipped(self):
        # #616: piece_paths() dropped a piece whose script name did not match.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root, "good-piece/README.md", "x")
            write(root, "good-piece/good_piece.py", "x")
            write(root, "odd-piece/README.md", "x")
            write(root, "odd-piece/oddpiece.py", "x")
            write(root, "no-readme/no_readme.py", "x")
            (root / "assets-only").mkdir()
            found = dict(cft.misnamed_pieces(str(root)))
        self.assertEqual(sorted(found), ["no-readme", "odd-piece"])
        self.assertIn("odd_piece.py", found["odd-piece"])
        self.assertIn("README.md", found["no-readme"])

    def test_flag_not_in_argparse(self):
        e = self.static(self.TABLE.format(t="LOD1", c=9), script="import argparse\n")
        self.assertTrue(any("not an argparse flag" in m for _, m in e), e)

    def test_exit_missing_from_exit_table(self):
        e = self.static(self.TABLE.format(t="LOD1", c=12))
        self.assertTrue(any("absent from the exit-code table" in m for _, m in e), e)

    def test_forbidden_exit(self):
        e = self.static(self.TABLE.format(t="LOD1", c=2))
        self.assertTrue(any("names no check" in m for _, m in e), e)

    def test_missing_budget(self):
        e = self.static(self.TABLE.format(t="", c=9))
        self.assertTrue(any("names no target budget" in m for _, m in e), e)

    def test_no_falsifier_table(self):
        e = self.static("")
        self.assertTrue(any("no falsifier table" in m for _, m in e), e)


class EngineId(unittest.TestCase):
    """check_engine_id must judge or reject every EEVEE id it finds (#560)."""

    # Each shape writes the id inverted (5.x gets the 4.x id) and must fail.
    INVERTED = {
        "statement form": (
            "import bpy\n"
            "if bpy.app.version >= (4, 2, 0):\n"
            "    e = 'BLENDER_EEVEE'\n"
            "else:\n"
            "    e = 'BLENDER_EEVEE_NEXT'\n"
        ),
        "bound version": (
            "import bpy\n"
            "def eevee_engine_id():\n"
            "    v = bpy.app.version\n"
            "    return 'BLENDER_EEVEE' if v >= (4, 2, 0) else 'BLENDER_EEVEE_NEXT'\n"
        ),
        "parameterised resolver": (
            "def eevee_engine_id(version):\n"
            "    if version >= (4, 2, 0):\n"
            "        return 'BLENDER_EEVEE'\n"
            "    return 'BLENDER_EEVEE_NEXT'\n"
        ),
        "unconditional assignment": (
            "import bpy\n"
            "bpy.context.scene.render.engine = 'BLENDER_EEVEE'\n"
        ),
    }

    def test_inverted_shapes_fail_and_exempt_marker_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for label, src in self.INVERTED.items():
                path = write(root, "case.py", src)
                _, _, fails = cei.check_file(str(path))
                self.assertTrue(
                    fails,
                    f"shape '{label}' passed with 0 judged mappings and no failures",
                )
                # The same line, carrying the exempt marker, is accepted.
                exempt = "\n".join(
                    line + "  # engine-id-exempt: fixture" if "'BLENDER_EEVEE" in line else line
                    for line in src.split("\n")
                )
                path = write(root, "case.py", exempt)
                _, exempted, fails = cei.check_file(str(path))
                self.assertEqual(fails, [], f"shape '{label}' exempt still failed: {fails}")
                self.assertGreaterEqual(exempted, 1, label)


if __name__ == "__main__":
    unittest.main()
