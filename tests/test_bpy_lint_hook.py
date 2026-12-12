"""Tests for the plugin's PostToolUse lint hook (hooks/hooks.json, tools/bpy_lint_hook.py, #609).

Run: python tests/test_bpy_lint_hook.py -v
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "scripts"))
import bpy_lint_hook as hook  # noqa: E402
import build_plugin_dist  # noqa: E402


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"BDT_LINT_HOOK": ""})
        env.start()
        self.addCleanup(env.stop)

    def file(self, name, text):
        path = Path(self.tmp.name, name)
        path.write_text(text, encoding="utf-8")
        return {"tool_name": "Write", "tool_input": {"file_path": str(path)}}

    def test_blender_file_with_findings(self):
        text = hook.feedback(self.file("a.py", "import bpy\nimport bgl\n"))
        self.assertIn("bpy_lint found 1 Blender API issue(s)", text)
        self.assertIn("no-bgl", text)
        self.assertIn("gpu-drawing-and-overlays", text)

    def test_quiet_cases(self):
        self.assertIsNone(hook.feedback(self.file("clean.py", "import bpy\nx = 1\n")))
        self.assertIsNone(hook.feedback(self.file("plain.py", "import bgl\n")))  # not Blender code
        self.assertIsNone(hook.feedback(self.file("notes.md", "import bpy\nimport bgl\n")))
        self.assertIsNone(hook.feedback({"tool_input": {"file_path": "/no/such/file.py"}}))
        self.assertIsNone(hook.feedback({}))
        self.assertIsNone(hook.feedback(self.file("broken.py", "import bpy\ndef (:\n")))

    def test_reads_the_manifest_minimum_like_the_cli(self):
        """A 5.0+ add-on gets no version-branch findings, from the hook or
        the CLI (#637); with no manifest both report them."""
        import bpy_lint
        src = ('import bpy\nbpy.context.scene.render.engine = "BLENDER_EEVEE"\n'
               'gp = bpy.data.grease_pencils.new("x")\n')
        self.assertIn("branch-grease-pencil-datablocks",
                      hook.feedback(self.file("loose.py", src)) or "")
        Path(self.tmp.name, "blender_manifest.toml").write_text(
            'schema_version = "1.0.0"\nid = "a"\nblender_version_min = "5.0.0"\n',
            encoding="utf-8")
        payload = self.file("addon.py", src)
        self.assertIsNone(hook.feedback(payload))
        path = payload["tool_input"]["file_path"]
        with open(os.devnull, "w") as quiet, mock.patch.object(sys, "stdout", io.StringIO()), \
                mock.patch.object(sys, "stderr", quiet):
            self.assertEqual(bpy_lint.main([path]), 0)

    def test_opt_out(self):
        payload = self.file("a.py", "import bpy\nimport bgl\n")
        with mock.patch.dict(os.environ, {"BDT_LINT_HOOK": "0"}):
            self.assertIsNone(hook.feedback(payload))

    def test_main_prints_post_tool_use_context(self):
        payload = self.file("a.py", "import bpy\nimport bgl\n")
        out = io.StringIO()
        self.assertEqual(hook.main(io.StringIO(json.dumps(payload)), out), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertIn("no-bgl", data["hookSpecificOutput"]["additionalContext"])

    def test_main_ignores_bad_input(self):
        out = io.StringIO()
        self.assertEqual(hook.main(io.StringIO("not json"), out), 0)
        self.assertEqual(out.getvalue(), "")


class WiringTest(unittest.TestCase):
    def test_hooks_json_runs_the_hook_after_write_and_edit(self):
        data = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        entry = data["hooks"]["PostToolUse"][0]
        self.assertEqual(entry["matcher"], "Write|Edit")
        command = entry["hooks"][0]["command"]
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/tools/bpy_lint_hook.py", command)
        self.assertTrue((ROOT / "tools" / "bpy_lint_hook.py").is_file())

    def test_plugin_dist_ships_hooks(self):
        self.assertIn("hooks", build_plugin_dist.DIRS)


if __name__ == "__main__":
    unittest.main()
