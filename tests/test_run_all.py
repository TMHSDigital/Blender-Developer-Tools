"""tests/run_all.py must cover every Validate step the way Validate runs it (#602).

Run: python tests/test_run_all.py -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_all  # noqa: E402


class RunAllParity(unittest.TestCase):
    def test_every_run_step_is_covered(self):
        missing = []
        for step in run_all.workflow_steps():
            run = step.get("run")
            if not run:
                continue
            name = step.get("name", "?")
            if run_all.PY_LINE.search(run) or "<< 'PYEOF'" in run or name in run_all.PORTED_BASH_STEPS:
                continue
            missing.append(name)
        self.assertEqual(missing, [], "Validate steps run_all.py does not run; port them and "
                                      "list them in PORTED_BASH_STEPS")

    def test_ported_step_names_still_exist(self):
        names = {s.get("name") for s in run_all.workflow_steps()}
        stale = [n for n in run_all.PORTED_BASH_STEPS if n not in names]
        self.assertEqual(stale, [], "PORTED_BASH_STEPS names a step validate.yml no longer has")

    def test_workflow_arguments_reach_the_commands(self):
        _, rest = run_all.commands("SITE")
        argv = {name: cmd for name, cmd in rest if isinstance(cmd, list)}
        drift = [c for n, c in argv.items() if n.startswith("check_helper_drift.py")]
        self.assertTrue(drift and "--strict" in drift[0], "check_helper_drift must run --strict")
        links = [c for n, c in argv.items() if n.startswith("check_site_links.py")]
        self.assertTrue(links and links[0][-2:] == ["--root", "SITE"],
                        "check_site_links must read the staged tree")
        self.assertTrue(any(n.startswith("bpy_lint.py snippets templates") for n in argv))

    def test_builders_run_first_not_in_the_pool(self):
        _, rest = run_all.commands("SITE")
        for name, cmd in rest:
            if isinstance(cmd, list):
                self.assertNotIn(Path(cmd[1]).as_posix().split("/scripts/")[-1],
                                 {"build_gallery.py", "site/build_site.py", "site/stage_public.py"}, name)


if __name__ == "__main__":
    unittest.main()
