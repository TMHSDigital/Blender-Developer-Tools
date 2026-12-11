"""Find a bash that can run the repo's .github/scripts/*.sh under test.

On Windows `shutil.which("bash")` walks PATH, where C:\\Windows\\System32
(WSL's bash.exe) comes before Git for Windows, so the shell-script tests ran
under WSL and failed (#601). Prefer the bash that ships with Git for Windows,
found next to git.exe, and never return the System32 one: a test that cannot
find a usable bash skips with a reason instead of failing.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path


def _git_bash(which) -> str | None:
    git = which("git")
    if not git:
        return None
    here = Path(git).resolve().parent  # ...\Git\cmd, ...\Git\bin or ...\Git\mingw64\bin
    for root in (here.parent, here.parent.parent):
        # usr\bin\bash.exe, not the bin\bash.exe wrapper: the wrapper puts
        # /mingw64/bin and /usr/bin ahead of the caller's PATH, so a test's
        # stub `gh` or `curl` would lose to the real one.
        for cand in (root / "usr" / "bin" / "bash.exe", root / "bin" / "bash.exe"):
            if cand.is_file():
                return str(cand)
    return None


def find_bash(os_name: str = os.name, which=shutil.which) -> str | None:
    if os_name != "nt":
        return which("bash")
    found = _git_bash(which)
    if found:
        return found
    bash = which("bash")
    if bash and "system32" not in bash.lower().replace("/", "\\"):
        return bash
    return None


BASH = find_bash()

# Git's usr\bin\bash.exe sees only the caller's PATH, where System32's sort.exe
# and curl.exe come before the coreutils the scripts need. Put bash's own
# directory first for this (test) process; tests still prepend their stubs.
if os.name == "nt" and BASH:
    _bin = str(Path(BASH).parent)
    if not os.environ.get("PATH", "").lower().startswith(_bin.lower()):
        os.environ["PATH"] = _bin + os.pathsep + os.environ.get("PATH", "")
SKIP_REASON = "no usable bash (on Windows install Git for Windows; WSL bash is not used)"
