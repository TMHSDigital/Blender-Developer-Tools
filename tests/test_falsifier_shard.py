"""Tests for tests/check_falsifier_targets.py --shard (the weekly sweep fan-out, #482).

Run: python tests/test_falsifier_shard.py -v
"""
from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_falsifier_targets as cft  # noqa: E402


class ShardTest(unittest.TestCase):
    def test_shards_partition_every_piece_exactly_once(self):
        pieces = [name for name, _r, _s in cft.piece_paths()]
        self.assertGreater(len(pieces), 0)
        for n in (1, 2, 4, 7):
            seen = []
            for k in range(n):
                seen += [p for i, p in enumerate(pieces) if cft.in_shard(i, (k, n))]
            self.assertEqual(sorted(seen), sorted(pieces), f"N={n}")

    def test_no_shard_keeps_everything(self):
        self.assertTrue(all(cft.in_shard(i, None) for i in range(10)))

    def test_parse_shard(self):
        self.assertEqual(cft.parse_shard("0/4"), (0, 4))
        self.assertEqual(cft.parse_shard("3/4"), (3, 4))
        for bad in ("4/4", "-1/4", "1/0", "x", "1/2/3"):
            with self.assertRaises(argparse.ArgumentTypeError, msg=bad):
                cft.parse_shard(bad)


class JudgeTest(unittest.TestCase):
    """A falsifier whose script names it in a message is judged by that text too (#603)."""

    SRC = ('fail("gnomon bite 0.1 (--float-gnomon is the designed fail)", 18)\n'
           'fail("ink lines proud", 18)\n')

    def test_marker_only_when_the_script_names_the_flag(self):
        self.assertEqual(cft.designed_fail_marker(self.SRC, "--float-gnomon"),
                         "--float-gnomon is the designed fail")
        self.assertIsNone(cft.designed_fail_marker(self.SRC, "--float-lines"))

    def test_sibling_check_with_the_same_code_fails(self):
        marker = cft.designed_fail_marker(self.SRC, "--float-gnomon")
        ok, detail = cft.judge(18, 18, "ERROR: ink lines proud\n", marker)
        self.assertFalse(ok)
        self.assertIn("not from the targeted check", detail)
        self.assertIn("ERROR: ink lines proud", detail)

    def test_targeted_check_passes(self):
        marker = cft.designed_fail_marker(self.SRC, "--float-gnomon")
        out = "ERROR: gnomon bite 0.1 (--float-gnomon is the designed fail)\n"
        self.assertEqual(cft.judge(18, 18, out, marker), (True, ""))

    def test_wrong_code_fails_with_or_without_a_marker(self):
        self.assertFalse(cft.judge(18, 17, "", None)[0])
        self.assertFalse(cft.judge(18, "timeout after 900s", "", "x")[0])

    def test_no_marker_is_judged_by_code_alone(self):
        self.assertEqual(cft.judge(18, 18, "", None), (True, ""))


if __name__ == "__main__":
    unittest.main()
