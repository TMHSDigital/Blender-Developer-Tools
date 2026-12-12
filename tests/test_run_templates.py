"""Tests for tests/smoke/run_templates.py, the template contract runner (#607).

Run: python tests/test_run_templates.py -v
"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "smoke"))
import run_templates as rt  # noqa: E402


def _case(name="c", template="extension-addon-template", exit_code=4, **extra):
    step = {"python": ["tests/smoke/run_templates.py"]}
    if exit_code is not None:
        step["expect_exit"] = exit_code
    return dict({"name": name, "template": template, "steps": [step]}, **extra)


class ShippedCasesTest(unittest.TestCase):
    def test_shipped_case_file_is_valid(self):
        self.assertEqual(rt.validate(rt.load()), [])

    def test_every_template_has_a_falsifier(self):
        data = rt.load()
        templates = {c.get("template") for c in data["cases"] if rt.is_falsifier(c)}
        for d in (Path(rt.ROOT) / "templates").iterdir():
            if d.is_dir():
                self.assertIn(d.name, templates)


class ValidateTest(unittest.TestCase):
    def base(self):
        data = copy.deepcopy(rt.load())
        return data

    def test_unknown_key(self):
        data = self.base()
        data["cases"][0]["expect_exits"] = 3
        self.assertTrue(any("unknown key 'expect_exits'" in p for p in rt.validate(data)))

    def test_forbidden_exit(self):
        data = self.base()
        data["cases"].append(_case("bad", exit_code=2))
        self.assertTrue(any("expect_exit 2 names no check" in p for p in rt.validate(data)))

    def test_template_without_falsifier(self):
        data = self.base()
        data["cases"] = [c for c in data["cases"]
                         if c.get("template") != "ai-asset-pipeline-template"
                         or not rt.is_falsifier(c)]
        self.assertIn("templates/ai-asset-pipeline-template: no falsifier case (a contract "
                      "that cannot fail witnesses nothing)", rt.validate(data))

    def test_missing_script(self):
        data = self.base()
        data["cases"].append({"name": "gone", "steps": [{"python": ["tests/smoke/nope.py"]}]})
        self.assertTrue(any("tests/smoke/nope.py does not exist" in p for p in rt.validate(data)))

    def test_after_must_name_an_earlier_case(self):
        data = self.base()
        data["cases"].insert(0, _case("first", after=["headless-gltf"]))
        self.assertTrue(any("not an earlier case" in p for p in rt.validate(data)))


class RunStepTest(unittest.TestCase):
    @staticmethod
    def fake(code, output=""):
        return lambda cmd, timeout=None: (code, output)

    def test_declared_exit_passes(self):
        step = {"blender": ["--background"], "expect_exit": 5}
        self.assertTrue(rt.run_step(step, "o", "blender", runner=self.fake(5))[0])

    def test_wrong_exit_fails(self):
        ok, detail, code = rt.run_step({"blender": []}, "o", "blender", runner=self.fake(3))
        self.assertFalse(ok)
        self.assertEqual((detail, code), ("exited 3, expected 0", 3))

    def test_missing_output_fails(self):
        step = {"blender": [], "expect_exit": 4, "expect_output": "Armature.check_register_leak"}
        ok, detail, _ = rt.run_step(step, "o", "blender", runner=self.fake(4, "ERROR: Scene.x"))
        self.assertFalse(ok)
        self.assertIn("lacks", detail)

    def test_timeout_fails(self):
        self.assertFalse(rt.run_step({"blender": []}, "o", "b", runner=self.fake(None))[0])

    def test_out_placeholder_and_xvfb(self):
        seen = []

        def runner(cmd, timeout=None):
            seen.append(cmd)
            return 0, ""

        rt.run_step({"blender": ["{out}/a.blend"]}, "/tmp/x", "blender", xvfb=True,
                    runner=runner)
        self.assertEqual(seen[0], ["xvfb-run", "-a", "blender", "/tmp/x/a.blend"])


class SelectTest(unittest.TestCase):
    def test_only_pulls_in_after_dependencies(self):
        names = [c["name"] for c in rt.select(rt.load(), ["pipeline-name-keeps-assets-apart"])]
        self.assertEqual(names, ["pipeline-unity", "pipeline-name-keeps-assets-apart"])

    def test_no_only_runs_everything(self):
        data = rt.load()
        self.assertEqual(len(rt.select(data, None)), len(data["cases"]))


if __name__ == "__main__":
    unittest.main()
