"""A falsifier must fail the budget it targets, not an earlier check.

A falsifier that exits non-zero on some *earlier* budget proves nothing
about the budget it was built for. The exit code is right there to catch
it, so this makes the flag -> budget -> exit-code mapping machine-checked
instead of prose.

Worked example, from the run that motivated this file: `stone-archway`'s
arch falsifier began as ``--flat-arch``, laying the voussoirs as a flat
lintel. A lintel is 0.62 m shorter than the arch, so it tripped the
bounding-box budget (exit 8) and never reached the intrados circle fit
(exit 19) it existed to break. It was replaced by ``--off-circle``, which
keeps the angles, joints, materials, triangle count and envelope
identical and wanders only the intrados radius. Four other falsifiers
needed the same treatment in the same run.

The fix is always to change the model or the falsifier. Never widen a
band so an ill-aimed falsifier lands.

Two modes
---------

**Static (default, no Blender).** Reads each piece's README and script and
asserts they agree:

1. every falsifier flag in the README table is a real argparse flag;
2. every declared exit code appears in that README's exit-code table;
3. every falsifier row names the budget it targets, in its own column;
4. every falsifier-shaped flag in the script is documented.

**Runtime (``--run BLENDER``).** Executes each falsifier and asserts the
*observed* exit equals the declared one. This is the mode that catches a
falsifier tripping an earlier check. Where the script's own message names
the flag ("--flag is the designed fail"), the run must also print that text,
so a sibling check sharing the exit code cannot pass for the target (#603).
A falsifier whose code another check also returns, and whose message does not
name the flag, has a fragment of its check's message recorded in
tests/smoke/falsifier_messages.json; the run must print that instead, and the
static mode fails a shared-code falsifier with neither. Every run prints its
last ERROR line, which is the text to record. It costs one Blender launch per
falsifier: measured at 276 s for the whole showcase tree on one version
(160 falsifiers, 25 pieces, Blender 5.2.1). That is an authoring and cron
tool, not a per-PR smoke step. At 80 pieces and 800+ falsifiers one serial
sweep outgrew the smoke job's budget (#482), so ``--shard K/N`` runs only
every N-th piece starting at K (0-based, sorted by name), and the weekly cron
fans the sweep out across N jobs. Each run prints its wall time so the slow
pieces are visible.

Exit codes: 0 clean, 1 a mapping disagrees, 2 usage.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests", "smoke"))
from protocol import FORBIDDEN_FALSIFIER_EXITS, in_shard, parse_shard  # noqa: E402,F401
sys.path.insert(0, os.path.join(ROOT, "tests"))
from check_exit_code_readme import exit_code_sites  # noqa: E402

MESSAGES_PATH = os.path.join(ROOT, "tests", "smoke", "falsifier_messages.json")


def load_messages(path=MESSAGES_PATH):
    """{piece: {flag: message fragment}} for shared-code falsifiers (#603)."""
    if not os.path.isfile(path):
        return {}
    with io.open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return {k: v for k, v in data.items() if not k.startswith("_")}

SHOWCASE = os.path.join(ROOT, "showcase")

# Pieces that predate the falsifier-table convention. Tracked for backfill;
# a NEW piece without a table is an error, not an entry here. Empty since
# cart, hay-bale and stone-well gained tables (#203): a piece left listed
# here after its table lands would be skipped silently if the table were
# later deleted.
KNOWN_UNDOCUMENTED: set[str] = set()

# Flags that select a code path rather than break a contract. Per
# CONTRIBUTING.md these are explicitly not falsifiers.
NOT_FALSIFIERS = {
    "--output", "--engine", "--api", "--check-pixels", "--obj",
    "--samples", "--width", "--height", "--force-run", "--expect-sidecar",
    "--seed", "--quality", "--verbose", "--no-render",
}

FLAG_RE = re.compile(r"`?(--[a-z0-9][a-z0-9-]*)`?")


def _tables(text):
    """Every markdown table as (headers, rows-of-cells)."""
    out = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        if lines[i].strip().startswith("|") and i + 1 < len(lines) and re.match(
            r"^\|[\s:|-]+\|$", lines[i + 1].strip()
        ):
            headers = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            rows = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append([c.strip() for c in lines[j].strip().strip("|").split("|")])
                j += 1
            out.append((headers, rows))
            i = j
        else:
            i += 1
    return out


def _column(headers, *patterns):
    for idx, h in enumerate(headers):
        low = h.lower()
        if any(re.search(p, low) for p in patterns):
            return idx
    return None


def parse_readme(path):
    """(falsifiers {flag: (exit, target)}, exit_table {code: meaning})."""
    with io.open(path, encoding="utf-8") as fh:
        text = fh.read()
    falsifiers, exits = {}, {}
    for headers, rows in _tables(text):
        code_col = _column(headers, r"^exit$", r"exit code", r"^code$")
        if code_col is None:
            continue
        flag_col = _column(headers, r"falsifier", r"^flag$")
        if flag_col is not None:
            # The remaining column is the declared target budget. Every
            # falsifier has to say what it aims at; that is the whole point.
            target_col = next(
                (i for i in range(len(headers)) if i not in (flag_col, code_col)),
                None,
            )
            for r in rows:
                if len(r) <= max(flag_col, code_col):
                    continue
                m = FLAG_RE.search(r[flag_col])
                if not m or not r[code_col].strip().strip("`").isdigit():
                    continue
                target = ""
                if target_col is not None and len(r) > target_col:
                    target = r[target_col].strip()
                falsifiers[m.group(1)] = (
                    int(r[code_col].strip().strip("`")), target
                )
            continue
        # exit-code table: code column plus a meaning column
        mean_col = _column(headers, r"meaning", r"description")
        if mean_col is None:
            mean_col = 1 if len(headers) > 1 else None
        if mean_col is None:
            continue
        for r in rows:
            if len(r) <= max(code_col, mean_col):
                continue
            c = r[code_col].strip().strip("`")
            if c.isdigit():
                exits[int(c)] = r[mean_col]
    return falsifiers, exits


def script_flags(path):
    """store_true argparse flags declared in the script."""
    with io.open(path, encoding="utf-8") as fh:
        src = fh.read()
    flags = set()
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return flags
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if not (isinstance(fn, ast.Attribute) and fn.attr == "add_argument"):
            continue
        store_true = any(
            kw.arg == "action"
            and isinstance(kw.value, ast.Constant)
            and kw.value.value == "store_true"
            for kw in node.keywords
        )
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if arg.value.startswith("--") and store_true:
                    flags.add(arg.value)
    return flags


def piece_paths():
    for name in sorted(os.listdir(SHOWCASE)):
        d = os.path.join(SHOWCASE, name)
        if not os.path.isdir(d):
            continue
        readme = os.path.join(d, "README.md")
        script = os.path.join(d, name.replace("-", "_") + ".py")
        if os.path.isfile(readme) and os.path.isfile(script):
            yield name, readme, script


def misnamed_pieces(showcase=None):
    """Showcase directories piece_paths() would skip silently (#616): a piece
    needs README.md and <name with - as _>.py, or the gate never sees it."""
    showcase = showcase or SHOWCASE
    out = []
    for name in sorted(os.listdir(showcase)):
        d = os.path.join(showcase, name)
        if not os.path.isdir(d) or name.startswith((".", "_")):
            continue
        files = os.listdir(d)
        if not any(f.endswith((".py", ".md")) for f in files):
            continue  # an empty or asset-only directory is not a piece
        want = name.replace("-", "_") + ".py"
        missing = [f for f in ("README.md", want) if f not in files]
        if missing:
            out.append((name, "missing " + " and ".join(missing)
                        + " (the falsifier gate and the sweep skip this piece)"))
    return out


def expected_text(src, flag, recorded):
    """What a falsifier's run must print besides its code: the script's own
    "--flag is the designed fail" text, else the recorded fragment, else None."""
    return designed_fail_marker(src, flag) or recorded.get(flag)


def check_messages(name, src, falsifiers, recorded):
    """A falsifier whose code several checks return needs text that tells its
    check from the others (#603); recorded text must be in the script."""
    failures = []
    sites = exit_code_sites(ast.parse(src))
    for flag, (code, _target) in sorted(falsifiers.items()):
        text = recorded.get(flag)
        if text is not None and text not in src:
            failures.append((name, f"{flag}: recorded message {text!r} is not in the script "
                                   "(tests/smoke/falsifier_messages.json)"))
        elif sites[code] > 1 and expected_text(src, flag, recorded) is None:
            failures.append((name, f"{flag}: exit {code} is returned from {sites[code]} places; "
                                   "end its check's message with "
                                   f"'({flag} is the designed fail)' or record a fragment of it in "
                                   "tests/smoke/falsifier_messages.json"))
    for flag in sorted(set(recorded) - set(falsifiers)):
        failures.append((name, f"{flag}: recorded in tests/smoke/falsifier_messages.json "
                               "but not a falsifier in the README"))
    return failures


def check_static():
    failures, checked, pieces = list(misnamed_pieces()), 0, 0
    undocumented_only = []
    undocumented_pieces = []
    messages = load_messages()
    for name, readme, script in piece_paths():
        falsifiers, exits = parse_readme(readme)
        if falsifiers:
            with io.open(script, encoding="utf-8") as fh:
                failures += check_messages(name, fh.read(), falsifiers, messages.get(name, {}))
        if not falsifiers:
            if name in KNOWN_UNDOCUMENTED:
                undocumented_pieces.append(name)
                continue
            failures.append(
                (name, "no falsifier table mapping flag to target budget to "
                       "exit code")
            )
            continue
        pieces += 1
        flags = script_flags(script)
        for flag, (code, target) in sorted(falsifiers.items()):
            checked += 1
            if flag not in flags:
                failures.append(
                    (name, f"{flag} documented but not an argparse flag")
                )
                continue
            if code in FORBIDDEN_FALSIFIER_EXITS:
                failures.append(
                    (name, f"{flag} declares exit {code}, which names no check "
                           f"(forbidden: {sorted(FORBIDDEN_FALSIFIER_EXITS)})")
                )
                continue
            if code not in exits:
                failures.append(
                    (name, f"{flag} declares exit {code}, absent from the "
                           "exit-code table")
                )
                continue
            if not target:
                failures.append(
                    (name, f"{flag} names no target budget in its row")
                )
        for flag in sorted(flags - set(falsifiers) - NOT_FALSIFIERS):
            undocumented_only.append((name, flag))
    return failures, undocumented_only, checked, pieces, undocumented_pieces


RUN_TIMEOUT = 900  # seconds per Blender run, matching tests/smoke/run_example.py


def designed_fail_marker(src, flag):
    """The text a falsifier's own check prints, when the script names it.

    Many pieces end a check's message with "(--flag is the designed fail)".
    Where the script carries that text for ``flag``, a run that exits with
    the declared code but lacks it came through a sibling check that shares
    the code (#603), so the sweep requires it. None when the script does not
    name the flag in a message: such falsifiers are still judged by code
    alone.
    """
    marker = f"{flag} is the designed fail"
    return marker if marker in src else None


def last_error_line(out):
    # Pieces print "FAIL[code]: ..."; examples print "ERROR: ...".
    lines = [ln.strip() for ln in out.splitlines() if "FAIL[" in ln or "ERROR" in ln]
    return lines[-1][:200] if lines else ""


def judge(want, got, out, marker):
    """(ok, detail) for one falsifier run."""
    if got != want:
        return False, f"declared exit {want} but exited {got}"
    if marker is not None and marker not in out:
        return False, (f"exited {want} as declared, but not from the targeted check: "
                       f"output lacks '{marker}' (got: {last_error_line(out) or 'no ERROR line'})")
    return True, ""


def check_runtime(blender, only=None, shard=None):
    failures, checked = [], 0
    messages = load_messages()
    for index, (name, readme, script) in enumerate(piece_paths()):
        if only and name not in only:
            continue
        if not in_shard(index, shard):
            continue
        falsifiers, _exits = parse_readme(readme)
        with io.open(script, encoding="utf-8") as fh:
            src = fh.read()
        for flag, (want, _target) in sorted(falsifiers.items()):
            checked += 1
            marker = expected_text(src, flag, messages.get(name, {}))
            started = time.monotonic()
            out = ""
            try:
                proc = subprocess.run(
                    [blender, "--background", "--factory-startup", "--python-exit-code", "1",
                     "--python", script, "--", flag],
                    capture_output=True,
                    timeout=RUN_TIMEOUT,
                )
                got = proc.returncode
                out = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
            except subprocess.TimeoutExpired as exc:
                # subprocess.run kills Blender on expiry; record it and move on so
                # one hang cannot stall the weekly sweep.
                got = f"timeout after {RUN_TIMEOUT}s"
                out = ((exc.stdout or b"") + (exc.stderr or b"")).decode(
                    "utf-8", errors="replace")
            ok, detail = judge(want, got, out, marker)
            secs = time.monotonic() - started
            how = "code+message" if marker else "code"
            print(f"  {'ok' if ok else 'MISMATCH':9} {name} {flag}: want {want} ({how}), "
                  f"got {got} ({secs:.0f}s) {last_error_line(out)}", flush=True)
            if not ok:
                tail = out.strip().splitlines()[-20:]
                if tail:
                    print("    last output lines:", flush=True)
                    for line in tail:
                        print(f"      {line}", flush=True)
                failures.append((name, f"{flag} {detail}"))

    return failures, checked


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--run", metavar="BLENDER", default=None,
                   help="also execute each falsifier with this Blender binary")
    p.add_argument("--only", action="append", default=None,
                   help="limit the runtime mode to these piece names")
    p.add_argument("--shard", type=parse_shard, default=None, metavar="K/N",
                   help="runtime mode: only every N-th piece, starting at K (0-based)")
    args = p.parse_args(argv)

    failures, undocumented, checked, pieces, skipped = check_static()
    for name, flag in undocumented:
        failures.append((name, f"{flag} looks like a falsifier but is not in "
                               "the falsifier table"))

    if skipped:
        print(
            f"note: {len(skipped)} piece(s) predate the falsifier table and are "
            f"tracked for backfill: {', '.join(sorted(skipped))}"
        )

    if args.run:
        shard = f" (shard {args.shard[0]}/{args.shard[1]})" if args.shard else ""
        print(f"runtime falsifier sweep with {args.run}{shard}", flush=True)
        rt_failures, rt_checked = check_runtime(args.run, set(args.only or []) or None,
                                                args.shard)
        failures.extend(rt_failures)
        checked += rt_checked

    if failures:
        print(f"\n{len(failures)} falsifier mapping problem(s):", file=sys.stderr)
        for name, detail in failures:
            print(f"  ERROR: showcase/{name}: {detail}", file=sys.stderr)
        print(
            "\nA falsifier must fail the budget it targets. Fix a collision by "
            "changing the model or the falsifier, never by widening a band.",
            file=sys.stderr,
        )
        return 1

    print(
        f"falsifier-target checks passed: {checked} falsifier(s) across "
        f"{pieces} showcase piece(s)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
