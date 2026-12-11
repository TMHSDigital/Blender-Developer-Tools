"""tools/new_addon.py scaffolds the extension template with no leftover tokens (#620).

    python tests/test_new_addon.py -v
"""
from __future__ import annotations

import ast
import contextlib
import io
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import new_addon  # noqa: E402


class ScaffoldTests(unittest.TestCase):
    def run_tool(self, *extra: str) -> tuple[int, str]:
        tmp = tempfile.mkdtemp()
        argv = ["--id", "my_tool", "--name", "My Tool", "--prefix", "MYT",
                "--dest", tmp, *extra]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = new_addon.main(argv)
        return code, str(Path(tmp) / "my_tool")

    def test_scaffold_has_no_leftover_tokens(self) -> None:
        code, dest = self.run_tool("--maintainer", "Jane <jane@example.com>")
        self.assertEqual(code, 0)
        dest_path = Path(dest)
        self.assertEqual(new_addon.leftovers(dest_path), [])
        init = (dest_path / "__init__.py").read_text(encoding="utf-8")
        ast.parse(init)
        self.assertIn("MYT_OT_nudge_active", init)
        self.assertIn('"my_tool.nudge_active"', init)
        self.assertIn("context.scene.my_tool", init)
        manifest = tomllib.loads((dest_path / "blender_manifest.toml").read_text(encoding="utf-8"))
        self.assertEqual(manifest["id"], "my_tool")
        self.assertEqual(manifest["name"], "My Tool")
        self.assertEqual(manifest["maintainer"], "Jane <jane@example.com>")
        self.assertFalse((dest_path / "dist").exists())

    def test_name_with_quotes_stays_valid(self) -> None:
        tmp = tempfile.mkdtemp()
        name = 'My "Tool" \\ Pro'
        with contextlib.redirect_stdout(io.StringIO()):
            code = new_addon.main(["--id", "my_tool", "--name", name, "--prefix", "MYT",
                                   "--dest", tmp])
        self.assertEqual(code, 0)
        dest_path = Path(tmp) / "my_tool"
        manifest = tomllib.loads((dest_path / "blender_manifest.toml").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], name)
        ast.parse((dest_path / "__init__.py").read_text(encoding="utf-8"))

    def test_failed_leftover_check_removes_dest(self) -> None:
        tmp = tempfile.mkdtemp()
        real = new_addon.leftovers
        new_addon.leftovers = lambda dest: ["forced: EXAMPLE_"]
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = new_addon.main(["--id", "my_tool", "--name", "My Tool", "--prefix", "MYT",
                                       "--dest", tmp])
        finally:
            new_addon.leftovers = real
        self.assertEqual(code, 1)
        self.assertFalse((Path(tmp) / "my_tool").exists())

    def test_rejects_bad_id_and_prefix(self) -> None:
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                new_addon.main(["--id", "my-tool", "--name", "X", "--prefix", "MYT",
                                "--dest", tempfile.mkdtemp()])
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                new_addon.main(["--id", "my_tool", "--name", "X", "--prefix", "myt",
                                "--dest", tempfile.mkdtemp()])


if __name__ == "__main__":
    unittest.main()
