"""Tests for tests/_shell.py: which bash the shell-script tests run under (#601).

Run: python tests/test_shell_finder.py -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import find_bash  # noqa: E402


def which_from(table):
    return lambda name: table.get(name)


class FindBash(unittest.TestCase):
    def test_posix_uses_path_bash(self):
        self.assertEqual(find_bash("posix", which_from({"bash": "/usr/bin/bash"})), "/usr/bin/bash")

    def test_windows_never_returns_system32_bash(self):
        wsl = r"C:\WINDOWS\system32\bash.exe"
        self.assertIsNone(find_bash("nt", which_from({"bash": wsl})))
        self.assertIsNone(find_bash("nt", which_from({"bash": "C:/Windows/System32/bash.exe"})))

    def test_windows_prefers_git_bash_next_to_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Git"
            (root / "cmd").mkdir(parents=True)
            (root / "bin").mkdir()
            git = root / "cmd" / "git.exe"
            git.write_bytes(b"")
            bash = root / "bin" / "bash.exe"
            bash.write_bytes(b"")
            got = find_bash("nt", which_from({"git": str(git), "bash": r"C:\WINDOWS\system32\bash.exe"}))
            self.assertEqual(Path(got).resolve(), bash.resolve())

    def test_windows_falls_back_to_a_non_wsl_bash_on_path(self):
        msys = r"C:\msys64\usr\bin\bash.exe"
        self.assertEqual(find_bash("nt", which_from({"bash": msys})), msys)


if __name__ == "__main__":
    unittest.main()
