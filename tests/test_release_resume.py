"""Tests for .github/scripts/release-resume.sh (release.yml's resume detection).

Builds a scratch git repository whose origin/main is set by hand. Run:
python tests/test_release_resume.py -v (needs bash + git).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "scripts" / "release-resume.sh"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


@unittest.skipIf(BASH is None or shutil.which("git") is None, SKIP_REASON)
class ReleaseResume(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.commit("feat: initial")
        git(self.repo, "tag", "v0.1.0")

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, msg):
        path = self.repo / "file.txt"
        path.write_text(path.read_text() + msg + "\n" if path.exists() else msg + "\n",
                        encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", msg)
        return git(self.repo, "rev-parse", "HEAD")

    def set_main(self, sha):
        git(self.repo, "update-ref", "refs/remotes/origin/main", sha)

    def resume(self, version):
        env = {**os.environ, "NEW_VERSION": version}
        proc = subprocess.run([BASH, SCRIPT.as_posix()], cwd=self.repo, env=env,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line), proc.stderr

    def test_existing_tag_finishes_that_version(self):
        sha = self.commit("fix: something")
        git(self.repo, "tag", "v0.2.0")
        self.set_main(sha)
        out, stderr = self.resume("0.2.0")
        self.assertEqual((out["skip"], out["version"], out["ref"]), ("true", "0.2.0", "v0.2.0"))
        self.assertIn("finishing its release", stderr)

    def test_untagged_bump_on_main_finishes_that_version(self):
        sha = self.commit("chore: bump version to 0.2.0 [skip ci]")
        self.set_main(sha)
        out, _ = self.resume("0.2.0")
        self.assertEqual((out["skip"], out["version"], out["ref"]), ("true", "0.2.0", sha))

    def test_bump_already_released_cuts_a_new_release(self):
        # The ordinary push after a released bump: the tag for the bump version
        # exists, so this run must not finish it again.
        sha = self.commit("chore: bump version to 0.2.0 [skip ci]")
        git(self.repo, "tag", "v0.2.0")
        self.set_main(sha)
        out, _ = self.resume("0.3.0")
        self.assertEqual((out["skip"], out["version"], out["ref"]), ("false", "0.3.0", ""))

    def test_ordinary_push_cuts_a_new_release(self):
        sha = self.commit("feat: new work")
        self.set_main(sha)
        out, _ = self.resume("0.2.0")
        self.assertEqual((out["skip"], out["version"], out["ref"]), ("false", "0.2.0", ""))


if __name__ == "__main__":
    unittest.main()
