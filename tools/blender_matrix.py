"""Run one Blender script on each LTS line and report the exact versions.

The pack's correctness claim is "it runs on 4.5 LTS and 5.2 LTS". This finds
a Blender binary for each requested series, runs the script headless on it,
and prints one line per series with the version the binary itself reports
and the exit code:

    python blender_matrix.py my_script.py
    python blender_matrix.py my_script.py --series 4.5,5.2,5.3 -- --my-arg 1
    python blender_matrix.py my_script.py --blender /opt/blender-4.5.14/blender --json

Binaries come from, in order: --blender PATH (repeatable), the environment
variables BLENDER_4_5 / BLENDER_5_2 / ... (one per series) and BLENDER,
`blender` on PATH, then the standard install locations for this OS. A series
is matched on major.minor exactly, so a 4.4 build never stands in for 4.5;
when several builds of one series are found, the highest point release runs.
Nothing is downloaded: get official builds from download.blender.org.

Each run is `blender --background --factory-startup --python-exit-code 1
--python SCRIPT -- ARGS`, so an uncaught exception exits 1.

Exit codes: 0 every series found and its run exited 0, 1 a run exited
non-zero or timed out, 3 a requested series has no binary, 2 usage.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys

DEFAULT_SERIES = ("4.5", "5.2")
VERSION_RE = re.compile(r"^Blender (\d+)\.(\d+)\.(\d+)(.*)$", re.M)
RUN_TIMEOUT = 900


def standard_locations(platform=sys.platform, home=os.path.expanduser("~")):
    if platform.startswith("win"):
        roots = [os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
        pats = [os.path.join(r, "Blender Foundation", "Blender*", "blender.exe") for r in roots]
        pats.append(os.path.join(roots[0], "Steam", "steamapps", "common", "Blender",
                                 "blender.exe"))
    elif platform == "darwin":
        pats = ["/Applications/Blender*.app/Contents/MacOS/Blender",
                os.path.join(home, "Applications", "Blender*.app", "Contents", "MacOS", "Blender")]
    else:
        pats = ["/opt/blender*/blender", "/usr/local/blender*/blender",
                os.path.join(home, "blender*", "blender"), "/snap/bin/blender"]
    found = []
    for pat in pats:
        found += sorted(glob.glob(pat))
    return found


def env_var(series):
    return "BLENDER_" + series.replace(".", "_")


def candidates(explicit=(), series=DEFAULT_SERIES, environ=None, which=shutil.which,
               locations=None):
    """Binary paths to probe, most explicit first, without duplicates."""
    environ = os.environ if environ is None else environ
    out = list(explicit)
    out += [environ[env_var(s)] for s in series if environ.get(env_var(s))]
    if environ.get("BLENDER"):
        out.append(environ["BLENDER"])
    on_path = which("blender")
    if on_path:
        out.append(on_path)
    out += standard_locations() if locations is None else locations
    seen, unique = set(), []
    for path in out:
        path = os.path.abspath(path)  # Windows will not launch a relative a/b.exe
        key = os.path.normcase(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def parse_version(output):
    """('5.2', (5, 2, 1), 'Blender 5.2.1 LTS') from `blender --version`, or None."""
    m = VERSION_RE.search(output or "")
    if not m:
        return None
    nums = tuple(int(g) for g in m.groups()[:3])
    return f"{nums[0]}.{nums[1]}", nums, m.group(0).strip()


def probe(path, run=subprocess.run):
    try:
        r = run([path, "--version"], capture_output=True, text=True, timeout=120,
                encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_version((r.stdout or "") + (r.stderr or ""))


def pick(paths, series, probe_fn=probe):
    """{series: (path, version tuple, version text)} with the highest point release each."""
    best = {}
    for path in paths:
        info = probe_fn(path)
        if info is None or info[0] not in series:
            continue
        s, nums, text = info
        if s not in best or nums > best[s][1]:
            best[s] = (path, nums, text)
    return best


def run_script(path, script, args, timeout=RUN_TIMEOUT, run=subprocess.run):
    cmd = [path, "--background", "--factory-startup", "--python-exit-code", "1",
           "--python", script, "--"] + list(args)
    try:
        r = run(cmd, capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired as exc:
        # keep what Blender printed before the kill: it shows where it hung (#638)
        return None, _text(exc.stdout) + _text(exc.stderr)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _text(out):
    """TimeoutExpired can hold bytes even when run() was asked for text."""
    if isinstance(out, bytes):
        return out.decode("utf-8", errors="replace")
    return out or ""


def _safe_streams():
    """Never crash on a character the console code page lacks (#632): on
    Windows a redirected stdout is cp1252 unless PYTHONUTF8 is set, and paths,
    source lines and Blender's output can hold anything."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="backslashreplace")
            except (ValueError, OSError):
                pass


def main(argv=None, probe_fn=probe, run=run_script):
    _safe_streams()
    argv = sys.argv[1:] if argv is None else argv
    script_args = []
    if "--" in argv:
        i = argv.index("--")
        argv, script_args = argv[:i], argv[i + 1:]
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("script", help="the Python file to run inside Blender")
    p.add_argument("--series", default=",".join(DEFAULT_SERIES),
                   help="comma-separated major.minor series (default 4.5,5.2)")
    p.add_argument("--blender", action="append", default=[], metavar="PATH",
                   help="a Blender binary to consider (repeatable)")
    p.add_argument("--timeout", type=float, default=RUN_TIMEOUT)
    p.add_argument("--json", action="store_true", help="print the results as JSON")
    p.add_argument("--tail", type=int, default=20,
                   help="lines of output to show for a failed run (default 20)")
    args = p.parse_args(argv)

    series = [s.strip() for s in args.series.split(",") if s.strip()]
    if not series or any(not re.fullmatch(r"\d+\.\d+", s) for s in series):
        p.error(f"--series {args.series!r}: give major.minor values like 4.5,5.2")
    if not os.path.isfile(args.script):
        p.error(f"no such script: {args.script}")
    for path in args.blender:
        if not os.path.isfile(path):
            p.error(f"--blender {path}: no such file")

    found = pick(candidates(args.blender, series), series, probe_fn)
    results = []
    for s in series:
        if s not in found:
            results.append({"series": s, "binary": None, "version": None, "exit": None,
                            "status": "not found",
                            "hint": f"set {env_var(s)} or pass --blender PATH"})
            continue
        path, _nums, text = found[s]
        code, out = run(path, args.script, script_args, args.timeout)
        status = "ok" if code == 0 else ("timeout" if code is None else "failed")
        row = {"series": s, "binary": path, "version": text, "exit": code, "status": status}
        if status != "ok":
            row["tail"] = out.splitlines()[-args.tail:]
        results.append(row)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            if r["binary"] is None:
                print(f"{r['series']:>5}  not found  ({r['hint']})")
                continue
            print(f"{r['series']:>5}  {r['version']}  exit {r['exit']}  {r['status']}  "
                  f"{r['binary']}")
            for line in r.get("tail", []):
                print(f"        | {line}")
    if any(r["binary"] is None for r in results):
        return 3
    return 0 if all(r["status"] == "ok" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
