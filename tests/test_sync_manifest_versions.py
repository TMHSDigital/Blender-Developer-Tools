""".github/scripts/sync_manifest_versions.py changes every manifest's version
and nothing else (#634).

    python tests/test_sync_manifest_versions.py -v
"""
from __future__ import annotations

import difflib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".github" / "scripts" / "sync_manifest_versions.py"
sys.path.insert(0, str(SCRIPT.parent))
import sync_manifest_versions as smv  # noqa: E402

ALL = (smv.CURSOR, *smv.JSON_MANIFESTS)


class Sync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for rel in ALL:
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / rel, self.root / rel)

    def tearDown(self):
        self.tmp.cleanup()

    def run_sync(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args, "--root", str(self.root)],
                              capture_output=True, text=True)

    def test_every_manifest_gets_the_version(self):
        r = self.run_sync("9.8.7")
        self.assertEqual(r.returncode, 0, r.stderr)
        for rel in ALL:
            data = json.loads((self.root / rel).read_text(encoding="utf-8"))
            with self.subTest(manifest=rel):
                if "version" in data:
                    self.assertEqual(data["version"], "9.8.7")
                for entry in data.get("plugins", []):
                    self.assertEqual(entry["version"], "9.8.7")
        self.assertEqual(json.loads((self.root / smv.CURSOR).read_text(encoding="utf-8"))["version"],
                         "9.8.7")

    def test_only_version_lines_change(self):
        self.assertEqual(self.run_sync("9.8.7").returncode, 0)
        for rel in ALL:
            old = (REPO / rel).read_text(encoding="utf-8").replace("\r\n", "\n").splitlines()
            new = (self.root / rel).read_text(encoding="utf-8").splitlines()
            changed = [l for l in difflib.unified_diff(old, new, lineterm="", n=0)
                       if l[:1] in "+-" and not l.startswith(("+++", "---"))]
            with self.subTest(manifest=rel):
                self.assertTrue(all('"version": "' in l for l in changed), changed)

    def test_a_second_run_changes_nothing(self):
        self.run_sync("9.8.7")
        before = {rel: (self.root / rel).read_bytes() for rel in ALL}
        self.run_sync("9.8.7")
        self.assertEqual(before, {rel: (self.root / rel).read_bytes() for rel in ALL})

    def test_a_missing_manifest_fails_and_names_it(self):
        (self.root / smv.JSON_MANIFESTS[2]).unlink()
        r = self.run_sync("9.8.7")
        self.assertEqual(r.returncode, 1)
        self.assertIn(smv.JSON_MANIFESTS[2], r.stderr)

    def test_a_malformed_version_is_a_usage_error(self):
        self.assertEqual(self.run_sync("9.8").returncode, 2)


if __name__ == "__main__":
    unittest.main()
