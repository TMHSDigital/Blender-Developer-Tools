"""Tests for .github/scripts/resume-release-notes.sh (the resume notes path).

Regression for 26c2697d: the tag step moves the floating v<major> and
v<major>.<minor> tags onto the bump commit, so a describe of HEAD finds one of
them and the notes come out empty. The previous release must be described
from HEAD^. Run: python tests/test_resume_release_notes.py -v (needs bash + git).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "scripts" / "resume-release-notes.sh"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


@unittest.skipIf(BASH is None or shutil.which("git") is None, SKIP_REASON)
class ResumeReleaseNotes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.notes = self.repo / "notes.md"
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.write("VERSION", "0.1.0\n")
        self.write("skills/a/SKILL.md", "one\n")
        self.commit("chore: initial")
        git(self.repo, "tag", "v0.1.0")
        self.write("skills/b/SKILL.md", "new skill\n")
        self.commit("feat: add the b skill")
        self.write("VERSION", "0.2.0\n")
        self.commit("chore: bump version to 0.2.0 [skip ci]")
        # The tag step's tags: the release tag plus the floating v0 and v0.2.
        for tag in ("v0.2.0", "v0", "v0.2"):
            git(self.repo, "tag", tag)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, msg):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", msg)

    def run_notes(self, ref, version):
        env = {**os.environ, "PYTHON": Path(sys.executable).as_posix()}
        return subprocess.run(
            [BASH, SCRIPT.as_posix(), ref, version, self.notes.as_posix()],
            cwd=self.repo, env=env, capture_output=True, text=True)

    def test_notes_cover_the_range_despite_floating_tags_on_head(self):
        # What the pre-26c2697d code looked up: a describe of HEAD finds a
        # floating tag on the bump commit, not the previous release.
        self.assertNotEqual(git(self.repo, "describe", "--tags", "--abbrev=0", "HEAD"), "v0.1.0")
        proc = self.run_notes("v0.2.0", "0.2.0")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = self.notes.read_text(encoding="utf-8")
        self.assertIn("feat: add the b skill", body)
        self.assertNotIn("No changes recorded.", body)
        self.assertNotIn("chore: bump version to 0.2.0", body)

    def test_version_mismatch_is_refused(self):
        git(self.repo, "tag", "v0.3.0", "v0.1.0")
        proc = self.run_notes("v0.3.0", "0.3.0")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not 0.3.0", proc.stderr)
        self.assertIn("not publishing", proc.stderr)


if __name__ == "__main__":
    unittest.main()
