"""Exit-code tests for .github/scripts/release-gate.sh against a stubbed gh.

The gate must fail closed: any gh error, empty output, or unparseable output
blocks the release. Run: python tests/test_release_gate.py -v (needs bash).
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GATE = REPO / ".github" / "scripts" / "release-gate.sh"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402

# Fake gh: behaviour comes from env vars so each test sets one scenario.
#   FAKE_RUN     "<status> <conclusion>" for `gh run list --workflow validate.yml`
#   FAKE_SMOKE   the same for `--workflow blender-smoke.yml`
#   FAKE_CONTENT the same for `--workflow content-smoke.yml`
#   FAKE_PR      PR number for `gh api .../pulls` (empty = direct push)
#   FAKE_FILES   changed files for `gh api .../commits/SHA` or `.../compare/...`
#   FAKE_CHECKS  stdout for `gh pr checks`; FAKE_CHECKS_RC its exit code
#   FAKE_COMMITS the release range, newest first, for the compare call that
#                asks for commits; FAKE_COMMITS_RC its exit code
#   FAKE_EARLIER_SMOKE / FAKE_EARLIER_CONTENT  "<status> <conclusion>" of the
#                run on the commit "old1"; other commits but $SHA have no run
#   FAKE_PARENT  a second commit answered like $SHA (the parent of a bump commit)
FAKE_GH = r"""#!/usr/bin/env bash
[ -n "${FAKE_LOG:-}" ] && echo "$*" >> "$FAKE_LOG"
case "$1 $2" in
  "run list")
    # FAKE_RUN_FLAKY: a file holding how many `run list` calls fail first
    if [ -n "${FAKE_RUN_FLAKY:-}" ]; then
      n=$(cat "$FAKE_RUN_FLAKY" 2>/dev/null || echo 0)
      if [ "$n" -gt 0 ]; then
        echo $((n - 1)) > "$FAKE_RUN_FLAKY"
        echo "HTTP 502: Bad Gateway" >&2
        exit 1
      fi
    fi
    # the gate asks for status alone when it probes an earlier commit
    earlier="none none"
    case " $* " in
      *" --commit ${SHA} "*|*" --commit ${FAKE_PARENT:-no-parent} "*) earlier="" ;;
      *" --commit old1 "*)
        case " $* " in
          *" blender-smoke.yml "*) earlier="${FAKE_EARLIER_SMOKE:-none none}" ;;
          *" content-smoke.yml "*) earlier="${FAKE_EARLIER_CONTENT:-none none}" ;;
        esac ;;
    esac
    if [ -n "$earlier" ]; then
      case " $* " in
        *" status,conclusion "*) echo "$earlier" ;;
        *) echo "${earlier%% *}" ;;
      esac
      exit 0
    fi
    case " $* " in
      *" blender-smoke.yml "*) echo "${FAKE_SMOKE:-completed success}" ;;
      *" content-smoke.yml "*) echo "${FAKE_CONTENT:-completed success}" ;;
      *) echo "${FAKE_RUN:-completed success}" ;;
    esac ;;
  "api "*/pulls) echo "${FAKE_PR:-}" ;;
  "api "*)
    case "$*" in
      *".commits[].sha"*) printf '%b\n' "${FAKE_COMMITS:-}"; exit "${FAKE_COMMITS_RC:-0}" ;;
    esac
    printf '%b\n' "${FAKE_FILES:-examples/a/a.py}" ;;
  "pr checks") printf '%s' "${FAKE_CHECKS:-}"; exit "${FAKE_CHECKS_RC:-0}" ;;
  *) echo "unexpected gh $*" >&2; exit 99 ;;
esac
"""


@unittest.skipIf(BASH is None, SKIP_REASON)
class ReleaseGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        gh = Path(self.tmp.name) / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8", newline="\n")
        gh.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def gate(self, cwd=None, **env):
        full = dict(os.environ)
        full.update(
            PATH=self.tmp.name + os.pathsep + full.get("PATH", ""),
            GITHUB_REPOSITORY="o/r",
            SHA="abc123",
            GATE_TIMEOUT="0",
            GATE_POLL="0",
        )
        full.update(env)
        proc = subprocess.run(
            [BASH, GATE.as_posix()], env=full, capture_output=True, text=True, cwd=cwd
        )
        return proc.returncode, proc.stdout + proc.stderr

    def test_direct_push_with_green_validate_and_smoke_passes(self):
        code, out = self.gate(FAKE_PR="")
        self.assertEqual(code, 0, out)
        self.assertIn("Blender Smoke: success", out)

    def test_direct_push_with_red_smoke_blocks(self):
        code, out = self.gate(FAKE_PR="", FAKE_SMOKE="completed failure")
        self.assertEqual(code, 1)
        self.assertIn("Blender Smoke concluded 'failure'", out)

    def test_direct_push_with_no_smoke_run_times_out(self):
        code, out = self.gate(FAKE_PR="", FAKE_SMOKE="none none", SMOKE_TIMEOUT="0")
        self.assertEqual(code, 1)
        self.assertIn("Blender Smoke did not finish", out)

    def test_skill_only_direct_push_waits_for_content_smoke(self):
        # #447: SKILL.md is smoke-ignored ("**.md") but its tagged blocks run
        # in content-smoke.yml, which the gate must wait for.
        files = r"skills/vse-python/SKILL.md"
        code, out = self.gate(FAKE_PR="", FAKE_SMOKE="none none", FAKE_FILES=files)
        self.assertEqual(code, 0, out)
        self.assertIn("Content Smoke: success", out)
        code, out = self.gate(FAKE_PR="", FAKE_SMOKE="none none", FAKE_FILES=files,
                              FAKE_CONTENT="completed failure")
        self.assertEqual(code, 1)
        self.assertIn("Content Smoke concluded 'failure'", out)

    def test_example_only_direct_push_skips_content_smoke(self):
        code, out = self.gate(FAKE_PR="", FAKE_CONTENT="none none", CONTENT_TIMEOUT="0")
        self.assertEqual(code, 0, out)
        self.assertNotIn("Content Smoke", out)

    def test_docs_only_direct_push_skips_smoke(self):
        code, out = self.gate(
            FAKE_PR="", FAKE_SMOKE="none none", FAKE_FILES=r"README.md\ndocs/gallery/x.html"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("only smoke-ignored paths", out)

    def test_docs_only_push_over_red_earlier_smoke_blocks(self):
        # #546: the release ships everything since the last tag. A docs-only
        # push has no smoke run, so the newest run in the range decides.
        docs = dict(FAKE_PR="", FAKE_SMOKE="none none", FAKE_CONTENT="none none",
                    FAKE_FILES=r"README.md", RANGE_BASE="v1.0.0",
                    FAKE_COMMITS=r"abc123\nold2\nold1\nold0")
        code, out = self.gate(**docs, FAKE_EARLIER_SMOKE="completed failure")
        self.assertEqual(code, 1, out)
        self.assertIn("Blender Smoke (earlier push, unreleased) concluded 'failure' for old1", out)
        code, out = self.gate(**docs, FAKE_EARLIER_SMOKE="completed success")
        self.assertEqual(code, 0, out)
        self.assertIn("Blender Smoke (earlier push, unreleased): success", out)
        # still running when the gate looks: wait, then give up
        code, out = self.gate(**docs, FAKE_EARLIER_SMOKE="in_progress none", SMOKE_TIMEOUT="0")
        self.assertEqual(code, 1, out)
        self.assertIn("did not finish for old1", out)

    def test_docs_only_push_over_red_earlier_content_smoke_blocks(self):
        docs = dict(FAKE_PR="", FAKE_SMOKE="none none", FAKE_CONTENT="none none",
                    FAKE_FILES=r"README.md", RANGE_BASE="v1.0.0",
                    FAKE_COMMITS=r"abc123\nold2\nold1\nold0")
        code, out = self.gate(**docs, FAKE_EARLIER_CONTENT="completed failure")
        self.assertEqual(code, 1, out)
        self.assertIn("Content Smoke (earlier push, unreleased) concluded 'failure' for old1", out)
        code, out = self.gate(**docs, FAKE_EARLIER_CONTENT="completed success")
        self.assertEqual(code, 0, out)

    def test_docs_only_push_with_no_earlier_runs_passes(self):
        code, out = self.gate(FAKE_PR="", FAKE_SMOKE="none none", FAKE_CONTENT="none none",
                              FAKE_FILES=r"README.md", RANGE_BASE="v1.0.0",
                              FAKE_COMMITS=r"abc123\nold2\nold0")
        self.assertEqual(code, 0, out)
        self.assertIn("Blender Smoke: no earlier run in v1.0.0..abc123", out)

    def test_unreadable_release_range_blocks(self):
        code, out = self.gate(FAKE_PR="", FAKE_SMOKE="none none", FAKE_FILES=r"README.md",
                              RANGE_BASE="v1.0.0", FAKE_COMMITS_RC="1")
        self.assertEqual(code, 1, out)
        self.assertIn("could not list the commits", out)

    def test_code_push_judges_its_own_smoke_not_an_earlier_red_one(self):
        # The head run tested the same tree; a fixed-forward push releases.
        code, out = self.gate(FAKE_PR="", RANGE_BASE="v1.0.0", FAKE_COMMITS=r"abc123\nold1",
                              FAKE_EARLIER_SMOKE="completed failure",
                              FAKE_FILES=r"examples/a/a.py\nskills/x/SKILL.md")
        self.assertEqual(code, 0, out)
        self.assertNotIn("earlier push", out)

    def test_manifest_and_mcp_only_direct_push_skips_smoke(self):
        # #495: a manifest or live-session change runs no Blender code.
        code, out = self.gate(
            FAKE_PR="", FAKE_SMOKE="none none", SMOKE_TIMEOUT="0",
            FAKE_FILES=r".claude-plugin/plugin.json\nlive-session/mcp.json\n.github/ISSUE_TEMPLATE/bug.yml",
        )
        self.assertEqual(code, 0, out)
        self.assertIn("only smoke-ignored paths", out)

    def test_gate_mirrors_smoke_paths(self):
        # release-gate.sh decides "no smoke run to wait for" from its own copy
        # of blender-smoke.yml's positive `paths` filter (#596); the two must
        # not drift. The workflow's "!**.md" is the gate's `*.md) ;;` arm.
        import re
        import yaml
        wf = yaml.safe_load((REPO / ".github" / "workflows" / "blender-smoke.yml")
                            .read_text(encoding="utf-8"))
        on = wf.get("on", wf.get(True))
        body = GATE.read_text(encoding="utf-8").split("smoke_applies() {", 1)[1]
        body = body.split("\n}", 1)[0]
        self.assertIsNotNone(re.search(r"^\s*\*\.md\) ;;", body, re.M), "Markdown exclusion arm missing")
        case = re.search(r"^\s*([^\n]*\|[^\n]*)\) return 0 ;;", body, re.M)
        self.assertIsNotNone(case, "smoke_applies case line not found")
        have = set(case.group(1).split("|"))
        for event in ("push", "pull_request"):
            globs = on[event]["paths"]
            self.assertIn("!**.md", globs, event)
            want = {g.replace("/**", "/*") for g in globs if not g.startswith("!")}
            self.assertEqual(have, want, event)

    def test_rules_tools_and_tests_only_push_skips_smoke(self):
        # #596: none of these run inside Blender Smoke.
        code, out = self.gate(
            FAKE_PR="", FAKE_SMOKE="none none", SMOKE_TIMEOUT="0",
            FAKE_FILES=r"rules/no-bgl.mdc\ntools/bpy_lint.py\ntests/test_bpy_lint.py\npyproject.toml",
        )
        self.assertEqual(code, 0, out)
        self.assertIn("only smoke-ignored paths", out)
        code, out = self.gate(
            FAKE_PR="", FAKE_SMOKE="none none", SMOKE_TIMEOUT="0",
            FAKE_FILES=r"examples/a/README.md\ntests/smoke/run_example.py",
        )
        self.assertEqual(code, 1, out)
        self.assertIn("Blender Smoke did not finish", out)

    def test_gate_mirrors_content_smoke_paths(self):
        # content_smoke_applies is release-gate.sh's copy of content-smoke.yml's
        # positive `paths` filter; a path added to one must reach the other (#537).
        import re
        import yaml
        wf = yaml.safe_load((REPO / ".github" / "workflows" / "content-smoke.yml")
                            .read_text(encoding="utf-8"))
        on = wf.get("on", wf.get(True))
        body = GATE.read_text(encoding="utf-8").split("content_smoke_applies() {", 1)[1]
        case = re.search(r"^\s*([^\n]*\|[^\n]*)\) return 0 ;;", body, re.M)
        self.assertIsNotNone(case, "content_smoke_applies case line not found")
        have = set(case.group(1).split("|"))
        for event in ("push", "pull_request"):
            want = {g.replace("/**", "/*") for g in on[event]["paths"]}
            self.assertEqual(have, want, event)

    def test_content_smoke_paths_cover_the_runner_imports(self):
        # #617: run_content.py imports protocol.py, which was not in the filter.
        import re
        import yaml
        smoke = REPO / "tests" / "smoke"
        local = {m for m in re.findall(r"^from (\w+) import", (smoke / "run_content.py")
                                       .read_text(encoding="utf-8"), re.M)
                 if (smoke / f"{m}.py").is_file()}
        self.assertTrue(local)
        wf = yaml.safe_load((REPO / ".github" / "workflows" / "content-smoke.yml")
                            .read_text(encoding="utf-8"))
        paths = (wf.get("on", wf.get(True)))["push"]["paths"]
        for m in sorted(local):
            self.assertIn(f"tests/smoke/{m}.py", paths)

    def test_truncated_file_list_waits_for_smoke(self):
        # 300 docs paths is the API's cap: a code change may sort after them.
        many = r"\n".join(f"docs/gallery/p{i:03d}.html" for i in range(300))
        code, out = self.gate(FAKE_PR="", FAKE_SMOKE="none none", SMOKE_TIMEOUT="0",
                              FAKE_FILES=many)
        self.assertEqual(code, 1)
        self.assertIn("Blender Smoke did not finish", out)

    def test_299_docs_files_still_skip_smoke(self):
        many = r"\n".join(f"docs/gallery/p{i:03d}.html" for i in range(299))
        code, out = self.gate(FAKE_PR="", FAKE_SMOKE="none none", FAKE_FILES=many)
        self.assertEqual(code, 0, out)
        self.assertIn("only smoke-ignored paths", out)

    def _big_push(self, *extra):
        """A repo whose head changes 310 docs pages plus `extra`; returns
        (dir, before, head, the first 300 paths, which is all the API lists)."""
        d = Path(self.tmp.name) / "big"
        d.mkdir()

        def git(*a):
            return subprocess.run(["git", *a], cwd=d, check=True, capture_output=True,
                                  text=True, encoding="utf-8").stdout.strip()

        def commit(msg):
            git("add", "-A")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                "--allow-empty", "-m", msg)
            return git("rev-parse", "HEAD")
        git("init", "-q")
        before = commit("feat: something")
        paths = sorted([f"docs/gallery/p{i:03d}.html" for i in range(310)] + list(extra))
        for p in paths:
            (d / p).parent.mkdir(parents=True, exist_ok=True)
            (d / p).write_text(p, encoding="utf-8")
        head = commit("fix: a big push")
        return d, before, head, r"\n".join(paths[:300])

    def test_big_push_reads_the_full_list_from_git(self):
        # The API stops at 300 files, so a 329-file push of examples waited 45
        # minutes for a Content Smoke run that never starts, then failed.
        d, before, head, listed = self._big_push("examples/a/a.py")
        code, out = self.gate(cwd=d, SHA=head, BEFORE=before, FAKE_PR="", FAKE_FILES=listed,
                              FAKE_CONTENT="none none", CONTENT_TIMEOUT="0")
        self.assertEqual(code, 0, out)
        self.assertIn("Blender Smoke: success", out)
        self.assertNotIn("Content Smoke status", out)

    def test_big_push_without_before_reads_the_head_commit(self):
        # a workflow_dispatch has no BEFORE
        d, _, head, listed = self._big_push("examples/a/a.py")
        code, out = self.gate(cwd=d, SHA=head, FAKE_PR="", FAKE_FILES=listed,
                              FAKE_CONTENT="none none", CONTENT_TIMEOUT="0")
        self.assertEqual(code, 0, out)

    def test_big_push_still_waits_for_code_past_the_api_cap(self):
        # Every one of these sorts after the 300 docs pages the API lists. The
        # accented name must not be hidden by git's path quoting.
        d, before, head, listed = self._big_push("showcase/caf\u00e9/a.py")
        self.assertNotIn("showcase", listed)
        code, out = self.gate(cwd=d, SHA=head, BEFORE=before, FAKE_PR="", FAKE_FILES=listed,
                              FAKE_SMOKE="none none", SMOKE_TIMEOUT="0")
        self.assertEqual(code, 1, out)
        self.assertIn("Blender Smoke did not finish", out)

    def test_big_push_still_waits_for_content_smoke_past_the_cap(self):
        d, before, head, listed = self._big_push("skills/x/SKILL.md")
        self.assertNotIn("skills", listed)
        code, out = self.gate(cwd=d, SHA=head, BEFORE=before, FAKE_PR="", FAKE_FILES=listed,
                              FAKE_CONTENT="completed failure")
        self.assertEqual(code, 1, out)
        self.assertIn("Content Smoke concluded 'failure'", out)

    def test_big_push_with_unknown_before_waits(self):
        # git cannot diff a commit it does not have: wait, never skip.
        d, _, head, listed = self._big_push()
        code, out = self.gate(cwd=d, SHA=head, BEFORE="1" * 40, FAKE_PR="", FAKE_FILES=listed,
                              FAKE_SMOKE="none none", SMOKE_TIMEOUT="0")
        self.assertEqual(code, 1, out)
        self.assertIn("Blender Smoke did not finish", out)

    def flaky(self, failures: int) -> str:
        path = Path(self.tmp.name) / "flaky"
        path.write_text(str(failures), encoding="utf-8")
        return str(path)

    def test_transient_gh_errors_are_retried(self):
        # #617: one failed `gh run list` used to end the gate with no message.
        code, out = self.gate(FAKE_PR="", FAKE_RUN_FLAKY=self.flaky(2), GH_RETRY_DELAY="0")
        self.assertEqual(code, 0, out)
        self.assertIn("Validate: success", out)

    def test_persistent_gh_errors_fail_closed_with_a_message(self):
        code, out = self.gate(FAKE_PR="", FAKE_RUN_FLAKY=self.flaky(99), GH_RETRY_DELAY="0")
        self.assertEqual(code, 1, out)
        self.assertIn("gh run list failed 4 times; not releasing", out)

    def _history(self, subject):
        """A two-commit repo whose head has `subject`; returns (dir, head, parent)."""
        d = Path(self.tmp.name) / "repo"
        d.mkdir()

        def git(*a):
            return subprocess.run(["git", *a], cwd=d, check=True, capture_output=True,
                                  text=True).stdout.strip()
        git("init", "-q")
        for msg in ("feat: something", subject):
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                "--allow-empty", "-m", msg)
        return d, git("rev-parse", "HEAD"), git("rev-parse", "HEAD~1")

    def test_bump_commit_gates_on_its_parent(self):
        # #547: GitHub runs nothing on the bot's [skip ci] bump, so a dispatch
        # on it waited out the timeout; its parent carries the CI evidence.
        d, head, parent = self._history("chore: bump version to 0.163.0 [skip ci]")
        code, out = self.gate(cwd=d, SHA=head, FAKE_PARENT=parent,
                              FAKE_FILES="docs/x.md")
        self.assertEqual(code, 0, out)
        self.assertIn(f"gating on its parent {parent}", out)

    def test_other_commits_are_gated_as_given(self):
        d, head, parent = self._history("fix: a real change")
        code, out = self.gate(cwd=d, SHA=head, FAKE_PARENT=parent, FAKE_FILES="docs/x.md")
        self.assertEqual(code, 0, out)
        self.assertNotIn("gating on its parent", out)

    def test_changed_files_are_listed_once(self):
        # #575: smoke_applies and content_smoke_applies each fetched the list.
        log = Path(self.tmp.name) / "calls.log"
        code, out = self.gate(FAKE_FILES="docs/a.md\\nREADME.md", FAKE_LOG=str(log))
        self.assertEqual(code, 0, out)
        listings = [c for c in log.read_text().splitlines()
                    if c.startswith("api repos/o/r/commits/abc123") and "filename" in c]
        self.assertEqual(len(listings), 1, listings)

    def test_red_validate_blocks(self):
        code, out = self.gate(FAKE_RUN="completed failure")
        self.assertEqual(code, 1)
        self.assertIn("Validate concluded 'failure'", out)

    def test_all_checks_green_passes(self):
        code, out = self.gate(FAKE_PR="7", FAKE_CHECKS="3:")
        self.assertEqual(code, 0, out)
        self.assertIn("3 checks passed", out)

    def test_pr_merge_over_red_earlier_smoke_blocks(self):
        # #592: a PR merge releases the whole range too. Its own checks say
        # nothing about an earlier direct push whose smoke run went red.
        pr = dict(FAKE_PR="7", FAKE_CHECKS="3:", RANGE_BASE="v1.0.0",
                  FAKE_COMMITS=r"abc123\nold2\nold1\nold0")
        code, out = self.gate(**pr, FAKE_EARLIER_SMOKE="completed failure")
        self.assertEqual(code, 1, out)
        self.assertIn("Blender Smoke (earlier push, unreleased) concluded 'failure' for old1", out)
        code, out = self.gate(**pr, FAKE_EARLIER_CONTENT="completed failure")
        self.assertEqual(code, 1, out)
        self.assertIn("Content Smoke (earlier push, unreleased) concluded 'failure' for old1", out)
        code, out = self.gate(**pr, FAKE_EARLIER_SMOKE="completed success",
                              FAKE_EARLIER_CONTENT="completed success")
        self.assertEqual(code, 0, out)
        self.assertIn("3 checks passed", out)

    def test_failing_check_blocks(self):
        code, out = self.gate(FAKE_PR="7", FAKE_CHECKS="3:smoke=fail", FAKE_CHECKS_RC="1")
        self.assertEqual(code, 1)
        self.assertIn("smoke=fail", out)

    def test_gh_error_with_no_output_blocks(self):
        code, out = self.gate(FAKE_PR="7", FAKE_CHECKS="", FAKE_CHECKS_RC="1")
        self.assertEqual(code, 1)
        self.assertIn("could not read checks", out)

    def test_garbage_output_blocks(self):
        code, _ = self.gate(FAKE_PR="7", FAKE_CHECKS="HTTP 502 Bad Gateway")
        self.assertEqual(code, 1)

    def test_zero_checks_blocks(self):
        self.assertEqual(self.gate(FAKE_PR="7", FAKE_CHECKS="0:")[0], 1)


if __name__ == "__main__":
    unittest.main()
