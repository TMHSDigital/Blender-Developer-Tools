"""Regression test for the 'cleanup on exit' worked example in
skills/drivers-and-app-handlers/SKILL.md (#589).

Extracts the block, runs it against stub bpy modules, and checks:
- 4.5-shaped handlers (no exit_pre): register/unregister do not raise and the
  atexit fallback is used;
- 5.x-shaped handlers (exit_pre present): the handler runs without NameError
  even when no log handle was ever bound.

Run: python tests/test_exit_pre_example.py -v
"""
from __future__ import annotations

import atexit
import re
import sys
import types
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skills" / "drivers-and-app-handlers" / "SKILL.md"


def extract_block():
    text = SKILL.read_text(encoding="utf-8")
    start = text.index("### Worked example: cleanup on exit")
    m = re.search(r"```python\n(.*?)```", text[start:], re.S)
    assert m, "worked example python block not found"
    return m.group(1)


def make_bpy(with_exit_pre):
    handlers = types.SimpleNamespace(save_pre=[])
    if with_exit_pre:
        handlers.exit_pre = []
    bpy = types.ModuleType("bpy")
    bpy.app = types.SimpleNamespace(handlers=handlers)
    handlers_mod = types.ModuleType("bpy.app.handlers")
    handlers_mod.persistent = lambda f: f
    return bpy, handlers_mod


class ExitPreExample(unittest.TestCase):
    def load(self, with_exit_pre):
        bpy, handlers_mod = make_bpy(with_exit_pre)
        saved = {k: sys.modules.get(k) for k in ("bpy", "bpy.app.handlers")}
        sys.modules["bpy"] = bpy
        sys.modules["bpy.app.handlers"] = handlers_mod
        self.addCleanup(self._restore, saved)
        ns = {"__name__": "exit_pre_example"}
        exec(compile(extract_block(), "SKILL.md:exit_pre", "exec"), ns)
        return ns, bpy

    def _restore(self, saved):
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def test_exit_pre_path_registers_and_handler_runs(self):
        ns, bpy = self.load(with_exit_pre=True)
        ns["register"]()
        self.assertIn(ns["cleanup_on_exit"], bpy.app.handlers.exit_pre)
        ns["cleanup_on_exit"](None)  # must not raise NameError with no log handle
        ns["unregister"]()
        self.assertNotIn(ns["cleanup_on_exit"], bpy.app.handlers.exit_pre)

    def test_4_5_path_uses_atexit_fallback(self):
        ns, bpy = self.load(with_exit_pre=False)
        calls = []
        orig_reg, orig_unreg = atexit.register, atexit.unregister
        atexit.register = lambda f, *a, **k: calls.append(("reg", f))
        atexit.unregister = lambda f: calls.append(("unreg", f))
        self.addCleanup(setattr, atexit, "register", orig_reg)
        self.addCleanup(setattr, atexit, "unregister", orig_unreg)
        ns["register"]()
        ns["unregister"]()
        self.assertEqual(calls, [("reg", ns["cleanup_on_exit"]), ("unreg", ns["cleanup_on_exit"])])
        ns["cleanup_on_exit"]()  # handler is callable with no arguments too


if __name__ == "__main__":
    unittest.main()
