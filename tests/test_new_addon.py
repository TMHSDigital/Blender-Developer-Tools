"""Tests for tools/new_addon.py, the extension add-on scaffolder (#620).

Run: python tests/test_new_addon.py -v
"""
from __future__ import annotations

import ast
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import new_addon  # noqa: E402

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

LEFTOVER = re.compile(r"EXAMPLE_|example_addon|example\.nudge|Example Addon|\"Example\"")


class ScaffoldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = os.path.join(self.tmp.name, "my_tool")
        rc = new_addon.main(["--id", "my_tool", "--name", "My Tool", "--prefix", "MYT",
                             "--dest", self.dest, "--maintainer", "Ada Lovelace <ada@example.org>"])
        self.assertEqual(rc, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, *parts):
        return Path(self.dest, *parts).read_text(encoding="utf-8")

    def test_no_template_identifier_survives(self):
        for path in Path(self.dest).rglob("*"):
            if path.is_file() and path.suffix in (".py", ".toml", ".md", ".yml"):
                text = path.read_text(encoding="utf-8")
                self.assertIsNone(LEFTOVER.search(text), f"{path}: {LEFTOVER.search(text)}")

    def test_identifiers_renamed(self):
        src = self.read("__init__.py")
        ast.parse(src)
        for token in ("class MYT_PG_settings", "class MYT_OT_nudge_active", "class MYT_PT_panel",
                      '"my_tool.nudge_active"', '"VIEW3D_PT_my_tool"', "context.scene.my_tool",
                      "bpy.types.Scene.my_tool = ", "del bpy.types.Scene.my_tool",
                      '"name": "My Tool"', 'bl_category = "My Tool"'):
            self.assertIn(token, src)

    @unittest.skipIf(tomllib is None, "tomllib needs Python 3.11")
    def test_manifest_fields(self):
        m = tomllib.loads(self.read("blender_manifest.toml"))
        self.assertEqual(m["id"], "my_tool")
        self.assertEqual(m["name"], "My Tool")
        self.assertEqual(m["maintainer"], "Ada Lovelace <ada@example.org>")
        self.assertTrue(m["copyright"][0].endswith(" Ada Lovelace"))
        self.assertIn("/tests/", m["build"]["paths_exclude_pattern"])
        self.assertNotIn("Replace the maintainer line", self.read("blender_manifest.toml"))

    def test_carries_the_template_mit_notice(self):
        """The scaffold is a substantial copy of the MIT template, so the
        notice goes with it (#639)."""
        notices = self.read("THIRD-PARTY-NOTICES.md")
        license_text = (ROOT / "templates" / "LICENSE").read_text(encoding="utf-8").strip()
        self.assertIn(license_text, notices)
        self.assertIn("THIRD-PARTY-NOTICES.md", self.read("README.md"))

    def test_ships_ci_and_register_check_but_no_cache(self):
        self.assertTrue(Path(self.dest, "tests", "check_register.py").is_file())
        self.assertTrue(Path(self.dest, ".github", "workflows", "blender.yml").is_file())
        self.assertFalse(any(p.name == "__pycache__" for p in Path(self.dest).rglob("*")))
        self.assertIn("# My Tool", self.read("README.md"))


class UsageTest(unittest.TestCase):
    def run_main(self, *args):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            new_addon.main(list(args))
        return cm.exception.code

    def test_bad_id_prefix_and_dest(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "x")
            self.assertEqual(self.run_main("--id", "My-Tool", "--name", "n", "--prefix", "MYT",
                                           "--dest", dest), 2)
            self.assertEqual(self.run_main("--id", "my_tool", "--name", "n", "--prefix", "myt",
                                           "--dest", dest), 2)
            self.assertEqual(self.run_main("--id", "my_tool", "--name", "n", "--prefix", "M",
                                           "--dest", dest), 2)
            Path(tmp, "full").mkdir()
            Path(tmp, "full", "f.txt").write_text("x")
            self.assertEqual(self.run_main("--id", "my_tool", "--name", "n", "--prefix", "MYT",
                                           "--dest", os.path.join(tmp, "full")), 2)

    def test_control_characters_in_text_fields_exit_2(self):
        # A newline in a TOML basic string is invalid, and in --name it also
        # ends the `# <name>: ...` comment in __init__.py mid-line.
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "x")
            base = ["--id", "my_tool", "--prefix", "MYT", "--dest", dest]
            for flag, value in (("--name", "My\nTool"), ("--tagline", "a\tb"),
                                ("--maintainer", "A <a@b.c>\r"), ("--copyright", "2026\x00 A")):
                name = [] if flag == "--name" else ["--name", "My Tool"]
                self.assertEqual(self.run_main(*base, *name, flag, value), 2, flag)
            self.assertFalse(os.path.exists(dest))


class Cp1252Stdout(unittest.TestCase):
    """#632: a redirected stdout on Windows is cp1252; output holding a
    character outside it must not crash the tool."""

    def run_tool(self, argv, cwd=None):
        import subprocess
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        env.pop("PYTHONUTF8", None)
        return subprocess.run([sys.executable, *argv], capture_output=True, env=env, cwd=cwd)

    def test_scaffold_with_an_arrow_in_the_name_exits_0(self):
        with tempfile.TemporaryDirectory() as td:
            tool = str(Path(__file__).resolve().parent.parent / "tools" / "new_addon.py")
            r = self.run_tool([tool, "--id", "my_tool", "--name", "Tool \u2192 X",
                               "--prefix", "MYT", "--dest", str(Path(td, "out"))])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn(b"Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
