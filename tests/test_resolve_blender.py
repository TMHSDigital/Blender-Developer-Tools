"""Tests for .github/scripts/resolve-blender.sh against a stubbed curl (#548).

The smoke workflows resolve the newest point release of a series from the
Blender download listing. One 403 there used to fail the job, so the script
must retry, pick the highest version, and fail closed when the listing never
arrives. Run: python tests/test_resolve_blender.py -v (needs bash).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".github" / "scripts" / "resolve-blender.sh"
# Resolve now: on Windows CreateProcess would find System32\bash.exe (WSL) first.
BASH = shutil.which("bash")

# Fake curl: fails (exit 22, like -f on a 403) for the first FAKE_FAILS calls,
# then prints FAKE_LISTING. Every call appends its arguments to $FAKE_LOG.
FAKE_CURL = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
calls=$(wc -l < "$FAKE_LOG")
if [ "$calls" -le "${FAKE_FAILS:-0}" ]; then
  echo "curl: (22) The requested URL returned error: 403" >&2
  exit 22
fi
printf '%b\n' "${FAKE_LISTING:-}"
"""

LISTING = (
    '<a href="blender-5.2.0-linux-x64.tar.xz">\\n'
    '<a href="blender-5.2.10-linux-x64.tar.xz">\\n'
    '<a href="blender-5.2.9-linux-x64.tar.xz">\\n'
    '<a href="blender-5.2.10-windows-x64.zip">\\n'
    '<a href="blender-5.20.1-linux-x64.tar.xz">'
)


@unittest.skipIf(BASH is None, "bash not available")
class ResolveBlender(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        curl = Path(self.tmp.name) / "curl"
        curl.write_text(FAKE_CURL, encoding="utf-8", newline="\n")
        curl.chmod(0o755)
        self.log = Path(self.tmp.name) / "calls.log"
        self.log.write_text("", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def resolve(self, series="5.2", **env):
        full = dict(os.environ)
        full.update(
            PATH=self.tmp.name + os.pathsep + full.get("PATH", ""),
            FAKE_LOG=self.log.as_posix(),
            FAKE_LISTING=LISTING,
            RESOLVE_DELAY="0",
        )
        full.update(env)
        proc = subprocess.run(
            [BASH, SCRIPT.as_posix(), series], env=full, capture_output=True, text=True
        )
        calls = self.log.read_text(encoding="utf-8").splitlines()
        return proc.returncode, proc.stdout.strip(), proc.stderr, calls

    def test_picks_the_highest_point_release_of_the_series(self):
        code, out, err, calls = self.resolve()
        self.assertEqual(code, 0, err)
        # 5.2.10 sorts above 5.2.9; 5.20.1 is another series; the zip is not linux.
        self.assertEqual(out, "blender-5.2.10-linux-x64.tar.xz")
        self.assertEqual(len(calls), 1)
        self.assertIn("/Blender5.2/", calls[0])

    def test_retries_a_failed_listing_then_resolves(self):
        code, out, err, calls = self.resolve(FAKE_FAILS="2")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "blender-5.2.10-linux-x64.tar.xz")
        self.assertEqual(len(calls), 3)

    def test_fails_closed_when_every_attempt_fails(self):
        code, out, err, calls = self.resolve(FAKE_FAILS="99", RESOLVE_ATTEMPTS="3")
        self.assertEqual(code, 1, err)
        self.assertEqual(out, "")
        self.assertEqual(len(calls), 3)
        self.assertIn("Could not resolve", err)

    def test_fails_closed_when_the_listing_has_no_build(self):
        code, out, err, _calls = self.resolve(series="4.5")
        self.assertEqual(code, 1, err)
        self.assertEqual(out, "")

    def test_sends_a_user_agent(self):
        _code, _out, _err, calls = self.resolve()
        self.assertIn("blender-developer-tools-ci", calls[0])


if __name__ == "__main__":
    unittest.main()
