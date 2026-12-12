"""Tests for .github/scripts/sync_manifest_version.py (release.yml's manifest sync).

Copies the checked-in manifests to a scratch tree, runs the sync, and checks
every version field moved while no other byte did. Run:
python tests/test_sync_manifest_version.py -v
"""
from __future__ import annotations

import difflib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / ".github" / "scripts"))
import sync_manifest_version as smv  # noqa: E402

FILES = (smv.CURSOR, *smv.JSON_MANIFESTS)


def copies(root: Path) -> None:
    for rel in FILES:
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((REPO / rel).read_bytes())


def run(root: Path, version: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(REPO / ".github" / "scripts"
                                                 / "sync_manifest_version.py"), version, str(root)],
                          capture_output=True, text=True)


class SyncManifestVersion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        copies(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_version_field_moves_and_nothing_else_changes(self):
        before = {rel: (self.root / rel).read_bytes() for rel in FILES}
        proc = run(self.root, "9.8.7")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for rel in FILES:
            with self.subTest(rel=rel):
                data = json.loads((self.root / rel).read_text(encoding="utf-8"))
                if "version" in data:
                    self.assertEqual(data["version"], "9.8.7")
                for entry in data.get("plugins", []):
                    self.assertEqual(entry["version"], "9.8.7")
                diff = difflib.unified_diff(
                    before[rel].decode().splitlines(),
                    (self.root / rel).read_text(encoding="utf-8").splitlines(),
                    lineterm="", n=0)
                changed = [line for line in diff
                           if line[:1] in "+-" and not line.startswith(("+++", "---"))]
                self.assertTrue(changed, rel)
                for line in changed:
                    self.assertIn('"version"', line, rel)

    def test_marketplace_lists_both_plugins(self):
        self.assertGreaterEqual(
            len(json.loads((self.root / ".claude-plugin/marketplace.json")
                           .read_text(encoding="utf-8"))["plugins"]), 2)

    def test_missing_manifest_fails(self):
        (self.root / smv.CURSOR).unlink()
        proc = run(self.root, "9.8.7")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("::error::", proc.stderr)


if __name__ == "__main__":
    unittest.main()
