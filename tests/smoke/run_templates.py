"""Run the template contract cases in tests/smoke/template_cases.json (#607).

The templates are the code users copy verbatim. Their contracts used to be
sixteen hand-written bash steps in blender-smoke.yml, which could only run in
CI. Each case is now data: a list of Blender or Python steps, the exit each
must return, and files the run must leave behind. This runner executes them
locally or in CI, writes one record per case to the smoke status file (a case
whose steps expect a non-zero exit is tabled as a falsifier by summarize.py),
and exits 1 when any case fails.

    python tests/smoke/run_templates.py --blender PATH
    python tests/smoke/run_templates.py --blender PATH --only pipeline-missing-input
    python tests/smoke/run_templates.py --check        # validate the case file, no Blender

Exit codes: 0 every selected case passed, 1 a case failed or the case file is
invalid, 2 usage.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from protocol import FORBIDDEN_FALSIFIER_EXITS  # noqa: E402
from run_example import DEFAULT_TIMEOUT, _now, append_status, stream  # noqa: E402

CASES = os.path.join(HERE, "template_cases.json")
CASE_KEYS = {"name", "template", "needs", "after", "steps", "nonempty", "magic", "_comment"}
STEP_KEYS = {"blender", "python", "expect_exit", "expect_output"}


def load(path=CASES):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def is_falsifier(case):
    return any(step.get("expect_exit", 0) != 0 for step in case["steps"])


def _repo_paths(args):
    return [a for a in args if a.startswith(("templates/", "tests/")) and "{" not in a]


def validate(data, root=ROOT):
    """Problems with the case file, as strings. Empty means valid."""
    problems = []
    fixtures = data.get("fixtures", {})
    seen = []
    falsified = set()
    for case in data.get("cases", []):
        name = case.get("name", "?")
        for key in set(case) - CASE_KEYS:
            problems.append(f"{name}: unknown key {key!r}")
        if name in seen:
            problems.append(f"{name}: duplicate case name")
        steps = case.get("steps") or []
        if not steps:
            problems.append(f"{name}: no steps")
        for i, step in enumerate(steps):
            for key in set(step) - STEP_KEYS:
                problems.append(f"{name} step {i}: unknown key {key!r}")
            kinds = [k for k in ("blender", "python") if k in step]
            if len(kinds) != 1:
                problems.append(f"{name} step {i}: needs exactly one of blender/python")
                continue
            want = step.get("expect_exit", 0)
            if "expect_exit" in step and want in FORBIDDEN_FALSIFIER_EXITS:
                problems.append(f"{name} step {i}: expect_exit {want} names no check "
                                f"(forbidden: {sorted(FORBIDDEN_FALSIFIER_EXITS)})")
            for path in _repo_paths(step[kinds[0]]):
                if not os.path.exists(os.path.join(root, path)):
                    problems.append(f"{name} step {i}: {path} does not exist")
        for need in case.get("needs", []):
            if need not in fixtures:
                problems.append(f"{name}: unknown fixture {need!r}")
        for dep in case.get("after", []):
            if dep not in seen:
                problems.append(f"{name}: 'after' names {dep!r}, which is not an earlier case")
        template = case.get("template")
        if template is not None:
            if not os.path.isdir(os.path.join(root, "templates", template)):
                problems.append(f"{name}: templates/{template} does not exist")
            elif steps and is_falsifier(case):
                falsified.add(template)
        seen.append(name)
    templates_dir = os.path.join(root, "templates")
    for template in sorted(os.listdir(templates_dir)):
        if os.path.isdir(os.path.join(templates_dir, template)) and template not in falsified:
            problems.append(f"templates/{template}: no falsifier case (a contract that "
                            "cannot fail witnesses nothing)")
    return problems


def expand(args, out):
    return [a.replace("{out}", out) for a in args]


def _make_outdirs(args):
    for flag, value in zip(args, args[1:]):
        if flag == "--outdir":
            os.makedirs(value, exist_ok=True)
        elif flag == "--report":
            os.makedirs(os.path.dirname(value) or ".", exist_ok=True)


def run_step(step, out, blender, xvfb=False, timeout=DEFAULT_TIMEOUT, runner=stream):
    """(ok, detail, exit) for one step."""
    if "blender" in step:
        cmd = [blender] + expand(step["blender"], out)
        if xvfb:
            cmd = ["xvfb-run", "-a"] + cmd
    else:
        cmd = [sys.executable] + expand(step["python"], out)
    _make_outdirs(cmd)
    print("  $ " + " ".join(cmd), flush=True)
    code, output = runner(cmd, timeout=timeout)
    want = step.get("expect_exit", 0)
    if code is None:
        return False, f"timeout after {timeout:g}s", None
    if code != want:
        return False, f"exited {code}, expected {want}", code
    marker = step.get("expect_output")
    if marker and marker not in output:
        return False, f"exited {code} as expected, but output lacks {marker!r}", code
    return True, "", code


def check_files(case, out):
    for path in expand(case.get("nonempty", []), out):
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            return f"{path} missing or empty"
    for path, magic in case.get("magic", []):
        path = expand([path], out)[0]
        if not os.path.isfile(path):
            return f"{path} missing"
        with open(path, "rb") as fh:
            if fh.read(len(magic)) != magic.encode("ascii"):
                return f"{path} does not start with {magic!r}"
    return ""


def select(data, only):
    """Cases to run, in file order, with every 'after' dependency pulled in."""
    by_name = {c["name"]: c for c in data["cases"]}
    if not only:
        return list(data["cases"])
    unknown = [n for n in only if n not in by_name]
    if unknown:
        raise SystemExit(f"unknown case(s): {', '.join(unknown)}; "
                         f"known: {', '.join(by_name)}")
    wanted, stack = set(), list(only)
    while stack:
        name = stack.pop()
        if name not in wanted:
            wanted.add(name)
            stack.extend(by_name[name].get("after", []))
    return [c for c in data["cases"] if c["name"] in wanted]


def run_cases(data, cases, blender, out, status=None, xvfb=False,
              timeout=DEFAULT_TIMEOUT, runner=stream):
    built = {}
    failed = 0
    for case in cases:
        name = case["name"]
        print(f"=== template case {name} ===", flush=True)
        ok, detail, code = True, "", None
        for need in case.get("needs", []):
            if need not in built:
                built[need] = ""
                for step in data["fixtures"][need]:
                    s_ok, s_detail, _ = run_step(step, out, blender, xvfb, timeout, runner)
                    if not s_ok:
                        built[need] = f"fixture {need}: {s_detail}"
                        break
            if built[need]:
                ok, detail = False, built[need]
                break
        if ok:
            for i, step in enumerate(case["steps"]):
                ok, step_detail, code = run_step(step, out, blender, xvfb, timeout, runner)
                if not ok:
                    detail = f"step {i}: {step_detail}"
                    break
        if ok:
            detail = check_files(case, out)
            ok = not detail
        record = {"name": f"template:{name}", "status": "PASS" if ok else "FAIL",
                  "detail": detail, "proc_exit": code, "ts": _now()}
        if is_falsifier(case):
            record["falsifier"] = True
        append_status(status, record)
        if ok:
            print(f"[PASS] template:{name}", flush=True)
        else:
            failed += 1
            print(f"[FAIL] template:{name}: {detail}", file=sys.stderr, flush=True)
    return failed


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--blender", help="Blender binary")
    p.add_argument("--only", action="append", default=None, help="run only this case (repeatable)")
    p.add_argument("--out", default=None, help="output directory (default: a new temp dir)")
    p.add_argument("--status", default=os.environ.get("BDT_SMOKE_STATUS"),
                   help="JSONL status file (default $BDT_SMOKE_STATUS)")
    p.add_argument("--xvfb", action="store_true", help="wrap Blender in xvfb-run -a")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    p.add_argument("--cases", default=CASES)
    p.add_argument("--check", action="store_true", help="only validate the case file")
    args = p.parse_args(argv)

    data = load(args.cases)
    problems = validate(data)
    for problem in problems:
        print(f"ERROR: {problem}", file=sys.stderr)
    if problems:
        return 1
    if args.check:
        n = len(data["cases"])
        print(f"template cases valid: {n} case(s), "
              f"{sum(is_falsifier(c) for c in data['cases'])} falsifier(s)")
        return 0
    if not args.blender:
        p.error("--blender is required unless --check")
    out = os.path.abspath(args.out or tempfile.mkdtemp(prefix="bdt-templates-"))
    os.makedirs(out, exist_ok=True)
    os.chdir(ROOT)  # case paths are repo-relative
    cases = select(data, args.only)
    failed = run_cases(data, cases, args.blender, out, args.status, args.xvfb, args.timeout)
    print(f"{len(cases) - failed} of {len(cases)} template case(s) passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
