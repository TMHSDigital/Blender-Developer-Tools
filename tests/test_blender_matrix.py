"""Tests for tools/blender_matrix.py, the two-LTS runner (#612).

Run: python tests/test_blender_matrix.py -v
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import blender_matrix as bm  # noqa: E402

VERSIONS = {"a": "Blender 4.5.11 LTS\r\n\tbuild date: x", "b": "Blender 4.5.14 LTS",
            "c": "Blender 5.2.1 LTS", "d": "Blender 4.4.3", "e": "not blender"}


def fake_probe(path):
    return bm.parse_version(VERSIONS.get(Path(path).name, ""))


class ParseTest(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(bm.parse_version("Blender 5.2.1 LTS\r\n\tbuild date: 2026"),
                         ("5.2", (5, 2, 1), "Blender 5.2.1 LTS"))
        self.assertEqual(bm.parse_version("Blender 5.3.0")[0], "5.3")
        self.assertIsNone(bm.parse_version("Python 3.11"))


class PickTest(unittest.TestCase):
    def test_highest_point_release_per_series_and_no_44_for_45(self):
        best = bm.pick(list("abcde"), ["4.5", "5.2"], fake_probe)
        self.assertEqual(Path(best["4.5"][0]).name, "b")
        self.assertEqual(best["4.5"][1], (4, 5, 14))
        self.assertEqual(Path(best["5.2"][0]).name, "c")
        only44 = bm.pick(["d"], ["4.5"], fake_probe)
        self.assertEqual(only44, {})

    def test_candidates_order_and_dedupe(self):
        env = {"BLENDER_4_5": "/x/b45", "BLENDER": "/x/any"}
        got = bm.candidates(["/x/flag", "/x/b45"], ["4.5", "5.2"], env,
                            which=lambda _n: "/x/onpath", locations=["/x/std"])
        names = [Path(p).name for p in got]
        self.assertEqual(names, ["flag", "b45", "any", "onpath", "std"])
        self.assertTrue(all(os.path.isabs(p) for p in got))


class MainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.script = os.path.join(self.tmp.name, "s.py")
        Path(self.script).write_text("import bpy\n")
        self.bins = []
        for name in ("b", "c"):
            p = os.path.join(self.tmp.name, name)
            Path(p).write_text("")
            self.bins.append(p)

    def main(self, extra, codes):
        calls = []

        def run(path, script, args, timeout):
            calls.append((Path(path).name, list(args)))
            return codes[Path(path).name], "line1\nTraceback: boom"

        argv = [self.script, "--json"] + sum((["--blender", b] for b in self.bins), []) + extra
        out = io.StringIO()
        saved = dict(os.environ)
        for k in [k for k in os.environ if k.startswith("BLENDER")]:
            del os.environ[k]
        try:
            with contextlib.redirect_stdout(out):
                rc = bm.main(argv, probe_fn=fake_probe, run=run)
        finally:
            os.environ.clear()
            os.environ.update(saved)
        return rc, json.loads(out.getvalue()), calls

    def test_both_pass(self):
        rc, rows, calls = self.main(["--", "--flag", "1"], {"b": 0, "c": 0})
        self.assertEqual(rc, 0)
        self.assertEqual([r["version"] for r in rows], ["Blender 4.5.14 LTS", "Blender 5.2.1 LTS"])
        self.assertEqual(calls[0][1], ["--flag", "1"])

    def test_one_fails(self):
        rc, rows, _ = self.main([], {"b": 0, "c": 1})
        self.assertEqual(rc, 1)
        self.assertEqual(rows[1]["status"], "failed")
        self.assertIn("Traceback: boom", rows[1]["tail"])

    def test_missing_series(self):
        rc, rows, _ = self.main(["--series", "4.5,5.3"], {"b": 0})
        self.assertEqual(rc, 3)
        self.assertEqual(rows[1]["status"], "not found")



class TimeoutOutputTest(unittest.TestCase):
    """#638: a timed-out run keeps what the child printed before the kill."""

    def test_timeout_keeps_str_output(self):
        def run(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 1, output="printed then hung\n",
                                            stderr="still here\n")
        code, out = bm.run_script("blender", "s.py", [], timeout=1, run=run)
        self.assertIsNone(code)
        self.assertEqual(out, "printed then hung\nstill here\n")

    def test_timeout_decodes_bytes_output(self):
        def run(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 1, output=b"printed then hung\n")
        code, out = bm.run_script("blender", "s.py", [], timeout=1, run=run)
        self.assertIsNone(code)
        self.assertEqual(out, "printed then hung\n")

    def test_timeout_without_output_still_empty(self):
        def run(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 1)
        self.assertEqual(bm.run_script("blender", "s.py", [], timeout=1, run=run),
                         (None, ""))


class Cp1252Stdout(unittest.TestCase):
    """#632: the failed run's tail can hold any character Blender printed."""

    def test_tail_with_an_arrow_does_not_crash(self):
        import blender_matrix as bm
        with tempfile.TemporaryDirectory() as td:
            fake = os.path.join(td, "blender.exe")
            script = os.path.join(td, "s.py")
            for f in (fake, script):
                open(f, "w").close()
            raw = io.BytesIO()
            out = io.TextIOWrapper(raw, encoding="cp1252")
            with contextlib.redirect_stdout(out):
                code = bm.main(["--series", "4.5", "--blender", fake, script],
                               probe_fn=lambda p: ("4.5", (4, 5, 14), "Blender 4.5.14 LTS"),
                               run=lambda *a: (3, "seat 0.5 mm \u2192 off\n"))
                out.flush()
        self.assertEqual(code, 1)
        self.assertIn(b"\\u2192", raw.getvalue())


if __name__ == "__main__":
    unittest.main()
