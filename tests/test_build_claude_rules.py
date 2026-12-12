"""scripts/build_claude_rules.py generates the shipped copies of rules/*.mdc;
its --check only compares them with themselves, so test what they contain (#635).

    python tests/test_build_claude_rules.py -v
"""
from __future__ import annotations

import contextlib
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import build_claude_rules as bcr  # noqa: E402

SKILL_DESCRIPTION_MAX = 1024  # the Agent Skills cap tests/check_frontmatter.py enforces


class Outputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.outputs = bcr.outputs()
        cls.stems = sorted(p.stem for p in (REPO / "rules").glob("*.mdc"))

    def test_every_rule_is_in_every_output_with_its_link_and_globs(self):
        for path, text in self.outputs.items():
            for stem in self.stems:
                with self.subTest(output=path.name, rule=stem):
                    self.assertIn(f"## {stem}\n", text)
                    self.assertIn(f"{bcr.RULE_URL}{stem}.mdc", text)
            self.assertEqual(text.count("Applies to: "), len(self.stems))

    def test_descriptions_come_through_unchanged(self):
        text = self.outputs[bcr.OUT]
        for stem in self.stems:
            desc, globs = bcr.parse(REPO / "rules" / f"{stem}.mdc")
            with self.subTest(rule=stem):
                self.assertIn(desc, text)
                self.assertTrue(globs, "a rule with no globs would print n/a")

    def test_skill_frontmatter_is_valid_yaml_under_the_cap(self):
        text = self.outputs[bcr.SKILL_OUT]
        m = re.match(r"---\n(.*?)\n---\n", text, re.S)
        self.assertIsNotNone(m)
        front = yaml.safe_load(m.group(1))
        self.assertEqual(front["name"], "blender-rules")
        self.assertIn("Use when", front["description"])
        self.assertLessEqual(len(front["description"]), SKILL_DESCRIPTION_MAX)
        for stem in self.stems:
            self.assertIn(bcr.TOPICS[stem], front["description"])

    def test_a_rule_with_no_topic_stops_the_build(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(REPO / "rules", root / "rules")
            shutil.copy(REPO / "rules" / "no-bgl.mdc", root / "rules" / "zz-new-rule.mdc")
            with mock.patch.object(bcr, "REPO", root), self.assertRaises(SystemExit) as cm:
                bcr.skill_front()
        self.assertIn("zz-new-rule", str(cm.exception))

    def test_check_fails_on_an_edited_copy(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(REPO / "rules", root / "rules")
            paths = {name: root / Path(getattr(bcr, name)).relative_to(REPO)
                     for name in ("OUT", "SKILL_OUT", "AGENTS_OUT", "COPILOT_OUT")}
            with mock.patch.multiple(bcr, REPO=root, **paths), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(bcr.main([]), 0)
                self.assertEqual(bcr.main(["--check"]), 0)
                paths["OUT"].write_text(paths["OUT"].read_text(encoding="utf-8") + "x\n",
                                        encoding="utf-8")
                self.assertEqual(bcr.main(["--check"]), 1)


if __name__ == "__main__":
    unittest.main()
