"""Tests for .github/scripts/tag-release.sh (release.yml's tag step).

Pushes to a bare origin so the release and floating tags can be inspected.
Run: python tests/test_tag_release.py -v (needs bash + git).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "scripts" / "tag-release.sh"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


@unittest.skipIf(BASH is None or shutil.which("git") is None, SKIP_REASON)
class TagRelease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.origin = base / "origin.git"
        self.work = base / "work"
        git(base, "init", "--bare", "-q", str(self.origin))
        git(base, "init", "-q", "-b", "main", str(self.work))
        git(self.work, "remote", "add", "origin", str(self.origin))
        git(self.work, "config", "user.email", "t@example.com")
        git(self.work, "config", "user.name", "t")
        (self.work / "VERSION").write_text("1.1.0\n", encoding="utf-8")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "chore: initial")
        git(self.work, "push", "-q", "origin", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def tag(self, version):
        proc = subprocess.run([BASH, SCRIPT.as_posix(), version], cwd=self.work,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout.strip(), proc.stderr

    def remote_tags(self):
        out = git(self.origin, "show-ref", "--tags")
        return {line.split("refs/tags/")[1]: line.split()[0] for line in out.splitlines()}

    def test_creates_and_pushes_release_and_floating_tags(self):
        head = git(self.work, "rev-parse", "HEAD")
        out, _ = self.tag("1.1.0")
        self.assertEqual(out, "tag=created")
        self.assertEqual(self.remote_tags(), {"v1.1.0": head, "v1": head, "v1.1": head})

    def test_existing_tag_is_left_alone(self):
        self.tag("1.1.0")
        (self.work / "VERSION").write_text("1.1.1\n", encoding="utf-8")
        git(self.work, "commit", "-q", "-am", "fix: later")
        head_before = self.remote_tags()
        out, stderr = self.tag("1.1.0")
        self.assertEqual(out, "tag=exists")
        self.assertIn("already exists", stderr)
        self.assertEqual(self.remote_tags(), head_before)

    def test_floating_tags_move_with_the_next_release(self):
        self.tag("1.1.0")
        (self.work / "VERSION").write_text("1.2.0\n", encoding="utf-8")
        git(self.work, "commit", "-q", "-am", "feat: next")
        head = git(self.work, "rev-parse", "HEAD")
        self.tag("1.2.0")
        tags = self.remote_tags()
        self.assertEqual(tags["v1.2.0"], head)
        self.assertEqual(tags["v1"], head)
        self.assertEqual(tags["v1.2"], head)
        self.assertNotEqual(tags["v1.1.0"], head)


if __name__ == "__main__":
    unittest.main()
