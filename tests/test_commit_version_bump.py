"""Tests for .github/scripts/commit-version-bump.sh (release.yml's bump commit).

Builds a bare origin and a work clone, so the stale and rejected-push paths
run against real push outcomes. Run: python tests/test_commit_version_bump.py -v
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

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "scripts" / "commit-version-bump.sh"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402

OWNED = (
    "VERSION", "CHANGELOG.md", "CLAUDE.md", "ROADMAP.md",
    ".cursor-plugin/plugin.json", ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json", ".codex-plugin/plugin.json",
    "live-session/.claude-plugin/plugin.json", "live-session/.cursor-plugin/plugin.json",
)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


@unittest.skipIf(BASH is None or shutil.which("git") is None, SKIP_REASON)
class CommitVersionBump(unittest.TestCase):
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
        for rel in OWNED:
            path = self.work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            text = "1.0.0\n" if rel == "VERSION" else ("{}\n" if rel.endswith(".json") else "docs\n")
            path.write_text(text, encoding="utf-8")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "chore: initial")
        git(self.work, "push", "-q", "origin", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def bump(self):
        env = {**os.environ, "GITHUB_SHA": git(self.work, "rev-parse", "HEAD")}
        proc = subprocess.run([BASH, SCRIPT.as_posix(), "1.0.1"], cwd=self.work, env=env,
                              capture_output=True, text=True)
        return proc.returncode, proc.stdout, proc.stderr

    def test_commits_and_pushes_the_bump(self):
        (self.work / "VERSION").write_text("1.0.1\n", encoding="utf-8")
        code, out, err = self.bump()
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "")
        subject = git(self.origin, "log", "-1", "--format=%s", "main")
        self.assertEqual(subject, "chore: bump version to 1.0.1 [skip ci]")
        self.assertIn("Signed-off-by:", git(self.origin, "log", "-1", "--format=%B", "main"))

    def test_origin_main_moved_means_stand_down(self):
        other = Path(self.tmp.name) / "other"
        git(Path(self.tmp.name), "clone", "-q", "-b", "main", str(self.origin), str(other))
        git(other, "config", "user.email", "o@example.com")
        git(other, "config", "user.name", "o")
        (other / "VERSION").write_text("1.0.1\n", encoding="utf-8")
        git(other, "commit", "-q", "-am", "fix: someone else")
        git(other, "push", "-q", "origin", "main")
        head = git(self.work, "rev-parse", "HEAD")
        (self.work / "VERSION").write_text("1.0.1\n", encoding="utf-8")
        code, out, err = self.bump()
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "stale=true")
        self.assertIn("origin/main moved", err)
        self.assertEqual(git(self.work, "rev-parse", "HEAD"), head)

    def test_rejected_push_without_main_moving_fails_loudly(self):
        # #516: a ruleset/token rejection must not look like a successful release.
        hook = self.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        before = git(self.origin, "rev-parse", "main")
        (self.work / "VERSION").write_text("1.0.1\n", encoding="utf-8")
        code, out, err = self.bump()
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), "")
        self.assertIn("::error::git push of the version bump failed", err)
        self.assertEqual(git(self.origin, "rev-parse", "main"), before)


if __name__ == "__main__":
    unittest.main()
