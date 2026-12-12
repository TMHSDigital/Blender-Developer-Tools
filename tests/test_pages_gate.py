"""Tests for .github/scripts/pages-gate.sh (pages.yml's deploy decision).

Builds scratch git repositories like tests/test_release_decision.py. Run:
python tests/test_pages_gate.py -v (needs bash + git).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "scripts" / "pages-gate.sh"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


@unittest.skipIf(BASH is None or shutil.which("git") is None, SKIP_REASON)
class PagesGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.write("README.md", "readme\n")
        self.write("skills/a/SKILL.md", "one\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "chore: initial")
        git(self.repo, "tag", "v1.0.0")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, msg, rel="README.md", text="x\n"):
        self.write(rel, text)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", msg)

    def gate(self, event="push"):
        env = {**os.environ, "EVENT": event, "PYTHON": Path(sys.executable).as_posix()}
        proc = subprocess.run([BASH, SCRIPT.as_posix()], cwd=self.repo, env=env,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)
        return out["deploy"], proc.stderr

    def test_release_worthy_range_skips_the_deploy(self):
        self.commit("feat: a new thing")
        deploy, stderr = self.gate()
        self.assertEqual(deploy, "false")
        self.assertIn("Release-worthy commit", stderr)

    def test_plugin_content_change_skips_the_deploy(self):
        self.commit("docs: clarify", "skills/a/SKILL.md", "two\n")
        deploy, stderr = self.gate()
        self.assertEqual(deploy, "false")
        self.assertIn("Plugin content changed", stderr)

    def test_docs_outside_plugin_deploys_and_lists_the_files(self):
        self.commit("docs: tidy", "README.md", "new readme\n")
        deploy, stderr = self.gate()
        self.assertEqual(deploy, "true")
        self.assertIn("README.md", stderr)

    def test_dispatch_always_deploys(self):
        self.commit("feat: a new thing")
        deploy, _ = self.gate(event="workflow_dispatch")
        self.assertEqual(deploy, "true")

    def test_no_tag_range_starts_at_the_root_commit(self):
        git(self.repo, "tag", "-d", "v1.0.0")
        self.commit("docs: tidy", "README.md", "new readme\n")
        deploy, _ = self.gate()
        self.assertEqual(deploy, "true")
        self.commit("feat: later", "skills/a/SKILL.md", "three\n")
        deploy, _ = self.gate()
        self.assertEqual(deploy, "false")


if __name__ == "__main__":
    unittest.main()
