"""Tests for the plugin's slash commands in commands/ (#610).

Each command is thin: it runs a tool the plugin ships and loads the skill
that owns the details. These checks keep the three in step with what ships.

Run: python tests/test_plugin_commands.py -v
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_plugin_dist  # noqa: E402

COMMANDS = {"blender-lint", "blender-port", "blender-new-addon"}
PLUGIN_PATH = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)")
SKILL_NAME = re.compile(r"`([a-z0-9-]+)` skill")


def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return dict(re.findall(r"^([\w-]+):\s*(.+)$", m.group(1), re.M)) if m else {}


class CommandsTest(unittest.TestCase):
    def files(self):
        return {p.stem: p.read_text(encoding="utf-8") for p in (ROOT / "commands").glob("*.md")}

    def test_the_three_commands_exist(self):
        self.assertEqual(set(self.files()), COMMANDS)

    def test_frontmatter_and_arguments(self):
        for name, text in self.files().items():
            meta = frontmatter(text)
            self.assertTrue(meta.get("description"), name)
            self.assertTrue(meta.get("argument-hint"), name)
            self.assertIn("$ARGUMENTS", text, name)

    def test_shipped_paths_and_skills_exist(self):
        for name, text in self.files().items():
            paths = PLUGIN_PATH.findall(text)
            self.assertTrue(paths, f"{name} runs no shipped tool")
            for rel in paths:
                self.assertTrue((ROOT / rel).is_file(), f"{name}: {rel}")
                self.assertIn(rel.split("/")[0], build_plugin_dist.DIRS, f"{name}: {rel} not shipped")
            for skill in SKILL_NAME.findall(text):
                self.assertTrue((ROOT / "skills" / skill / "SKILL.md").is_file()
                                or (ROOT / "claude" / "skills" / skill / "SKILL.md").is_file(),
                                f"{name}: skill {skill}")

    def test_plugin_dist_ships_commands(self):
        self.assertIn("commands", build_plugin_dist.DIRS)


if __name__ == "__main__":
    unittest.main()
