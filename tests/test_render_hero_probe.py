"""Blender version probe and falsifier-sweep output, without Blender.

A wrong --blender path exits 2 from scripts/render_hero.py and
scripts/asset_sheet.py. A probe that exits non-zero or prints nothing also exits 2.
The falsifier sweep prints the tail of Blender's output on a mismatch or timeout.

Run:
    python tests/test_render_hero_probe.py -v
"""
from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

import asset_sheet  # noqa: E402
import check_falsifier_targets  # noqa: E402
import render_hero  # noqa: E402


class MissingBlenderPath(unittest.TestCase):
    def test_nonexistent_blender_exits_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = render_hero.main(
                ["--blender", str(REPO / "no-such-dir" / "blender"), "--only", "bmesh-gear"])
        self.assertEqual(code, 2, err.getvalue())
        self.assertIn("cannot run Blender", err.getvalue())


class BadVersionProbe(unittest.TestCase):
    def _probe(self, returncode, stdout):
        fake = types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr="boom")
        return mock.patch("subprocess.run", return_value=fake)

    def test_render_hero_nonzero_probe_exits_2(self):
        err = io.StringIO()
        with self._probe(3, "Blender 5.2.0\n"), contextlib.redirect_stderr(err):
            code = render_hero.main(["--blender", str(REPO / "blender"), "--only", "x"])
        self.assertEqual(code, 2, err.getvalue())
        self.assertIn("failed (exit 3)", err.getvalue())

    def test_render_hero_empty_probe_exits_2(self):
        err = io.StringIO()
        with self._probe(0, ""), contextlib.redirect_stderr(err):
            code = render_hero.main(["--blender", str(REPO / "blender"), "--only", "x"])
        self.assertEqual(code, 2, err.getvalue())
        self.assertIn("printed nothing", err.getvalue())

    def test_asset_sheet_nonzero_probe_exits_2(self):
        err = io.StringIO()
        entry = {"name": "x"}
        with mock.patch.object(asset_sheet, "entries", return_value=[entry]), \
                mock.patch.object(asset_sheet, "asset_select", return_value=("a", None)), \
                mock.patch.object(asset_sheet, "reference_set", return_value=[]), \
                self._probe(3, "Blender 5.2.0\n"), contextlib.redirect_stderr(err):
            code = asset_sheet.main(["--blender", str(REPO / "blender"), "x"])
        self.assertEqual(code, 2, err.getvalue())
        self.assertIn("failed (exit 3)", err.getvalue())

    def test_asset_sheet_empty_probe_exits_2(self):
        err = io.StringIO()
        entry = {"name": "x"}
        with mock.patch.object(asset_sheet, "entries", return_value=[entry]), \
                mock.patch.object(asset_sheet, "asset_select", return_value=("a", None)), \
                mock.patch.object(asset_sheet, "reference_set", return_value=[]), \
                self._probe(0, ""), contextlib.redirect_stderr(err):
            code = asset_sheet.main(["--blender", str(REPO / "blender"), "x"])
        self.assertEqual(code, 2, err.getvalue())
        self.assertIn("printed nothing", err.getvalue())


class SweepMismatchTail(unittest.TestCase):
    def _run_sweep(self, run_side_effect):
        with tempfile.TemporaryDirectory() as tmp:
            readme = Path(tmp) / "README.md"
            script = Path(tmp) / "example.py"
            readme.write_text("", encoding="utf-8")
            script.write_text("", encoding="utf-8")
            pieces = [("demo", readme, script)]
            with mock.patch.object(check_falsifier_targets, "piece_paths", return_value=pieces), \
                    mock.patch.object(check_falsifier_targets, "parse_readme",
                                      return_value=({"--bad": (1, "t")}, {})), \
                    mock.patch.object(check_falsifier_targets.subprocess, "run",
                                      side_effect=run_side_effect):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    failures, checked = check_falsifier_targets.check_runtime("/fake/blender")
        return failures, checked, out.getvalue()

    def test_mismatch_prints_blender_tail(self):
        lines = [f"Blender line {i}" for i in range(25)]
        proc = subprocess.CompletedProcess(
            args=[], returncode=3, stdout=("\n".join(lines) + "\n").encode(), stderr=b"")
        failures, checked, out = self._run_sweep(lambda *a, **k: proc)
        self.assertEqual(checked, 1)
        self.assertEqual(len(failures), 1)
        self.assertIn("last output lines:", out)
        self.assertIn("Blender line 24", out)
        self.assertIn("Blender line 5", out)
        self.assertNotIn("Blender line 4\n", out)

    def test_timeout_prints_partial_output(self):
        exc = subprocess.TimeoutExpired(cmd=["blender"], timeout=1, output=b"partial stdout\n",
                                        stderr=b"partial stderr\n")
        failures, _checked, out = self._run_sweep(exc)
        self.assertEqual(len(failures), 1)
        self.assertIn("timeout after", out)
        self.assertIn("partial stdout", out)
        self.assertIn("partial stderr", out)


if __name__ == "__main__":
    unittest.main()
