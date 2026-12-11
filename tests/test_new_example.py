"""scripts/new_example.py scaffolds a check-only example that passes the gates (#572).

No Blender: the scaffold is written into a temp copy of the files it edits and
the catalog, skills-index and exit-code gates are run against that copy.

    python tests/test_new_example.py -v
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))
import new_example  # noqa: E402

NAME = "zz-sample-check"


class NewExample(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for d in ("examples", "skills", "snippets"):
            shutil.copytree(REPO / d, self.root / d)
        (self.root / "showcase").mkdir()
        (self.root / "tests" / "smoke").mkdir(parents=True)
        shutil.copy(REPO / "tests/smoke/catalog.json", self.root / "tests/smoke/catalog.json")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = new_example.main([*args, "--root", str(self.root)])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue() + err.getvalue()

    def test_scaffold_passes_the_gates(self):
        code, out = self.run_main(NAME, "--skills", "mesh-editing-and-bmesh")
        self.assertEqual(code, 0, out)
        d = self.root / "examples" / NAME
        self.assertTrue((d / "zz_sample_check.py").is_file())
        rows = json.loads((self.root / "tests/smoke/catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(rows[-1]["falsifiers"], [{"args": ["--break-contract"], "expect_exit": 3}])
        mapping = json.loads((self.root / "examples/skills.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping[NAME], ["mesh-editing-and-bmesh"])
        index = json.loads((self.root / "examples/index.json").read_text(encoding="utf-8"))
        self.assertIn(NAME, [e["name"] for e in index])

        import check_smoke_catalog
        import check_exit_code_readme as cer
        errors = [e for e in check_smoke_catalog.check(self.root) if NAME in e]
        self.assertEqual(errors, [])
        from unittest import mock
        with mock.patch.object(cer, "ROOT", str(self.root)):
            self.assertEqual(cer.check_file(str(d / "zz_sample_check.py")), [])
        import build_examples_index as bei
        bei.ROOT = self.root
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bei.main(["--check"]), 0)

    def test_refuses_a_taken_name_and_unknown_skills(self):
        self.assertEqual(self.run_main("bmesh-gear", "--skills", "mesh-editing-and-bmesh")[0], 2)
        self.assertEqual(self.run_main(NAME, "--skills", "no-such-skill")[0], 2)
        self.assertEqual(self.run_main("Bad_Name", "--skills", "mesh-editing-and-bmesh")[0], 2)
        self.assertFalse((self.root / "examples" / NAME).exists())


if __name__ == "__main__":
    unittest.main()
