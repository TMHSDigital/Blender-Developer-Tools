"""Unit tests for scripts/site/build_site.py's parsing helpers (#615).

Run: python tests/test_build_site.py -v   (needs the site deps: jinja2, PyYAML)
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "site"))
import build_site as bs  # noqa: E402


class Frontmatter(unittest.TestCase):
    def test_plain_quoted_and_colon_values(self):
        meta, body = bs.parse_frontmatter(
            '---\nname: x\ndescription: "Run a: b thing"\n---\n# Body\n')
        self.assertEqual(meta["name"], "x")
        self.assertEqual(meta["description"].strip('"'), "Run a: b thing")
        self.assertEqual(body, "# Body\n")

    def test_folded_and_literal_blocks(self):
        meta, _ = bs.parse_frontmatter(
            "---\nname: x\ndescription: >\n  first line\n  second line\nglobs: '*.py'\n---\n")
        self.assertEqual(meta["description"], "first line second line")
        self.assertEqual(meta["globs"], "'*.py'")
        meta, _ = bs.parse_frontmatter("---\ndescription: |\n  a\n  b\n---\n")
        self.assertEqual(meta["description"], "a\nb")

    def test_no_frontmatter(self):
        self.assertEqual(bs.parse_frontmatter("# Title\n"), ({}, "# Title\n"))

    def test_agrees_with_yaml_on_every_shipped_skill_and_rule(self):
        files = [*sorted(ROOT.glob("skills/*/SKILL.md")), *sorted(ROOT.glob("rules/*.mdc"))]
        self.assertTrue(files)
        for f in files:
            text = f.read_text(encoding="utf-8")
            want = yaml.safe_load(text.split("---", 2)[1]) or {}
            got, _ = bs.parse_frontmatter(text)
            with self.subTest(f.name):
                self.assertEqual(got.get("description", "").strip().strip("\"'"),
                                 str(want.get("description", "")).strip())


class Summarize(unittest.TestCase):
    def test_short_text_is_whole(self):
        self.assertEqual(bs._summarize("Short one. Two.", 100), "Short one. Two.")

    def test_keeps_whole_sentences_and_does_not_split_on_eg_or_dotted_paths(self):
        text = ("Use bpy.types.Operator, e.g. for redo. Second sentence here. "
                + "Third sentence is long " * 20)
        out = bs._summarize(text, 70)
        self.assertEqual(out, "Use bpy.types.Operator, e.g. for redo. Second sentence here.")

    def test_one_long_sentence_is_cut_at_a_word(self):
        out = bs._summarize("word " * 100, 40)
        self.assertTrue(out.endswith("…") and len(out) <= 41)


class Changelog(unittest.TestCase):
    def changelog(self, text: str, n: int):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "CHANGELOG.md").write_text(text, encoding="utf-8")
            return bs.parse_changelog(Path(d), max_entries=n)

    TEXT = ("# Changelog\n\n## [Unreleased]\n\n"
            "## [3.0.0] - 2026-03-01\n\n### Features\n\n- c1\n\n### Fixes\n\n- c2\n\n"
            "## [2.0.0] - 2026-02-01\n\n### Features\n\n- b1\n\n### Fixes\n\n- b2\n\n"
            "## [1.0.0] - 2026-01-01\n\n### Fixes\n\n- a1\n")

    def test_each_section_once_when_cut_at_max_entries(self):
        entries = self.changelog(self.TEXT, 2)
        self.assertEqual([e["version"] for e in entries], ["3.0.0", "2.0.0"])
        self.assertEqual([s["heading"] for s in entries[1]["sections"]], ["Features", "Fixes"])

    def test_all_entries_when_under_the_cap(self):
        entries = self.changelog(self.TEXT, 10)
        self.assertEqual([e["version"] for e in entries], ["3.0.0", "2.0.0", "1.0.0"])
        self.assertEqual(entries[2]["sections"][0]["entries"], ["a1"])


class InlineCode(unittest.TestCase):
    def test_escapes_and_renders_backticks(self):
        self.assertEqual(str(bs.inline_code("a <b> `x.y`")), "a &lt;b&gt; <code>x.y</code>")

    def test_unbalanced_backticks_stay_literal(self):
        self.assertEqual(str(bs.inline_code("a `b")), "a `b")


if __name__ == "__main__":
    unittest.main()
