"""Tests for .github/scripts/next-version.sh (release.yml's version arithmetic).

Run: python tests/test_next_version.py -v (needs bash).
"""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "scripts" / "next-version.sh"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402


def run(*args: str) -> tuple[int, str, str]:
    p = subprocess.run([BASH, SCRIPT.as_posix(), *args], capture_output=True, text=True)
    return p.returncode, p.stdout.strip(), p.stderr


@unittest.skipIf(BASH is None, SKIP_REASON)
class NextVersion(unittest.TestCase):
    def test_patch_minor_major_after_1_0(self):
        self.assertEqual(run("1.4.2", "patch")[1], "1.4.3")
        self.assertEqual(run("1.4.2", "minor")[1], "1.5.0")
        self.assertEqual(run("1.4.2", "major")[1], "2.0.0")

    def test_breaking_marker_before_1_0_is_minor_with_warning(self):
        # #593: one feat!: must not publish 1.0.0 from 0.x.
        code, out, err = run("0.160.0", "major")
        self.assertEqual((code, out), (0, "0.161.0"))
        self.assertIn("::warning::", err)

    def test_release_as_cuts_the_named_version(self):
        self.assertEqual(run("0.160.0", "major", "1.0.0")[:2], (0, "1.0.0"))
        self.assertEqual(run("0.160.0", "patch", "1.0.0")[:2], (0, "1.0.0"))

    def test_release_as_must_be_above_current_and_semver(self):
        for bad in ("0.160.0", "0.159.9", "1.0", "v1.0.0"):
            code, _, err = run("0.160.0", "minor", bad)
            self.assertEqual(code, 1, bad)
            self.assertIn("::error::", err)

    def test_unknown_bump_fails(self):
        self.assertEqual(run("0.160.0", "none")[0], 1)


if __name__ == "__main__":
    unittest.main()
