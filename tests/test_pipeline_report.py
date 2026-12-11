"""Tests for tests/smoke/check_pipeline_report.py, the witness of the pipeline
template's --report contract (#569, #615). Every malformed report must be a
named problem, never a crash.

Run: python tests/test_pipeline_report.py -v
"""
from __future__ import annotations

import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "smoke"))
import check_pipeline_report as cpr  # noqa: E402


class PipelineReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        files = []
        for name in ("a_LOD0.glb", "a_LOD1.glb", "a_collider.glb"):
            (d / name).write_bytes(b"glTF")
            files.append(str(d / name))
        self.good = {
            "input": "a.glb", "preset": "unity", "blender": "5.2.1", "largest_extent_m": 1.2,
            "source_tris": 5000, "error": None, "exit_code": 0,
            "lods": [{"tris": 4000, "budget": 5000, "file": files[0]},
                     {"tris": 900, "budget": 1000, "file": files[1]}],
            "collider": {"kind": "convex", "file": files[2]},
        }

    def tearDown(self):
        self.tmp.cleanup()

    def bad(self, **changes):
        r = copy.deepcopy(self.good)
        r.update(changes)
        return cpr.problems(r, 0)

    def test_good_report_passes(self):
        self.assertEqual(cpr.problems(self.good, 0, lods=2, collider="convex"), [])

    def test_rejects_malformed_shapes_without_crashing(self):
        cases = {
            "non-dict LOD": dict(lods=["x"]),
            "null lods": dict(lods=None),
            "empty lods": dict(lods=[]),
            "string lods": dict(lods="LOD0"),
            "non-dict collider": dict(collider="convex"),
            "LOD over budget": dict(lods=[{"tris": 6000, "budget": 5000, "file": "x"}]),
            "missing LOD file": dict(lods=[{"tris": 10, "budget": 50, "file": "nope.glb"}]),
            "zero source tris": dict(source_tris=0),
            "error on success": dict(error="boom"),
        }
        for label, change in cases.items():
            with self.subTest(label):
                self.assertNotEqual(self.bad(**change), [], label)

    def test_count_and_kind_expectations(self):
        self.assertTrue(cpr.problems(self.good, 0, lods=3))
        self.assertTrue(cpr.problems(self.good, 0, collider="box"))
        r = copy.deepcopy(self.good)
        r["collider"] = "convex"
        self.assertTrue(cpr.problems(r, 0, collider="convex"))

    def test_failure_report_needs_its_error(self):
        r = dict(self.good, exit_code=9, error=None, lods=[], collider=None)
        self.assertTrue(cpr.problems(r, 9))
        r["error"] = "LOD1 is over its budget"
        self.assertEqual(cpr.problems(r, 9, error="over its budget"), [])
        self.assertTrue(cpr.problems(r, 9, error="not in the message"))

    def test_main_prints_fail_lines_not_a_traceback(self):
        path = Path(self.tmp.name) / "r.json"
        path.write_text(json.dumps(dict(self.good, lods=None)), encoding="utf-8")
        err, out = io.StringIO(), io.StringIO()
        with redirect_stderr(err), redirect_stdout(out):
            code = cpr.main([str(path), "--exit-code", "0", "--lods", "2"])
        self.assertEqual(code, 1)
        self.assertIn("FAIL:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
