"""release.yml's resume decision and pages.yml's deploy gate, run against
scratch git histories (#634).

    python tests/test_release_scripts.py -v      (needs bash and git)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shell import BASH, SKIP_REASON  # noqa: E402

BUMP = "chore: bump version to {} [skip ci]"


@unittest.skipUnless(BASH, SKIP_REASON)
class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.origin = root / "origin.git"
        self.work = root / "work"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.work)], check=True)
        self.git("remote", "add", "origin", str(self.origin))
        # The scripts and the path list they read, at the same repo paths.
        shutil.copytree(REPO / ".github" / "scripts", self.work / ".github" / "scripts")
        (self.work / "scripts").mkdir()
        shutil.copy(REPO / "scripts" / "build_plugin_dist.py", self.work / "scripts")
        self.git("add", ".github", "scripts")
        self.commit("chore: tooling")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                              cwd=self.work, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, msg, path=None):
        if path:
            p = self.work / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(msg + "\n", encoding="utf-8")
            self.git("add", path)
        self.git("commit", "-q", "--allow-empty", "-m", msg)
        return self.git("rev-parse", "HEAD")

    def release(self, version):
        """The bot's bump commit, tagged with v<version> and the moved floating tags."""
        sha = self.commit(BUMP.format(version))
        major, minor, _ = version.split(".")
        self.git("tag", f"v{version}")
        for t in (f"v{major}", f"v{major}.{minor}"):
            self.git("tag", "-f", t)
        return sha

    def push(self):
        self.git("push", "-q", "-f", "origin", "main", "--tags")

    def run_script(self, name, *args):
        # CI runners have no git identity; release.yml sets the bot's before the bump.
        env = dict(os.environ, PYTHON=sys.executable, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        r = subprocess.run([BASH, f".github/scripts/{name}", *args], cwd=self.work, env=env,
                           capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr


class Resume(Base):
    def decide(self, new_version):
        code, out, err = self.run_script("release-resume.sh", new_version)
        self.assertEqual(code, 0, err)
        return dict(line.split("=", 1) for line in out.strip().splitlines())

    def test_an_ordinary_push_cuts_a_new_release(self):
        self.release("0.1.0")
        self.commit("feat: more")
        self.push()
        self.assertEqual(self.decide("0.2.0"), {"skip": "false", "version": "0.2.0", "ref": ""})

    def test_a_tagged_version_is_finished_from_its_tag(self):
        self.release("0.1.0")
        self.commit("feat: more")
        self.release("0.2.0")
        self.push()
        self.assertEqual(self.decide("0.2.0"), {"skip": "true", "version": "0.2.0", "ref": "v0.2.0"})

    def test_an_untagged_bump_at_main_is_finished_from_the_bump(self):
        self.release("0.1.0")
        self.commit("feat: more")
        bump = self.commit(BUMP.format("0.2.0"))
        self.push()
        # A re-run recomputes a version past the bump; the bump's own wins.
        self.assertEqual(self.decide("0.2.1"), {"skip": "true", "version": "0.2.0", "ref": bump})

    def test_a_released_bump_at_main_does_not_hold_a_new_release(self):
        self.release("0.1.0")
        self.push()
        self.assertEqual(self.decide("0.1.1")["skip"], "false")

    def test_previous_tag_skips_the_floating_tags_on_the_bump(self):
        first = self.release("0.1.0")
        self.commit("feat: more")
        self.commit("fix: and more")
        head = self.release("0.2.0")
        code, out, err = self.run_script("release-resume.sh", "--prev", "HEAD")
        self.assertEqual(code, 0, err)
        prev = out.strip()
        self.assertTrue(prev, "no previous tag found")
        self.assertEqual(self.git("rev-parse", f"{prev}^{{commit}}"), first)
        self.assertNotEqual(self.git("rev-parse", f"{prev}^{{commit}}"), head)
        self.assertEqual(self.git("rev-list", "--count", f"{prev}..HEAD"), "3")


class PagesGate(Base):
    def deploy(self):
        code, out, err = self.run_script("pages-deploy.sh")
        self.assertEqual(code, 0, out + err)
        last = out.strip().splitlines()[-1]
        self.assertIn(last, ("deploy=true", "deploy=false"))
        return last == "deploy=true", out

    def setUp(self):
        super().setUp()
        self.release("0.1.0")

    def test_docs_only_change_to_unshipped_files_deploys(self):
        self.commit("docs: readme", "README.md")
        deploy, out = self.deploy()
        self.assertTrue(deploy, out)
        self.assertIn("README.md", out)

    def test_release_worthy_subject_leaves_it_to_the_release(self):
        self.commit("feat: example", "examples/x/README.md")
        deploy, out = self.deploy()
        self.assertFalse(deploy, out)
        self.assertIn("Release-worthy", out)

    def test_plugin_content_change_leaves_it_to_the_patch_release(self):
        self.commit("docs: skill wording", "skills/x/SKILL.md")
        deploy, out = self.deploy()
        self.assertFalse(deploy, out)
        self.assertIn("Plugin content changed", out)



class CommitBump(Base):
    def setUp(self):
        super().setUp()
        owned = ["VERSION", "CHANGELOG.md", "CLAUDE.md", "ROADMAP.md"] + subprocess.run(
            [sys.executable, str(REPO / ".github/scripts/sync_manifest_versions.py"), "--list"],
            capture_output=True, text=True, check=True).stdout.split()
        for rel in owned:
            self.commit("chore: seed", rel)
        (self.work / "VERSION").write_text("0.1.0\n", encoding="utf-8")
        self.git("commit", "-q", "-am", "chore: version")
        self.push()

    def bump(self):
        (self.work / "VERSION").write_text("0.2.0\n", encoding="utf-8")
        return self.run_script("commit-bump.sh", "0.2.0")

    def origin_head(self):
        return subprocess.run(["git", "--git-dir", str(self.origin), "log", "-1", "--format=%s", "main"],
                              capture_output=True, text=True, check=True).stdout.strip()

    def hook(self, body):
        h = self.origin / "hooks" / "pre-receive"
        h.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8", newline="\n")
        h.chmod(0o755)

    def test_commits_only_owned_files_and_pushes(self):
        (self.work / "stray.txt").write_text("x\n", encoding="utf-8")
        code, out, err = self.bump()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out.strip().splitlines()[-1], "stale=false")
        self.assertEqual(self.origin_head(), BUMP.format("0.2.0"))
        self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD"), "VERSION")
        warning = out[out.find("does not own"):]
        self.assertIn("stray.txt", warning)
        self.assertNotIn("VERSION", warning, "a staged file was reported as not owned")

    def test_main_moved_before_the_commit_stands_down(self):
        other = Path(self.tmp.name) / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(other)], check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "feat: newer"], cwd=other, check=True)
        subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=other, check=True)
        code, out, err = self.bump()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out.strip().splitlines()[-1], "stale=true")
        self.assertEqual(self.origin_head(), "feat: newer")

    def test_rejected_push_with_main_unmoved_fails(self):
        self.hook("exit 1")
        code, out, err = self.bump()
        self.assertEqual(code, 1, out + err)
        self.assertIn("origin/main has not moved", out + err)

    def test_rejected_push_after_main_moved_stands_down(self):
        root = self.git("rev-list", "--max-parents=0", "HEAD")
        # The ref moves while the push is being refused.
        self.hook(f"env -u GIT_QUARANTINE_PATH git update-ref refs/heads/main {root}\nexit 1")
        code, out, err = self.bump()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out.strip().splitlines()[-1], "stale=true")


if __name__ == "__main__":
    unittest.main()
