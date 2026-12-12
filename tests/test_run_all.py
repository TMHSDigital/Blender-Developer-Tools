"""tests/run_all.py must cover every Validate step the way Validate runs it (#602).

Run: python tests/test_run_all.py -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_all  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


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

    def test_every_test_file_runs_in_some_workflow(self):
        # #575: run_all.py finds tests by glob, workflows name each script, and
        # nothing checked a new test file was added to a workflow.
        import yaml
        runs = []
        for wf in sorted((REPO / ".github" / "workflows").glob("*.yml")):
            data = yaml.safe_load(wf.read_text(encoding="utf-8"))
            for job in (data.get("jobs") or {}).values():
                runs += [st.get("run", "") for st in job.get("steps", [])]
        text = "\n".join(runs)
        tests = sorted(p.name for p in (REPO / "tests").glob("*.py")
                       if p.name.startswith(("check_", "test_")))
        missing = [t for t in tests if f"tests/{t}" not in text]
        self.assertEqual(missing, [], "no workflow runs these; add a step (validate.yml)")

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
        lint = [c for n, c in argv.items() if n.startswith("bpy_lint.py")]
        self.assertTrue(lint and {"skills", "rules", "snippets", "templates"} <= set(lint[0]),
                        "bpy_lint must lint the skills' and rules' Markdown too (#568)")

    def test_builders_run_first_not_in_the_pool(self):
        _, rest = run_all.commands("SITE")
        for name, cmd in rest:
            if isinstance(cmd, list):
                self.assertNotIn(Path(cmd[1]).as_posix().split("/scripts/")[-1],
                                 {"build_gallery.py", "site/build_site.py", "site/stage_public.py"}, name)


if __name__ == "__main__":
    unittest.main()
