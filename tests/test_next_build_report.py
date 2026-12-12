"""Tests for .github/scripts/next_build_report.py: reads blender-next smoke
results as data and calls gh with arguments.

    python tests/test_next_build_report.py -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".github" / "scripts" / "next_build_report.py"

# A stand-in gh: logs its argv as one JSON line; "issue list" answers 42 for
# the 5.3 series and nothing otherwise.
FAKE_GH = r'''
import json, os, sys
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\n")
if sys.argv[1:3] == ["issue", "list"] and "5.3" in " ".join(sys.argv):
    print("42")
'''


class Report(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.log = self.root / "gh.log"
        gh = self.root / "fake_gh.py"
        gh.write_text(FAKE_GH, encoding="utf-8")
        self.gh_cmd = json.dumps([sys.executable, str(gh)])

    def tearDown(self):
        self.tmp.cleanup()

    def result(self, name, meta, rows):
        d = self.root / "results" / name
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        (d / "status.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def run_report(self):
        env = dict(os.environ, GH_CMD=self.gh_cmd, GH_LOG=str(self.log), RUN_URL="https://run/1")
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.root / "results")],
                           capture_output=True, text=True, env=env)
        calls = [json.loads(l) for l in self.log.read_text(encoding="utf-8").splitlines()] \
            if self.log.exists() else []
        return r, calls

    def test_failing_build_opens_an_issue_and_green_build_closes_one(self):
        self.result("next-5.4.0-alpha", {"VERSION": "5.4.0", "RISK": "alpha", "SERIES": "5.4",
                                         "OUTCOME": "success"},
                    [{"name": "timers", "status": "FAIL", "falsifier": True, "detail": "exit 3"}])
        self.result("next-5.3.2-candidate", {"VERSION": "5.3.2", "RISK": "candidate",
                                             "SERIES": "5.3", "OUTCOME": "success"},
                    [{"name": "a", "status": "PASS"}])
        r, calls = self.run_report()
        self.assertEqual(r.returncode, 0, r.stderr)
        verbs = [c[:2] for c in calls]
        self.assertIn(["issue", "close"], verbs)
        create = next(c for c in calls if c[:2] == ["issue", "create"])
        self.assertIn("Blender 5.4 compatibility (daily builds)", create)
        self.assertTrue(any("`timers` (falsifier): exit 3" in a for a in create))

    def test_a_malformed_field_skips_the_result_without_calling_gh(self):
        for name, bad in (("risk", {"RISK": "alpha beta"}), ("series", {"SERIES": "5.4 x"}),
                          ("version", {"VERSION": "5"})):
            with self.subTest(field=name):
                meta = {"VERSION": "5.4.0", "RISK": "alpha", "SERIES": "5.4", "OUTCOME": "failure"}
                meta.update(bad)
                self.result(f"next-{name}", meta, [{"name": "x", "status": "FAIL"}])
        (self.root / "results" / "next-notjson").mkdir()
        (self.root / "results" / "next-notjson" / "meta.json").write_text("VERSION=5.4.0\n")
        r, calls = self.run_report()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(calls, [])
        self.assertEqual(r.stdout.count("malformed; skipped"), 4, r.stdout)


if __name__ == "__main__":
    unittest.main()
