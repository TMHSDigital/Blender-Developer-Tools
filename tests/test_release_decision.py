"""Tests for .github/scripts/release-decision.sh (release.yml's release decision).

Builds scratch git repositories with a VERSION, a tag and commits, like
tests/test_plugin_content_changed.py. Run: python tests/test_release_decision.py -v
(needs bash + git).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "scripts" / "release-decision.sh"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


@unittest.skipIf(BASH is None or shutil.which("git") is None, SKIP_REASON)
class ReleaseDecision(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.write("VERSION", "0.1.0\n")
        self.write("README.md", "readme\n")
        self.write("skills/a/SKILL.md", "one\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "chore: initial")
        git(self.repo, "tag", "v0.1.0")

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

    def raw(self):
        env = {**os.environ, "PYTHON": Path(sys.executable).as_posix()}
        return subprocess.run([BASH, SCRIPT.as_posix()], cwd=self.repo, env=env,
                              capture_output=True, text=True)

    def decide(self):
        proc = self.raw()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line), proc.stderr

    def test_feat_is_minor(self):
        self.commit("feat: add a thing")
        out, _ = self.decide()
        self.assertEqual((out["bump"], out["release"], out["version"]), ("minor", "true", "0.2.0"))

    def test_fix_is_patch(self):
        self.commit("fix: repair a thing")
        out, _ = self.decide()
        self.assertEqual((out["bump"], out["release"], out["version"]), ("patch", "true", "0.1.1"))

    def test_plugin_content_only_docs_is_patch(self):
        # #350: a docs: correction to a skill still reaches plugin users.
        self.commit("docs: clarify the skill", "skills/a/SKILL.md", "two\n")
        out, stderr = self.decide()
        self.assertEqual((out["bump"], out["release"]), ("patch", "true"))
        self.assertIn("Plugin content changed", stderr)

    def test_docs_outside_plugin_does_not_release(self):
        self.commit("docs: tidy the readme", "README.md", "new readme\n")
        out, _ = self.decide()
        self.assertEqual(out["release"], "false")

    def test_mixed_range_takes_the_highest(self):
        self.commit("fix: a", text="a\n")
        self.commit("feat: b", text="b\n")
        out, _ = self.decide()
        self.assertEqual((out["bump"], out["release"]), ("minor", "true"))

    def test_breaking_before_1_0_is_minor_with_a_warning(self):
        # #593: one feat!: must not publish 1.0.0 from 0.x.
        self.commit("feat!: drop the old API")
        out, stderr = self.decide()
        self.assertEqual((out["bump"], out["version"]), ("major", "0.2.0"))
        self.assertIn("::warning::", stderr)

    def test_release_as_footer_is_honoured(self):
        self.commit("feat: the big one\n\nRelease-As: 1.0.0\n")
        out, _ = self.decide()
        self.assertEqual(out["version"], "1.0.0")

    def test_initial_release_keeps_version(self):
        git(self.repo, "tag", "-d", "v0.1.0")
        self.commit("feat: first")
        out, _ = self.decide()
        self.assertEqual((out["release"], out["version"]), ("true", "0.1.0"))

    def test_removed_name_after_1_0_fails_without_a_breaking_marker(self):
        # #498: skill/rule names are a stable contract from 1.0.
        self.write("VERSION", "1.0.0\n")
        git(self.repo, "add", "VERSION")
        git(self.repo, "commit", "-q", "-m", "chore: 1.0")
        git(self.repo, "tag", "v1.0.0")
        (self.repo / "skills" / "a" / "SKILL.md").unlink()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "fix: drop a skill")
        proc = self.raw()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("skill a", proc.stderr)
        self.assertIn("::error::", proc.stderr)


if __name__ == "__main__":
    unittest.main()
