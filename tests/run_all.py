#!/usr/bin/env python3
"""Run every Validate check locally in one command (#364). No Blender needed.

    uv sync                            # pins from pyproject.toml + uv.lock
    uv run python tests/run_all.py     # all checks, summary at the end
    python tests/run_all.py -k gallery # only checks whose name contains "gallery"
    python tests/run_all.py -j 1       # one at a time (default: one per CPU)

It runs what .github/workflows/validate.yml runs, the way it runs it (#602):
every tests/check_*.py with the arguments Validate passes (read from the
workflow, so `--strict` and `--root _site` cannot drift), check_site_links on
a tree staged by scripts/site/stage_public.py, tools/bpy_lint.py, every
tests/test_*.py and the smoke-harness tests, the generator --check modes, the
Python heredoc checks that live inline in the workflow, and Python ports of
its few bash-only steps (py_compile of snippets and templates, the action SHA
pin, the CLAUDE.md routing-block check, the VERSION format).
tests/test_run_all.py fails when the workflow gains a step this script does
not cover. It does not run Blender, `gh`, or network checks. Exit 0 only if
everything passed.
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "validate.yml"

# Checks that install from the network (uv + the upstream MCP server); they
# have their own workflow (mcp-server.yml) and stay out of the offline run.
NEEDS_NETWORK = {"check_mcp_server.py"}

# Builders Validate runs before the checks that read their output; run_all runs
# them first, in order (the `first` list below), never in the parallel pool.
RUN_FIRST = {"scripts/build_gallery.py", "scripts/site/build_site.py", "scripts/site/stage_public.py"}

# Validate `run:` steps that are not a python invocation or a PYEOF heredoc,
# keyed by step name, with the Python port that run_all uses instead. A new
# bash-only step makes tests/test_run_all.py fail until it is listed here.
PORTED_BASH_STEPS = {
    "Check referenced paths exist": "PATHS_EXIST",
    "Validate VERSION file": "VERSION_FORMAT",
    "Validate snippet Python syntax": "PY_COMPILE",
    "Validate template Python syntax": "PY_COMPILE",
    "Check every workflow action is pinned to a full commit SHA": "SHA_PINS",
    "Check CLAUDE.md carries no personal plugin routing block": "ROUTING_BLOCK",
    # Covered by their own entries below (generators, site build, installs).
    "Check committed gallery matches its generator": "GALLERY_DRIFT",
    "Install locked dev dependencies (pyproject.toml + uv.lock)": None,
    "Install locked site dependencies (pyproject.toml + uv.lock)": None,
    "Install locked dev dependencies (the release-gate mirror test reads YAML)": None,
    "Install Python 3.9 with uv and put it first on PATH": None,
}


def workflow_steps() -> list[dict]:
    import yaml

    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return [s for job in wf["jobs"].values() for s in job.get("steps", [])]


def inline_checks() -> list[tuple[str, str]]:
    """(name, python source) for each `python3 << 'PYEOF'` step in validate.yml."""
    out = []
    for step in workflow_steps():
        run = step.get("run") or ""
        if "<< 'PYEOF'" in run:
            body = run.split("<< 'PYEOF'\n", 1)[1].rsplit("PYEOF", 1)[0]
            out.append((f"validate.yml: {step.get('name', '?')}", textwrap.dedent(body)))
    return out


PY_LINE = re.compile(r"^\s*python3?\s+((?:tests|tools|scripts)/\S+\.py)(.*)$", re.M)


def workflow_invocations() -> list[tuple[str, list[str]]]:
    """(script path, args) for every `python3 <repo script> ...` line in validate.yml."""
    out = []
    for step in workflow_steps():
        for m in PY_LINE.finditer(step.get("run") or ""):
            out.append((m.group(1), shlex.split(m.group(2))))
    return out


GALLERY_DRIFT = """
import subprocess, sys
subprocess.run([sys.executable, "scripts/build_gallery.py"], check=True, capture_output=True)
diff = subprocess.run(["git", "status", "--porcelain", "docs/gallery"], capture_output=True, text=True).stdout
if diff.strip():
    sys.exit("docs/gallery/ is stale; commit the regenerated pages: " + diff)
"""

# check_site_links reads the built landing page, which is not committed.
SITE_BUILD = """
import subprocess, sys
subprocess.run([sys.executable, "scripts/site/build_site.py", "--repo-root", ".", "--out", "docs"],
               check=True)
"""

PY_COMPILE = """
import py_compile, sys
from pathlib import Path
bad = []
for p in [*sorted(Path("snippets").glob("*.py")), *sorted(Path("templates").rglob("*.py"))]:
    try:
        py_compile.compile(str(p), doraise=True, cfile=None)
    except py_compile.PyCompileError as e:
        bad.append(f"{p}: {e.msg}")
sys.exit("\\n".join(bad) if bad else 0)
"""

SHA_PINS = r"""
import re, sys
from pathlib import Path
files = [*Path(".github/workflows").glob("*.yml"), *Path("templates").glob("*/.github/workflows/*.yml")]
bad = []
for f in files:
    for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
        if re.match(r"^\s*(-\s+)?uses:\s+[^./ ]", line) and not re.search(r"uses:\s+\S+@[0-9a-f]{40}(\s|$)", line):
            bad.append(f"{f}:{n}: {line.strip()}")
        if re.match(r"^\s*meta-repo-ref:", line) and not re.search(r"meta-repo-ref:\s+[0-9a-f]{40}(\s|$)", line):
            bad.append(f"{f}:{n}: {line.strip()}")
sys.exit("pin to a full commit SHA:\n" + "\n".join(bad) if bad else 0)
"""

ROUTING_BLOCK = r"""
import re, sys
text = open("CLAUDE.md", encoding="utf-8").read()
pat = r"context-mode|MANDATORY routing rules|ctx_(execute|batch_execute|search|fetch_and_index)"
sys.exit("CLAUDE.md contains a personal plugin routing block (see #288)" if re.search(pat, text) else 0)
"""

PATHS_EXIST = """
import os, sys
need = ["skills", "rules", "templates", "snippets"]
missing = [d for d in need if not os.path.isdir(d)] + [f for f in ("VERSION", "LICENSE") if not os.path.isfile(f)]
sys.exit("missing: " + ", ".join(missing) if missing else 0)
"""

VERSION_FORMAT = """
import re, sys
v = open("VERSION", encoding="utf-8").read().strip()
sys.exit(0 if re.fullmatch(r"[0-9]+\\.[0-9]+\\.[0-9]+", v) else f"VERSION '{v}' is not X.Y.Z")
"""

PORTS = {"PY_COMPILE": PY_COMPILE, "SHA_PINS": SHA_PINS, "ROUTING_BLOCK": ROUTING_BLOCK,
         "PATHS_EXIST": PATHS_EXIST, "VERSION_FORMAT": VERSION_FORMAT}


def stage_site(dest: str) -> str:
    """Stage docs/ the way validate-site does; return the staged root."""
    return f"""
import subprocess, sys
subprocess.run([sys.executable, "scripts/site/stage_public.py", "--src", "docs", "--out", {dest!r}],
               check=True)
"""


def commands(site_dir: str) -> tuple[list, list]:
    """(first, rest): `first` runs in order before anything else, `rest` in parallel."""
    py = sys.executable
    first = [
        ("build landing page (for check_site_links)", SITE_BUILD),
        ("committed gallery matches its generator", GALLERY_DRIFT),
        ("stage the public site (as validate-site does)", stage_site(site_dir)),
    ]
    rest: list[tuple[str, list[str] | str]] = []
    seen = set()
    for script, args in workflow_invocations():
        name = Path(script).name
        if name in NEEDS_NETWORK or script in RUN_FIRST:
            continue
        args = [site_dir if a == "_site" else a for a in args]
        label = " ".join([name, *args]) if args else name
        if label in seen:
            continue
        seen.add(label)
        rest.append((label, [py, str(ROOT / script), *args]))
    covered = {Path(s).name for s, _ in workflow_invocations()}
    for path in sorted((ROOT / "tests").glob("check_*.py")):
        if path.name not in covered and path.name not in NEEDS_NETWORK:
            rest.append((path.name, [py, str(path)]))
    for path in [*sorted((ROOT / "tests").glob("test_*.py")), ROOT / "tests" / "smoke" / "test_harness.py"]:
        if path.name not in covered:
            rest.append((path.name, [py, str(path)]))
    for port in sorted({v for v in PORTED_BASH_STEPS.values() if v in PORTS}):
        rest.append((f"validate.yml (bash step, ported): {port.lower()}", PORTS[port]))
    rest += inline_checks()
    return first, rest


def run(name: str, cmd: list[str] | str) -> tuple[bool, str]:
    tmp = None
    if isinstance(cmd, str):  # inline Python source
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as fh:
            fh.write(cmd)
            tmp = fh.name
        argv = [sys.executable, tmp]
    else:
        argv = cmd
    try:
        proc = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
    finally:
        if tmp:
            os.unlink(tmp)
    ok = proc.returncode == 0
    # unittest reports "OK (skipped=N)": a skip is not a pass, so say so (#601).
    skipped = re.search(r"OK \(skipped=(\d+)\)", proc.stdout + proc.stderr)
    label = ("SKIP" if skipped else "PASS") if ok else "FAIL"
    note = f" ({skipped.group(1)} skipped)" if ok and skipped else ""
    lines = [f"{label}  {name}{note}"]
    if not ok:
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-15:]
        lines += ["      " + line for line in tail]
    return ok, "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-k", default="", help="only run checks whose name contains this")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 1,
                    help="parallel jobs after the site and gallery builds (default: CPUs)")
    args = ap.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="bdt-site-") as site:
        first, rest = commands(os.path.join(site, "_site"))
        rest = [(n, c) for n, c in rest if args.k.lower() in n.lower()]
        needs_site = any("check_site_links" in n for n, _ in rest)
        first = [(n, c) for n, c in first if needs_site or "gallery" in n] if args.k else first
        results = []
        for n, c in first:  # these write docs/ and _site, which later checks read
            ok, out = run(n, c)
            print(out, flush=True)
            results.append(ok)
        with ThreadPoolExecutor(max_workers=max(1, args.j)) as pool:
            for ok, out in pool.map(lambda nc: run(*nc), rest):  # submission order
                print(out, flush=True)
                results.append(ok)
    failed = results.count(False)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
